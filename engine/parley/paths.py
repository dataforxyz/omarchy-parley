"""Every path Parley uses. Nothing else builds paths."""
import os
import re
from pathlib import Path

SESSION_ID = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{6}(-[0-9]+)?")
EVENTS = "events.jsonl"
TRANSCRIPT = "transcript.txt"
PLUGIN_ID = "dataforxyz.parley"


def _base(variable: str, default: str) -> Path:
    value = os.environ.get(variable, "")
    return Path(value) if value.startswith("/") else Path.home() / default


def private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fchmod(fd, 0o700)
    finally:
        os.close(fd)
    return path


def plugin_root() -> Path:
    return Path(__file__).resolve().parents[2]


def settings_file() -> Path:
    return _base("XDG_CONFIG_HOME", ".config") / "parley" / "settings.json"


def data_dir() -> Path:
    return _base("XDG_DATA_HOME", ".local/share") / "parley"


def sessions_dir() -> Path:
    return data_dir() / "sessions"


def session_dir(session_id: str) -> Path:
    if not SESSION_ID.fullmatch(session_id):
        raise ValueError("invalid session id")
    return sessions_dir() / session_id


def runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR", "")
    if not base.startswith("/"):
        raise RuntimeError("XDG_RUNTIME_DIR is not set")
    return Path(base) / "parley"


def lock_file() -> Path:
    return runtime_dir() / "engine.lock"


def control_socket() -> Path:
    return runtime_dir() / "control.sock"
