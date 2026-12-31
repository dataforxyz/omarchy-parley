import json
import os
import subprocess
import unittest
from unittest.mock import patch

from parley import keys, paths, sessions, settings
from support import CLI, PrivateHome


class Settings(PrivateHome, unittest.TestCase):
    def test_atomic_and_validated(self):
        path = paths.settings_file()
        self.assertEqual(settings.load(), settings.DEFAULTS)
        self.assertFalse(path.exists())
        settings.update({"target": "es-MX"})
        before = path.stat().st_ino
        settings.update({"showTarget": False})
        self.assertNotEqual(before, path.stat().st_ino)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(settings.load()["target"], "es-MX")
        for changes in ({"showSource": False}, {"target": "auto"}, {"mode": "oops"},
                        {"mic": 1}, {"textSize": 9}, {"split": 0.86}):
            with self.assertRaises(ValueError):
                settings.update(changes)

    def test_failed_write_preserves_only_the_previous_settings(self):
        previous = settings.update({"engine": "local"})
        with patch("parley.paths.os.fsync", side_effect=OSError("full disk")), self.assertRaises(OSError):
            settings.update({"mic": True})
        self.assertEqual(settings.load(), previous)
        path = paths.settings_file()
        self.assertEqual(list(path.parent.iterdir()), [path])

    def test_repair_and_keep_unknown(self):
        path = paths.settings_file()
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"engine": "openai-live", "extra": ["hello"], "showTarget": False,
                                    "showSource": False, "textSize": "30", "target": []}))
        settings.update({"mic": True})
        self.assertEqual(settings.load(), settings.DEFAULTS | {"extra": ["hello"], "mic": True})

    def test_a_lost_engine_choice_never_becomes_the_cloud(self):
        path = paths.settings_file()
        for text in ("{", "[]", '{"setupDone": true, "mic": true}', '{"engine": "gone", "setupDone": true, "textSize": 20}'):
            settings.update({"engine": "local", "setupDone": True})
            self.assertFalse(settings.read()[1])
            path.write_text(text)
            self.assertTrue(settings.read()[1])
            self.assertFalse(settings.load()["setupDone"])
            for command in ("engine", "listen"):
                done = subprocess.run([CLI, command], stdin=subprocess.DEVNULL,
                                      capture_output=True, timeout=30)
                self.assertEqual((done.returncode, done.stdout), (1, b""))
                self.assertIn(b"Choose an engine", done.stderr)
            for changes in ({"textSize": 18}, {"setupDone": True}):
                with self.assertRaises(ValueError):
                    settings.update(changes)
            self.assertEqual(path.read_text(), text)
        self.assertEqual(settings.update({"engine": "local"})["textSize"], 20)
        self.assertFalse(settings.read()[1])


class Journals(PrivateHome, unittest.TestCase):
    def create(self, timestamp=123):
        journal = sessions.Journal()
        journal.record({"type": "session.started", "t": timestamp, "id": journal.id})
        journal.record({"type": "segment", "track": "me", "side": "source",
                        "lang": "de", "text": "Straße? [a-z] \033\r\x9b", "t": timestamp})
        journal.record({"type": "segment", "track": "them", "side": "target",
                        "lang": "en", "text": "Street?", "t": timestamp})
        return journal

    def test_private_search_crash_and_delete(self):
        journal = self.create()
        with self.assertRaises(BlockingIOError):
            sessions.delete(journal.id)
        journal.close()
        for path in (journal.path, paths.sessions_dir(), paths.data_dir()):
            self.assertEqual(path.stat().st_mode & 0o777, 0o700)
        for path in journal.path.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        transcript = (journal.path / paths.TRANSCRIPT).read_text()
        self.assertIn("Me · Original (de)", transcript)
        self.assertIn("Them · Translation (en)", transcript)
        self.assertNotRegex(transcript, r"[\r\033\x9b]")
        with (journal.path / paths.EVENTS).open("ab") as out:
            out.write(b'{"text":"\xc3')
        self.assertEqual(len(list(sessions.events(journal.id))), 3)
        for query in ("STRASSE", "[A-z]", "street?"):
            self.assertEqual(sessions.list_sessions(query)[0]["id"], journal.id)
        self.assertEqual(sessions.list_sessions(".*"), [])
        sessions.delete(journal.id)
        self.assertFalse(journal.path.exists())

    def test_transcript_survives_journal_read_error(self):
        journal = self.create()
        self.addCleanup(journal.close)
        original = journal.path / paths.TRANSCRIPT
        data = original.read_bytes()
        inode = original.stat().st_ino
        real_open = os.open

        def fail(name, *args, **kwargs):
            if name == paths.EVENTS:
                raise OSError("read failed")
            return real_open(name, *args, **kwargs)

        with patch("parley.sessions.os.open", side_effect=fail):
            with self.assertRaises(OSError):
                journal.record(dict(type="session.ended", saved=True))
        self.assertEqual(original.read_bytes(), data)
        self.assertEqual(original.stat().st_ino, inode)

    def test_corrupt_row_blocks_transcript_replacement(self):
        journal = self.create()
        self.addCleanup(journal.close)
        transcript = journal.path / paths.TRANSCRIPT
        inode = transcript.stat().st_ino
        journal.log.write("broken row\n")
        with self.assertRaises(OSError):
            journal.record(dict(type="session.ended", saved=True))
        self.assertEqual(transcript.stat().st_ino, inode)
        self.assertIn("Straße", transcript.read_text())

    def test_empty_and_id_collision(self):
        with (patch("parley.sessions.time.strftime", return_value="2020-05-13_191919"),
              patch("parley.sessions.secrets.randbits", side_effect=[1, 2, 2, 3])):
            empty = sessions.Journal()
            empty.record({"type": "session.started"})
            empty.record({"type": "session.ended"})
            empty.close()
            self.assertFalse(paths.sessions_dir().exists())
            first = self.create()
            first.close()
            second = self.create(234)
            second.close()
        self.assertEqual([empty.id, first.id, second.id], [f"2020-05-13_191919-{i}" for i in (1, 2, 3)])
        self.assertEqual(sessions.list_sessions()[0]["id"], second.id)

    def test_no_symlink_traversal(self):
        journal = self.create()
        journal.close()
        folder = journal.path
        real = folder.rename(self.root / "real")
        folder.symlink_to(real)
        with self.assertRaises(OSError):
            sessions.delete(journal.id)
        self.assertEqual(list(sessions.events(journal.id)), [])
        folder.unlink()
        folder.mkdir()
        (folder / paths.EVENTS).symlink_to(real / paths.EVENTS)
        self.assertEqual(list(sessions.events(journal.id)), [])
        (folder / "inside").symlink_to(real)
        sessions.delete(journal.id)
        self.assertTrue((real / paths.EVENTS).is_file())
        for invalid in (journal.id + "\n", "invalid", "../", "/tmp", journal.id + "/.."):
            with self.assertRaises(ValueError):
                sessions.delete(invalid)


class Keys(PrivateHome, unittest.IsolatedAsyncioTestCase):
    async def test_missing_locked_and_timeout(self):
        self.assertEqual(await keys.lookup("example"), ("missing", None))
        self.script("secret-tool", "echo locked >&2; exit 1")
        self.assertEqual(await keys.lookup("example"), ("unavailable", None))
        self.script("secret-tool", "exec sleep 30")
        with patch.object(keys, "_TIMEOUT", 0.1):
            self.assertEqual(await keys.lookup("example"), ("unavailable", None))
