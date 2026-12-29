"""Every path Parley uses. Nothing else builds paths."""
import fcntl
import os
import re
import uuid
from contextlib import contextmanager, suppress
from pathlib import Path

SESSION_ID = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{6}(-[0-9]+)?")
EVENTS = "events.jsonl"
TRANSCRIPT = "transcript.txt"
PLUGIN_ID = "dataforxyz.parley"


def _base(variable: str, default: str) -> Path:
    value = os.environ.get(variable, "")
    return Path(value) if value.startswith("/") else Path.home() / default


@contextmanager
def folder(name, parent=None):
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


def private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    with folder(path) as fd:
        os.fchmod(fd, 0o700)
    return path


@contextmanager
def atomic_write(directory, name):
    """Publish a complete private file, leaving the previous version on failure."""
    temp = uuid.uuid4().hex
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            yield file
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, name, src_dir_fd=directory, dst_dir_fd=directory)
    finally:
        with suppress(FileNotFoundError):
            os.unlink(temp, dir_fd=directory)


def plugin_root() -> Path:
    return Path(__file__).resolve().parents[2]


def settings_file() -> Path:
    return _base("XDG_CONFIG_HOME", ".config") / "parley" / "settings.json"


def data_dir() -> Path:
    return _base("XDG_DATA_HOME", ".local/share") / "parley"


def sessions_dir() -> Path:
    return data_dir() / "sessions"


def session_id(value: str) -> str:
    if not SESSION_ID.fullmatch(value):
        raise ValueError("invalid session id")
    return value


def session_dir(value: str) -> Path:
    return sessions_dir() / session_id(value)


def runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR", "")
    if not base.startswith("/"):
        raise RuntimeError("XDG_RUNTIME_DIR is not set")
    return Path(base) / "parley"


def lock_file() -> Path:
    return runtime_dir() / "engine.lock"


@contextmanager
def audio_lock():
    """Only one call or device test may use the audio streams at a time."""
    private_dir(runtime_dir())
    fd = os.open(lock_file(), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            os.fchmod(fd, 0o600)
            yield True
    finally:
        os.close(fd)


def control_socket() -> Path:
    return runtime_dir() / "control.sock"
