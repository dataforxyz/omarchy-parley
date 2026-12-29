"""OpenAI continuous interpretation and manually committed live transcription."""
import asyncio
import base64
import time
from collections import deque

from .. import http, ws
from .base import EngineError, EngineInfo


# The speech guides document ISO 639-1 hints plus selected ISO 639-3 and zh
# variants, without an exhaustive list. Offer common hints and those examples.
LANGUAGES = tuple((
    "af ar hy az be bs bg ca zh zh-CN zh-TW zh-HK cmn yue hr cs da nl en et fi fr gl de el "
    "he hi hu is id it ja kn kk ko lv lt mk ms mr mi ne no fa pl pt ro ru sr sk sl es sw sv "
    "tl ta th tr uk ur vi cy"
).split())
# OpenAI Cookbook, realtime_translation_guide/browser-translation-demo/src/public/languages.ts
TARGETS = ("en", "es", "pt", "fr", "ja", "ru", "zh", "de", "ko", "hi", "id", "vi", "it")
TRANSCRIPT = "conversation.item.input_audio_transcription."


class Turns:
    """Stream the oldest turn and release later ones in commit order."""

    def __init__(self, out):
        self.out = out
        self.pending = 0
        self.order = deque()
        self.text = {}
        self.finals = {}
        self.shown = None

    def event(self, event):
        kind = event["type"]
        if kind == "input_audio_buffer.committed":
            self.order.append(event["item_id"])
        elif kind == TRANSCRIPT + "failed":
            raise http.api_error(400, event["error"])
        elif kind == TRANSCRIPT + "delta":
            item = event["item_id"]
            self.text[item] = self.text.get(item, "") + event["delta"]
        elif kind == TRANSCRIPT + "completed":
            self.finals[event["item_id"]] = event["transcript"]
        else:
            return

        # Completions can precede their acknowledgement or an earlier final.
        while self.order and self.order[0] in self.finals:
            item = self.order.popleft()
            self.out.turn("source", item, self.finals.pop(item), final=True)
            self.text.pop(item, None)
            self.pending -= 1
            self.shown = None

        # Before the first commit we may already have live speech. While an
        # acknowledgement is missing, don't let a later item jump the queue.
        if self.order:
            item = self.order[0]
        elif not self.pending and self.text:
            item = next(iter(self.text))
        else:
            return
        partial = self.text.get(item)
        if partial and self.shown != (item, partial):
            self.out.turn("source", item, partial)
            self.shown = (item, partial)


async def transcribe(socket, audio, turns):
    from ..vad import phrases

    buffered = False

    async def forward():
        nonlocal buffered
        async for chunk in audio:
            await socket.send_json({"type": "input_audio_buffer.append",
                                    "audio": base64.b64encode(chunk).decode()})
            buffered = True
            yield chunk

    async def commit():
        nonlocal buffered
        if buffered:
            turns.pending += 1
            if turns.pending > 16:
                raise EngineError("network", "Transcription stalled")
            buffered = False
            await socket.send_json({"type": "input_audio_buffer.commit"})

    # Tap the VAD's input so the model hears each 100 ms chunk immediately.
    async for _ in phrases(forward(), 24000, max_seconds=15.0):
        await commit()
    await commit()


class OpenAILive:
    info = EngineInfo(
        id="openai-live", label="OpenAI Live", modes=("transcribe", "translate"),
        cost_per_hour={"transcribe": 1.02, "translate": 2.04},
        leaves_computer=True, sources=("auto", *LANGUAGES), targets=TARGETS,
        provider="openai", rate=24000, source_modes=("transcribe",),
        notes=("Translation detects the input language automatically. Source hints apply to transcription.",
               "Translation estimate excludes any separate source transcription charge."),
    )

    def available(self):
        return None

    async def run(self, config, audio, out):
        headers = {"Authorization": f"Bearer {http.credentials(config)}"}
        translate = config.mode == "translate"
        if translate:
            if config.target not in TARGETS:
                raise EngineError("unsupported-language", fatal=True)
            path = "/v1/realtime/translations?model=gpt-realtime-translate"
            session = {"audio": {
                "input": {"transcription": {"model": "gpt-realtime-whisper"}},
                "output": {"language": config.target},
            }}
        else:
            path = "/v1/realtime?intent=transcription"
            transcription = {"model": "gpt-live-transcribe"}
            if config.source != "auto":
                transcription["languages"] = [config.source]
            session = {"type": "transcription", "audio": {"input": {
                "format": {"type": "audio/pcm", "rate": self.info.rate},
                "transcription": transcription, "turn_detection": None,
            }}}
        ready = asyncio.Event()
        turns = Turns(out)
        finishing = False

        async def send(socket):
            nonlocal finishing
            async with asyncio.timeout(6):
                await ready.wait()
            if translate:
                async for chunk in audio:
                    await socket.send_json({"type": "session.input_audio_buffer.append",
                                            "audio": base64.b64encode(chunk).decode()})
                # The original lost its last word in most live runs without both the
                # silence and the wait, although the translation was complete.
                for _ in range(20):
                    await socket.send_json({"type": "session.input_audio_buffer.append",
                                            "audio": base64.b64encode(bytes(4800)).decode()})
                await asyncio.sleep(0.6)
                finishing = True
                await socket.send_json({"type": "session.close"})
            else:
                await transcribe(socket, audio, turns)
                finishing = True
                return turns.pending == 0

        def receive(event, limit):
            kind = event["type"]
            if kind in ("session.created", "session.updated"):
                expiry = event.get("session", {}).get("expires_at")
                if expiry:
                    limit.shorten(expiry - time.time())
            if kind == "session.updated" and not ready.is_set():
                out.ready()
                ready.set()
            elif not translate:
                turns.event(event)
                return finishing and not turns.pending
            elif kind == "session.input_transcript.delta":
                out.text("source", event["delta"])
            elif kind == "session.output_transcript.delta":
                out.text("target", event["delta"], config.target)
            elif kind == "session.closed":
                if not finishing:
                    raise EngineError("network", "Translation ended early")
                return True

        await ws.stream(http.endpoint("openai", path, websocket=True), headers,
                        {"type": "session.update", "session": session}, send, receive,
                        out=out, seconds=60 * 60)


ENGINE = OpenAILive()
