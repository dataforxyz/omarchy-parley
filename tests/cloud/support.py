import asyncio
import os
import sys
from types import SimpleNamespace
from unittest.mock import patch

from fake import FakeCloud
from parley.engines.base import EngineConfig


class Output:
    def __init__(self):
        self.started = asyncio.Event()
        self.deltas = []
        self.phrases = []

    def ready(self):
        assert not self.started.is_set()
        self.started.set()

    def text(self, side, delta, lang=None):
        self.deltas.append((side, delta, lang))

    def phrase(self, start, end, source=None, target=None, lang=None):
        self.phrases.append((start, end, source, target, lang))

    def transcript(self, side):
        return "".join(text for key, text, _ in self.deltas if key == side)


async def chunks(count=2, rate=24000):
    for i in range(count):
        await asyncio.sleep(0)
        yield bytes([i % 256]) * (rate // 5)


async def turns(audio, rate, **options):
    # Unit tests use predictable boundaries, one per chunk.
    i = 0
    async for pcm in audio:
        yield SimpleNamespace(pcm=pcm, start=1700000000 + i, end=1700000000.1 + i)
        i += 1


async def run(engine, handler, mode="translate", source="auto", audio=None, out=None, vad=turns):
    config = EngineConfig(mode, source, "en", "them", key="test-placeholder")
    out = out or Output()
    async with FakeCloud(handler) as server:
        bases = {"PARLEY_OPENAI_BASE": server.base, "PARLEY_GOOGLE_BASE": server.base}
        with patch.dict(os.environ, bases), patch.dict(sys.modules, {"parley.vad": SimpleNamespace(phrases=vad)}):
            await asyncio.wait_for(engine.run(config, audio or chunks(rate=engine.info.rate), out), 30)
    return out
