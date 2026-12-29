"""Optional real-time replay of the Spanish test call. See docs/local.md."""

import asyncio
import os
import random
import resource
import statistics
import subprocess
import time
import unittest
from pathlib import Path

from parley.engines import local
from parley.engines.base import EngineConfig


@unittest.skipUnless(os.getenv("PARLEY_TEST_LOCAL") == "1", "requires an installed model and ffmpeg")
class RealModel(unittest.IsolatedAsyncioTestCase):
    async def test_call(self):
        fixture = Path(__file__).resolve().parents[1] / "fixtures" / "es-phone-call.wav"
        pcm = subprocess.check_output([
            "ffmpeg", "-loglevel", "error", "-threads", "1", "-i", str(fixture),
            "-ac", "1", "-ar", "16000", "-f", "s16le", "-",
        ])
        duration = len(pcm) / 32000
        elapsed, delays, texts = [], [], []

        class Replay(local.Local):
            async def _exchange(self, *args):
                start = time.monotonic()
                reply = await super()._exchange(*args)
                if args:
                    elapsed.append(time.monotonic() - start)
                return reply

        class Results:
            def ready(self):
                print(f"Model ready at {time.time() - origin:.2f}s")

            def warning(self, code, detail):
                if code != "missed":
                    raise AssertionError((code, detail))
                print(code, detail)

            def phrase(self, start, end, source, target, lang):
                now = time.time()
                delays.append(now - end)
                texts.append((source, target, lang))
                print(f"{start-origin:.2f}-{end-origin:.2f} at {now-origin:.2f} "
                      f"(+{now-end:.2f}s) [{lang}] {source} / {target}")

        async def stream():
            for i in range(0, len(pcm), 3200):
                block = pcm[i:i + 3200]
                await asyncio.sleep(origin + (i + len(block)) / 32000 - time.time())
                yield block

        engine = Replay()
        self.assertIsNone(engine.available())
        print("Starting load", os.getloadavg())
        origin = time.time()
        try:
            await engine.run(EngineConfig("translate", "auto", "en", "them"), stream(), Results())
            for noise in (bytes(32000), random.Random(42).randbytes(32000)):
                self.assertIsNone(await local.Local._exchange(engine, noise, "es", "en"))
        finally:
            await engine.aclose()
        print("Ending load", os.getloadavg())
        print(f"{duration:.2f}s, RTF {sum(elapsed)/duration:.3f}, "
              f"peak child RSS {resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss/1024:.0f} MiB, "
              f"median delay {statistics.median(delays):.2f}s")
        self.assertIn("hola", texts[0][0].lower())
        self.assertIn("hello", texts[0][1].lower())
        self.assertEqual(texts[0][2], "es")
        self.assertGreater(len(texts), 5)
