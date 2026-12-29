import json
import os
import select
import subprocess
import threading
import unittest

from private_audio import PrivateAudio, terminate
from parley import paths
from support import CLI, PrivateHome


class AudioChecks(PrivateAudio, unittest.TestCase):
    def start_test(self, *args):
        process = subprocess.Popen([CLI, "test-audio", *args, "--json"],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(terminate, process)
        return process

    def play(self, sink):
        self.wait_for(lambda: "Parley" in self.pactl("list", "source-outputs"))
        playback = subprocess.run(
            ["paplay", f"--device={sink}", "--raw", "--format=s16le", "--channels=1",
             "--rate=24000"], input=(b"\0\x20" * 8 + b"\0\xe0" * 8) * 1500, capture_output=True, timeout=5)
        self.assertEqual(playback.returncode, 0, playback.stderr)

    def unplug(self, during_replay):
        headphones = self.pactl("load-module", "module-null-sink", "sink_name=headphones")
        self.pactl("set-default-sink", "headphones")
        self.wait_for(lambda: self.pactl("get-default-sink") == "headphones")
        self.assertEqual(self.pactl("get-default-source"), "mic_a")
        process = self.start_test("mic", "--playback")
        self.play("a")
        # The one-second synthetic input has ended. Listen to the fallback
        # sink from now until the end of replay, including the device switch.
        for _ in range(21):
            self.assertIn("level", json.loads(process.stdout.readline()))
        monitor = subprocess.Popen(["parec", "--device=a.monitor", "--raw", "--format=s16le",
                                    "--channels=1", "--rate=8000", "--latency-msec=25"],
                                   stdout=subprocess.PIPE)
        samples = bytearray()
        def listen():
            for block in iter(lambda: monitor.stdout.read(800), b""):
                samples.extend(block)
        reader = threading.Thread(target=listen)
        reader.start()
        self.addCleanup(monitor.stdout.close)
        self.addCleanup(reader.join)
        self.addCleanup(terminate, monitor)
        self.wait_for(lambda: samples)
        if during_replay:
            self.wait_for(lambda: "Parley" in self.pactl("list", "sink-inputs"))
        self.pactl("unload-module", headphones)
        stdout, stderr = process.communicate(timeout=10)
        self.assertEqual(process.returncode, 1, stderr)
        self.assertEqual(json.loads(stdout.splitlines()[-1])["code"], "playback-failed")
        self.wait_for(lambda: self.pactl("get-default-sink") == "a")
        end = len(samples) + 1600
        self.wait_for(lambda: len(samples) >= end)
        self.assertFalse(any(samples), "Microphone replay reached the fallback sink")

    def test_lost_headphones_do_not_redirect_mic_replay(self):
        self.unplug(during_replay=False)

    def test_removed_sink_during_replay_does_not_move_sample(self):
        self.unplug(during_replay=True)

    def check(self, kind, *options, tone=None):
        process = self.start_test(kind, *options)
        if tone:
            self.play(tone)
        stdout, stderr = process.communicate(timeout=10)
        self.assertEqual(process.returncode, 0, stderr)
        rows = [json.loads(line) for line in stdout.splitlines()]
        self.assertTrue(rows)
        for row in rows:
            if "level" in row:
                self.assertEqual(row["type"], "progress")
                self.assertGreaterEqual(row["level"], 0)
                self.assertLessEqual(row["level"], 1)
        return rows

    def test_output_detects_only_computer_audio(self):
        rows = self.check("output", tone="a")
        self.assertEqual(rows[-1], {"type": "done", "result": "detected"})
        self.assertTrue(any(row.get("level", 0) > 0 for row in rows))

    def test_output_does_not_pick_up_the_microphone(self):
        self.pactl("load-module", "module-null-sink", "sink_name=b")
        self.pactl("set-default-sink", "b")
        self.wait_for(lambda: self.pactl("get-default-sink") == "b")
        self.assertEqual(self.pactl("get-default-source"), "mic_a")
        rows = self.check("output", tone="a")
        self.assertEqual(rows[-1], {"type": "done", "result": "quiet"})

    def test_mic_playback_is_opt_in_and_follows_capture(self):
        rows = self.check("mic", tone="a")
        self.assertEqual(rows[-1], {"type": "done", "result": "detected"})
        self.assertFalse(any(row.get("playing") for row in rows))
        rows = self.check("mic", "--playback", tone="a")
        self.assertEqual(rows[-2:], [
            {"type": "progress", "playing": True},
            {"type": "done", "result": "played"},
        ])
        self.assertFalse(paths.sessions_dir().exists())

    def test_speaker_tone_is_short_and_uses_default_sink(self):
        self.assertEqual(self.check("speakers"), [
            {"type": "progress", "playing": True},
            {"type": "done", "result": "played"},
        ])

    def test_cancelling_device_lookup_stops_pactl(self):
        self.script("pactl", 'echo $$ > "$HOME/lookup"; exec sleep 6')
        process = self.start_test("speakers")
        lookup = self.root / "lookup"
        pid = self.wait_for(lambda: lookup.exists() and lookup.read_text())
        child = os.pidfd_open(int(pid))
        self.addCleanup(os.close, child)
        process.terminate()
        process.communicate(timeout=2)
        self.assertTrue(select.select([child], [], [], 1)[0], "pactl outlived cancellation")


class CheckErrors(PrivateHome, unittest.TestCase):
    def test_mic_checks_source_type_before_capture_or_replay(self):
        self.script("parec", 'touch "$HOME/capture"; yes signal | head -c 144000')
        self.script("paplay", 'touch "$HOME/playback"; cat >/dev/null')
        self.script("pactl", """case "$1" in
            get-default-source) cat "$HOME/input" ;;
            get-default-sink) echo desk ;;
            -f) echo '[{"name":"desk.monitor","monitor_source":"desk"},
                       {"name":"loopback","monitor_source":"headphones"},
                       {"name":"voice.monitor","monitor_source":""}]' ;;
        esac""")
        source = self.root / "input"
        for name, code in (("desk.monitor", "monitor"), ("loopback", "monitor"), ("gone", "unavailable")):
            source.write_text(name)
            for flags in ([], ["--playback"]):
                result = subprocess.run([CLI, "test-audio", "mic", *flags, "--json"],
                                        capture_output=True, text=True, timeout=3)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(json.loads(result.stdout), dict(type="error", result=code, code=code))
        self.assertFalse((self.root / "capture").exists() or (self.root / "playback").exists())
        source.write_text("voice.monitor")
        result = subprocess.check_output([CLI, "test-audio", "mic", "--json"], timeout=3)
        self.assertEqual(json.loads(result.splitlines()[-1])["result"], "detected")

    def test_active_caption_lock_returns_busy_without_audio_processes(self):
        with paths.audio_lock():
            result = subprocess.run([CLI, "test-audio", "output", "--json"],
                                    capture_output=True, text=True, timeout=3)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(json.loads(result.stdout), dict(type="error", result="busy", code="busy"))
            self.assertFalse(result.stderr)

    def test_playback_option_is_limited_to_the_microphone(self):
        result = subprocess.run([CLI, "test-audio", "output", "--playback", "--json"],
                                capture_output=True, text=True, timeout=3)
        self.assertEqual(result.returncode, 2)
        self.assertIn("only for the microphone", result.stderr)
