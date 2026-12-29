"""Capture a current PulseAudio source and gate the stream on long silence."""
import os
import sys
import time


def _exec_child():
    # Install the Linux parent-death signal in a fresh interpreter. Running
    # Python in Popen's preexec_fn is unsafe with threads (e.g. a DNS lookup).
    import ctypes
    import signal

    pr_set_pdeathsig = 1
    if ctypes.CDLL(None).prctl(pr_set_pdeathsig, signal.SIGKILL, 0, 0, 0):
        raise SystemExit(1)
    if os.getppid() != int(sys.argv[1]):  # parent died before prctl
        raise SystemExit(1)
    if sys.argv[2] == "pactl":
        os.environ["LC_ALL"] = "C"
    os.execvp(sys.argv[2], sys.argv[2:])


if __name__ == "__main__":
    _exec_child()

import asyncio
import math
from array import array
from collections import deque
from contextlib import asynccontextmanager, suppress
from operator import mul

from . import clock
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


def _child(*args):
    return _process(sys.executable, "-IBS", __file__, str(os.getpid()), *args)


async def _watch(changed):
    # Server changes include a new default. A periodic check in capture also
    # covers the brief window before pactl has subscribed.
    try:
        async with _child("pactl", "subscribe") as proc:
            async for line in proc.stdout:
                if b" on server " in line:
                    changed.set()
    except OSError:
        pass
    while True:  # unsupported or disconnected subscription
        changed.set()
        await asyncio.sleep(.5)


async def _record(device, rate, ready, receive):
    async with _child(
        "parec", f"--device={device}", "--raw", "--format=s16le", f"--rate={rate}",
        "--channels=1", "--latency-msec=50", "--client-name=Parley",
        # A vanished monitor must never fall back to the microphone.
        "--property=node.dont-fallback=true", "--property=node.dont-reconnect=true",
    ) as proc:
        # Spawning the process alone does not mean it has opened its source.
        async with asyncio.timeout(3):
            first = await proc.stdout.readexactly(2)
        ready.set()
        stamp = behind = None
        early = []  # waiting for a time
        asleep = clock.slept()
        while True:
            asked = clock.now()
            async with asyncio.timeout(3):
                block = first + await proc.stdout.readexactly(rate // 10 * 2 - len(first))
                first = b""
            # Count samples so buffering cannot blur the times, and lean slightly
            # towards the clock for drift. A busy moment only delays blocks, so
            # start over just after a sleep, or once it is clear some were lost.
            now = clock.now()
            if clock.slept() - asleep > 1:
                stamp, asleep = None, clock.slept()
            elif stamp is not None and now - stamp > 1.1:
                behind = behind or time.monotonic()
                if time.monotonic() - behind > 3:
                    stamp = None
            else:
                behind = None
            if stamp is None:
                # Blocks that were already waiting are older than they seem. The
                # first one that took an ordinary wait, neither none nor a stall
                # of our own, ended just now. It dates those before it.
                early.append(block)
                if not .02 <= now - asked < .15 and len(early) < 30:
                    continue
                stamp, behind = now - .1 * len(early), None
                for block in early:
                    receive(Chunk(block, stamp))
                    stamp += .1
                early.clear()
                continue
            receive(Chunk(block, stamp))
            stamp += .1
            if now - asked >= .02:  # not while catching up
                stamp += max(-.0005, min(.0005, now - stamp))


async def capture(track, rate, fixed, receive, switched=None):
    """Call receive(Chunk) for each block or receive(None) on device loss."""
    delay = .5

    def deliver(block):
        nonlocal delay
        delay = .5
        receive(block)

    while True:
        changed = asyncio.Event()
        device = reader = None
        pause = .1  # look again soon, as a change now can precede the subscription
        try:
            async with asyncio.TaskGroup() as group:
                if not fixed:
                    group.create_task(_watch(changed))
                while True:
                    changed.clear()
                    name = fixed or await _device(track)
                    if name != device:
                        ready = asyncio.Event()
                        new = group.create_task(_record(name, rate, ready, deliver))
                        await ready.wait()
                        if reader:
                            reader.cancel()
                            if switched:
                                switched()
                        reader, device = new, name
                    if fixed:
                        await asyncio.Future()
                    with suppress(TimeoutError):
                        pause = min(2 * pause, 5)
                        async with asyncio.timeout(pause):
                            await changed.wait()
        except* (OSError, asyncio.IncompleteReadError):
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
        self.unvoiced = _PAUSE  # blocks since the last sound
        self.lead = deque(maxlen=_PREROLL)

    def gate(self):
        if self.levels is None or len(self.levels) < 50:
            return _SILENCE
        # The cap keeps soft speech in a loud room from counting as silence.
        noise = sorted(self.levels)[len(self.levels) // 10]
        return max(_SILENCE, min(300, 3 * noise))

    def silent(self, block):
        level = rms(block)
        if self.levels is not None:
            self.levels.append(level)
        return level < self.gate()

    def end(self):
        if self.queue is not None:
            self.queue.put_nowait(None)
            self.queue = None

    def discard(self, queue=None):
        """Drop what nobody will read any more. True if it held more than silence."""
        gate, found = self.gate(), False
        queue = queue or self.queue
        self.lead.clear()
        while queue is not None and not queue.empty():
            item = queue.get_nowait()
            found = found or bool(item) and rms(item[1]) >= gate
        return found

    def receive(self, block):
        if block is None:
            self.end()
            self.lead.clear()
            self.quiet = 0
            self.unvoiced = _PAUSE
            self.state("reconnecting", "no-audio-device")
            return
        now = time.monotonic()
        if not isinstance(block, Chunk):
            block = Chunk(block, clock.now() - len(block) / (2 * RATE))
        silent = self.silent(block)
        self.quiet = self.quiet + 1 if silent else 0
        self.unvoiced = self.unvoiced + 1 if silent else 0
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
