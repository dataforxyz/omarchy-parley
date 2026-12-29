"""Capture a current PulseAudio source and gate the stream on long silence."""
import asyncio
import math
import os
import sys
import time
from array import array
from collections import deque
from contextlib import asynccontextmanager
from operator import mul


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

from .engines.base import Chunk
from .vad import rms

_MUTE = 300     # 30 seconds, in 100 ms chunks
_PAUSE = 1200   # 2 minutes
_PREROLL = 10
_BACKLOG = 300  # 30 seconds, in 100 ms chunks
RATE = 24000    # one recorder serves engines that want this or 16 kHz
_TAPS = 16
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
                    stamp = None
                    while True:
                        async with asyncio.timeout(3):
                            block = await proc.stdout.readexactly(rate // 10 * 2)
                        if stamp is None:
                            stamp = time.time() - .1
                        receive(Chunk(block, stamp))
                        stamp += .1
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

    def change_engine(self, active):
        # The retiring connection drains its own queue. If there is no
        # connection, nobody can safely consume the old provider's backlog.
        self.lead.clear()
        if not active and self.queue is not None:
            old, self.queue = self.queue, asyncio.Queue()
            while not old.empty():
                _, block = old.get_nowait()
                if rms(block) >= _SILENCE:
                    self.warning("missed")
                    break

    def receive(self, block):
        if block is None:
            self.end()
            self.lead.clear()
            self.quiet = 0
            self.state("reconnecting", "no-audio-device")
            return
        now = time.monotonic()
        if not isinstance(block, Chunk):
            block = Chunk(block, time.time() - len(block) / (2 * RATE))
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


def _taps(shift):
    """A windowed-sinc low-pass at 7.4 kHz, centred `shift` samples off the middle."""
    taps = []
    for i in range(_TAPS):
        x = i - (_TAPS - 1) / 2 - shift
        sinc = math.sin(2 * math.pi * 7400 / RATE * x) / x if x else 2 * math.pi * 7400 / RATE
        taps.append(sinc * (.54 + .46 * math.cos(2 * math.pi * x / (_TAPS + 1))))
    return [tap / sum(taps) for tap in taps]


class Resampler:
    """Turns captured blocks into 16 kHz without folding higher sounds into speech."""

    def __init__(self):
        self.tail = bytes(2 * (_TAPS - 1))

    def __call__(self, block):
        pcm = self._convert(block)
        return Chunk(pcm, block.t) if isinstance(block, Chunk) else pcm

    def _convert(self, block):
        data = self.tail + block
        self.tail = data[-len(self.tail):]
        if data.count(0) == len(data):
            return bytes(len(block) * 2 // 3)
        samples = memoryview(data).cast("h")
        # Every three samples in become two out, the second one halfway between two.
        output = [0] * (len(block) // 3)
        for phase, taps in enumerate(_PHASES):
            output[phase::2] = [round(sum(map(mul, taps, samples[i:i + _TAPS])))
                                for i in range(phase, len(block) // 2, 3)]
        try:
            return array("h", output).tobytes()
        except OverflowError:  # filtered peaks can pass the limit of the loudest input
            return array("h", (max(-32768, min(32767, value)) for value in output)).tobytes()


_PHASES = (_taps(-.25), _taps(.25))


async def chunks(queue, count, warning=None, rate=RATE):
    resample = Resampler() if rate == 16000 else None
    while (item := await queue.get()) is not None:
        timestamp, block = item
        if time.monotonic() - timestamp < _BACKLOG / 10:
            count(block)
            yield resample(block) if resample else block
        elif warning:
            warning("missed")
