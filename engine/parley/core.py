"""One Parley process, with independent capture and connection lifetimes per track."""
import asyncio
import fcntl
import itertools
import json
import os
import select
import signal
import stat
import time
import uuid
from contextlib import suppress

from . import audio, engines, keys, paths, sessions, settings
from .engines.base import EngineConfig, EngineError
from .segments import Segments

_DRAIN = 8
_FATAL = {"bad-key", "no-credit", "unsupported-language", "no-key", "not-set-up"}
_CODES = _FATAL | {"internal", "rate-limited", "network", "no-audio-device",
                   "engine-refused", "overloaded", "already-running"}


def event(kind, **fields):
    return {"v": 1, "type": kind, "t": time.time(), **fields}


class Track:
    def __init__(self, session, name, device):
        self.session = session
        self.name = name
        self.state = "starting"
        self.code = None
        self.closing = False
        self.deadline = None
        self.engine = session.engine
        cfg = session.current
        self.config = EngineConfig(cfg["mode"], cfg["source"], cfg["target"], name, session.key)
        self.price = self.engine.info.cost_per_hour[self.config.mode]
        self.feed = audio.Feed(self.set_state, noisy=name == "me")
        self.output = Segments(self.config, session.emit, self.ready, session.seg_ids,
                               session.pair_ids, session.warning)
        self.capture = asyncio.create_task(audio.capture(
            name, self.engine.info.rate, device, self.feed.receive))
        self.stream = asyncio.create_task(self.connect())
        for task in (self.capture, self.stream):
            task.add_done_callback(self.finished)

    def finished(self, task):
        if not self.closing and not self.session.reason:
            self.session.error("internal", self.name, fatal=True)

    def set_state(self, state, code=None):
        if self.closing or (state, code) == (self.state, self.code):
            return
        if self.deadline and self.feed.queue is None:
            # The recorder is still watching for sound or a new device. Put
            # the same limit on this connection's drain as on a full stop.
            self.deadline.reschedule(asyncio.get_running_loop().time() + _DRAIN)
        if code:
            self.session.error(code, self.name)
        self.state, self.code = state, code
        self.session.refresh_state(code)

    def ready(self):
        if self.feed.queue is not None:
            self.set_state("listening")

    def count(self):
        self.session.blocks += 1
        if self.price is not None:
            self.session.cost += self.price / 36000

    async def connect(self):
        delay = 0.5
        while not self.closing:
            self.feed.changed.clear()
            queue = self.feed.queue
            if queue is None:
                await self.feed.changed.wait()
                continue
            if self.state == "paused":
                self.set_state("starting")
            started = time.monotonic()
            try:
                async with asyncio.timeout(None) as self.deadline:
                    await self.engine.run(self.config, audio.chunks(queue, self.count), self.output)
                failure = EngineError("network")
            except EngineError as exc:
                failure = exc
            except OSError:
                failure = EngineError("network")
            except Exception:
                # In particular never print arbitrary exceptions from a provider.
                failure = EngineError("internal")
            finally:
                self.deadline = None
                self.output.flush()
            if self.closing:
                return
            if failure.fatal or failure.code in _FATAL:
                self.session.error(failure.code, failure.detail or self.name, fatal=True)
                return
            if queue is not self.feed.queue:
                delay = 0.5
                continue
            self.session.error(failure.code, failure.detail or self.name)
            self.set_state("reconnecting")
            if time.monotonic() - started >= 15:
                delay = 0.5
            with suppress(TimeoutError):
                await asyncio.wait_for(self.feed.changed.wait(), delay)
            delay = min(15, 2 * delay)

    def stop(self):
        if not self.closing:
            self.closing = True
            self.capture.cancel()
            self.feed.end()
            self.feed.changed.set()
            self.drain_timer = asyncio.get_running_loop().call_later(_DRAIN, self.stream.cancel)


