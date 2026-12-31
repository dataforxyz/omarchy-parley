import json
import os
import select
import subprocess
import sys
import time
import unittest
from dataclasses import fields
from pathlib import Path

from parley import paths, sessions
from parley.engines.base import EngineInfo
from support import CLI, PrivateHome

SCRIPTED = str(Path(__file__).with_name("scripted.py"))


class Cli(PrivateHome, unittest.TestCase):
    def cli(self, *args, code=0, stdin=None):
        result = subprocess.run(args, input=stdin, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def test_keys_include_no_material(self):
        secret = os.urandom(24).hex().encode()
        self.script("secret-tool", """
            echo "$@" > "$HOME/arguments"
            env > "$HOME/environment"
            case "$1" in
            store) cat > "$HOME/secret" ;;
            lookup) cat "$HOME/secret" ;;
            clear) rm "$HOME/secret" ;;
            esac
        """)
        for action in ("set", "status", "clear"):
            result = self.cli(CLI, "key", action, "example", "--json",
                              stdin=secret if action == "set" else None)
            self.assertNotIn(secret, result.stdout + result.stderr)
            self.assertNotIn(secret, (self.root / "environment").read_bytes())
            self.assertNotIn(secret, (self.root / "arguments").read_bytes())
            self.assertTrue((self.root / "arguments").read_text().endswith(
                "service parley account example\n"))
            self.assertEqual(json.loads(result.stdout), {"provider": "example",
                             "key": "missing" if action == "clear" else "set"})
        self.script("secret-tool", "cat >&2; exit 1")
        result = self.cli(CLI, "key", "set", "example", "--json", stdin=secret, code=1)
        self.assertNotIn(secret, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)["key"], "unavailable")

    def test_help_is_descriptive_and_parse_errors_hide_values(self):
        help_text = self.cli(CLI, "--help").stdout.decode()
        self.assertIn("captions and translation", help_text)
        self.assertIn("manage provider keys in the system keyring", help_text)
        key_help = self.cli(CLI, "key", "set", "--help").stdout.decode()
        self.assertIn("provider", key_help)
        self.assertIn("stdin", key_help)
        secret = "do-not-print-this"
        result = self.cli(CLI, "key", "set", "example", secret, code=2)
        self.assertNotIn(secret.encode(), result.stdout + result.stderr)

    def test_sample_translation_requires_the_full_flag_and_a_supported_mode(self):
        self.script("secret-tool", 'touch "$HOME/lookup"')
        for engine, mode, flag in [("openai-phrases", "translate", "--test"),
                                   ("openai-phrases", "transcribe", "--test-translation"),
                                   ("openai-live", "translate", "--test-translation")]:
            self.cli(CLI, "key", "check", engine, mode, "auto", "en", flag, code=2)
        self.assertFalse((self.root / "lookup").exists())

    def test_missing_locked_and_malformed_keys_fail_locally(self):
        for script, code in (("exit 1", "no-key"), ("echo locked >&2; exit 1", "keyring"),
                             ("echo 'malformed key'", "bad-key")):
            self.script("secret-tool", script)
            result = self.cli(CLI, "key", "check", "openai-live", "translate", "auto", "en", "--json", code=1)
            self.assertEqual(json.loads(result.stdout), {"type": "error", "code": code})
            self.assertEqual(result.stderr, b"")

    def test_cancelling_a_key_check_stops_a_blocked_lookup(self):
        self.script("secret-tool", 'echo $$ > "$HOME/lookup"; exec sleep 8')
        marker = self.root / "lookup"
        with subprocess.Popen([CLI, "key", "check", "openai-live", "translate", "auto", "en"]) as proc:
            while proc.poll() is None and not (marker.exists() and marker.read_text()):
                time.sleep(.01)
            child = os.pidfd_open(int(marker.read_text()))
            self.addCleanup(os.close, child)
            proc.terminate()
            proc.wait(timeout=2)
            self.assertTrue(select.select([child], [], [], 1)[0], "keyring lookup outlived cancellation")

    def test_closed_output(self):
        closed = ("sh", "-c", 'exec "$@" >&-', "sh", CLI)
        self.cli(*closed, "settings", "set", "textSize=23")
        self.cli(*closed, "stop", code=3)
        self.cli(*closed, "follow")
        reader, writer = os.pipe()
        os.close(reader)
        with os.fdopen(writer, "wb") as pipe:
            subprocess.run([CLI, "--help"], stdout=pipe, check=True, timeout=10)

    def test_engines(self):
        self.script("secret-tool", "echo test-secret-value")
        result = self.cli(sys.executable, SCRIPTED, "key", "engines", "--json")
        self.assertNotIn(b"test-secret-value", result.stdout + result.stderr)
        paid, free, _ = json.loads(result.stdout)
        self.assertEqual(set(paid), {f.name for f in fields(EngineInfo)} | {"available", "key"})
        self.assertIsNone(paid["available"])
        self.assertEqual(paid["key"], "set")
        self.assertIsNone(free["key"])

    def test_settings_and_sessions(self):
        self.cli(CLI, "settings", "set", "mic=true", "target=es", "--json")
        self.assertTrue(json.loads(self.cli(CLI, "settings", "--json", "get", "mic").stdout))
        self.cli(CLI, "settings", "get", "unknown", "--json", code=3)
        self.assertEqual(json.loads(self.cli(CLI, "sessions", "list", "--json").stdout), [])
        self.cli(CLI, "sessions", "search", "missing", code=3)
        journal, transcript, _ = self.journal()
        self.cli(CLI, "sessions", "delete", journal.id, "../", code=2)
        self.assertTrue(transcript.exists())
        self.assertEqual(json.loads(self.cli(CLI, "status", "--json", code=3).stdout),
                         {"ok": False, "code": "not-running"})

    def test_summon_without_shell(self):
        self.script("omarchy-shell", """printf '%s\\n' "$@" > "$HOME/args"; echo ok""")
        for args in (["start"], ["settings", "open"]):
            self.cli(CLI, *args)
            self.assertEqual((self.root / "args").read_text().splitlines(),
                             ["shell", "summon", paths.PLUGIN_ID, json.dumps({"action": args[0]}, separators=(",", ":"))])
        self.script("omarchy-shell", "echo unknown")
        result = self.cli(CLI, "open", code=1)
        self.assertIn(b"enable", result.stderr.lower())

    def journal(self):
        journal = sessions.Journal()
        journal.record(dict(type="session.started", t=100, id=journal.id))
        for seg, start, word in ((3, 110, "third"), (2, 103, "second"), (1, 103, "first")):
            journal.record(dict(type="segment", t=115, seg=seg, start=start, text=word,
                                track="them", side="source", lang="en"))
        transcript = journal.path / paths.TRANSCRIPT
        inode = transcript.stat().st_ino
        journal.record(dict(type="session.ended", seconds=19, t=120))
        journal.close()
        return journal, transcript, inode

    def test_speech_order(self):
        journal, transcript, inode = self.journal()
        saved = [e["text"] for e in sessions.events(journal.id) if e["type"] == "segment"]
        self.assertEqual(saved, ["third", "second", "first"])
        self.assertNotEqual(inode, transcript.stat().st_ino)
        printed = self.cli(CLI, "sessions", "show", journal.id).stdout.decode()
        self.assertEqual(printed, transcript.read_text())
        refused = self.cli(CLI, "sessions", "show", journal.id, "--json", "--max-bytes", "1", code=4)
        self.assertFalse(refused.stdout)
        self.assertLess(printed.index("first"), printed.index("second"))
        self.assertLess(printed.index("second"), printed.index("third"))

    def test_search_stdin(self):
        journal, _, _ = self.journal()
        result = self.cli(CLI, "sessions", "search", "-", "--json", stdin=b"FiRST\n")
        self.assertEqual(json.loads(result.stdout)[0]["id"], journal.id)
        self.cli(CLI, "sessions", "search", "-", stdin=b"first\n\n", code=3)
        self.cli(CLI, "sessions", "search", "-", stdin=b"x" * 70000, code=2)

    def test_old_duration(self):
        self.journal()
        self.assertEqual(sessions.list_sessions()[0]["duration"], 19)
