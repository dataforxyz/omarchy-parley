"""Gemini Live translation and verbatim transcription over BidiGenerateContent."""
import asyncio
import base64

from .. import http, ws
from .base import EngineError, EngineInfo

PATH = "/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
# Tables in the Live Translation and Live Transcription guides respectively.
TARGETS = tuple((
    "af ak sq am ar hy az eu be bn bg my ca zh-Hans zh-Hant hr cs da nl en et fil fi fr gl ka "
    "de el gu ha he hi hu is id it ja jv kn kk km rw ko lo lv lt mk ms ml mr mn ne no nb fa pl "
    "pt-BR pt-PT pa ro ru sr sd si sk sl es su sw sv ta te th tr uk ur uz vi zu"
).split())
SOURCES = tuple((
    "auto af-ZA am-ET ar-EG hy-AM as-IN az-AZ be-BY bn-BD bn-IN bs-BA bg-BG rup-BG my-MM "
    "yue-Hant-HK ca-ES ceb km-KH hr-HR cs-CZ da-DK nl-NL en-GB en-IN en-US et-EE fa-IR "
    "fil-PH fi-FI fr-FR gl-ES ka-GE de-DE el-GR gu-IN ha-NG he-IL hi-IN hu-HU is-IS id-ID "
    "it-IT ja-JP jv-ID kea-CV kn-IN kk-KZ ko-KR ky-KG lv-LV ln-CD lt-LT mk-MK ms-MY ml-IN "
    "mt-MT cmn-Hans-CN mr-IN mn-MN ne-NP nb-NO or-IN pl-PL pt-BR pt-PT pa-IN pa-Guru-IN "
    "ro-RO ru-RU sr-RS sd-Arab-IN sk-SK sl-SI es-419 es-ES es-US sw-KE sv-SE tg-TJ te-IN "
    "th-TH tr-TR uk-UA uz-UZ vi-VN"
).split())


class GoogleLive:
    info = EngineInfo(
        id="google-live", label="Google Live", modes=("transcribe", "translate"),
        # Paid tier USD per million tokens, 25 audio tokens/s. Assume equal
        # translated duration: 3600 * 25 * ($3.50 + $21) / 1e6 = $2.205/h.
        # Transcribe: (3600 * 25 * $2.50 + 60 * 175 text tokens * $15) / 1e6.
        cost_per_hour={"transcribe": 0.3825, "translate": 2.205},
        leaves_computer=True, sources=SOURCES, targets=TARGETS, provider="google", rate=16000,
        notes=("Translation detects the input language automatically. Hints apply to transcription.",
               "Paid tier estimate. Actual cost depends on output length.",
               "Google may use free-tier content to improve its products."),
    )

    def available(self):
        return None

    async def run(self, config, audio, out):
        # As in google-genai's Python Live client, keep the key out of the URI.
        headers = {"x-goog-api-key": http.credentials(config)}
        translate = config.mode == "translate"
        if translate:
            if config.target not in TARGETS:
                raise EngineError("unsupported-language", fatal=True)
            setup = {
                "model": "models/gemini-4-live-translate",
                "inputAudioTranscription": {}, "outputAudioTranscription": {},
                "generationConfig": {
                    "responseModalities": ["AUDIO"],
                    "translationConfig": {"targetLanguageCode": config.target, "echoTargetLanguage": True},
                },
            }
        else:
            setup = {
                "model": "models/gemini-transcribe-live-1",
                "generationConfig": {"responseModalities": ["TEXT"]},
                "inputAudioTranscription": {
                    "languageCodes": [] if config.source == "auto" else [config.source],
                },
            }
        ready = asyncio.Event()

        async def send(socket):
            async with asyncio.timeout(6):
                await ready.wait()
            async for chunk in audio:
                await socket.send_json({"realtimeInput": {"audio": {
                    "data": base64.b64encode(chunk).decode(), "mimeType": "audio/pcm;rate=16000",
                }}})
            await socket.send_json({"realtimeInput": {"audioStreamEnd": True}})

        def receive(event):
            if "setupComplete" in event and not ready.is_set():
                out.ready()
                ready.set()
            content = event.get("serverContent", {})
            # Verbatim inputTranscription is append-only. Interim hypotheses
            # can be replaced in full, which Output.text cannot represent.
            source = content.get("inputTranscription", {})
            target = content.get("outputTranscription", {})
            if source.get("text"):
                out.text("source", source["text"], source.get("languageCode"))
            if translate and target.get("text"):
                out.text("target", target["text"], target.get("languageCode") or config.target)
            if "goAway" in event:
                raise EngineError("network", "Google requested a new session")

        # Transcripts can follow turnComplete. Google documents a five-second
        # drain after audioStreamEnd, with no session.closed acknowledgement.
        await ws.stream(http.endpoint("google", PATH, websocket=True), headers,
                        {"setup": setup}, send, receive, drain=5, require_end=False)


ENGINE = GoogleLive()
