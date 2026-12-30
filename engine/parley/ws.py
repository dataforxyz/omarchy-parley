"""Small RFC 6455 client for streaming JSON, with no extensions or redirects."""
import asyncio
import base64
import hashlib
import json
import secrets
import struct
from contextlib import suppress
from urllib.parse import urlsplit

from . import http
from .engines.base import EngineError

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_MESSAGE = 8 * 1024 * 1024


class HandshakeError(ConnectionError):
    def __init__(self, status, body):
        super().__init__(f"WebSocket upgrade failed ({status})")
        self.status, self.body = status, body


class Closed(ConnectionError):
    def __init__(self, code, reason):
        super().__init__(f"WebSocket closed ({code})")
        self.code, self.reason = code, reason


async def connect(url, headers, *, timeout=6, ping_interval=15, ping_timeout=8):
    url = urlsplit(url)
    if url.scheme not in ("ws", "wss") or not url.hostname or url.username or url.fragment:
        raise ValueError("Invalid WebSocket endpoint")
    key = base64.b64encode(secrets.token_bytes(16)).decode()
    expected = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
    fields = {**headers, "Connection": "Upgrade", "Upgrade": "websocket",
              "Sec-WebSocket-Key": key, "Sec-WebSocket-Version": "13"}
    async with asyncio.timeout(timeout):
        reader, writer = await http.dial(url)
        try:
            writer.write(http.request("GET", url, fields))
            await writer.drain()
            status, fields = await http.response(reader)
            if status != 101:
                body = b""
                with suppress(ValueError, EOFError, asyncio.LimitOverrunError):
                    body = await http.read_body(reader, fields, 65536)
                raise HandshakeError(status, body)
            connection = fields.get("connection", "").lower().split(",")
            if ("upgrade" not in {token.strip() for token in connection}
                    or fields.get("upgrade", "").lower() != "websocket"
                    or fields.get("sec-websocket-accept") != expected
                    or "sec-websocket-extensions" in fields or "sec-websocket-protocol" in fields):
                raise HandshakeError(101, b"")
            return WebSocket(reader, writer, ping_interval, ping_timeout)
        except BaseException:
            writer.transport.abort()
            raise


