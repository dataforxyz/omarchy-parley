"""Loopback APIs for tests. Run with python3 tests/cloud/fake.py and read the port.

Point PARLEY_OPENAI_BASE or PARLEY_GOOGLE_BASE at http://127.0.0.1:<port>.
Import FakeCloud and use "async with FakeCloud() as server" for server.base,
or pass a coroutine taking a Peer to script a custom response. For a single
track across handovers, --session-limit N shortens each session to N seconds
and continues replay at the next chunk. --drop-on-close simulates a lost tail.
--fail-uploads N refuses the first N transcription uploads with HTTP 503.
"""
import argparse
import asyncio
import base64
import hashlib
import json
import math
import re
import struct
import time
from pathlib import Path

SOURCE = (Path(__file__).resolve().parents[1] / "fixtures/es-phone-call.txt").read_text().strip()
TARGET = (
    "Hello, good afternoon, how are you? I'm calling because we've been reviewing the contract "
    "and there are a couple of things I'd like to discuss with you. The first is the delivery "
    "date. We had it down for January fifteenth, but with the holidays I don't think we'll "
    "make it. How about moving it to the twenty-second? The other thing is the deposit. "
    "We agreed on thirty percent, but my partner says he'd prefer forty."
)
SECONDS = 27.9


def words(text, start, end):
    # The fixture lasts 27.9 s. Keep the whitespace attached to its following word.
    tokens = re.findall(r"\s*\S+", text)
    return "".join(tokens[int(start * len(tokens) / SECONDS):int(end * len(tokens) / SECONDS)])


class Peer:
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer

    async def request(self):
        raw = await self.reader.readuntil(b"\r\n\r\n")
        first, *fields = raw.decode().strip().split("\r\n")
        self.method, self.path, _ = first.split()
        self.headers = {k.lower(): v.strip() for k, v in (line.split(":", 1) for line in fields)}
        self.body = await self.reader.readexactly(int(self.headers.get("content-length", 0)))

    def reply(self, status, data):
        body = json.dumps(data).encode()
        self.writer.write(f"HTTP/1.1 {status} Test\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body)

    def upgrade(self, valid=True):
        key = self.headers["sec-websocket-key"]
        guid = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
        accept = base64.b64encode(hashlib.sha1((key + guid).encode()).digest()).decode()
        if not valid:
            accept = "wrong"
        self.writer.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: WebSocket\r\n"
                           "Connection: keep-alive, Upgrade\r\n"
                           f"Sec-WebSocket-Accept: {accept}\r\n\r\n").encode())

    def frame(self, opcode, payload=b"", final=True):
        first, n = opcode | (128 if final else 0), len(payload)
        if n < 126:
            header = bytes([first, n])
        elif n < 65536:
            header = struct.pack(">BBH", first, 126, n)
        else:
            header = struct.pack(">BBQ", first, 127, n)
        self.writer.write(header + payload)

    async def read_frame(self):
        opcode, size = await self.reader.readexactly(2)
        assert size & 128 and opcode & 128
        size &= 127
        if size >= 126:
            size = int.from_bytes(await self.reader.readexactly(2 if size == 126 else 8))
        mask = await self.reader.readexactly(4)
        data = await self.reader.readexactly(size)
        return opcode & 15, bytes(b ^ mask[i % 4] for i, b in enumerate(data))

    def send(self, data, *, binary=False):
        self.frame(2 if binary else 1, json.dumps(data).encode())

    async def receive(self):
        while True:
            opcode, data = await self.read_frame()
            if opcode == 9:
                self.frame(10, data)
            elif opcode == 8:
                self.frame(8, data)
                return None
            else:
                assert opcode == 1
                return json.loads(data)


