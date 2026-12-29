"""Capture a current PulseAudio source and gate the stream on long silence."""
import asyncio
import os
import sys
import time
from array import array
from collections import deque
from contextlib import asynccontextmanager


def _exec_recorder():
    # Install the Linux parent-death signal in a fresh interpreter. Running
    # Python in Popen's preexec_fn is unsafe with threads (e.g. a DNS lookup).
    import ctypes
    import signal

    pr_set_pdeathsig = 1
    if ctypes.CDLL(None).prctl(pr_set_pdeathsig, signal.SIGKILL, 0, 0, 0):
        raise SystemExit(1)
    if os.getppid() != int(sys.argv[1]):  # parent died before prctl
        raise SystemExit(1)
    os.execvp("parec", ["parec", *sys.argv[2:]])


if __name__ == "__main__":
    _exec_recorder()

from .vad import rms

_MUTE = 300     # 30 seconds, in 100 ms chunks
_PAUSE = 1200   # 2 minutes
_PREROLL = 10
_BACKLOG = 300  # 30 seconds, in 100 ms chunks
RATE = 48000  # one hardware stream for 24 and 16 kHz consumers
_SILENCE = 32


@asynccontextmanager
async def _process(*command):
    proc = await asyncio.create_subprocess_exec(
        *command, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL)
    try:
        yield proc
    finally:
        if proc.returncode is None:
            proc.kill()
        await proc.communicate()


async def _device(track):
    output = track == "them"
    command = "get-default-sink" if output else "get-default-source"
    async with _process("pactl", command) as proc:
        async with asyncio.timeout(2):
            data, _ = await proc.communicate()
    name = os.fsdecode(data).strip()
    if not name or name.startswith("@DEFAULT_") or proc.returncode:
        raise OSError("no device")
    return name + ".monitor" if output else name


async def _watch(proc, track, device):
    while True:
        await asyncio.sleep(1.5)
        try:
            if device == await _device(track):
                continue
        except OSError:
            pass
        if proc.returncode is None:
            proc.kill()  # unblock readexactly, then re-resolve the device
        return


async def capture(track, rate, fixed, receive):
    """Call receive(bytes) for each chunk or receive(None) on device loss."""
    delay = 0.5
    while True:
        try:
            device = fixed or await _device(track)
            async with _process(
                sys.executable, "-IBS", __file__, str(os.getpid()), f"--device={device}",
                "--raw", "--format=s16le", f"--rate={rate}", "--channels=1",
                "--latency-msec=50", "--client-name=Parley",
                # A vanished monitor must never fall back to the microphone.
                "--property=node.dont-fallback=true", "--property=node.dont-reconnect=true",
            ) as proc:
                watch = None if fixed else asyncio.create_task(_watch(proc, track, device))
                try:
                    while True:
                        async with asyncio.timeout(3):
                            block = await proc.stdout.readexactly(rate // 10 * 2)
                        receive(block)
                        delay = 0.5
                except asyncio.IncompleteReadError:
                    if watch and watch.done():
                        continue  # a default-device change needn't break the connection
                finally:
                    if watch:
                        watch.cancel()
                        await asyncio.gather(watch, return_exceptions=True)
        except OSError:
            pass
        receive(None)
        await asyncio.sleep(delay)
        delay = min(delay * 2, 5)


class Feed:
    """One bounded queue per uninterrupted stretch of audio, across reconnects."""

    def __init__(self, state, noisy=False, warning=None):
        self.state = state
        # A microphone is never digitally silent, so follow the room's own noise.
        self.levels = deque(maxlen=300) if noisy else None
        self.warning = warning
        self.queue = None
        self.quiet = 0
        self.lead = deque(maxlen=_PREROLL)

    def silent(self, block):
        level = rms(block)
        if self.levels is None:
            return level < _SILENCE
        self.levels.append(level)
        if len(self.levels) < 50:
            return level < _SILENCE
        # The cap keeps soft speech in a loud room from counting as silence.
        noise = sorted(self.levels)[len(self.levels) // 10]
        return level < max(_SILENCE, min(300, 3 * noise))

    def end(self):
        if self.queue is not None:
            self.queue.put_nowait(None)
            self.queue = None

    def receive(self, block):
        if block is None:
            self.end()
            self.lead.clear()
            self.quiet = 0
            self.state("reconnecting", "no-audio-device")
            return
        now = time.monotonic()
        self.quiet = self.quiet + 1 if self.silent(block) else 0
        if self.quiet > _MUTE:
            self.lead.append((now, block))
            if self.quiet == _PAUSE:
                self.end()
                self.state("paused")
            return
        if self.queue is None:
            self.queue = asyncio.Queue()
        while self.lead:
            self.enqueue(self.lead.popleft())
        self.enqueue((now, block))

    def enqueue(self, item):
        if self.queue.qsize() >= _BACKLOG:
            self.queue.get_nowait()
            if self.warning:
                self.warning("missed")
        self.queue.put_nowait(item)


def convert(block, rate):
    """Downsample one 100 ms capture block, averaging adjacent input samples."""
    if rate == RATE:
        return block
    samples = memoryview(block).cast("h")
    it = iter(samples)
    if rate == 16000:
        output = ((a + b + c) // 3 for a, b, c in zip(it, it, it))
    elif rate == 24000:
        output = ((a + b) // 2 for a, b in zip(it, it))
    else:
        output = (samples[i * RATE // rate] for i in range(rate // 10))
    return array("h", output).tobytes()


async def chunks(queue, count, warning=None, rate=RATE):
    while (item := await queue.get()) is not None:
        timestamp, block = item
        if time.monotonic() - timestamp < _BACKLOG / 10:
            count()
            yield convert(block, rate)
        elif warning:
            warning("missed")
