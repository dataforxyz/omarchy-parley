"""Cut mono PCM16 into phrases using short-time energy."""
import math
from collections import deque
from collections.abc import AsyncIterator
from dataclasses import dataclass

from . import clock


@dataclass(frozen=True)
class Phrase:
    pcm: bytes
    start: float
    end: float


def rms(pcm: bytes) -> float:
    # Both supported architectures are little endian. sumprod loops in C.
    samples = memoryview(pcm).cast("h")
    return math.sqrt(math.sumprod(samples, samples) / len(samples))


async def phrases(audio: AsyncIterator[bytes], rate: int, max_seconds=7.0,
                  min_silence=0.45, short_silence=None) -> AsyncIterator[Phrase]:
    """Keep 160 ms either side of speech, including a short final word on drain."""
    frame = 2 * (rate // 50)  # 20 ms
    limit = max(frame, int(max_seconds * rate) * 2)
    padding = min(8, limit // frame - 1)
    lead = deque(maxlen=padding)
    levels = deque(maxlen=150)
    threshold = 90
    buf = bytearray()
    voiced = quiet = 0
    end = None
    async for chunk in audio:
        # Engines can read a backlog in a burst, or wait for a slow request.
        # Untimed inputs (e.g. a WAV) have a continuous sample clock.
        start = getattr(chunk, "t", end)
        if start is None:
            start = clock.now() - len(chunk) / (2 * rate)
        if end is not None and start - end > .001:
            if voiced >= 3:
                yield Phrase(bytes(buf), end - len(buf) / (2 * rate), end)
            buf.clear()
            lead.clear()
            voiced = quiet = 0
        for offset in range(0, len(chunk), frame):
            block = chunk[offset:offset + frame]
            end = start + (offset + len(block)) / (2 * rate)
            level = rms(block)
            levels.append(level)
            # The quietest tenth of the last 3 s estimates the room noise.
            # Cap the floor so sustained speech doesn't mute itself.
            if offset == 0 and len(levels) >= 50:
                noise = sorted(levels)[len(levels) // 10]
                threshold = max(90, min(600, 3 * noise))
            if level >= threshold:
                if not buf:
                    buf.extend(b"".join(lead))
                    lead.clear()
                voiced += 1
                quiet = 0
            elif buf:
                quiet += 1
            else:
                lead.append(block)
                continue
            buf.extend(block)
            # A little more context helps local models translate short greetings.
            pause = short_silence if short_silence and len(buf) - quiet * frame < 4 * rate else min_silence
            if quiet / 50 >= pause or len(buf) + frame > limit:
                if voiced >= 3:  # ignore isolated clicks
                    trim = max(0, quiet - padding) * frame
                    yield Phrase(bytes(buf[:len(buf) - trim]), end - len(buf) / (2 * rate),
                                 end - trim / (2 * rate))
                    if pause > min_silence:  # keep the next word's lead-in during the extra wait
                        first = len(buf) - min(trim, padding * frame)
                        lead.extend(buf[i:i + frame] for i in range(first, len(buf), frame))
                buf.clear()
                voiced = quiet = 0
    if voiced >= 3:
        yield Phrase(bytes(buf), end - len(buf) / (2 * rate), end)
