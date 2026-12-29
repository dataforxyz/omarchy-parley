"""Validate live settings separately from atomic, explicit settings writes."""
import fcntl
import json
import os
import re
import tempfile

from . import engines, paths

DEFAULTS = {
    "engine": "openai-live", "mode": "translate", "source": "auto", "target": "en",
    "mic": False, "insights": False, "textSize": 16, "split": 0.5, "showSource": True,
    "showTarget": True, "layout": "auto", "saveAudio": False, "setupDone": False,
}
LIVE = ("engine", "mode", "source", "target", "mic", "insights")
_LANGUAGE = re.compile(r"[a-zA-Z]{2,8}(?:-[a-zA-Z0-9]{1,8})*")


def valid(key, value):
    if key == "engine":
        return isinstance(value, str) and value in engines.load()
    if key == "mode":
        return value in ("translate", "transcribe")
    if key in ("source", "target"):
        if value == "auto":
            return key == "source"
        return isinstance(value, str) and len(value) <= 63 and bool(_LANGUAGE.fullmatch(value))
    if key == "textSize":
        return type(value) is int and 10 <= value <= 40
    if key == "split":
        return type(value) is float and 0.15 <= value <= 0.85
    if key == "layout":
        return value in ("auto", "rows", "columns")
    return key in DEFAULTS and type(value) is bool


def read() -> tuple[dict, bool]:
    """The settings, and whether the engine somebody picked can no longer be read.

    The default engine sends audio away, so it must never stand in for a lost choice.
    """
    raw, lost = {}, False
    try:
        raw = json.loads(paths.settings_file().read_text(encoding="utf-8"))
        lost = not isinstance(raw, dict) or not valid("engine", raw.get("engine"))
    except FileNotFoundError:
        pass
    except (OSError, ValueError, RecursionError):
        lost = True
    result = DEFAULTS.copy()
    for key, value in raw.items() if isinstance(raw, dict) else ():
        if key not in DEFAULTS or valid(key, value):
            result[key] = value
    if lost:
        result["setupDone"] = False  # ask again which engine to use
    if not result["showSource"] and not result["showTarget"]:
        result["showSource"] = result["showTarget"] = True
    return result, lost


def load() -> dict:
    return read()[0]


def update(changes: dict) -> dict:
    if not all(valid(k, v) for k, v in changes.items()):
        raise ValueError("invalid settings")
    path = paths.settings_file()
    directory = paths.private_dir(path.parent)
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        current, lost = read()
        if lost and "engine" not in changes:
            raise ValueError("choose an engine first")
        result = current | changes
        if not result["showSource"] and not result["showTarget"]:
            raise ValueError("both sides hidden")
        with tempfile.NamedTemporaryFile("w", dir=directory, delete=False) as out:
            try:
                json.dump(result, out, indent=2, allow_nan=False)
                out.write("\n")
                out.flush()
                os.fsync(out.fileno())
                os.replace(out.name, path)
            finally:
                if os.path.exists(out.name):
                    os.unlink(out.name)
        return result
    finally:
        os.close(fd)
