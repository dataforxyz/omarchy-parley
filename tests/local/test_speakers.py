import argparse
import contextlib
import fcntl
import io
import json
import os
import struct
import tempfile
import unittest
from types import SimpleNamespace
import wave
from unittest import mock

from parley import localsetup, paths, speakers, speaker_alignment, speaker_worker

SESSION = "2026-01-01_120000"
ORIGIN = 1700000000
RATE = 16000


def turn(a, b, who):
    return dict(start=a, end=b, speaker=who)


class Commands(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.dict(os.environ, XDG_DATA_HOME=home))
        self.parser = argparse.ArgumentParser()
        speakers.add_commands(self.parser.add_subparsers(required=True))
        self.folder = paths.session_dir(SESSION)
        self.folder.mkdir(parents=True)
        self.log = self.folder / paths.EVENTS
        self.result = self.folder / "speakers.json"
        self.event("session.started", engine="local", t=ORIGIN)
        self.ready = self.enterContext(mock.patch.object(localsetup, "ready", return_value=True))
        self.real_worker = speakers._analyze
        self.analyze = self.enterContext(mock.patch.object(speakers, "_analyze",
                                                           return_value=[[0, 2, 1], [3, 5, 2]]))

    def event(self, kind, **fields):
        with self.log.open("a") as file:
            file.write(json.dumps(dict(type=kind, **fields)) + "\n")

    def recording(self, track="them"):
        path = self.folder / f"audio-{track}.wav"
        with wave.open(str(path), "wb") as file:
            file.setparams((1, 2, RATE, 0, "NONE", ""))
            file.writeframes(b"\x02\x03" * (5 * RATE))
        self.event("audio", track=track, file=path.name, start=ORIGIN, rate=RATE)
        return path

    def cli(self, *options, code=0, stdin=""):
        args = self.parser.parse_args(["speakers", SESSION, "--json", *options])
        with contextlib.redirect_stdout(io.StringIO()) as output, mock.patch("sys.stdin", io.StringIO(stdin)):
            status = args.func(args)
        lines = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(status, code, lines)
        return lines

    def test_identify_both_tracks_and_name(self):
        self.recording()
        self.recording("me")
        self.analyze.side_effect = [self.analyze.return_value, [[0, 4, 1]]]
        for seg, track, side in [(1, "them", "source"), (2, "them", "target"), (3, "me", "source")]:
            self.event("segment", seg=seg, track=track, side=side, start=ORIGIN, end=ORIGIN + 2)
        lines = self.cli("--count", "2")
        self.assertEqual(lines[0], dict(type="progress", done=0, total=10))
        self.assertEqual(lines[-2], dict(type="progress", done=10, total=10))
        self.assertEqual(lines[-1], {"type": "done"})
        self.assertEqual([call.args[2] for call in self.analyze.call_args_list], [2, 1])
        self.assertEqual(self.result.stat().st_mode & 0o777, 0o600)
        self.ready.return_value = False
        result, = self.cli("--show")
        self.assertEqual(result["tracks"]["me"], [turn(ORIGIN, ORIGIN + 4, 3)])
        self.assertEqual(result["segments"], {"1": 1, "2": 1, "3": 3})
        self.assertEqual(self.cli("--name", "3", stdin="Zoë\n")[0]["names"], {"3": "Zoë"})
        self.assertEqual(self.cli("--name", "3", stdin="\n")[0]["names"], {})
        self.assertEqual(self.cli("--name", "1=Ada")[0]["names"], {"1": "Ada"})
        self.cli("--name", "9", stdin="nobody", code=1)
        self.assertEqual(self.cli("--show")[0]["names"], {"1": "Ada"})

    def test_preconditions_and_directory_lock(self):
        self.assertEqual(self.cli("--show", code=3), [])
        self.assertEqual(self.cli(code=1)[-1]["code"], "no-audio")
        self.recording()
        self.ready.return_value = False
        self.assertEqual(self.cli(code=1)[-1]["code"], "not-set-up")
        fd = os.open(self.folder, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        self.assertEqual(self.cli(code=1)[-1]["code"], "live")
        self.analyze.assert_not_called()
        self.assertFalse(self.result.exists())

    def test_names_follow_voice_time_and_drop_on_split(self):
        self.recording()
        self.cli()
        self.cli("--name", "1=Ada")
        self.analyze.return_value = [[0.1, 2, 2], [3.1, 5, 1]]
        self.cli()
        self.assertEqual(self.cli("--show")[0]["names"], {"2": "Ada"})
        self.analyze.return_value = [[0, 1, 1], [1, 2, 2], [3, 5, 3]]
        self.cli()
        self.assertEqual(self.cli("--show")[0]["names"], {})

    def test_bad_wavs_preserve_previous_result_and_stale_length_is_usable(self):
        path = self.recording()
        original = path.read_bytes()
        stale = bytearray(original)
        struct.pack_into("<I", stale, 4, 36)
        struct.pack_into("<I", stale, 40, 0)
        path.write_bytes(stale)
        self.cli()
        self.assertEqual(self.analyze.call_args.args[1], 5 * RATE)
        previous = self.result.read_bytes()
        for invalid in (b"", original[:36], original[:-2], stale[:-1], b"oops" + original[4:],
                        original[:24] + struct.pack("<I", 44100) + original[28:]):
            path.write_bytes(invalid)
            self.assertEqual(self.cli(code=1)[-1]["code"], "no-audio")
            self.assertEqual(self.result.read_bytes(), previous)
        path.unlink()
        self.assertEqual(self.cli(code=1)[-1]["code"], "no-audio")
        self.assertEqual(self.result.read_bytes(), previous)

    def test_worker_failure_no_speech_and_atomic_failure(self):
        self.recording()
        self.cli()
        previous = self.result.read_bytes()
        self.analyze.return_value = []
        self.assertEqual(self.cli(code=1)[-1]["code"], "no-audio")
        self.analyze.side_effect = OSError()
        self.assertEqual(self.cli(code=1)[-1]["code"], "internal")
        with mock.patch.object(os, "replace", side_effect=OSError()):
            self.cli("--name", "1", stdin="A", code=1)
        self.assertEqual(self.result.read_bytes(), previous)
        self.assertFalse(list(self.folder.glob("*.tmp")))

    def test_isolated_worker_progress_and_crash(self):
        path = self.recording()
        script = self.folder / "fake.py"
        script.write_text("print(1.5)\nprint('[[0, 2, 1]]')\n")
        progress = mock.Mock()
        with mock.patch.object(speaker_worker, "__file__", str(script)), path.open("rb") as file:
            self.assertEqual(self.real_worker(file, RATE * 5, 0, progress), [[0, 2, 1]])
            progress.assert_called_once_with(1.5)
            script.write_text("print('[]')\nraise SystemExit(1)\n")
            with self.assertRaises(speakers.Problem):
                self.real_worker(file, RATE * 5, 0, progress)

    def test_no_symlink_traversal(self):
        path = self.recording()
        path.unlink()
        path.symlink_to(self.log)
        self.assertEqual(self.cli(code=1)[-1]["code"], "no-audio")
        self.analyze.assert_not_called()
        self.result.symlink_to(self.log)
        self.cli("--show", code=1)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.parser.parse_args(["speakers", "../" + SESSION])


class Alignment(unittest.TestCase):
    def test_stream_side_lags_independent_and_caption_ties_omitted(self):
        spans = [turn(0, 1.5, 1), turn(3, 5, 2), turn(7.7, 10, 1), turn(12, 13, 2)]
        segments = []
        for side, delay in [("source", 1.8), ("target", 3.6)]:
            for s in spans:
                segments.append((len(segments) + 1, "them", side, s["start"] + delay,
                                 s["end"] + delay, False))
        matches = speaker_alignment.match({"them": spans}, segments[::-1], [(0, "openai-live")])
        self.assertEqual(matches, {str(i + 1): s["speaker"] for i, s in enumerate(spans * 2)})
        ambiguous = [(1, "them", "source", 3, 5, False)]
        self.assertEqual(speaker_alignment.match({"them": spans}, ambiguous, [(0, "google-live")]), {})

    def test_mixed_timing_and_overlapping_voices(self):
        turns = [turn(0, 3, 1), turn(1, 2, 2), turn(4, 6, 2)]
        segments = [(1, "them", "source", 1, 2, False), (2, "them", "source", 4, 6, True),
                    (3, "them", "target", 3, 4, True)]
        self.assertEqual(speaker_alignment.match({"them": turns}, segments,
                                                 [(0, "local"), (4, "openai-live")]), {"2": 2})

    def test_instantaneous_finals_and_competing_delays(self):
        turns = [turn(0, 1.5, 1), turn(3, 5, 2), turn(7.7, 10, 1), turn(12, 13, 2)]
        segments = [(i, "them", "target", t["end"] + 2.6, t["end"] + 2.6, False)
                    for i, t in enumerate(turns)]
        stream = [(0, "google-live")]
        self.assertEqual(speaker_alignment.match({"them": turns}, segments, stream),
                         {"0": 1, "1": 2, "2": 1, "3": 2})
        # Both a 1 s delay and a 4 s delay fit perfectly, with different voices.
        turns = [turn(0, 1, 1), turn(3, 4, 2), turn(6, 7, 1)]
        segments = [(0, "them", "source", 4, 5, False), (1, "them", "source", 7, 8, False)]
        self.assertEqual(speaker_alignment.match({"them": turns}, segments, stream), {})


class Worker(unittest.TestCase):
    def test_sparse_three_hour_recording(self):
        frames = 3 * 3600 * RATE
        with tempfile.TemporaryFile() as file:
            file.write(bytes(44))
            file.seek(44 + 2 * (frames - RATE))
            file.write(b"\1\2" * RATE)
            file.flush()
            if os.lseek(file.fileno(), 2 * RATE, os.SEEK_DATA) < 2 * RATE * 3600:
                self.skipTest("filesystem does not report sparse extents")
            with mock.patch.object(os, "pread", wraps=os.pread) as read:
                windows = list(speaker_worker.windows(file.fileno(), frames))
            self.assertLessEqual(read.call_count, 2)
            self.assertTrue(all(len(raw) <= 20 * RATE for _, _, _, raw in windows))
            self.assertEqual(windows[-1][1], frames)

    def test_digital_silence_splits_a_turn_before_embedding(self):
        raw = b"\1\2" * RATE + bytes(2 * RATE) + b"\1\2" * RATE
        turns = [SimpleNamespace(start=0, end=3)]
        self.assertEqual(list(speaker_worker._regions(raw, turns)), [(0, RATE), (2 * RATE, 3 * RATE)])

    def test_repeated_speaker_and_bounded_bank(self):
        voices = []
        for i, vector in enumerate(([1, 0], [0, 1], [0.99, 0.01])):
            speaker_worker._assign(voices, speaker_worker.Voice(vector, i, i + 1), 0)
        self.assertEqual(speaker_worker._finish(voices, 0), [[0, 1, 1], [1, 2, 2], [2, 3, 1]])
        self.assertEqual(speaker_worker._finish(voices, 1), [[0, 3, 1]])
        voices.clear()
        for i in range(40):
            vector = [float(j == i) for j in range(40)]
            speaker_worker._assign(voices, speaker_worker.Voice(vector, i, i + 1), 0)
        self.assertLessEqual(len(voices), 32)
