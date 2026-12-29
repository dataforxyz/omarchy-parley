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


def damaged() -> bool:
    """Whether the engine somebody picked can no longer be read.

    The default engine sends audio away, so it must never stand in for a lost choice.
    """
    raw = _read()
    return raw is None or "engine" in raw and not valid("engine", raw["engine"])


def _read():
    try:
        raw = json.loads(paths.settings_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError):
        return None
    return raw if isinstance(raw, dict) else None


def load() -> dict:
    result = DEFAULTS.copy()
    for key, value in (_read() or {}).items():
        if key not in DEFAULTS or valid(key, value):
            result[key] = value
    if damaged():
        result["setupDone"] = False  # ask again which engine to use
    if not result["showSource"] and not result["showTarget"]:
        result["showSource"] = result["showTarget"] = True
    return result


def update(changes: dict) -> dict:
    if not all(valid(k, v) for k, v in changes.items()):
        raise ValueError("invalid settings")
    path = paths.settings_file()
    directory = paths.private_dir(path.parent)
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        if damaged() and not ("engine" in changes or changes.get("setupDone")):
            raise ValueError("choose an engine first")
        result = load() | changes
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
