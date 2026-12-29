"""Local phrase engine. One offline, serialized CPU worker for both tracks."""

import asyncio
import json
import os
import sys
from contextlib import suppress

from .. import localsetup, local_worker
from .base import EngineConfig, EngineError, EngineInfo, Output


async def _spawn():
    runtime, models = localsetup.locations()
    threads = str(max(1, min(4, len(os.sched_getaffinity(0)) - 1)))
    return await asyncio.create_subprocess_exec(
        sys.executable, "-ISB", local_worker.__file__, str(os.getpid()),
        str(runtime / "lib"), str(models), threads,
        env={"OMP_NUM_THREADS": threads, "MKL_NUM_THREADS": threads, "OPENBLAS_NUM_THREADS": "1",
             "OMP_WAIT_POLICY": "PASSIVE"},
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, limit=16384,
    )


async def _read(process):
    line = await process.stdout.readline()
    if not line.endswith(b"\n"):
        raise ValueError("Incomplete worker reply")
    return json.loads(line)


def _validate(result, source, target):
    if result is None or result in ({"unsupported": True}, {"missed": True}):
        return
    if not isinstance(result, dict) or result.keys() != {"source", "target", "lang"}:
        raise ValueError("Malformed worker reply")
    lang = result["lang"]
    if lang not in local_worker.SOURCES or source not in ("auto", lang):
        raise ValueError("Wrong language")
    for key in ("source", "target"):
        text = result[key]
        if key == "target" and text is None:
            continue
        if not isinstance(text, str) or not text.strip() or len(text.encode()) > 4096:
            raise ValueError("Malformed text")
    if target is None and result["target"] is not None:
        raise ValueError("Unexpected translation")


class Local:
    info = EngineInfo(
        id="local", label="Local · Whisper Small", modes=("transcribe", "translate"),
        cost_per_hour={"transcribe": None, "translate": None}, leaves_computer=False,
        rate=16000, sources=("auto", *local_worker.SOURCES), targets=local_worker.TARGETS,
        notes=("Offline CPU captions, one phrase at a time. Requires local setup.",),
    )

    def __init__(self):
        self._lock = asyncio.Lock()
        self._process = None
        self._runs = 0

    def available(self):
        return None if localsetup.ready() else "not-set-up"

    async def _close(self):
        process, self._process = self._process, None
        if process is not None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.communicate()

    async def aclose(self):
        async with self._lock:
            await self._close()

    async def _exchange(self, pcm=None, source=None, target=None, previous=None):
        async with self._lock:
            try:
                async with asyncio.timeout(15):
                    if self._process is None or self._process.returncode is not None:
                        await self._close()
                        self._process = await _spawn()
                        if await _read(self._process) != {"ready": True}:
                            raise ValueError("Invalid worker greeting")
                    if pcm is None:
                        return
                    header = dict(bytes=len(pcm), source=source, target=target, previous=previous)
                    pipe = self._process.stdin
                    pipe.write(json.dumps(header).encode() + b"\n")
                    pipe.write(pcm)
                    await pipe.drain()
                    result = await _read(self._process)
                    _validate(result, source, target)
                    return result
            except asyncio.CancelledError:
                await self._close()
                raise
            except (OSError, ValueError, RecursionError) as exc:
                await self._close()
                raise EngineError("internal", "Local speech worker stopped.") from exc

    async def run(self, config: EngineConfig, audio, out: Output):
        if self.available():
            raise EngineError("not-set-up", fatal=True)
        target = config.target if config.mode == "translate" else None
        if config.source not in self.info.sources or (target is not None and target not in self.info.targets):
            raise EngineError("unsupported-language", fatal=True)

        from ..vad import phrases

        # Allow one extra phrase while loading the model and decoding the first.
        waiting = 3
        queue = asyncio.Queue(maxsize=waiting)

        async def collect(deadline):
            try:
                async for phrase in phrases(audio, self.info.rate, max_seconds=4.2, min_silence=0.28, short_silence=0.5):
                    if queue.qsize() >= waiting:
                        queue.get_nowait()
                        out.warning("overloaded", "Skipped older audio to catch up.")
                    queue.put_nowait(phrase)
            except Exception as exc:
                await queue.put(exc)
                return
            deadline.reschedule(asyncio.get_running_loop().time() + 6.5)
            await queue.put(None)

        self._runs += 1
        try:
            async with asyncio.timeout(None) as deadline:
                producer = asyncio.create_task(collect(deadline))
                try:
                    await self._exchange()
                    out.ready()
                    previous = None
                    while (phrase := await queue.get()) is not None:
                        if isinstance(phrase, Exception):
                            raise phrase
                        result = await self._exchange(phrase.pcm, config.source, target, previous)
                        waiting = 2
                        if not result:
                            continue
                        if result.get("unsupported"):
                            out.warning("missed", "Unknown language. Try setting the spoken language.")
                            continue
                        if result.get("missed"):
                            out.warning("missed", "Could not understand a phrase.")
                            continue
                        if target and not result["target"]:
                            out.warning("missed", "Could not translate a phrase.")
                        previous = result["lang"]
                        out.phrase(phrase.start, phrase.end, **result)
                finally:
                    producer.cancel()
                    with suppress(asyncio.CancelledError):
                        await producer
        except TimeoutError:
            out.warning("missed", "Local captions did not finish before stopping.")
            raise EngineError("internal", "Final local phrases timed out.") from None
        except EngineError:
            out.warning("missed", "Local captions were interrupted.")
            raise
        except asyncio.CancelledError:
            if self._runs == 1:
                await self.aclose()
            raise
        finally:
            self._runs -= 1


ENGINE = Local()
