"""CLI with test engines and no route to the providers."""
import asyncio
import collections
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine"))
from parley import audio, cli, engines
from parley.engines.base import EngineError, EngineInfo

script = sys.argv.pop(1)


class Scripted:
    def __init__(self, name, provider=None):
        self.info = EngineInfo(name, "Test", ("translate", "transcribe"),
                               {"translate": 36.0, "transcribe": 72.0}, False,
                               ("auto", "es"), ("en", "fr"), provider, rate=16000)
        self.count = collections.Counter()
        self.running = set()

    def available(self):
        return None

    async def run(self, config, audio, out):
        track = config.track
        assert track not in self.running
        self.running.add(track)
        self.count[track] += 1
        try:
            out.ready()
            first = True
            async for chunk in audio:
                assert len(chunk) == 3200
                if not first:
                    continue
                first = False
                n = self.count[track]
                if script == "empty":
                    continue
                if script == "drop" and n == 1 and track == "them":
                    raise EngineError("network")
                out.text("source", f"run {track} {n}", "es")
                if script in ("bad-key", "unsupported-language", "no-credit"):
                    raise EngineError(script, f"invalid {config.key}")
                if script == "warn":
                    out.warning("overloaded")
                    out.warning("overloaded")
            if script == "slow":
                await asyncio.sleep(40)
            if script != "empty":
                out.text("source", " drained.")
                now = time.time()
                out.phrase(now - 1, now, "Adiós", "Goodbye", "es")
        finally:
            self.running.remove(track)

    async def aclose(self):
        assert not self.running
        with (Path.home() / "closed").open("a") as file:
            print(self.info.id, file=file)


if script == "pause":
    audio._MUTE = 2
    audio._PAUSE = 5

fake = Scripted("openai-live", provider="example" if script in ("bad-key", "key") else None)
other = Scripted("other")
locked = Scripted("locked", provider="example")
engines.load = lambda: {e.info.id: e for e in (fake, other, locked)}
raise SystemExit(cli.main())
