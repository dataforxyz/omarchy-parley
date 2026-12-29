import asyncio
import base64
import unittest

from fake import SOURCE, TARGET
from support import Output, chunks, run
from parley.engines.base import Chunk, EngineError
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
                "generationConfig": {"responseModalities": ["AUDIO"],
                                     "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "Kore"}}},
                                     "translationConfig": {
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
        self.assertAlmostEqual(out.seconds, 0.2)
        self.assertTrue(ENGINE.info.reports_sent)
        self.assertEqual(out.deltas, [("source", "Hola", "es"), ("target", "Hello", "en")])

    async def test_transcribe_replaces_interim_with_final_verbatim(self):
        async def handler(peer):
            peer.upgrade()
            self.assertEqual((await peer.receive())["setup"], {
                "model": "models/gemini-transcribe-live-1",
                "generationConfig": {"responseModalities": ["TEXT"]},
                "inputAudioTranscription": {"languageCodes": ["es-419"]},
            })
            peer.send({"setupComplete": {}})
            for text in ("Ola", "Hola tú"):
                await peer.receive()
                peer.send({"serverContent": {"interimInputTranscription": {"text": text}}})
            self.assertEqual(await peer.receive(), {"realtimeInput": {"audioStreamEnd": True}})
            peer.send({"serverContent": {"turnComplete": True}})
            peer.send({"serverContent": {"inputTranscription": {"text": "Hola", "languageCode": "es-419"}}})
            peer.send({"serverContent": {"interimInputTranscription": {"text": "Adiós"}}})
            peer.send({"serverContent": {"inputTranscription": {"text": "Adiós."}}})
            peer.frame(8)
            self.assertEqual(await peer.read_frame(), (8, b""))

        out = await run(ENGINE, handler, "transcribe", source="es-419")
        self.assertAlmostEqual(out.seconds, 0.2)
        self.assertFalse(out.deltas)
        self.assertEqual([(t[2], t[3]) for t in out.turns], [
            ("Ola", False), ("Hola tú", False), ("Hola", True), ("Adiós", False), ("Adiós.", True)])
        self.assertEqual(len({t[1] for t in out.turns[:3]}), 1)
        self.assertEqual(out.turns[2][-1], "es-419")
        self.assertNotEqual(out.turns[2][1], out.turns[3][1])
        self.assertEqual(out.turns[3][1], out.turns[4][1])

    async def test_go_away_drains_before_closing(self):
        out = Output()

        async def handler(peer):
            peer.upgrade()
            await peer.receive()
            peer.send({"setupComplete": {}})
            await peer.receive()
            loop = asyncio.get_running_loop()
            end = loop.time() + 2
            peer.send({"goAway": {"timeLeft": "2s"}})
            peer.send({"goAway": {"timeLeft": "9s"}})
            self.assertEqual(await peer.receive(), {"realtimeInput": {"audioStreamEnd": True}})
            # Arrive inside the final 200 ms that used to be lost.
            await asyncio.sleep(max(0, end - loop.time() - 0.1))
            peer.send({"serverContent": {"outputTranscription": {"text": "forty."}}})
            self.assertEqual(await peer.read_frame(), (8, b"\x03\xe8"))
            peer.frame(8)

        async def audio():
            yield Chunk(bytes(3200), 1700000000)
            await out.handed_over.wait()

        with self.assertRaises(EngineError) as result:
            await run(ENGINE, handler, audio=audio(), out=out)
        self.assertEqual(result.exception.code, "network")
        self.assertTrue(out.handed_over.is_set())
        self.assertEqual(out.transcript("target"), "forty.")

    async def test_incomplete_verbatim_turn_on_drain(self):
        async def handler(peer):
            peer.upgrade()
            await peer.receive()
            peer.send({"setupComplete": {}})
            while "audio" in (await peer.receive())["realtimeInput"]:
                pass
            peer.send({"serverContent": {"interimInputTranscription": {"text": "Perhaps"}}})
            peer.frame(8)
            await peer.read_frame()

        with self.assertRaises(EngineError):
            await run(ENGINE, handler, "transcribe")

    def test_source_hints_and_speech_notice(self):
        self.assertEqual(ENGINE.info.source_modes, ("transcribe",))
        self.assertIn("discards", " ".join(ENGINE.info.notes))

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

    async def test_server_closes_early_during_handover(self):
        out = Output()

        async def handler(peer):
            peer.upgrade()
            await peer.receive()
            peer.send({"setupComplete": {}})
            await peer.receive()
            peer.send({"goAway": {"timeLeft": "1s"}})
            self.assertEqual(await peer.receive(), {"realtimeInput": {"audioStreamEnd": True}})
            peer.frame(8, b"\x03\xe8")
            await peer.read_frame()

        async def audio():
            yield Chunk(bytes(3200), 1700000000)
            await out.handed_over.wait()

        with self.assertRaises(EngineError):
            await run(ENGINE, handler, audio=audio(), out=out)