class FakeCloud:
    def __init__(self, handler=None, *, session_limit=None, drop_on_close=False, fail_uploads=0):
        self.session_limit = session_limit
        self.drop_on_close = drop_on_close
        self.fail_uploads = fail_uploads
        self.handler = handler or self.replay
        self.tasks = set()
        self.errors = []
        self.elapsed = 0
        self.translations = {}

    async def __aenter__(self):
        self.server = await asyncio.start_server(self._accept, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.ws = f"ws://127.0.0.1:{self.port}"
        return self

    async def __aexit__(self, kind, value, tb):
        self.server.close()
        if self.tasks:
            _, pending = await asyncio.wait(self.tasks, timeout=30)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
        await self.server.wait_closed()
        if self.errors and not kind:
            raise self.errors[0]

    async def _accept(self, reader, writer):
        task = asyncio.current_task()
        self.tasks.add(task)
        try:
            peer = Peer(reader, writer)
            await peer.request()
            await self.handler(peer)
        except (ConnectionError, asyncio.IncompleteReadError) as exc:
            if self.handler != self.replay:
                self.errors.append(exc)
        except Exception as exc:
            self.errors.append(exc)
        finally:
            writer.close()
            self.tasks.remove(task)

    async def replay(self, peer):
        if peer.method == "POST":
            return await self._phrase(peer)
        peer.upgrade()
        if not peer.path.startswith("/ws/"):
            return await self._openai(peer)
        notice = None
        if self.session_limit:
            remaining = min(15, self.session_limit / 2)
            notice = asyncio.get_running_loop().call_later(
                self.session_limit - remaining, peer.send, {"goAway": {"timeLeft": f"{remaining}s"}})
        try:
            await self._google(peer)
        finally:
            if notice:
                notice.cancel()

    async def _google(self, peer):
        setup = (await peer.receive())["setup"]
        translate = "outputAudioTranscription" in setup
        peer.send({"setupComplete": {}}, binary=True)
        elapsed = sent = self.elapsed if self.session_limit else 0
        transcript = ""
        while event := await peer.receive():
            data = event["realtimeInput"]
            if data.get("audioStreamEnd"):
                if self.drop_on_close:
                    return
                end = round(elapsed, 4) if self.session_limit or elapsed < 27 else SECONDS
                await asyncio.sleep(0.12)
            else:
                elapsed += len(base64.b64decode(data["audio"]["data"])) / 32000
                if self.session_limit:
                    self.elapsed = elapsed
                end = max(sent, elapsed - 0.5)
            source = words(SOURCE, sent, end)
            target = words(TARGET, sent, end)
            sent = end
            content = {}
            if translate and source:
                content["inputTranscription"] = {"text": source, "languageCode": "es"}
            elif not translate:
                transcript += source
                if transcript and (data.get("audioStreamEnd") or len(transcript.split()) >= 6):
                    content["inputTranscription"] = {"text": transcript, "languageCode": "es-419"}
                    transcript = ""
                elif source:
                    content["interimInputTranscription"] = {"text": transcript}
            if translate and target:
                content["outputTranscription"] = {"text": target, "languageCode": "en"}
            if content:
                peer.send({"serverContent": content}, binary=True)
            if data.get("audioStreamEnd"):
                peer.send({"serverContent": {"turnComplete": True}})
                assert await peer.receive() is None
                return

    async def _phrase(self, peer):
        if peer.path == "/v1/audio/transcriptions":
            if self.fail_uploads:
                self.fail_uploads -= 1
                return peer.reply(503, {"error": {"code": "server_is_overloaded"}})
            wav = peer.body.index(b"RIFF")
            duration = int.from_bytes(peer.body[wav + 40:wav + 44], "little") / 32000
            start = self.elapsed
            self.elapsed += duration
            end = self.elapsed if self.elapsed < 25 else SECONDS  # phrases leave out about 2 s of silence
            source = words(SOURCE, start, end).strip()
            self.translations[source] = words(TARGET, start, end).strip()
            await asyncio.sleep(0.2)
            peer.reply(200, {"text": source, "languages": [{"code": "es"}]})
        elif peer.path == "/v1/chat/completions":
            line = json.loads(peer.body)["messages"][-1]["content"]
            await asyncio.sleep(0.1)
            peer.reply(200, {"choices": [{"message": {"content": self.translations[line]}}]})
        else:
            peer.reply(404, {})

    async def _openai(self, peer):
        translate = peer.path.startswith("/v1/realtime/translations")
        expiry = math.ceil(time.time() + (self.session_limit or 3600))
        peer.send({"type": "session.created", "session": {"expires_at": expiry}})
        assert (await peer.receive())["type"] == "session.update"
        peer.send({"type": "session.updated"})
        elapsed = sent = self.elapsed if self.session_limit else 0
        quiet = 0
        turn, transcript = 1, ""
        prefix = "conversation.item.input_audio_transcription."
        while event := await peer.receive():
            kind = event["type"]
            if kind.endswith(".append"):
                pcm = base64.b64decode(event["audio"])
                # Count internal pauses, but don't advance the fixture through
                # the translation client's trailing two seconds of padding.
                if translate and not any(pcm):
                    quiet += len(pcm)
                    continue
                elapsed += (quiet + len(pcm)) / 48000
                quiet = 0
                if self.session_limit:
                    self.elapsed = elapsed
                end = max(sent, elapsed - 0.6)
            else:
                if self.drop_on_close:
                    return
                end = round(elapsed, 4) if self.session_limit or elapsed < 27 else SECONDS
                await asyncio.sleep(0.12)
            source = words(SOURCE, sent, end)
            target = words(TARGET, sent, end)
            sent = end
            if translate:
                if source:
                    peer.send({"type": "session.input_transcript.delta", "delta": source})
                if target:
                    peer.send({"type": "session.output_transcript.delta", "delta": target})
                if kind == "session.close":
                    peer.send({"type": "session.closed"})
            else:
                if source:
                    transcript += source
                    peer.send({"type": prefix + "delta", "delta": source, "item_id": str(turn)})
                if kind == "input_audio_buffer.commit":
                    peer.send({"type": "input_audio_buffer.committed", "item_id": str(turn)})
                    peer.send({"type": prefix + "completed", "transcript": transcript, "item_id": str(turn)})
                    turn += 1
                    transcript = ""


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-limit", type=float)
    parser.add_argument("--drop-on-close", action="store_true")
    parser.add_argument("--fail-uploads", type=int, default=0)
    async with FakeCloud(**vars(parser.parse_args())) as server:
        print(server.port, flush=True)
        await server.server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