class WebSocket:
    """One reader. A frame is always written in one call, including control replies."""

    def __init__(self, reader, writer, interval, timeout):
        self.reader, self.writer = reader, writer
        self._closing = self._reading = False
        self._closed = asyncio.Event()
        self._pong = asyncio.Event()
        self._nonce = None
        self._heartbeat = asyncio.create_task(self._ping(interval, timeout))

    def abort(self):
        self._heartbeat.cancel()
        self.writer.transport.abort()
        self._closed.set()

    async def _ping(self, interval, timeout):
        try:
            while True:
                await asyncio.sleep(interval)
                self._nonce = secrets.token_bytes(8)
                self._pong.clear()
                async with asyncio.timeout(timeout):
                    await self._frame(9, self._nonce)
                    await self._pong.wait()
        except OSError:
            self.abort()

    async def _frame(self, opcode, payload):
        length = len(payload)
        if length < 126:
            header = bytes((128 + opcode, 128 + length))
        elif length < 65536:
            header = struct.pack("!BBH", 128 + opcode, 254, length)
        else:
            header = struct.pack("!BBQ", 128 + opcode, 255, length)
        mask = secrets.token_bytes(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.writer.write(header + mask + masked)
        await self.writer.drain()

    async def send(self, text):
        if self._closing or self._closed.is_set():
            raise ConnectionError("Socket closed")
        payload = text.encode("utf-8")
        if len(payload) > MAX_MESSAGE:
            raise ValueError("Message too large")
        try:
            await self._frame(1, payload)
        except BaseException:
            self.abort()
            raise

    async def send_json(self, data):
        await self.send(json.dumps(data))

    async def _send_close(self, payload):
        self._heartbeat.cancel()
        if not self._closing:
            self._closing = True
            await self._frame(8, payload)

    async def close(self):
        if self._closed.is_set():
            return
        try:
            async with asyncio.timeout(0.6):
                await self._send_close(struct.pack("!H", 1000))
                if self._reading:
                    await self._closed.wait()
                else:
                    async for _ in self:
                        pass
        except (OSError, EOFError):
            pass
        finally:
            self.abort()

    async def _fail(self, code):
        with suppress(OSError):
            await self._send_close(struct.pack("!H", code))
        raise ConnectionError(f"Invalid WebSocket frame ({code})")

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._closed.is_set():
            raise StopAsyncIteration
        self._reading = True
        try:
            return await self._message()
        except BaseException:
            self.abort()
            raise
        finally:
            self._reading = False

    async def _message(self):
        data = bytearray()
        fragmented = False
        while True:
            a, b = await self.reader.readexactly(2)
            final, opcode, size = bool(a & 128), a & 15, b & 127
            if a & 112 or b & 128 or opcode not in (0, 1, 2, 8, 9, 10):
                await self._fail(1002)
            control = opcode >= 8
            if control and (not final or size > 125):
                await self._fail(1002)
            if not control and (opcode == 0) != fragmented:
                await self._fail(1002)
            if size in (126, 127):
                n = 2 if size == 126 else 8
                size = int.from_bytes(await self.reader.readexactly(n))
                if not (126 if n == 2 else 65536) <= size < 2**63:
                    await self._fail(1002)
            if not control and size > MAX_MESSAGE - len(data):
                await self._fail(1009)
            payload = await self.reader.readexactly(size)
            if opcode == 8:
                code = int.from_bytes(payload[:2]) if payload else 1000
                if len(payload) == 1 or not (1000 <= code <= 1014 and code not in (1004, 1005, 1006)
                                             or 3000 <= code <= 4999):
                    await self._fail(1002)
                try:
                    reason = payload[2:].decode()
                except UnicodeDecodeError:
                    await self._fail(1007)
                await self._send_close(payload)
                if code != 1000:
                    raise Closed(code, reason)
                raise StopAsyncIteration
            if opcode == 9:
                await self._frame(10, payload)
            elif opcode == 10:
                if payload == self._nonce:
                    self._pong.set()
            else:
                # Gemini also sends JSON as binary messages. Both must decode as UTF-8.
                data.extend(payload)
                if final:
                    try:
                        return data.decode()
                    except UnicodeDecodeError:
                        await self._fail(1007)
                fragmented = True


class SessionLimit:
    """One handover per connection, leaving time for the old run to drain."""

    def __init__(self, out, seconds):
        self.out = out
        self.loop = asyncio.get_running_loop()
        self.timer = self.cutoff = None
        self.expired = self.loop.create_future()
        self.ending = False
        self.notified = False
        self.shorten(seconds)

    def shorten(self, seconds, *, notice=False):
        if self.expired.done():
            return
        end = self.loop.time() + seconds
        if not self.cutoff or end < self.cutoff.when():
            if self.cutoff:
                self.cutoff.cancel()
                self.timer.cancel()
            self.cutoff = self.loop.call_at(end, self.expired.set_result, None)
            self.timer = self.loop.call_at(end - min(15, seconds / 2), self.request)
        if notice:
            self.notified = True
            self.request()

    def request(self):
        if not self.ending:
            self.ending = True
            self.out.handover()

    def close(self):
        self.timer.cancel()
        self.cutoff.cancel()
        self.expired.cancel()


async def events(socket):
    async for raw in socket:
        event = json.loads(raw)
        if not isinstance(event, dict):
            raise ValueError
        if "error" in event:
            raise http.api_error(400, event["error"])
        yield event


async def stream(url, headers, setup, accepted, send=None, receive=None, *,
                 out=None, seconds=None, drain=6.5, require_end=True):
    """With no sender, verify setup and disconnect before audio can start."""
    limit = SessionLimit(out, seconds) if send else None

    async def listen():
        async for event in events(socket):
            if receive(event, limit):
                return
        # A clean WebSocket close during goAway can still truncate the drain.
        if require_end or limit.notified or not sender.done():
            raise EngineError("network", "Stream ended early")
        sender.result()

    tasks = []
    socket = None
    try:
        socket = await connect(url, headers)
        async with asyncio.timeout(6):
            await socket.send_json(setup)
            async for event in events(socket):
                if receive:
                    receive(event, limit)
                if accepted(event):
                    break
            else:
                raise EngineError("network", "Stream ended before setup")
        if not send:
            return "accepted"
        out.ready()
        reader = asyncio.create_task(listen())
        sender = asyncio.create_task(send(socket))
        tasks = [reader, sender]
        done, _ = await asyncio.wait([*tasks, limit.expired], return_when=asyncio.FIRST_COMPLETED)
        limit.ending = True
        if reader in done:
            reader.result()
            return
        if sender not in done:
            raise EngineError("network", "Session expired before flush")
        if sender.result():  # No audio or all commits already completed.
            return
        done, _ = await asyncio.wait([reader, limit.expired], timeout=drain,
                                     return_when=asyncio.FIRST_COMPLETED)
        if reader in done:
            reader.result()
        elif require_end or limit.expired in done:
            raise EngineError("network", "Final captions timed out")
    except HandshakeError as exc:
        raise http.api_error(exc.status, exc.body) from None
    except Closed as exc:
        status = {1007: 400, 1008: 403, 1013: 429}.get(exc.code, 503)
        raise http.api_error(status, exc.reason) from None
    except (OSError, EOFError, asyncio.LimitOverrunError):
        raise EngineError("network") from None
    except (ValueError, RecursionError, KeyError, TypeError, AttributeError):
        raise EngineError("engine-refused", "Invalid stream response") from None
    finally:
        if limit:
            limit.close()
        if tasks:
            sender.cancel()
        try:
            if socket:
                if asyncio.current_task().cancelling():
                    socket.abort()
                else:
                    await socket.close()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
