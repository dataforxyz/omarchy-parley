"""Private, post-call speaker identification. No transcript or audio leaves the machine."""

import argparse
import fcntl
import json
import math
import os
import stat
import struct
import subprocess
import sys
import uuid
from contextlib import ExitStack
from datetime import datetime

from . import localsetup, paths, sessions, speaker_alignment, speaker_worker

_RESULT = "speakers.json"
_TRACKS = ("them", "me")
_RATE = speaker_worker.RATE


class Problem(Exception):
    def __init__(self, code, detail):
        self.code = code
        super().__init__(detail)


def _open(directory, name):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise ValueError("Expected a regular file")
    return os.fdopen(fd, "rb")


def _read(directory):
    try:
        with _open(directory, _RESULT) as file:
            result = json.load(file)
    except FileNotFoundError:
        return None
    if (result["v"] != 1 or not isinstance(result["segments"], dict)
            or not isinstance(result["tracks"], dict)
            or not all(isinstance(name, str) for name in result["names"].values())):
        raise ValueError("Invalid speaker result")
    for track, turns in result["tracks"].items():
        if track not in _TRACKS or not isinstance(turns, list):
            raise ValueError("Invalid track")
        for turn in turns:
            if (type(turn["speaker"]) is not int or turn["speaker"] < 1
                    or not math.isfinite(turn["start"]) or not math.isfinite(turn["end"])
                    or turn["start"] >= turn["end"]):
                raise ValueError("Invalid speaker turn")
    return result


def _save(directory, result):
    temp = f".speakers-{uuid.uuid4().hex}.tmp"
    fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(result, file, allow_nan=False, ensure_ascii=False)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, _RESULT, src_dir_fd=directory, dst_dir_fd=directory)
    finally:
        try:
            os.unlink(temp, dir_fd=directory)
        except FileNotFoundError:
            pass


def _frames(file):
    # Parley's recorder writes the canonical 44-byte PCM header. It can lag
    # behind actual writes after a crash. A length *ahead* indicates truncation.
    size = os.fstat(file.fileno()).st_size
    header = file.read(speaker_worker.HEADER)
    invalid = Problem("no-audio", "The recording is damaged or cut short.")
    if len(header) != speaker_worker.HEADER or size % 2:
        raise invalid
    riff, claimed, wave, fmt, length, encoding, channels, rate, speed, align, bits, data, samples = (
        struct.unpack("<4sI4s4sIHHIIHH4sI", header))
    if ((riff, wave, fmt, length, encoding, channels, rate, speed, align, bits, data)
            != (b"RIFF", b"WAVE", b"fmt ", 16, 1, 1, _RATE, 2 * _RATE, 2, 16, b"data")
            or claimed > size - 8 or samples > size - len(header)):
        raise invalid
    return (size - len(header)) // 2


def _metadata(directory):
    # Read from the locked folder and keep only timing metadata, not call text.
    recordings, segments, changes = {}, [], []
    with _open(directory, paths.EVENTS) as events:
        for line in events:
            try:
                event = json.loads(line)
            except (ValueError, RecursionError):
                if not line.endswith(b"\n"):
                    break  # last event interrupted by a crash
                raise
            kind = event.get("type")
            if kind == "audio":
                track = event["track"]
                if (track not in _TRACKS or event["file"] != f"audio-{track}.wav"
                        or event["rate"] != _RATE or not math.isfinite(event["start"])
                        or track in recordings):
                    raise Problem("no-audio", "Invalid recording metadata.")
                recordings[track] = event["start"]
            elif kind in ("session.started", "config"):
                changes.append((event["t"], event["engine"]))
            elif kind == "segment":
                segments.append((event["seg"], event["track"], event["side"],
                                 event["start"], event["end"], "pair" in event))
    return recordings, segments, changes


