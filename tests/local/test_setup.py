import argparse
import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from parley import localsetup, paths
from parley.local_artifacts import File


def tiny_wheel():
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as wheel:
        for package in ("numpy", "ctranslate2", "sentencepiece", "yaml"):
            wheel.writestr(f"{package}/__init__.py", "pass")
        for module in ("numpy/_core/_multiarray_umath", "ctranslate2/_ext",
                       "sentencepiece/_sentencepiece"):
            wheel.writestr(module + ".test.so", b"stub")
        wheel.writestr("sherpa_onnx/__init__.py", "pass")
        wheel.writestr("sherpa_onnx/lib/_sherpa_onnx.test.so", b"stub")
        wheel.writestr("sherpa_onnx/lib/libonnxruntime.so", b"stub")
    return archive.getvalue()


class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.dict(os.environ, XDG_DATA_HOME=temp))
        self.runtime, self.models = localsetup.locations()
        self.payload = {"test.whl": tiny_wheel(), "small/model.bin": b"speech", "mt/model.bin": b"text"}

        def artifact(name):
            data = self.payload[name]
            return File(name, "https://example.invalid/" + name, len(data),
                        hashlib.sha256(data).hexdigest())

        self.enterContext(mock.patch.object(localsetup, "wheels", return_value=(artifact("test.whl"),)))
        self.enterContext(mock.patch.object(localsetup, "MODELS",
                                            (artifact("small/model.bin"), artifact("mt/model.bin"))))
        self.fetch = self.enterContext(mock.patch("urllib.request.urlopen", side_effect=self.open_url))
        self.parser = argparse.ArgumentParser()
        localsetup.add_commands(self.parser.add_subparsers())

    def open_url(self, url, timeout):
        return io.BytesIO(self.payload[url.removeprefix("https://example.invalid/")])

    def run_cli(self, *options, code=0, kind="local"):
        args = self.parser.parse_args(["setup", kind, "--json", *options])
        with contextlib.redirect_stdout(io.StringIO()) as stdout, contextlib.redirect_stderr(io.StringIO()):
            status = args.func(args)
        output = [json.loads(line) for line in stdout.getvalue().splitlines()]
        self.assertEqual(status, code, output)
        return output

    def test_installations_are_independent(self):
        self.enterContext(mock.patch.object(localsetup, "speaker_wheels", localsetup.wheels))
        self.enterContext(mock.patch.object(localsetup, "SPEAKER_MODELS", localsetup.MODELS[:1]))
        self.run_cli("--yes", kind="speakers")
        self.assertTrue(localsetup.ready("speakers"))
        self.assertFalse(localsetup.ready())
        self.run_cli("--yes")
        self.run_cli("--remove", "--yes", kind="speakers")
        self.assertTrue(localsetup.ready())
        self.assertFalse(localsetup.ready("speakers"))
        self.run_cli("--yes", kind="speakers")
        self.run_cli("--remove", "--yes")
        self.assertTrue(localsetup.ready("speakers"))
        self.assertFalse(localsetup.ready())

    def test_status_and_decline_do_nothing(self):
        status, = self.run_cli("--status")
        self.assertFalse(status["ready"])
        self.assertEqual(status["bytes"], sum(map(len, self.payload.values())))
        self.assertEqual(Path(status["models"]), self.models)
        with mock.patch("sys.stdin", io.StringIO("n\n")):
            self.run_cli(code=1)
        self.fetch.assert_not_called()
        self.assertFalse(paths.data_dir().exists())

    def test_removal_does_not_quote_the_download_size(self):
        self.run_cli("--yes")
        args = self.parser.parse_args(["setup", "local", "--remove", "--yes"])
        with contextlib.redirect_stderr(io.StringIO()) as stderr, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(args.func(args), 0)
        self.assertIn("Remove Parley local\n", stderr.getvalue())
        self.assertNotIn("MB", stderr.getvalue())

    def test_install_progress_permissions_and_idempotence(self):
        lines = self.run_cli("--yes")
        self.assertEqual(lines[-1], dict(type="done", ready=True))
        self.assertEqual(lines[-2]["downloaded"], lines[-2]["bytes"])
        self.assertTrue(self.run_cli("--status")[0]["ready"])
        for path in paths.data_dir().rglob("*"):
            self.assertEqual(path.stat().st_mode & 0o777, 0o700 if path.is_dir() else 0o600)
        self.fetch.reset_mock()
        self.run_cli("--yes")
        self.fetch.assert_not_called()
        (self.models / "small/model.bin").unlink()
        self.assertFalse(localsetup.ready())

    def test_interruption_reuses_only_verified_files(self):
        self.fetch.side_effect = [io.BytesIO(self.payload["test.whl"]), KeyboardInterrupt()]
        self.assertEqual(self.run_cli("--yes", code=1)[-1]["type"], "error")
        self.assertFalse(localsetup.ready())
        self.fetch.side_effect = self.open_url
        self.fetch.reset_mock()
        self.run_cli("--yes")
        self.assertTrue(localsetup.ready())
        self.assertEqual(self.fetch.call_count, 2)

    def test_setup_again_repairs_damage_of_the_same_size(self):
        self.run_cli("--yes")
        downloads = self.fetch.call_count
        self.run_cli("--yes")
        self.assertEqual(self.fetch.call_count, downloads)
        for path in (self.models / "small/model.bin", self.runtime / "lib/yaml/__init__.py"):
            sound = path.read_bytes()
            path.write_bytes(bytes(len(sound)))
            self.assertTrue(localsetup.ready())  # the quick check cannot see it
            self.run_cli("--yes")
            self.assertEqual(path.read_bytes(), sound)
            self.assertEqual(self.fetch.call_count, downloads + 1)
            downloads += 1

    def test_damage_found_but_not_repaired_is_not_ready(self):
        self.run_cli("--yes")
        path = self.models / "small/model.bin"
        sound = path.read_bytes()
        path.write_bytes(bytes(len(sound)))
        with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")):
            self.run_cli("--yes", code=1)
        self.assertFalse(localsetup.ready())
        self.run_cli("--yes")
        self.assertTrue(localsetup.ready())
        self.assertEqual(path.read_bytes(), sound)

    def test_linked_parts_are_refused(self):
        for part in (self.runtime / "lib", self.runtime / "lib/yaml", self.runtime / "lib/sherpa_onnx", self.runtime / "lib/yaml/__init__.py",
                     self.models / "small", self.models / "small/model.bin"):
            self.run_cli("--yes")
            moved = part.with_name("moved")
            part.rename(moved)
            part.symlink_to(moved)
            self.assertFalse(localsetup.ready())
            if part.name in ("lib", "yaml", "sherpa_onnx", "small"):
                self.run_cli("--yes", code=1)
            part.unlink()
            moved.rename(part)

    def test_a_link_beside_the_packages_is_refused(self):
        self.run_cli("--yes")
        (self.runtime / "other").symlink_to("/")
        self.assertFalse(localsetup.ready())

    def test_hash_and_size_failures(self):
        for bad in (b"broken", b"short", b"too long"):
            with self.subTest(bad=bad):
                self.payload["small/model.bin"] = bad
                self.assertEqual(self.run_cli("--yes", code=1)[-1]["type"], "error")
                self.assertFalse(localsetup.ready())
                self.assertFalse((self.models / "small/model.bin").exists())
        self.run_cli("--remove", "--yes")
        self.assertFalse(self.models.exists())
        self.assertFalse(self.runtime.exists())

    def test_bad_package_hash_prevents_extraction(self):
        self.payload["test.whl"] = bytes(len(self.payload["test.whl"]))
        result = self.run_cli("--yes", code=1)
        self.assertIn("SHA-256", result[-1]["detail"])
        self.assertFalse((self.runtime / "lib").exists())
        self.assertFalse(localsetup.ready())

    def test_unsafe_archive(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as wheel:
            wheel.writestr("../../../escape", "do not unpack")
        self.payload["test.whl"] = buf.getvalue()
        with mock.patch.object(localsetup, "wheels", return_value=(File(
                "test.whl", "https://example.invalid/test.whl", len(buf.getvalue()),
                hashlib.sha256(buf.getvalue()).hexdigest()),)):
            self.run_cli("--yes", code=1)
        self.assertFalse((self.runtime.parent / "escape").exists())

    def test_removal_preserves_other_data(self):
        self.run_cli("--yes")
        other = [self.runtime / "lib/keep", self.models / "small/keep", paths.sessions_dir() / "keep"]
        for path in other:
            path.parent.mkdir(exist_ok=True)
            path.write_text("mine")
        result = self.run_cli("--remove", "--yes")
        self.assertEqual(result[-1], dict(type="done", ready=False))
        self.assertFalse(localsetup.ready())
        self.assertFalse((self.models / "small/model.bin").exists())
        for path in other:
            self.assertEqual(path.read_text(), "mine")

    def test_never_follow_symlinks(self):
        outside = paths.sessions_dir()
        outside.mkdir(parents=True)
        keep = outside / "model.bin"
        keep.write_text("keep")
        self.models.parent.symlink_to(outside)
        for options in ((), ("--remove",)):
            self.run_cli(*options, "--yes", code=1)
        self.models.parent.unlink()
        self.run_cli("--yes")
        (self.models / "small").rename(self.models / "moved")
        (self.models / "small").symlink_to(outside)
        self.run_cli("--remove", "--yes")
        self.assertEqual(keep.read_text(), "keep")

    def test_empty_directories_and_repeated_removal(self):
        self.run_cli("--remove", "--yes")
        self.assertFalse(paths.data_dir().exists())
        self.runtime.parent.mkdir(parents=True)
        self.run_cli("--yes")
        keep = self.runtime / "empty"
        keep.mkdir()
        self.run_cli("--remove", "--yes")
        self.assertTrue(keep.is_dir())
        self.assertTrue(self.runtime.parent.is_dir())
        self.assertFalse(self.models.parent.exists())

    def test_tampered_inventory_cannot_escape(self):
        self.run_cli("--yes")
        keep = self.runtime.parent / "keep"
        keep.write_text("mine")
        index = self.runtime / ".files"
        inventory = json.loads(index.read_bytes())
        inventory["files"].extend(["../keep", str(keep)])
        index.write_text(json.dumps(inventory))
        self.run_cli("--remove", "--yes")
        self.assertEqual(keep.read_text(), "mine")

    def test_unowned_directory(self):
        self.models.mkdir(parents=True)
        keep = self.models / "keep"
        keep.write_text("important")
        self.run_cli("--remove", "--yes", code=1)
        self.assertEqual(keep.read_text(), "important")
