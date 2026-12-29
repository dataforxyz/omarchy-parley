import asyncio
import os
import struct
import unittest
from unittest.mock import patch

from fake import FakeCloud
from parley import http, ws
from parley.engines.base import EngineError


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_handshake_verification(self):
        async def handler(peer):
            self.assertEqual(peer.headers["sec-websocket-version"], "13")
            peer.upgrade(valid=False)

        async with FakeCloud(handler) as server:
            with self.assertRaises(ws.HandshakeError) as result:
                await ws.connect(server.ws, {})
            self.assertEqual(result.exception.status, 101)

    async def test_fragments_ping_close_and_masking(self):
        async def handler(peer):
            peer.upgrade()
            for size in (3, 400, 70000):
                self.assertEqual(await peer.read_frame(), (1, b"x" * size))
            peer.frame(1, b"ol\xc3", final=False)
            peer.frame(9, b"hello")
            peer.frame(0, b"\xa1")
            self.assertEqual(await peer.read_frame(), (10, b"hello"))
            peer.frame(2, b"y" * 100000)
            peer.frame(8, b"\x03\xe8")
            self.assertEqual(await peer.read_frame(), (8, b"\x03\xe8"))

        async with FakeCloud(handler) as server:
            socket = await ws.connect(server.ws, {})
            for size in (3, 400, 70000):
                await socket.send("x" * size)
            self.assertEqual([msg async for msg in socket], ["olá", "y" * 100000])
            await socket.close()

    async def test_bad_frames(self):
        for frame, code in [
            (b"\x81\x01\xff", 1007), (b"\x80\x00", 1002), (b"\xc1\x00", 1002),
            (b"\x89\x7e", 1002), (b"\x09\x00", 1002), (b"\x81\x80", 1002),
            (b"\x88\x01x", 1002), (b"\x88\x02\x03\xee", 1002),
            (b"\x81\x7e\x00\x01", 1002), (b"\x81\x7f" + (2**63).to_bytes(8), 1002),
            (b"\x81\x7f" + (ws.MAX_MESSAGE + 1).to_bytes(8), 1009),
            (b"\x01\x01x\x80\x7f" + ws.MAX_MESSAGE.to_bytes(8), 1009),
        ]:
            async def handler(peer):
                peer.upgrade()
                peer.writer.write(frame)
                self.assertEqual(await peer.read_frame(), (8, struct.pack("!H", code)))

            with self.subTest(frame=frame):
                async with FakeCloud(handler) as server:
                    socket = await ws.connect(server.ws, {})
                    with self.assertRaises(ConnectionError):
                        await asyncio.wait_for(anext(socket), 30)

    async def test_dead_connection(self):
        async def handler(peer):
            peer.upgrade()
            opcode, _ = await peer.read_frame()
            self.assertEqual(opcode, 9)
            peer.frame(10, b"not a matching pong")
            peer.frame(1, b"after pong")
            self.assertEqual(await peer.reader.read(1), b"")  # No second ping.

        async with FakeCloud(handler) as server:
            socket = await ws.connect(server.ws, {}, ping_interval=0.02, ping_timeout=1)
            # Prove the reader handled the wrong pong before the heartbeat expires.
            self.assertEqual(await asyncio.wait_for(anext(socket), 30), "after pong")
            with self.assertRaises(EOFError):
                await asyncio.wait_for(anext(socket), 30)

    async def test_timeouts_and_http_cancellation(self):
        disconnected = asyncio.Event()
        connected = asyncio.Event()

        async def handler(peer):
            connected.set()
            await peer.reader.read()
            disconnected.set()

        async with FakeCloud(handler) as server:
            with self.assertRaises(TimeoutError):
                await ws.connect(server.ws, {}, timeout=0.25)
            await asyncio.wait_for(disconnected.wait(), 30)
            disconnected.clear()
            with self.assertRaises(EngineError) as result:
                await http.post(server.base, {}, {}, timeout=0.25)
            self.assertEqual(result.exception.code, "network")
            await asyncio.wait_for(disconnected.wait(), 30)
            disconnected.clear()
            connected.clear()
            task = asyncio.create_task(http.post(server.base, {}, {}))
            await asyncio.wait_for(connected.wait(), 30)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            await asyncio.wait_for(disconnected.wait(), 30)

    async def test_post_bounds_and_no_redirect_or_retry(self):
        for status in (302, 503, 200):
            calls = []

            async def handler(peer):
                calls.append(peer.path)
                peer.writer.write((f"HTTP/1.1 {status} Test\r\nLocation: /next\r\n"
                                   "Content-Length: 123456789\r\n\r\n").encode())

            async with FakeCloud(handler) as server:
                with self.assertRaises(EngineError):
                    await http.post(server.base, {}, {})
                self.assertEqual(calls, ["/"])

    async def test_chunked_post(self):
        async def handler(peer):
            peer.writer.write(b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n'
                              b'3\r\n{"x\r\n4;test=1\r\n":2}\r\n0\r\n\r\n')

        async with FakeCloud(handler) as server:
            self.assertEqual(await http.post(server.base, {}, {}), {"x": 2})
            with self.assertRaises(EngineError):
                await http.post(server.base, {}, {}, limit=6)

    def test_loopback_only(self):
        for url in ["http://example.org", "http://127.0.0.1@example.org",
                    "http://127.0.0.1:bad", "https://[::]", "http://127.0.0.1/path"]:
            with patch.dict(os.environ, PARLEY_OPENAI_BASE=url):
                with self.assertRaises(EngineError):
                    http.endpoint("openai", "/v1/path")
        with patch.dict(os.environ, PARLEY_OPENAI_BASE="http://[::1]:8080/v1"):
            self.assertEqual(http.endpoint("openai", "/v1/path", websocket=True),
                             "ws://[::1]:8080/v1/path")

    async def test_verified_tls_for_production(self):
        import ssl
        from urllib.parse import urlsplit

        for provider, websocket in [("google", True), ("openai", False), ("openai", True)]:
            with patch.dict(os.environ, {f"PARLEY_{provider.upper()}_BASE": ""}):
                url = urlsplit(http.endpoint(provider, "/path", websocket=websocket))
            with patch("asyncio.open_connection") as open_connection:
                await http.dial(url)
            self.assertEqual(open_connection.call_args.args, (url.hostname, 443))
            kwargs = open_connection.call_args.kwargs
            self.assertEqual(kwargs["server_hostname"], url.hostname)
            self.assertTrue(kwargs["ssl"].check_hostname)
            self.assertEqual(kwargs["ssl"].verify_mode, ssl.CERT_REQUIRED)

    async def test_retry_only_before_write(self):
        calls = 0
        dial = http.dial

        async def dial_once_unavailable(url):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise ConnectionRefusedError
            return await dial(url)

        async def handler(peer):
            peer.reply(200, {"ok": True})

        async with FakeCloud(handler) as server:
            with patch.object(http, "dial", dial_once_unavailable):
                self.assertEqual(await http.post(server.base, {}, {}), {"ok": True})
        self.assertEqual(calls, 2)
