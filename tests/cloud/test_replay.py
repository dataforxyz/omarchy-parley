import asyncio
import os
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from fake import FakeCloud, SOURCE, TARGET
from support import Output, chunks
from parley.engines.base import EngineConfig, EngineError
from parley.engines.google_live import ENGINE as GOOGLE
from parley.engines.openai_live import ENGINE as LIVE
from parley.engines.openai_phrases import ENGINE as PHRASES


class ReplayTests(unittest.IsolatedAsyncioTestCase):
    async def test_overlap_keeps_every_word(self):
        for engine in (GOOGLE, LIVE):
            async with FakeCloud(session_limit=2) as server:
                config = EngineConfig("translate", "auto", "en", "them", key="test-placeholder")
                out, replacement = Output(), Output()

                async def first_second():
                    async for chunk in chunks(10, engine.info.rate):
                        yield chunk
                    await out.handed_over.wait()

                with patch.dict(os.environ, PARLEY_OPENAI_BASE=server.base, PARLEY_GOOGLE_BASE=server.base):
                    async with asyncio.timeout(30), asyncio.TaskGroup() as group:
                        group.create_task(engine.run(config, first_second(), out))
                        await out.handed_over.wait()
                        group.create_task(engine.run(config, chunks(269, engine.info.rate), replacement))
                for side, expected in (("source", SOURCE), ("target", TARGET)):
                    self.assertTrue(out.transcript(side))
                    self.assertEqual(out.transcript(side) + replacement.transcript(side), expected)

    async def test_google_replay_includes_interim_and_final_words(self):
        async with FakeCloud() as server:
            config = EngineConfig("transcribe", "auto", "en", "them", key="test-placeholder")
            out = Output()
            with patch.dict(os.environ, PARLEY_GOOGLE_BASE=server.base):
                await GOOGLE.run(config, chunks(279, 16000), out)
        self.assertTrue(any(not final for _, _, _, final, _ in out.turns))
        self.assertEqual(out.transcript("source"), SOURCE)

    async def test_missing_final_is_an_error(self):
        for engine in (LIVE, GOOGLE):
            async with FakeCloud(drop_on_close=True) as server:
                config = EngineConfig("translate", "auto", "en", "them", key="test-placeholder")
                with patch.dict(os.environ, PARLEY_OPENAI_BASE=server.base, PARLEY_GOOGLE_BASE=server.base):
                    with self.assertRaises(EngineError):
                        await engine.run(config, chunks(rate=engine.info.rate), Output())

    async def test_real_vad_keeps_final_transcription(self):
        async def audio():
            sample = Path(__file__).resolve().parents[1] / "fixtures/es-phone-call.wav"
            with wave.open(str(sample)) as recording:
                while chunk := recording.readframes(2400):
                    yield chunk
                    await asyncio.sleep(0)

        async with FakeCloud() as server:
            config = EngineConfig("transcribe", "auto", "en", "them", key="test-placeholder")
            out = Output()
            with patch.dict(os.environ, PARLEY_OPENAI_BASE=server.base):
                await LIVE.run(config, audio(), out)
        self.assertEqual(out.transcript("source"), SOURCE)

    async def test_retry_replay_counts_uploaded_audio_only(self):
        async def audio():
            for _ in range(10):
                yield b"\x01\x01" * 1600

        async with FakeCloud(fail_uploads=1) as server:
            config = EngineConfig("translate", "auto", "en", "them", key="test-placeholder")
            out = Output()
            with patch.dict(os.environ, PARLEY_OPENAI_BASE=server.base):
                await PHRASES.run(config, audio(), out)
        self.assertTrue(out.phrases[0][2].startswith("Hola"))
        self.assertTrue(out.phrases[0][3].startswith("Hello"))
        self.assertAlmostEqual(out.seconds, 2.0)
