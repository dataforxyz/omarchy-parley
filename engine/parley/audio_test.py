"""Bounded local checks. Only explicit microphone replay keeps more than one frame."""
import asyncio
import json
import math
import sys
from array import array

from . import audio, paths
from .vad import rms


def _tone():
    # Quiet 330 ms beep with a short fade at both ends.
    count = audio.RATE // 3
    return array("h", (round(2200 * min(1, i / 240, (count - i - 1) / 240)
                             * math.sin(2 * math.pi * 660 * i / audio.RATE))
                       for i in range(count))).tobytes()


async def _is_monitor(name):
    # A virtual input can also end in .monitor. Prefer the server's mapping.
    try:
        sources = json.loads(await audio.pactl("-f", "json", "list", "sources"))
        monitors = {s["name"]: s["monitor_source"] for s in sources}
        return bool(monitors[name])
    except (OSError, ValueError, KeyError, TypeError):
        if name.endswith(".monitor"):
            return True
        raise OSError("unknown input") from None


async def _check(args):
    def progress(**fields):
        if args.json:
            print(json.dumps(dict(type="progress", **fields)), flush=True)
        elif "level" in fields:
            print(f"\rLevel {fields['level']:.1%}", end="", flush=True)
        else:
            print("Playing tone…" if speakers else "\nPlaying sample…", flush=True)

    speakers = args.kind == "speakers"
    mic = args.kind == "mic"
    # Pin the output before asking for speech. Disconnecting headphones during
    # the sample must not redirect someone's voice to a new default speaker.
    output = await audio.default_device("speakers") if speakers or args.playback else None
    if speakers:
        sample = _tone()
    else:
        device = await audio.default_device("me" if mic else "them")
        if mic and await _is_monitor(device):
            return "monitor"
        frames, peak = bytearray(), 0
        duration = 3 if mic else 4
        async with audio.stream(device) as proc, asyncio.timeout(duration + 3):
            for _ in range(duration * 10):
                block = await proc.stdout.readexactly(audio.RATE // 10 * 2)
                level = rms(block)
                peak = max(peak, level)
                progress(level=round(level / 32768, 5))
                if args.playback:
                    frames.extend(block)
        if peak < (80 if mic else 32):
            return "quiet"
        if not args.playback:
            return "detected"
        # Stop capture before playback. Leave the user's system volume alone.
        sample = array("h", (int(s * .35) for s in memoryview(frames).cast("h"))).tobytes()

    try:
        async with audio.stream(output, playback=True) as proc, asyncio.timeout(6):
            progress(playing=True)
            await proc.communicate(sample)
            if not proc.returncode:
                return "played"
    except OSError:
        pass
    return "unavailable" if speakers else "playback-failed"


def run(args):
    if args.playback and args.kind != "mic":
        print("--playback is available only for the microphone test.", file=sys.stderr)
        return 2
    try:
        with paths.audio_lock() as acquired:
            result = asyncio.run(_check(args)) if acquired else "busy"
    except (OSError, RuntimeError, asyncio.IncompleteReadError):
        result = "unavailable"
    ok = result in ("detected", "quiet", "played")
    if args.json:
        event = dict(type="done") if ok else dict(type="error", code=result)
        print(json.dumps(dict(result=result, **event)))
    else:
        print("\n" + {
            "detected": "Sound detected.",
            "quiet": "No sound detected. Check the default device and volume.",
            "played": "Playback finished. If you heard nothing, check the output and volume.",
            "busy": "Finish the other test or call, then try again.",
            "monitor": "The default input captures computer audio. Choose a microphone in Sound settings.",
            "unavailable": "Check the default audio device and libpulse tools.",
            "playback-failed": "Sound detected, but playback failed. Check the output device.",
        }[result])
    return 0 if ok else 1