class Session:
    def __init__(self, config, device, output):
        self.current = config.copy()
        self.desired = config.copy()
        self.device = device
        self.output = output
        self.journal = sessions.Journal()
        self.storage_error = False
        self.state = "starting"
        self.reason = None
        self.changed = asyncio.Event()
        self.engine = self.key = self.lookup = None
        self.tracks = {}
        self.blocks = 0
        self.cost = None
        self.partials = {}
        self.warnings = {}
        self.seg_ids = itertools.count(1)
        self.pair_ids = itertools.count(1)

    def usage(self):
        return {"seconds": self.blocks / 10,
                "cost": None if self.cost is None else round(self.cost, 9)}

    def emit(self, kind, **fields):
        for name in ("text", "from", "lang", "detail"):
            if name in fields:
                value = fields[name].encode("utf-8", "replace").decode()
                fields[name] = value.replace(self.key, "[redacted]") if self.key else value
        item = event(kind, **fields)
        if not self.storage_error:
            try:
                self.journal.record(item)
            except OSError:
                self.storage_error = True
                self.error("internal", "Cannot save the transcript", fatal=True)
        if kind == "partial":
            self.partials[item["seg"]] = item
        elif kind == "segment":
            self.partials.pop(item["seg"], None)
        elif kind in ("session.started", "config"):
            item = dict(item, path=str(self.journal.path))
        self.output(item)

    def announce(self, kind):
        fields = {k: self.current[k] for k in settings.LIVE if k != "insights"}
        self.emit(kind, id=self.journal.id, **fields)

    def error(self, code, detail="", fatal=False):
        code = code if code in _CODES else "internal"
        if self.key:
            detail = detail.replace(self.key, "[redacted]")
        self.emit("error", code=code, detail=sessions.clean(detail)[:240], fatal=fatal)
        if fatal:
            self.stop("error")

    def warning(self, code, detail=""):
        now = time.monotonic()
        if code not in self.warnings or now - self.warnings[code] >= 30:
            self.warnings[code] = now
            self.error(code, detail)

    def refresh_state(self, code=None):
        if self.reason:
            return
        states = {track.state for track in self.tracks.values()}
        state = next((s for s in ("reconnecting", "listening", "starting", "paused")
                      if s in states), "starting")
        if self.state != state or code:
            self.state = state
            self.emit("state", state=state, **({"code": code} if code else {}))

    def command(self, command):
        if not isinstance(command, dict):
            return {"ok": False, "code": "invalid-command"}
        kind = command.get("cmd")
        if kind == "status":
            return {"ok": True, "id": self.journal.id, "state": self.state,
                    "path": str(self.journal.path) if self.journal.saved else None,
                    "usage": self.usage(), "settings": self.current,
                    "partials": list(self.partials.values())}
        if kind == "stop":
            self.stop()
        elif self.reason:
            return {"ok": False, "code": "not-running"}
        elif kind == "configure":
            changes = {k: v for k, v in command.items() if k != "cmd"}
            if not all(k in settings.LIVE and settings.valid(k, v) for k, v in changes.items()):
                return {"ok": False, "code": "invalid-settings"}
            self.desired.update(changes)
            self.current["insights"] = self.desired["insights"]
            self.changed.set()
        elif kind == "insight":
            if not self.current["insights"]:
                return {"ok": False, "code": "insights-off"}
            text, author = command.get("text"), command.get("from", "Agent")
            if not (isinstance(text, str) and text.strip() and isinstance(author, str)):
                return {"ok": False, "code": "invalid-command"}
            self.emit("insight", id=uuid.uuid4().hex, text=text, **{"from": author})
        else:
            return {"ok": False, "code": "invalid-command"}
        return {"ok": True}

    def stop(self, reason="stopped"):
        if self.reason:
            if reason == "stopped":
                for track in self.tracks.values():
                    track.stream.cancel()
            return
        self.reason = reason
        self.state = "stopping"
        if self.lookup:
            self.lookup.cancel()
        for track in self.tracks.values():
            track.stop()
        self.changed.set()
        self.emit("state", state=self.state)

    async def drain(self, names):
        tasks = []
        for name in names:
            track = self.tracks[name]
            track.stop()
            tasks.extend((track.capture, track.stream))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
            for name in names:
                track = self.tracks.pop(name)
                track.drain_timer.cancel()
                track.output.flush()

    async def close_engine(self):
        close = getattr(self.engine, "aclose", None)
        if close:
            try:
                async with asyncio.timeout(3):
                    await close()
            except Exception:
                self.error("internal", "Engine shutdown failed")
        self.engine = self.key = None

    async def prepare(self, config):
        """Check a configuration before it can interrupt captions that work."""
        engine, key = self.engine, self.key
        if engine is None or self.current["engine"] != config["engine"]:
            key = None
            engine = engines.load().get(config["engine"])
            code = engine.available() if engine else "not-set-up"
            if code:
                raise EngineError(code)
            if provider := engine.info.provider:
                self.lookup = asyncio.create_task(keys.lookup(provider))
                try:
                    status, key = await self.lookup
                finally:
                    self.lookup = None
                if key is None:
                    raise EngineError("no-key", "Keyring unavailable or locked"
                                      if status == "unavailable" else "")
        info = engine.info
        if (config["mode"] not in info.modes or config["source"] not in info.sources or
                (config["mode"] == "translate" and config["target"] not in info.targets)):
            raise EngineError("unsupported-language")
        return engine, key

    async def apply(self, config):
        try:
            engine, key = await self.prepare(config)
        except asyncio.CancelledError:
            if self.reason:
                return
            raise
        except EngineError as exc:
            self.error(exc.code, exc.detail, fatal=not self.tracks)
            if self.tracks:
                # Keep captioning as before, and tell the window what is in use.
                for name, value in config.items():
                    if self.desired[name] == value:
                        self.desired[name] = self.current[name]
                self.announce("config")
            return
        if self.reason:
            return
        changed = self.current != config
        restart = any(self.current[k] != config[k] for k in ("engine", "mode", "source", "target"))
        wanted = ("them", "me") if config["mic"] else ("them",)
        await self.drain([k for k in self.tracks if restart or k not in wanted])
        if self.reason:
            return
        if self.current["engine"] != config["engine"]:
            await self.close_engine()
        config["insights"] = self.desired["insights"]
        self.current = config
        if changed:
            self.announce("config")
        if self.reason:
            return
        self.engine, self.key = engine, key
        if engine.info.cost_per_hour[config["mode"]] is not None and self.cost is None:
            self.cost = 0
        for name in wanted:
            if name not in self.tracks:
                self.tracks[name] = Track(self, name, self.device if name == "them" else None)
        self.refresh_state()

    async def tick(self):
        next_usage = time.monotonic() + 5
        while True:
            await asyncio.sleep(0.2)
            for track in self.tracks.values():
                track.output.flush(due_only=True)
            if self.output.broken():
                self.stop("shell-closed")
            if time.monotonic() >= next_usage:
                self.emit("usage", **self.usage())
                next_usage = time.monotonic() + 5

    async def run(self):
        timer = asyncio.create_task(self.tick())
        try:
            while not self.reason:
                self.changed.clear()
                await self.apply(self.desired.copy())
                await self.changed.wait()
        except Exception:
            self.error("internal", fatal=True)
        finally:
            await self.drain(list(self.tracks))
            await self.close_engine()
            timer.cancel()
            await asyncio.gather(timer, return_exceptions=True)
            self.emit("session.ended", reason=self.reason,
                      saved=self.journal.saved and not self.storage_error, **self.usage())
        return int(self.reason == "error")


