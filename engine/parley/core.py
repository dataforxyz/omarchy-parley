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

from . import audio, clock, engines, keys, paths, sessions, settings
from .engines.base import EngineConfig, EngineError
from .segments import Segments

_DRAIN = 8
_FATAL = {"bad-key", "no-credit", "unsupported-language", "no-key", "not-set-up"}
_CODES = _FATAL | {"internal", "rate-limited", "network", "no-audio-device",
                   "audio-not-saved", "transcript-not-saved",
                   "engine-refused", "overloaded", "missed", "already-running"}


def event(kind, **fields):
    return {"v": 1, "type": kind, "t": clock.now(), **fields}


class Connection:
    """One provider run. A retiring connection can still deliver captions."""

    def __init__(self, track):
        self.track = track
        session = track.session
        cfg = session.current
        self.engine = session.engine
        source = cfg["source"] if cfg["mode"] in self.engine.info.source_modes else "auto"
        self.config = EngineConfig(cfg["mode"], source, cfg["target"], track.name, session.key)
        self.queue = track.feed.queue
        self.started = time.monotonic()
        self.read = False
        self.timer = None
        self.output = Segments(self.config, session.emit, self.ready, session.seg_ids,
                               session.pair_ids, session.warning, self.handover, self.sent)
        session.runs.add(self)
        self.task = asyncio.create_task(self.run())
        self.task.add_done_callback(self.finished)

    def ready(self):
        if self.track.active is self:
            self.track.set_state("listening")

    def sent(self, seconds):
        session = self.track.session
        session.seconds += seconds
        price = self.engine.info.cost_per_hour[self.config.mode]
        if price is not None:
            session.cost += seconds * price / 3600

    def count(self, block):
        self.output.heard(block.t, block.t + .1)
        self.read = True
        if not self.engine.info.reports_sent:
            self.sent(.1)

    def handover(self):
        if self.track.active is self:
            self.track.replace(handover=True)

    def drain(self):
        self.timer = asyncio.get_running_loop().call_later(_DRAIN, self.force)

    def force(self):
        if self.task.cancel():
            self.track.session.warning("missed", self.track.name)

    async def run(self):
        try:
            chunks = audio.chunks(self.queue, self.count, self.track.session.warning,
                                  self.engine.info.rate)
            await self.engine.run(self.config, chunks, self.output)
        except EngineError as exc:
            return exc
        except OSError:
            return EngineError("network")
        except Exception:
            # Never expose arbitrary exception messages from a provider.
            return EngineError("internal")

    def finished(self, task):
        session = self.track.session
        failure = EngineError("internal") if task.cancelled() else task.result()
        self.output.flush()
        session.runs.remove(self)
        if self.timer:
            self.timer.cancel()
            if failure or self.queue.qsize() > 1:
                session.warning("missed", self.track.name)
        else:
            if self.read:
                session.warning("missed", self.track.name)
            self.track.dropped(failure or EngineError("network"), self.started)
        if self.engine is not session.engine:
            session.retire(self.engine)