def _analyze(file, frames, count, progress):
    runtime, models = localsetup.locations("speakers")
    fd = file.fileno()
    command = [sys.executable, "-ISB", speaker_worker.__file__, str(os.getpid()),
               str(runtime / "lib"), str(models), str(fd), str(frames), str(count)]
    with subprocess.Popen(command, pass_fds=(fd,), env={"OMP_NUM_THREADS": "1"},
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as child:
        turns = None
        try:
            for line in child.stdout:
                item = json.loads(line)
                if isinstance(item, list):
                    turns = item
                else:
                    progress(item)
            if child.wait() or turns is None:
                raise Problem("internal", "The speaker worker stopped. Check the speaker setup.")
        finally:
            if child.poll() is None:
                child.kill()
    return turns


def _identify(directory, count, previous, progress):
    starts, segments, changes = _metadata(directory)
    if not starts:
        raise Problem("no-audio", "This session has no saved recording.")
    tracks = {}
    done = offset = 0
    with ExitStack() as stack:
        inputs = {}
        for track in _TRACKS:
            if track not in starts:
                continue
            try:
                file = stack.enter_context(_open(directory, f"audio-{track}.wav"))
            except OSError:
                raise Problem("no-audio", "A saved recording is missing or unreadable.") from None
            inputs[track] = file, _frames(file), os.fstat(file.fileno())
        total = sum(n for _, n, _ in inputs.values()) / _RATE
        if any(n == 0 for _, n, _ in inputs.values()):
            raise Problem("no-audio", "The saved recording is empty.")
        if not localsetup.ready("speakers"):
            raise Problem("not-set-up", "Run parley setup speakers first.")
        progress(0, total)
        for track, (file, frames, _) in inputs.items():
            # A personal microphone has its own speaker ID. Never match the
            # microphone voice to a remote participant or a speakerphone echo.
            requested = count if track == "them" else 1
            turns = _analyze(file, frames, requested, lambda t: progress(done + t, total))
            tracks[track] = []
            for start, end, who in turns:
                if not (0 <= start < end <= frames / _RATE and type(who) is int and 1 <= who <= 32):
                    raise ValueError("Invalid speaker interval")
                tracks[track].append(dict(start=starts[track] + start, end=starts[track] + end,
                                          speaker=offset + who))
            found = {turn["speaker"] for turn in tracks[track]}
            if found and requested and len(found) != requested:
                raise Problem("internal", "Too few speech turns for the requested speaker count.")
            offset += len(found)
            done += frames / _RATE
            progress(done, total)
        for file, _, before in inputs.values():
            after = os.fstat(file.fileno())
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise Problem("no-audio", "The recording changed during analysis.")
    if not any(tracks.values()):
        raise Problem("no-audio", "No speech was detected in the recording.")
    names = speaker_alignment.retain_names(previous, tracks) if previous else {}
    return dict(v=1, tracks=tracks, segments=speaker_alignment.match(tracks, segments, changes),
                names=names)


def _name(result, value):
    number, inline, name = value.partition("=")
    if not any(str(turn["speaker"]) == number
               for turns in result["tracks"].values() for turn in turns):
        raise Problem("internal", "Unknown speaker number.")
    if not inline:
        name = sys.stdin.readline(256)
    name = sessions.clean(name).strip()
    if len(name) > 100:
        raise Problem("internal", "Choose a name of 100 characters or fewer.")
    if name:
        result["names"][number] = name
    else:
        result["names"].pop(number, None)


def _display(result, machine):
    if machine:
        print(json.dumps(result, ensure_ascii=False))
        return
    for track, turns in result["tracks"].items():
        for turn in turns:
            who = str(turn["speaker"])
            name = sessions.clean(result["names"].get(who, ""))
            times = [datetime.fromtimestamp(turn[key]).strftime("%H:%M:%S") for key in ("start", "end")]
            print(f"{times[0]}–{times[1]}  {track}  Speaker {who}  {name}".rstrip())


def _run(args):
    last = -1

    def progress(done, total):
        nonlocal last
        done = min(done, total)
        if done <= last:
            return
        last = done
        if args.json:
            print(json.dumps(dict(type="progress", done=done, total=total)), flush=True)
        else:
            print(f"\rAnalyzed {done:.0f} / {total:.0f} seconds", end="", file=sys.stderr, flush=True)

    try:
        with sessions._directory(args.id) as (_, directory):
            if not args.show:
                fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = _read(directory)
            if args.show or args.name is not None:
                if result is None:
                    return 3
                if args.name is not None:
                    _name(result, args.name)
                    _save(directory, result)
                _display(result, args.json)
            else:
                result = _identify(directory, args.count, result, progress)
                _save(directory, result)
                if args.json:
                    print('{"type":"done"}')
                else:
                    print(file=sys.stderr)
                    _display(result, False)
        return 0
    except Problem as exc:
        code, detail = exc.code, str(exc)
    except FileNotFoundError:
        if args.show or args.name is not None:
            return 3
        code, detail = "no-audio", "No recording found for this session."
    except BlockingIOError:
        code, detail = "live", "The session is still running or in use."
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
        code, detail = "internal", "Cannot read or update speaker information."
    if args.json:
        print(json.dumps(dict(type="error", code=code, detail=detail)))
    else:
        print(detail, file=sys.stderr)
    return 1


def _session_id(value):
    if not paths.SESSION_ID.fullmatch(value):
        raise argparse.ArgumentTypeError("Invalid session ID")
    return value


def add_commands(subparsers):
    parser = subparsers.add_parser("speakers", help="Identify speakers in a saved recording")
    parser.add_argument("id", type=_session_id)
    parser.add_argument("--json", action="store_true")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--show", action="store_true")
    actions.add_argument("--name", metavar="N", help="Read a name from stdin, blank to clear")
    actions.add_argument("--count", type=int, choices=range(1, 33), default=0, metavar="N",
                         help="Number of computer-audio speakers (1 to 32)")
    parser.set_defaults(func=_run)