class Output:
    """Keep stop and EOF responsive even when the shell's pipe is full."""

    def __init__(self, terminal):
        self.terminal = terminal
        self.pending = bytearray()
        self.closed = False
        self.poll = select.poll()
        self.poll.register(1, select.POLLERR | select.POLLHUP)
        if stat.S_ISFIFO(os.fstat(1).st_mode):
            os.set_blocking(1, False)

    def broken(self):
        return self.closed or bool(self.poll.poll(0))

    def __call__(self, item):
        if self.closed:
            return
        kind = item["type"]
        if not self.terminal:
            line = json.dumps(item, ensure_ascii=os.isatty(1))
        elif kind in ("segment", "insight"):
            line = sessions.readable(item)
        elif kind == "error":
            line = sessions.clean(item["code"] + " " + item["detail"])
        elif kind == "state":
            line = sessions.clean(item["state"])
        else:
            return
        self.pending.extend((line + "\n").encode("utf-8", "replace"))
        self.flush()

    def flush(self):
        loop = asyncio.get_running_loop()
        try:
            while self.pending:
                written = os.write(1, self.pending)
                del self.pending[:written]
        except BlockingIOError:
            if len(self.pending) < 1024 * 1024:
                loop.add_writer(1, self.flush)
                return
            self.closed = True
        except OSError:
            self.closed = True
        loop.remove_writer(1)


def _parse(line):
    try:
        return json.loads(line)
    except (ValueError, RecursionError):
        return None


async def _serve(session):
    loop = asyncio.get_running_loop()
    buffer = bytearray()

    def stdin():
        try:
            chunk = os.read(0, 65536)
        except OSError:
            chunk = b""
        if not chunk:
            loop.remove_reader(0)
            session.stop("shell-closed")
            return
        buffer.extend(chunk)
        while (end := buffer.find(b"\n")) >= 0:
            result = session.command(_parse(buffer[:end]))
            del buffer[:end + 1]
            if not result["ok"]:
                session.error("engine-refused", result["code"])
        if len(buffer) > 65536:
            buffer.clear()

    async def client(reader, writer):
        try:
            async with asyncio.timeout(2):
                line = await reader.readline()
                response = session.command(_parse(line))
                writer.write(json.dumps(response).encode() + b"\n")
                await writer.drain()
        except (OSError, ValueError):
            pass
        finally:
            writer.close()

    path = paths.control_socket()
    if os.path.lexists(path) and not stat.S_ISSOCK(path.lstat().st_mode):
        raise OSError("unexpected file at socket path")
    server = await asyncio.start_unix_server(client, path=path)
    inode = path.lstat().st_ino
    try:
        path.chmod(0o600)
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            loop.add_signal_handler(sig, session.stop)
        session.announce("session.started")
        session.emit("state", state="starting")
        try:
            loop.add_reader(0, stdin)
        except PermissionError:  # regular file or /dev/null
            stdin()
            if not session.reason:
                session.stop("shell-closed")
        return await session.run()
    finally:
        loop.remove_reader(0)
        server.close()
        with suppress(FileNotFoundError):
            if path.lstat().st_ino == inode:
                path.unlink()


async def run(config, device=None, terminal=False):
    output = Output(terminal)
    try:
        paths.private_dir(paths.runtime_dir())
        lock = os.open(paths.lock_file(), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(lock, "r+") as file:
            try:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                output(event("error", code="already-running", detail="", fatal=True))
                return 1
            os.fchmod(lock, 0o600)
            session = Session(config, device, output)
            try:
                return await _serve(session)
            finally:
                session.journal.close()
    except (OSError, RuntimeError):
        output(event("error", code="internal", detail="Cannot open session files", fatal=True))
        return 1
