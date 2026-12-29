import itertools
import time
import unittest
import wave
from unittest.mock import patch

from parley import paths, vad
from parley.engines.base import Chunk, EngineConfig
from parley.segments import Segments


class Segmentation(unittest.TestCase):
    def setUp(self):
        self.events = []
        ids = itertools.count(1)
        pairs = itertools.count(1)

        def output(track):
            return Segments(EngineConfig("translate", "auto", "en", track),
                            lambda kind, **fields: self.events.append(dict(type=kind, **fields)),
                            lambda: None, ids, pairs)
        self.them = output("them")
        self.me = output("me")

    def finals(self):
        return [e["text"] for e in self.events if e["type"] == "segment"]

    def test_independent_clocks_and_join(self):
        with patch("parley.segments.clock.now") as clock:
            clock.return_value = 100
            self.them.text("source", "Buenas", "es")
            clock.return_value = 101
            self.them.text("target", "Good")
            clock.return_value = 101.5
            self.them.text("source", "tardes.")
            self.them.text("target", "bye")
            self.assertEqual(self.finals(), ["Buenas tardes."])
            self.assertEqual(self.events[0]["seg"], self.events[2]["seg"])
            self.assertEqual(self.events[-1]["text"], "Goodbye")
            clock.return_value = 104
            self.them.flush(due_only=True)
            self.assertEqual(self.finals()[-1], "Goodbye")

    def test_pauses_without_spaces_and_punctuation(self):
        for first, last in (("สวัส", "ดี!"), ("您", "好。"), ("今日", "は？")):
            with patch("parley.segments.clock.now") as clock:
                clock.return_value = 100
                self.them.text("source", first)
                clock.return_value = 101.4
                self.them.text("source", last)
            self.assertEqual(self.finals()[-1], first + last)
        self.them.text("source", "你好！再见。مرحبا؟")
        self.assertEqual(self.finals()[-3:], ["你好！", "再见。", "مرحبا؟"])

    def test_abbreviations_and_split_decimal(self):
        for part in ("Dr", ".", " López spent 3.", "5 minutes in the U.S. office. Next", "!"):
            self.them.text("source", part)
        self.assertEqual(self.finals(), ["Dr. López spent 3.5 minutes in the U.S. office.", "Next!"])

    def test_long_stream_and_pairs(self):
        with patch("parley.segments.clock.now") as clock:
            for i in range(22):
                clock.return_value = 100 + i
                self.them.text("source", "a")
        self.assertEqual(self.finals(), ["a" * 20])
        self.them.flush()
        self.me.phrase(130, 132, "hola", "hello", "es")
        self.assertEqual(self.events[-2]["lang"], "es")
        self.assertEqual(self.events[-1]["lang"], "en")
        self.assertEqual(self.events[-2]["pair"], self.events[-1]["pair"])
        self.me.phrase(133, 134, source="ok")
        self.assertNotIn("pair", self.events[-1])
        self.assertEqual([e["seg"] for e in self.events if e["type"] == "segment"],
                         [1, 2, 3, 4, 5])

    def test_very_long_text_is_cut_not_lost(self):
        words = " ".join(f"word{i}" for i in range(2000))
        self.them.turn("source", "a", words)
        self.assertLessEqual(len(self.events[-1]["text"]), 4000)
        self.them.turn("source", "a", words, final=True)
        self.them.turn("source", "b", "字" * 9000, final=True)
        finals = self.finals()
        self.assertLessEqual(max(map(len, finals)), 4000)
        self.assertEqual(" ".join(finals[:-3]), words)
        self.assertEqual("".join(finals[-3:]), "字" * 9000)
        segs = [e["seg"] for e in self.events if e["type"] == "segment"]
        self.assertEqual(segs, sorted(set(segs)))
        self.assertEqual(self.events[0]["seg"], segs[0])  # the first piece replaces the partial


class VoiceDetection(unittest.IsolatedAsyncioTestCase):
    async def test_slow_consumer_preserves_capture_times(self):
        rate = 16000
        async def captured():
            for i in range(36):
                yield Chunk((b"\x01\x10" if i % 6 == 0 else b"\0\0") * 1600, 1000 + i / 10)
        phrases = []
        with patch("parley.vad.clock.now", return_value=1000.1) as clock:
            async for phrase in vad.phrases(captured(), rate):
                phrases.append(phrase)
                clock.return_value += 1.4  # wait for each response before reading more
        self.assertEqual(len(phrases), 6)
        self.assertAlmostEqual(phrases[0].start, 1000)
        self.assertGreater(phrases[-1].start, 1002.8)
        self.assertLessEqual(phrases[-1].end, 1003.6)

    async def test_a_late_start_does_not_cut_a_phrase(self):
        # A recorder read late dates its first blocks by their arrival, so they overlap.
        async def captured():
            for i in range(20):
                sound = b"\x01\x10" if i < 12 else b"\0\0"
                yield Chunk(sound * 1600, 1000 + max(8, i) / 10)
        found = [p async for p in vad.phrases(captured(), 16000)]
        self.assertEqual(len(found), 1)
        self.assertGreaterEqual(len(found[0].pcm), 12 * 3200)

    async def test_short_phrases_keep_context_and_the_next_onset(self):
        tone, quiet = b"\x01\x10" * 1600, bytes(3200)

        async def audio():
            yield tone + quiet * 3 + tone + quiet * 5 + tone * 22 + quiet * 3 + tone

        found = [p async for p in vad.phrases(audio(), 16000, min_silence=.28, short_silence=.5)]
        self.assertEqual(len(found), 3)
        self.assertTrue(found[0].pcm.startswith(tone + quiet * 3 + tone))
        self.assertTrue(found[1].pcm.startswith(bytes(5120) + tone))
        self.assertTrue(found[2].pcm.endswith(tone))

    async def test_phone_call(self):
        path = paths.plugin_root() / "tests/fixtures/es-phone-call.wav"
        with wave.open(str(path)) as wav:
            rate = wav.getframerate()

            async def audio():
                while chunk := wav.readframes(rate // 10):
                    yield chunk

            before = time.time()
            phrases = [p async for p in vad.phrases(audio(), rate)]
        self.assertGreaterEqual(len(phrases), 7)
        self.assertLessEqual(len(phrases), 12)
        self.assertGreater(sum(len(p.pcm) for p in phrases) / (2 * rate), 24)
        self.assertAlmostEqual(phrases[0].start, before, delta=.2)
        self.assertAlmostEqual(phrases[-1].end - phrases[0].start, 27.9, delta=.3)
        for p in phrases:
            self.assertAlmostEqual(p.end - p.start, len(p.pcm) / (2 * rate), delta=.001)
            self.assertLessEqual(len(p.pcm), 7 * 2 * rate)

    async def test_clicks_limit_and_drain(self):
        silence = bytes(3200)
        tone = b"\x01\x10" * 1600

        async def audio():
            yield tone[:640] + silence[640:]
            for _ in range(10):
                yield silence
            for _ in range(25):
                yield tone

        phrases = [p async for p in vad.phrases(audio(), 16000, max_seconds=1)]
        self.assertEqual(len(phrases), 3)
        self.assertEqual(b"".join(p.pcm for p in phrases).lstrip(b"\0"), tone * 25)
