import asyncio
import base64
import unittest

from fake import SOURCE, TARGET
from support import chunks, run
from parley.engines.base import EngineError
from parley.engines.google_live import ENGINE


class GoogleTests(unittest.IsolatedAsyncioTestCase):
    async def test_translate_binary_json_and_drain(self):
        async def handler(peer):
            self.assertEqual(peer.path, "/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent")
            self.assertEqual(peer.headers["x-goog-api-key"], "test-placeholder")
            peer.upgrade()
            setup = (await peer.receive())["setup"]
            self.assertEqual(setup, {
                "model": "models/gemini-4-live-translate",
                "generationConfig": {"responseModalities": ["AUDIO"], "translationConfig": {
                    "targetLanguageCode": "en", "echoTargetLanguage": True}},
                "inputAudioTranscription": {}, "outputAudioTranscription": {},
            })
            peer.send({"setupComplete": {}}, binary=True)
            for _ in range(2):
                audio = (await peer.receive())["realtimeInput"]["audio"]
                self.assertEqual(audio["mimeType"], "audio/pcm;rate=16000")
                self.assertEqual(len(base64.b64decode(audio["data"])), 3200)
            peer.send({"serverContent": {
                "inputTranscription": {"text": "Hola", "languageCode": "es"},
                "modelTurn": {"parts": [{"inlineData": {"data": "ignored"}}]},
            }}, binary=True)
            self.assertEqual(await peer.receive(), {"realtimeInput": {"audioStreamEnd": True}})
            peer.send({"serverContent": {"turnComplete": True}})
            await asyncio.sleep(0.06)
            peer.send({"serverContent": {"outputTranscription": {"text": "Hello"}}})
            self.assertEqual(await peer.read_frame(), (8, b"\x03\xe8"))
            peer.frame(8)

        out = await run(ENGINE, handler)
        self.assertTrue(out.started.is_set())
        self.assertEqual(out.deltas, [("source", "Hola", "es"), ("target", "Hello", "en")])

    async def test_transcribe_only_final_verbatim(self):
        async def handler(peer):
            peer.upgrade()
            self.assertEqual((await peer.receive())["setup"], {
                "model": "models/gemini-transcribe-live-1",
                "generationConfig": {"responseModalities": ["TEXT"]},
                "inputAudioTranscription": {"languageCodes": ["es-419"]},
            })
            peer.send({"setupComplete": {}})
            while "audio" in (await peer.receive())["realtimeInput"]:
                peer.send({"serverContent": {"interimInputTranscription": {"text": "Ola"}}})
            peer.send({"serverContent": {"inputTranscription": {"text": "Hola", "languageCode": "es-419"}}})
            peer.frame(8)
            self.assertEqual(await peer.read_frame(), (8, b""))

        out = await run(ENGINE, handler, "transcribe", source="es-419")
        self.assertEqual(out.deltas, [("source", "Hola", "es-419")])

    async def test_go_away_ends_cleanly_then_reconnects(self):
        async def handler(peer):
            peer.upgrade()
            await peer.receive()
            peer.send({"setupComplete": {}})
            await peer.receive()
            peer.send({"goAway": {"timeLeft": "30s"}})
            self.assertEqual(await peer.read_frame(), (8, b"\x03\xe8"))
            peer.frame(8)

        async def audio():
            yield bytes(3200)
            await asyncio.Event().wait()

        with self.assertRaises(EngineError) as result:
            await run(ENGINE, handler, audio=audio())
        self.assertEqual(result.exception.code, "network")
        self.assertFalse(result.exception.fatal)

    async def test_close_codes_and_redaction(self):
        for code, reason, expected in [
            (1008, "401 UNAUTHENTICATED", "bad-key"),
            (1011, "429 RESOURCE_EXHAUSTED", "rate-limited"),
            (1011, "payment_required", "no-credit"),
            (1007, "Invalid targetLanguageCode", "unsupported-language"),
            (1008, "Session closed due to client inactivity.", "network"),
        ]:
            async def handler(peer):
                peer.upgrade()
                await peer.receive()
                peer.frame(8, code.to_bytes(2) + reason.encode() + b" test-placeholder")
                self.assertEqual((await peer.read_frame())[0], 8)

            with self.subTest(code=code, reason=reason):
                with self.assertRaises(EngineError) as result:
                    await run(ENGINE, handler)
                self.assertEqual(result.exception.code, expected)
                self.assertEqual(result.exception.detail, "")

    async def test_replay(self):
        out = await run(ENGINE, None, audio=chunks(279, 16000))
        self.assertEqual(out.transcript("source"), SOURCE)
        self.assertEqual(out.transcript("target"), TARGET)