class Track:
    """A recorder's lifetime is independent of provider changes and drains."""

    def __init__(self, session, name, device):
        self.session = session
        self.name = name
        self.state = "starting"
        self.code = None
        self.stopped = False
        self.active = self.retry = None
        self.delay = .5
        self.device = device
        self.feed = audio.Feed(self.set_state, noisy=name == "me", warning=session.warning)
        self.received = False
        self.recorder = self.capture = None
        self.captures = set()
        self.open()

    def open(self):
        """Start a recorder. Whatever an earlier one still holds is never heard."""
        old, recorder = self.capture, object()
        self.recorder = recorder

        def receive(block):
            if self.recorder is recorder:
                self.receive(block)

        def interrupted():
            if self.recorder is recorder:
                self.interrupted()

        async def capture():
            if old:
                await asyncio.wait([old])
            await audio.capture(self.name, audio.RATE, self.device, receive, interrupted)

        if old:
            old.cancel()
        self.capture = asyncio.create_task(capture())
        self.captures.add(self.capture)
        self.capture.add_done_callback(self.finished)

    def finished(self, task):
        self.captures.discard(task)
        if task is self.capture and not self.stopped:
            self.session.error("internal", self.name, fatal=True)

    def set_state(self, state, code=None):
        if self.stopped or (state, code) == (self.state, self.code):
            return
        if code:
            self.session.error(code, self.name)
        self.state, self.code = state, code
        self.session.refresh_state(code)

    def interrupted(self):
        if self.received and not self.stopped:
            self.session.warning("missed", self.name)
            self.session.record(self.name, None)
            self.received = False

    def receive(self, block):
        if self.stopped:
            return
        if block is None:
            self.interrupted()
        else:
            self.received = True
            self.session.record(self.name, block)
        previous = self.feed.queue
        self.feed.receive(block)
        if self.feed.queue is None:
            self.disconnect(previous)
        elif self.active is None and self.retry is None:
            self.replace()

    def reroute(self):
        """Continue with another provider. Neither may hear sound meant for the other.

        The recorder holds sound from both sides of this moment, so close it and
        open another. That costs a fraction of a second, but nothing can cross.
        """
        midword = self.feed.unvoiced < 3
        unread = not self.active and self.feed.discard()
        if midword or unread:
            self.session.warning("missed", self.name)
        self.feed.lead.clear()
        self.session.record(self.name, None)
        self.received = False
        self.open()
        self.replace()

    def replace(self, handover=False):
        if self.retry:
            self.retry.cancel()
            self.retry = None
        if self.feed.queue is None:
            return
        old = self.active
        if old:
            self.feed.queue = asyncio.Queue()
            if handover:
                # A provider limit applies now, even with a backlog of unread chunks.
                while not old.queue.empty():
                    self.feed.queue.put_nowait(old.queue.get_nowait())
        if self.state == "paused":
            self.set_state("starting")
        self.active = Connection(self)
        if old:
            old.queue.put_nowait(None)
            old.drain()

    def dropped(self, failure, started):
        self.active = None
        fatal = failure.fatal or failure.code in _FATAL
        if fatal and self.feed.discard():
            self.session.warning("missed", self.name)
        self.session.error(failure.code, failure.detail or self.name, fatal)
        if fatal or self.stopped:
            return
        self.set_state("reconnecting")
        if time.monotonic() - started >= 15:
            self.delay = .5
        self.retry = asyncio.get_running_loop().call_later(self.delay, self.replace)
        self.delay = min(15, 2 * self.delay)

    def disconnect(self, queue):
        if self.retry:
            self.retry.cancel()
            self.retry = None
            if self.feed.discard(queue):
                self.session.warning("missed", self.name)
        if self.active:
            self.active.drain()
            self.active = None
        self.delay = .5

    def stop(self):
        self.stopped = True
        self.capture.cancel()
        self.session.record(self.name, None)
        previous = self.feed.queue
        self.feed.end()
        self.disconnect(previous)


