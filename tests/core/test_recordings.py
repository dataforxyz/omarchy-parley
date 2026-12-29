import errno
import wave
from unittest.mock import patch

from parley import audio, paths, sessions
from test_connections import Scripted


class Recordings(Scripted):
    save_audio = True

    def path(self, track="them"):
        return self.session.journal.path / f"audio-{track}.wav"

    def samples(self, track="them"):
        path = self.path(track)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        with wave.open(str(path)) as file:
            self.assertEqual((file.getnchannels(), file.getsampwidth(), file.getframerate()),
                             (1, 2, 16000))
            return memoryview(file.readframes(file.getnframes())).cast("h")

    async def end(self):
        for engine in (self.first, self.next):
            for call in engine.calls:
                call.release.set()
        self.session.stop()
        await self.task

    async def test_pause_reconnect_and_engine_change(self):
        original = self.first.calls[0]
        with patch.object(audio, "_MUTE", 2), patch.object(audio, "_PAUSE", 5):
            for _ in range(120):
                self.send(0)
            await self.until(lambda: original.drained)
            self.send(500)
        await self.until(lambda: len(self.first.calls) == 2)
        second = self.first.calls[1]
        second.fail = True
        self.send(600)
        await self.until(lambda: self.session.state == "reconnecting")
        self.send(700)
        self.change(engine="next")
        await self.until(self.lookup.is_set)
        self.send(800)
        self.assertFalse(self.path().parent.exists())
        self.unlock.set()
        await self.until(lambda: self.session.engine is self.next)
        self.send(900)
        await self.until(lambda: self.next.calls and self.next.calls[0].blocks)
        self.assertEqual(self.next.calls[0].blocks, [900])
        self.next.calls[0].out.text("source", "First words.")
        await self.end()
        samples = self.samples()
        self.assertEqual(len(samples), 126 * 1600)
        self.assertEqual(list(samples[800::1600]), [100] + [0] * 120 + [500, 600, 700, 800, 900])
        self.assertLess(self.path().stat().st_blocks * 512, self.path().stat().st_size // 2)
        records = [e for e in sessions.events(self.session.journal.id) if e["type"] == "audio"]
        self.assertEqual(len(records), 1)
        self.assertEqual((records[0]["file"], records[0]["rate"]), ("audio-them.wav", 16000))
        self.assertEqual(records, [e for e in self.log if e["type"] == "audio"])
        self.session.journal.close()
        sessions.delete(self.session.journal.id)
        self.assertFalse(self.path().exists())

    async def test_gap_and_mic_off(self):
        self.first.calls[0].out.text("source", "Go.")
        self.change(mic=True)
        await self.until(lambda: len(self.first.calls) == 2)
        first = next(e["start"] for e in self.log if e["type"] == "audio" and e["track"] == "me")
        late_callback = self.sources["me"][1]
        self.change(mic=False)
        await self.until(lambda: "me" not in self.sources)
        late_callback(bytes(audio.RATE // 5))
        self.assertEqual(len(self.samples("me")), 1600)
        with patch("parley.sessions.time.time", return_value=first + 10.1):
            self.change(mic=True)
            await self.until(lambda: "me" in self.sources)
        self.sources["them"][1](None)
        then = next(e["start"] for e in self.log if e["type"] == "audio" and e["track"] == "them")
        with patch("parley.sessions.time.time", return_value=then + 5.1):
            self.send(500)
        await self.until(lambda: len(self.first.calls) == 4)
        await self.end()
        for name, gap, sample in (("me", 10, 100), ("them", 5, 500)):
            frames = self.samples(name)
            self.assertEqual(len(frames), gap * 16000 + 1600)
            self.assertEqual(frames[800], 100)
            self.assertFalse(any(frames[1600:-1600]))
            self.assertEqual(frames[-800], sample)
            self.assertEqual(sum(e.get("track") == name and e["type"] == "audio"
                                 for e in self.log), 1)

    async def test_no_words_and_no_live_toggle(self):
        result = self.session.command(dict(cmd="configure", saveAudio=False))
        self.assertFalse(result["ok"])
        self.send(500)
        await self.end()
        self.assertFalse(self.log[-1]["saved"])
        self.assertFalse(self.path().parent.exists())
        self.assertFalse(list(paths.data_dir().rglob("*.wav")))

    async def test_withdrawn_turn_does_not_keep_a_recording(self):
        out = self.first.calls[0].out
        out.turn("source", "x", "maybe")
        out.turn("source", "x", "", final=True)
        await self.end()
        self.assertFalse(self.log[-1]["saved"])
        self.assertFalse(self.path().parent.exists())

    async def test_recording_indicator_follows_capture(self):
        self.assertTrue(self.log[0]["saveAudio"])
        self.assertEqual([e["on"] for e in self.log if e["type"] == "recording"], [True])
        self.first.calls[0].out.text("source", "Hello.")
        self.sources["them"][1](None)
        self.send(400)
        await self.until(lambda: len(self.first.calls) == 2)
        await self.end()
        self.assertEqual([e["on"] for e in self.log if e["type"] == "recording"],
                         [True, False, True, False])
        saved = list(sessions.events(self.session.journal.id))
        self.assertTrue(saved[0]["saveAudio"])
        self.assertFalse(any(e["type"] == "recording" for e in saved))

    async def test_publish_failure_keeps_captions(self):
        out = self.first.calls[0].out
        with patch("os.sendfile", side_effect=OSError(errno.ENOSPC, "no space")):
            out.text("source", "First.")
        self.assertFalse(self.path().exists())
        self.assertEqual([e["fatal"] for e in self.log if e["type"] == "error"], [False])
        out.text("source", "Still here.")
        await self.end()
        self.assertFalse(self.log[-1]["saved"])
        self.assertTrue(self.session.command({"cmd": "status"})["saving"])

    async def test_failed_audio_event_stops_publishing_both_tracks(self):
        self.change(mic=True)
        await self.until(lambda: len(self.first.calls) == 2)
        journal = self.session.journal
        original = journal.record

        def fail(event):
            if event["type"] == "audio":
                raise OSError(errno.ENOSPC, "full")
            original(event)

        with patch.object(journal, "record", side_effect=fail):
            self.first.calls[0].out.text("source", "Please keep captioning.")
        self.assertFalse(self.path("me").exists())
        self.assertFalse(self.session.reason)
        self.assertFalse(self.session.command({"cmd": "status"})["saving"])
        self.assertEqual([e["on"] for e in self.log if e["type"] == "recording"], [True, False])
        await self.end()
        self.assertFalse(self.log[-1]["saved"])

    async def test_failed_last_write_changes_final_saved_flag(self):
        self.first.calls[0].out.text("source", "First.")
        self.assertTrue(self.session.command({"cmd": "status"})["saving"])
        original = self.session.journal.record

        def fail(event):
            if event["type"] == "session.ended":
                raise OSError("full")
            original(event)

        with patch.object(self.session.journal, "record", side_effect=fail):
            await self.end()
        self.assertFalse(self.log[-1]["saved"])
        self.assertFalse(self.session.command({"cmd": "status"})["saving"])
        self.assertTrue(any(e.get("code") == "transcript-not-saved" for e in self.log))

    async def test_disk_full_does_not_stop_captions(self):
        out = self.first.calls[0].out
        out.text("source", "First.")
        with patch("os.pwrite", side_effect=OSError(errno.ENOSPC, "no space")):
            self.send(500)
            self.send(600)
        self.assertFalse(self.session.reason)
        out.text("source", "Still here.")
        await self.end()
        errors = [e for e in self.log if e["type"] == "error"]
        self.assertEqual(len(errors), 1)
        self.assertFalse(errors[0]["fatal"])
        self.assertEqual(errors[0]["code"], "audio-not-saved")
        self.assertFalse(self.log[-1]["saved"])
        self.assertEqual([e["on"] for e in self.log if e["type"] == "recording"], [True, False])
        self.assertIn("Still here.", (self.path().parent / paths.TRANSCRIPT).read_text())
