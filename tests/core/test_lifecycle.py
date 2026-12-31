import contextlib
import ctypes
import json
import os
import select
import signal
import socket
import subprocess
import sys
import time
import unittest
import wave
from pathlib import Path

from parley import paths, sessions, settings
from private_audio import PrivateAudio, terminate
from test_cli import SCRIPTED


def recorders(pid, prefix=(b"parec",)):
    """Only inspect direct children of the engine this test started."""
    info = Path(f"/proc/{pid}/task/{pid}/children")
    result = []
    for child in info.read_text().split():
        with contextlib.suppress(FileNotFoundError):
            cmd = Path(f"/proc/{child}/cmdline").read_bytes().split(b"\0")
            if tuple(cmd[:len(prefix)]) == prefix:
                result.append(int(child))
    return result


class Lifecycle(PrivateAudio, unittest.TestCase):
    def launch(self, script, *flags):
        self.seen = []
        self.pids = []
        command = [sys.executable, SCRIPTED, script, "listen", "--json", *flags]
        self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, bufsize=0)
        for file in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            self.addCleanup(file.close)
        self.addCleanup(terminate, self.proc)
        self.started = self.until(type="session.started")

    def start(self, script="normal", *, mic=False):
        self.launch(script, "--mic" if mic else "--no-mic")
        self.until(state="listening")
        if script != "empty":
            self.until(type="partial")
        if script not in ("bad-key", "no-credit", "unsupported-language"):
            self.pids = recorders(self.proc.pid)
            self.assertTrue(self.pids)

    def until(self, **fields):
        deadline = time.monotonic() + 30
        while True:
            if not select.select([self.proc.stdout], [], [], max(deadline - time.monotonic(), 0))[0]:
                self.fail(f"waiting for {fields}, saw {self.seen}")
            line = self.proc.stdout.readline()
            if not line:
                self.fail(f"waiting for {fields}, saw {self.seen}, stderr {self.proc.stderr.read()}")
            item = json.loads(line)
            self.seen.append(item)
            if fields.items() <= item.items():
                return item

    def send(self, **command):
        self.proc.stdin.write(json.dumps(command).encode() + b"\n")

    def finish(self, *, reason="stopped", code=0, saved=True, broken=False):
        self.assertEqual(self.proc.wait(30), code)
        self.assertEqual(self.proc.stderr.read(), b"")
        if not broken:
            self.seen.extend(json.loads(line) for line in self.proc.stdout)
            self.assertEqual(self.seen[-1]["type"], "session.ended")
            self.assertEqual(self.seen[-1]["reason"], reason)
            self.assertEqual(self.seen[-1]["saved"], saved)
        self.assertFalse(paths.control_socket().exists())
        for pid in self.pids:
            self.assertFalse(Path(f"/proc/{pid}").exists())
        events = list(sessions.events(self.started["id"]))
        if saved:
            self.assertEqual(events[-1]["type"], "session.ended")
            self.assertEqual(events[-1]["reason"], reason)
            self.assertNotIn("path", events[0])
        else:
            self.assertFalse(Path(self.started["path"]).exists())
        return events

    def stop_by(self, way):
        self.start()
        if way == "stdin":
            self.send(cmd="stop")
        elif way == "eof":
            self.proc.stdin.close()
        elif way == "socket":
            self.assertEqual(sessions.request({"cmd": "stop"}), {"ok": True})
        elif way == "pipe":
            self.proc.stdout.close()
        else:
            self.proc.send_signal(way)
        reason = "shell-closed" if way in ("eof", "pipe") else "stopped"
        events = self.finish(reason=reason, broken=way == "pipe")
        self.assertIn("drained.", events[1]["text"])
        self.assertEqual(events[-2]["text"], "Goodbye")
        self.assertGreater(events[-1]["seconds"], 0)
        self.assertAlmostEqual(events[-1]["cost"], events[-1]["seconds"] * .01)

    def test_stop_command(self):
        self.stop_by("stdin")

    def test_stop_when_shell_goes_away(self):
        self.stop_by("eof")

    def test_stop_from_socket(self):
        self.stop_by("socket")

    def test_stop_when_nobody_reads(self):
        self.stop_by("pipe")

    def test_stop_on_sigint(self):
        self.stop_by(signal.SIGINT)

    def test_stop_on_sigterm(self):
        self.stop_by(signal.SIGTERM)

    def test_stop_on_sighup(self):
        self.stop_by(signal.SIGHUP)

    def test_drain_deadline_and_second_stop(self):
        self.start("slow")
        started = time.monotonic()
        self.send(cmd="stop")
        self.until(state="stopping")
        self.send(cmd="stop")
        self.finish()
        self.assertLess(time.monotonic() - started, 5)
        self.start("slow")
        started = time.monotonic()
        self.send(cmd="stop")
        self.finish()
        self.assertAlmostEqual(time.monotonic() - started, 8, delta=2)

    def test_speech_immediately_after_device_change(self):
        self.pactl("load-module", "module-null-sink", "sink_name=b")
        self.wait_for(lambda: "b.monitor" in self.pactl("list", "short", "sources"))
        self.pactl("set-default-sink", "a")
        settings.update({"saveAudio": True})
        self.start()
        self.pactl("set-default-sink", "b")
        tone = (b"\0\x20" * 8 + b"\0\xe0" * 8) * 600
        subprocess.run(["paplay", "--device=b", "--raw", "--format=s16le",
                        "--channels=1", "--rate=16000"], input=tone, check=True, timeout=30)
        self.wait_for(lambda: set(recorders(self.proc.pid)) - set(self.pids))
        self.send(cmd="stop")
        events = self.finish()
        self.assertFalse(events[-1]["complete"])
        self.assertTrue(any(e.get("code") == "missed" for e in events))
        with wave.open(str(Path(self.started["path"]) / "audio-them.wav")) as wav:
            samples = memoryview(wav.readframes(wav.getnframes())).cast("h")
            self.assertGreater(max(samples), 500)

    def test_no_device_and_storage_failure_keep_session_controllable(self):
        self.launch("empty", "--device=missing-source")
        self.until(type="error", code="no-audio-device", fatal=False)
        self.until(state="reconnecting")
        self.send(cmd="stop")
        self.finish(saved=False)

        paths.data_dir().parent.mkdir(parents=True, exist_ok=True)
        paths.data_dir().write_text("not a directory")
        self.launch("normal")
        self.until(type="error", code="transcript-not-saved", fatal=False)
        self.until(type="partial")
        self.assertFalse(sessions.request({"cmd": "status"})["saving"])
        self.send(cmd="stop")
        self.finish(saved=False)

    def test_save_audio_with_one_recorder_per_track(self):
        settings.update({"saveAudio": True})
        self.start(mic=True)
        for name in ("them", "me"):
            if not any(e["type"] == "audio" and e["track"] == name for e in self.seen):
                self.until(type="audio", track=name)
        self.assertEqual(len(recorders(self.proc.pid)), 2)
        self.send(cmd="configure", mic=False)
        self.until(type="config", mic=False)
        self.assertEqual(len(recorders(self.proc.pid)), 1)
        tone = (b"\\0\\x20" * 8 + b"\\0\\xe0" * 8) * 750
        subprocess.run(["paplay", "--device=a", "--raw", "--format=s16le",
                        "--channels=1", "--rate=16000"], input=tone, check=True, timeout=30)
        self.send(cmd="stop")
        events = self.finish()
        self.assertEqual(sum(e["type"] == "audio" for e in events), 2)
        for name in ("them", "me"):
            with wave.open(str(Path(self.started["path"]) / f"audio-{name}.wav")) as wav:
                self.assertEqual(wav.getframerate(), 16000)
                samples = memoryview(wav.readframes(wav.getnframes())).cast("h")
                self.assertGreater(len(samples), 0)
                self.assertEqual(max(samples) > 500, name == "them")

    def test_empty_single_instance_stale_socket_and_permissions(self):
        paths.private_dir(paths.runtime_dir())
        with socket.socket(socket.AF_UNIX) as stale:
            stale.bind(str(paths.control_socket()))
        self.start("empty")
        for file in (paths.control_socket(), paths.lock_file()):
            self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(paths.runtime_dir().stat().st_mode & 0o777, 0o700)
        inode = paths.control_socket().stat().st_ino
        second = subprocess.run([sys.executable, SCRIPTED, "empty", "engine"],
                                input=b"", capture_output=True, timeout=30)
        self.assertEqual(second.returncode, 1)
        self.assertEqual(json.loads(second.stdout)["code"], "already-running")
        self.assertEqual(paths.control_socket().stat().st_ino, inode)
        status = sessions.request({"cmd": "status"})
        self.assertIsNone(status["path"])
        self.assertEqual(status["id"], self.started["id"])
        self.assertFalse(paths.sessions_dir().exists())
        self.send(cmd="stop")
        self.finish(saved=False)
        self.assertFalse(paths.sessions_dir().exists())

    def test_sigkill_removes_recorders_and_replaces_socket(self):
        # Adopt this test's orphaned recorders, even in containers with a minimal PID 1.
        libc = ctypes.CDLL(None)
        previous = ctypes.c_int()
        self.assertEqual(libc.prctl(37, ctypes.byref(previous), 0, 0, 0), 0)
        self.assertEqual(libc.prctl(36, 1, 0, 0, 0), 0)
        self.addCleanup(libc.prctl, 36, previous.value, 0, 0, 0)
        self.start(mic=True)
        pids = self.wait_for(lambda: recorders(self.proc.pid)
                             if len(recorders(self.proc.pid)) == 2 else None)
        pids += recorders(self.proc.pid, (b"pactl", b"subscribe"))
        self.proc.kill()
        self.proc.wait(30)
        for pid in pids:
            self.wait_for(lambda: os.waitpid(pid, os.WNOHANG)[0])
        self.start("empty")
        self.send(cmd="stop")
        self.finish(saved=False)

    def test_reconnect_one_track(self):
        self.start("drop", mic=True)
        if not any(e.get("text") == "run them 2" for e in self.seen):
            self.until(text="run them 2")
        if not any(e.get("text") == "run me 1" for e in self.seen):
            self.until(text="run me 1")
        self.assertTrue(any(e.get("state") == "reconnecting" for e in self.seen))
        self.assertTrue(any(e.get("code") == "network" for e in self.seen))
        self.send(cmd="stop")
        events = self.finish()
        self.assertEqual({e["track"] for e in events if e["type"] == "segment"}, {"me", "them"})
        self.assertEqual((self.root / "closed").read_text().splitlines(), ["openai-live"])

    def test_pause_then_play(self):
        self.start("pause")
        self.until(state="paused")
        # Each stretch of capture sends 2 silent blocks, then nothing for the 3 before the
        # pause. A busy machine can restart the recorder, which starts another stretch.
        blocks = round(sessions.request({"cmd": "status"})["usage"]["seconds"] * 10)
        self.assertEqual(blocks % 2, 0)
        self.assertLess(blocks, 20)
        tone = (b"\0\x20" * 8 + b"\0\xe0" * 8) * 750
        subprocess.run(["paplay", "--device=a", "--raw", "--format=s16le",
                        "--channels=1", "--rate=16000"], input=tone, check=True, timeout=30)
        self.until(type="partial")  # captions start again
        self.send(cmd="stop")
        self.finish()

    def test_mic_from_outside(self):
        def mic(*state):
            return subprocess.run([Path(__file__).resolve().parents[2] / "bin/parley", "mic", *state], capture_output=True, text=True, timeout=30)

        self.assertEqual(mic().returncode, 3)
        self.start()
        self.assertEqual(mic().stdout, "Microphone on\n")
        self.until(type="config", mic=True)
        self.until(text="run me 1")
        self.assertEqual(mic().stdout, "Microphone off\n")
        self.until(type="config", mic=False)
        self.assertEqual(recorders(self.proc.pid), self.pids)
        self.assertEqual(mic("off").stdout, "Microphone off\n")
        # Quick presses alternate without waiting for the microphone to open.
        self.assertEqual([sessions.request({"cmd": "mic"})["mic"] for _ in range(3)], [True, False, True])
        self.assertEqual(sessions.request({"cmd": "mic", "on": "yes"})["code"], "invalid-settings")
        self.wait_for(lambda: sessions.request({"cmd": "status"})["settings"]["mic"])
        self.assertFalse(paths.settings_file().exists())
        self.send(cmd="stop")
        self.finish()

    def test_configure_status_and_insights(self):
        self.start("warn")
        initial = sessions.request({"cmd": "status"})
        self.assertEqual(initial["path"], self.started["path"])
        self.assertEqual(initial["partials"][0]["text"], "run them 1")
        self.assertTrue(sessions.list_sessions()[0]["live"])
        with self.assertRaises(BlockingIOError):
            sessions.delete(initial["id"])
        note = {"cmd": "insight", "text": "help", "from": "test"}
        self.assertEqual(sessions.request(note)["code"], "insights-off")
        self.assertTrue(sessions.request({"cmd": "configure", "insights": True})["ok"])
        self.assertEqual(sessions.request(dict(note, session="2021-01-01_123456"))["code"], "not-running")
        self.assertTrue(sessions.request(dict(note, session=initial["id"]))["ok"])
        self.until(type="insight")
        self.send(cmd="configure", mic=True)
        self.until(type="config", mic=True)
        self.until(text="run me 1")
        self.assertIn(self.pids[0], recorders(self.proc.pid))
        self.send(cmd="configure", mic=False)
        self.until(type="config", mic=False)
        self.assertEqual(recorders(self.proc.pid), self.pids)
        self.send(cmd="configure", target="fr")
        self.until(type="config", target="fr")
        self.until(text="run them 2")
        self.send(cmd="configure", engine="other", mode="transcribe")
        self.until(type="config", engine="other")
        self.until(text="run them 1")
        self.assertEqual(sessions.request({"cmd": "status"})["id"], initial["id"])
        self.assertFalse(paths.settings_file().exists())
        self.send(cmd="stop")
        events = self.finish()
        self.assertEqual(sum(e.get("code") == "overloaded" for e in events), 1)
        self.assertFalse([e for e in events if e["type"] == "error" and e["code"] != "overloaded"])
        self.assertEqual((self.root / "closed").read_text().splitlines(), ["openai-live", "other"])

    def test_refused_change_keeps_captions_running(self):
        self.start()
        for change, code in (({"target": "de"}, "unsupported-language"),
                             ({"engine": "locked", "mode": "transcribe"}, "no-key")):
            with self.subTest(code=code):
                self.send(cmd="configure", **change)
                self.assertFalse(self.until(type="error", code=code)["fatal"])
                kept = self.until(type="config")
                self.assertEqual((kept["engine"], kept["mode"], kept["target"]),
                                 ("openai-live", "translate", "en"))
        self.assertEqual(recorders(self.proc.pid), self.pids)
        self.assertEqual(sessions.request({"cmd": "status"})["partials"][0]["text"], "run them 1")
        # A later, valid change still applies.
        self.send(cmd="configure", target="fr")
        self.until(type="config", target="fr")
        self.until(text="run them 2")
        self.send(cmd="stop")
        self.finish()

    def test_fatal_codes_and_no_key_in_output(self):
        secret = os.urandom(24).hex()
        self.script("secret-tool", f"echo {secret}")
        for code in ("bad-key", "no-credit", "unsupported-language"):
            with self.subTest(code=code):
                self.start(code)
                events = self.finish(reason="error", code=1)
                self.assertTrue(any(e.get("code") == code and e.get("fatal") for e in events))
                self.assertNotIn(secret, json.dumps(self.seen))
                self.assertNotIn(secret, json.dumps(events))
                for file in Path(self.started["path"]).iterdir():
                    self.assertNotIn(secret, file.read_text())