class Session:
    def __init__(self, config, device, output):
        self.current = config.copy()
        self.desired = config.copy()
        self.device = device
        self.output = output
        self.journal = sessions.Journal()
        self.storage_error = False
        self.audio_error = False
        self.recording = False
        self.recordings = {} if config["saveAudio"] else None
        self.state = "starting"
        self.reason = None
        self.changed = asyncio.Event()
        self.engine = self.key = self.lookup = None
        self.tracks = {}
        self.runs = set()
        self.secrets = set()
        self.closing = {}
        self.muting = None
        self.asked = self.answered = None  # request numbers, so replies can name theirs
        self.started = time.monotonic()
        self.duration = None
        self.complete = True
        self.seconds = 0
        self.cost = None
        self.partials = {}
        self.warnings = {}
        self.seg_ids = itertools.count(1)
        self.pair_ids = itertools.count(1)

    def usage(self):
        duration = self.duration if self.duration is not None else time.monotonic() - self.started
        return {"seconds": round(self.seconds, 6), "duration": round(duration, 3),
                "cost": None if self.cost is None else round(self.cost, 9)}

    def record(self, track, block):
        if self.recordings is None:
            return
        if block is None:
            if track in self.recordings:
                self.recordings[track].gap = True
                self.recording_state()
            return
        try:
            if track not in self.recordings:
                self.recordings[track] = sessions.Recording(track)
                self.recordings[track].resample = audio.Resampler()
            recording = self.recordings[track]
            recording.write(recording.resample(block))
            self.recording_state()
            if not recording.published and self.journal.saved:
                self.publish_audio()
        except OSError:
            self.end_audio(failed=True)

    def recording_state(self):
        on = any(not rec.gap for rec in (self.recordings or {}).values())
        if self.recording != on:
            self.recording = on
            self.output(event("recording", on=on))

    def publish_audio(self):
        try:
            for track, recording in (self.recordings or {}).items():
                if not recording.published:
                    metadata = recording.publish(self.journal.directory)
                    self.emit("audio", track=track, **metadata)
                    if self.storage_error:
                        break  # a failed journal write closed both recordings
        except OSError:
            self.end_audio(failed=True)

    def end_audio(self, failed=False):
        recordings, self.recordings = self.recordings, None
        self.recording_state()
        for recording in (recordings or {}).values():
            try:
                recording.file.close()
            except OSError:
                failed = True
        if failed:
            self.audio_error = True
            self.current["saveAudio"] = self.desired["saveAudio"] = False
            self.error("audio-not-saved", "Audio saving stopped. Check available disk space.")

    def redact(self, value):
        for secret in self.secrets:
            value = value.replace(secret, "[redacted]")
        return value

    def emit(self, kind, **fields):
        for name in ("text", "from", "lang", "detail"):
            if name in fields:
                value = fields[name].encode("utf-8", "replace").decode()
                fields[name] = self.redact(value)
        item = event(kind, **fields)
        saved = self.journal.saved
        if not self.storage_error:
            try:
                self.journal.record(item)
            except OSError:
                self.storage_error = True
                if kind == "session.ended":
                    item["saved"] = False
                self.end_audio()
                self.error("transcript-not-saved", "Cannot save the transcript")
        if kind == "partial" and item["text"]:
            self.partials[item["seg"]] = item
        elif kind in ("partial", "segment"):
            self.partials.pop(item["seg"], None)
        elif kind in ("session.started", "config"):
            item = dict(item, path=str(self.journal.path))
        self.output(item)
        if not saved and self.journal.saved:
            self.publish_audio()

    def announce(self, kind):
        fields = {k: self.current[k] for k in settings.LIVE if k != "insights"}
        if kind == "config" and self.answered is not None:
            fields["request"] = self.answered
        self.emit(kind, id=self.journal.id, saveAudio=self.recordings is not None, **fields)

    def error(self, code, detail="", fatal=False):
        code = code if code in _CODES else "internal"
        detail = self.redact(detail)
        self.emit("error", code=code, detail=sessions.clean(detail)[:240], fatal=fatal)
        if fatal:
            self.stop("error")

    def warning(self, code, detail=""):
        if code in ("missed", "overloaded"):
            self.complete = False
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
            return {"ok": True, "id": self.journal.id, "state": self.state, "t": clock.now(),
                    "saving": not self.storage_error,
                    "path": str(self.journal.path) if self.journal.saved else None,
                    "usage": self.usage(), "settings": self.current,
                    "partials": list(self.partials.values())}
        if kind == "stop":
            self.stop()
        elif self.reason:
            return {"ok": False, "code": "not-running"}
        elif kind == "mic":
            # Decide here, so quick presses alternate even while one is pending.
            on = command.get("on")
            result = self.command({"cmd": "configure",
                                   "mic": not self.desired["mic"] if on is None else on})
            return dict(result, mic=self.desired["mic"]) if result["ok"] else result
        elif kind == "configure":
            if command.get("mic") is False:
                self.mute()
            changes = {k: v for k, v in command.items() if k not in ("cmd", "request")}
            if not all(k in settings.LIVE and settings.valid(k, v) for k, v in changes.items()):
                return {"ok": False, "code": "invalid-settings"}
            if type(command.get("request")) is int:
                self.asked = command["request"]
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
                for run in self.runs:
                    run.force()
            return
        self.reason = reason
        self.duration = time.monotonic() - self.started
        self.state = "stopping"
        if self.lookup:
            self.lookup.cancel()
        for track in self.tracks.values():
            track.stop()
        self.changed.set()
        self.emit("state", state=self.state)

    def mute(self):
        # Do this in the command handler, independently of a pending key lookup.
        self.desired["mic"] = False
        mic = self.tracks.pop("me", None)
        if mic:
            mic.stop()
            self.muting = asyncio.create_task(self.confirm_mute(mic))
        elif self.current["mic"] and not self.muting:
            self.current["mic"] = False
            self.announce("config")

    async def confirm_mute(self, mic):
        await asyncio.gather(*mic.captures, return_exceptions=True)
        self.current["mic"] = False
        self.muting = None
        self.announce("config")
        self.refresh_state()

    def retire(self, engine):
        if not hasattr(engine, "aclose") or any(r.engine is engine for r in self.runs):
            return
        self.closing[engine.info.id] = asyncio.create_task(self.close_engine(engine))

    async def close_engine(self, engine):
        try:
            async with asyncio.timeout(3):
                await engine.aclose()
        except Exception:
            self.error("internal", "Engine shutdown failed")
        finally:
            self.closing.pop(engine.info.id)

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
        if (config["mode"] not in info.modes or
                (config["mode"] in info.source_modes and config["source"] not in info.sources) or
                (config["mode"] == "translate" and config["target"] not in info.targets)):
            raise EngineError("unsupported-language")
        return engine, key

    async def apply(self, config):
        request = self.asked
        fields = ("engine", "mode", "source", "target")
        try:
            engine, key = await self.prepare(config)
        except asyncio.CancelledError:
            if self.reason:
                return
            raise
        except EngineError as exc:
            if self.muting:
                await self.muting
            if any(config[k] != self.desired[k] for k in fields):
                return  # somebody has already chosen something else
            self.error(exc.code, exc.detail, fatal=not self.tracks)
            if self.tracks:
                for name, value in config.items():
                    if self.desired[name] == value:
                        self.desired[name] = self.current[name]
                self.answered = request
                self.announce("config")
            return
        while pending := self.muting or self.closing.get(engine.info.id):
            await pending
        if self.reason or any(config[k] != self.desired[k] for k in fields):
            return
        config["mic"] = self.desired["mic"]
        config["insights"] = self.desired["insights"]
        changed = self.current != config
        restart = any(self.current[k] != config[k] for k in fields
                      if k != "source" or config["mode"] in engine.info.source_modes)
        old = self.engine
        self.current, self.engine, self.key = config, engine, key
        if key:
            self.secrets.add(key)
        if engine.info.cost_per_hour[config["mode"]] is not None and self.cost is None:
            self.cost = 0
        for name in (("them", "me") if config["mic"] else ("them",)):
            if name not in self.tracks:
                self.tracks[name] = Track(self, name, self.device if name == "them" else None)
            elif restart and old.info.provider != engine.info.provider:
                self.tracks[name].reroute()
            elif restart:
                self.tracks[name].replace()
        if old is not None and old is not engine:
            self.retire(old)
        if changed or request != self.answered:
            self.answered = request
            self.announce("config")
        self.refresh_state()

    async def tick(self):
        next_usage = time.monotonic() + 5
        while True:
            await asyncio.sleep(0.2)
            for run in self.runs:
                run.output.flush(due_only=True)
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
            if self.muting:
                await self.muting
            await asyncio.gather(*(task for track in self.tracks.values() for task in track.captures),
                                 *(run.task for run in self.runs), return_exceptions=True)
            self.end_audio()
            self.retire(self.engine)
            await asyncio.gather(*self.closing.values())
            timer.cancel()
            await asyncio.gather(timer, return_exceptions=True)
            try:
                self.journal.discard_empty()
            except OSError:
                self.error("internal", "Cannot remove the empty session")
            self.emit("session.ended", reason=self.reason, complete=self.complete,
                      saved=self.journal.saved and not (self.storage_error or self.audio_error),
                      **self.usage())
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
