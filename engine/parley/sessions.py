"""Private session journals, their human-readable companion, and live queries."""
import fcntl
import json
import os
import shutil
import socket
import stat
import time
import uuid
import unicodedata
from collections import deque
from contextlib import ExitStack, contextmanager
from datetime import datetime

from . import paths

_DURABLE = {"session.started", "config", "segment", "insight", "error", "session.ended"}
_DIR = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY


def clean(text):
    """Keep spoken words on one terminal line, including when reading old sessions."""
    return "".join(" " if ch.isspace() else ch for ch in str(text)
                   if ch.isspace() or ch in "\u200c\u200d"
                   or unicodedata.category(ch) not in ("Cc", "Cf", "Cs"))


def readable(event):
    when = datetime.fromtimestamp(event.get("start", event["t"])).strftime("%H:%M:%S")
    if event["type"] == "insight":
        return f'[{when}] Insight ({clean(event["from"])})  {clean(event["text"])}'
    who = "Me" if event["track"] == "me" else "Them"
    label = "Original" if event["side"] == "source" else "Translation"
    return f'[{when}] {who} · {label} ({clean(event["lang"])})  {clean(event["text"])}'


def ordered(events):
    rows = (e for e in events if e["type"] in ("segment", "insight"))
    return sorted(rows, key=lambda e: (e.get("start", e["t"]), e.get("seg", 0)))


def request(command: dict) -> dict:
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(2)
            sock.connect(str(paths.control_socket()))
            sock.sendall(json.dumps(command).encode() + b"\n")
            with sock.makefile("rb") as reply:
                data = json.loads(reply.readline(1024 * 1024))
                if isinstance(data, dict):
                    return data
    except (FileNotFoundError, ConnectionRefusedError, RuntimeError):
        return {"ok": False, "code": "not-running"}
    except (OSError, ValueError, RecursionError):
        pass
    return {"ok": False, "code": "internal"}


def _append(directory, name):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND | os.O_NOFOLLOW
    return os.fdopen(os.open(name, flags, 0o600, dir_fd=directory),
                     "a", encoding="utf-8", buffering=1)


class Journal:
    """Reserve the id under the engine lock. Defer all writes until the first word."""

    def __init__(self):
        base = time.strftime("%Y-%m-%d_%H%M%S")
        self.id = base
        suffix = 1
        while os.path.lexists(paths.session_dir(self.id)):
            suffix += 1
            self.id = f"{base}-{suffix}"
        self.path = paths.session_dir(self.id)
        self.saved = False
        self.pending = deque()
        self.directory = self.log = self.transcript = None

    def _create(self):
        paths.private_dir(paths.data_dir())
        paths.private_dir(paths.sessions_dir())
        self.path.mkdir(mode=0o700)
        self.directory = os.open(self.path, _DIR)
        fcntl.flock(self.directory, fcntl.LOCK_EX)
        self.log = _append(self.directory, paths.EVENTS)
        self.transcript = _append(self.directory, paths.TRANSCRIPT)
        self.saved = True
        while self.pending:
            self.record(self.pending.popleft())

    def record(self, event):
        kind = event["type"]
        if not self.saved and kind in ("partial", "segment") and event["text"].strip():
            self._create()
        if kind not in _DURABLE:
            return
        if not self.saved:
            self.pending.append(event)
            return
        self.log.write(json.dumps(event, ensure_ascii=False) + "\n")
        if kind in ("segment", "insight"):
            self.transcript.write(readable(event) + "\n")

        elif kind == "session.ended":
            self._reorder()

    def _reorder(self):
        # Publish a complete transcript in a single rename. A crash leaves the
        # original append-only file readable until its replacement is ready.
        temp = uuid.uuid4().hex
        with _append(self.directory, temp) as output:
            try:
                for item in ordered(events(self.id)):
                    output.write(readable(item) + "\n")
                output.flush()
                os.replace(temp, paths.TRANSCRIPT,
                           src_dir_fd=self.directory, dst_dir_fd=self.directory)
            except Exception:
                os.unlink(temp, dir_fd=self.directory)
                raise

    def close(self):
        for file in (self.log, self.transcript):
            if file:
                file.close()
        if self.directory is not None:
            os.close(self.directory)


@contextmanager
def _directory(session_id):
    # Pin every Parley-owned path component. No symlink traversal on reads or deletes.
    paths.session_dir(session_id)  # validate before any disk access
    with ExitStack() as stack:
        data = os.open(paths.data_dir(), _DIR)
        stack.callback(os.close, data)
        parent = os.open(paths.sessions_dir().name, _DIR, dir_fd=data)
        stack.callback(os.close, parent)
        folder = os.open(session_id, _DIR, dir_fd=parent)
        stack.callback(os.close, folder)
        yield parent, folder


def events(session_id):
    try:
        with _directory(session_id) as (_, folder):
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            with os.fdopen(os.open(paths.EVENTS, flags, dir_fd=folder), "rb") as journal:
                if not stat.S_ISREG(os.fstat(journal.fileno()).st_mode):
                    return
                for line in journal:
                    try:
                        event = json.loads(line)
                    except (ValueError, RecursionError):
                        continue  # possible crash during the last write
                    if isinstance(event, dict) and str(event.get("type")) in _DURABLE:
                        yield event
    except OSError:
        return


def delete(session_id):
    with _directory(session_id) as (parent, folder):
        # The writer holds this lock from before its first write until close.
        fcntl.flock(folder, fcntl.LOCK_EX | fcntl.LOCK_NB)
        shutil.rmtree(session_id, dir_fd=parent)


def _summary(session_id, live, query):
    first = preview = None
    usage = {}
    for event in events(session_id):
        kind = event["type"]
        if kind == "session.started":
            first = event
        elif kind == "session.ended":
            usage = event
        elif kind in ("segment", "insight") and not preview:
            text = event.get("text")
            if isinstance(text, str) and query in text.casefold():
                preview = clean(text)[:200]
    if not first or (query and not preview):
        return None
    active = live.get("id") == session_id
    if active:
        usage = live["usage"]
    fields = {k: first.get(k) for k in ("t", "engine", "mode", "source", "target", "mic")}
    seconds = usage.get("seconds", 0)
    return dict(fields, id=session_id, live=active, preview=preview or "",
                seconds=seconds, duration=usage.get("duration", seconds), cost=usage.get("cost"))


def list_sessions(search="") -> list:
    live = request({"cmd": "status"})
    folder = paths.sessions_dir()
    if paths.data_dir().is_symlink() or folder.is_symlink() or not folder.is_dir():
        return []
    result = []
    for item in folder.iterdir():
        if paths.SESSION_ID.fullmatch(item.name):
            summary = _summary(item.name, live, search.casefold())
            if summary:
                result.append(summary)
    return sorted(result, key=lambda s: (s["t"], s["id"]), reverse=True)
