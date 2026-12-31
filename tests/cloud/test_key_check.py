"""Run the real key command with a private keyring double and loopback providers."""
import asyncio
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from fake import FakeCloud
from parley import paths

CLI = str(paths.plugin_root() / "bin/parley")


class KeyCheckTests(unittest.IsolatedAsyncioTestCase):
    async def check(self, handler, engine="openai-live", mode="translate", source="auto",
                    target="fr", *, result="accepted", error=None, flags=()):
        with tempfile.TemporaryDirectory() as home:
            tool = Path(home) / "secret-tool"
            tool.write_text("""#!/bin/sh
case "$*" in
    "lookup service parley account openai") echo openai-test-key ;;
    "lookup service parley account google") echo google-test-key ;;
    *) exit 1 ;;
esac
""")
            tool.chmod(0o700)
            async with FakeCloud(handler) as server:
                env = dict(HOME=home, PATH=home + os.pathsep + os.defpath,
                           PARLEY_OPENAI_BASE=server.base, PARLEY_GOOGLE_BASE=server.base)
                run = await asyncio.to_thread(
                    subprocess.run, [CLI, "key", "check", engine, mode, source, target, *flags, "--json"],
                    env=env, capture_output=True, timeout=20)
            self.assertEqual(list(Path(home).iterdir()), [tool])
            self.assertEqual(run.stderr, b"")
            self.assertEqual(run.returncode, int(error is not None))
            expected = dict(type="error", code=error) if error else dict(type="done", result=result)
            self.assertEqual(json.loads(run.stdout), expected)

    async def test_live_waits_for_selected_setup_then_closes_without_audio(self):
        for provider, mode, source in (("openai", "translate", "auto"), ("openai", "transcribe", "es"),
                                       ("google", "translate", "auto"), ("google", "transcribe", "es-419")):
            async def handler(peer):
                peer.upgrade()
                request = await peer.receive()
                if provider == "openai":
                    self.assertEqual(peer.headers["authorization"], "Bearer openai-test-key")
                    self.assertNotIn("x-goog-api-key", peer.headers)
                    audio = request["session"]["audio"]
                    if mode == "translate":
                        self.assertEqual(peer.path, "/v1/realtime/translations?model=gpt-realtime-translate")
                        self.assertEqual(audio["output"]["language"], "fr")
                    else:
                        self.assertEqual(audio["input"]["transcription"]["languages"], [source])
                    peer.send({"type": "session.updated"})
                else:
                    self.assertEqual(peer.headers["x-goog-api-key"], "google-test-key")
                    self.assertNotIn("authorization", peer.headers)
                    setup = request["setup"]
                    if mode == "translate":
                        self.assertEqual(setup["generationConfig"]["translationConfig"]["targetLanguageCode"], "fr")
                    else:
                        self.assertEqual(setup["inputAudioTranscription"]["languageCodes"], [source])
                    peer.send({"setupComplete": {}}, binary=True)
                self.assertIsNone(await peer.receive())  # Not even the usual trailing silence.

            with self.subTest(provider=provider, mode=mode):
                await self.check(handler, provider + "-live", mode, source)

    async def test_phrases_checks_only_required_models_and_requires_matching_ids(self):
        for mode, refusal in (("transcribe", None), ("translate", None), ("translate", 403), ("translate", 200)):
            seen = []

            async def handler(peer):
                self.assertEqual((peer.method, peer.body), ("GET", b""))
                self.assertEqual(peer.headers["authorization"], "Bearer openai-test-key")
                seen.append(peer.path)
                if refusal and len(seen) == 2:
                    peer.reply(refusal, {"id": "wrong", "message": "denied openai-test-key"})
                else:
                    peer.reply(200, {"id": peer.path.rsplit("/", 1)[-1]})

            await self.check(handler, "openai-phrases", mode, result="models",
                             error="engine-refused" if refusal else None)
            paths = ["/v1/models/gpt-transcribe", "/v1/models/gpt-6-luna"]
            self.assertEqual(seen, paths if mode == "translate" else paths[:1])

    async def test_translation_sample_uses_only_fixed_text_and_returns_no_provider_content(self):
        for status, code in [(200, None), (401, "translation-access"), (403, "translation-refused")]:
            seen = []

            async def handler(peer):
                seen.append((peer.method, peer.path))
                request = json.loads(peer.body)
                self.assertEqual(request["model"], "gpt-6-luna")
                self.assertIs(request["store"], False)
                setup, greeting = request["messages"]
                self.assertIn("BCP-47 code fr", setup["content"])
                self.assertEqual(greeting, {"role": "user", "content": "Hola, buenas tardes."})
                if status == 200:
                    peer.reply(status, {"choices": [{"message": {"content": "Bonjour."}}]})
                else:
                    reason = "Missing scopes" if status == 401 else "Denied"
                    peer.reply(status, {"error": {"message": reason + " openai-test-key"}})

            await self.check(handler, "openai-phrases", flags=["--test-translation"], error=code, result="translated")
            self.assertEqual(seen, [("POST", "/v1/chat/completions")])

    async def test_errors_never_echo_provider_text(self):
        for status, reason, code in ((401, "invalid_api_key", "bad-key"), (401, "Missing scopes", "engine-refused"),
                                     (403, "access_denied", "engine-refused"), (503, "overloaded", "network"),
                                     (429, "insufficient_quota", "no-credit"), (429, "rate_limit_exceeded", "rate-limited")):
            async def handler(peer):
                peer.reply(status, {"error": {"message": reason + " openai-test-key"}})

            await self.check(handler, error=code)

    async def test_upgrade_and_session_creation_do_not_prove_access(self):
        async def early_close(peer):
            peer.upgrade()
            await peer.receive()
            peer.send({"type": "session.created"})
            peer.frame(8, b"\x03\xe8")
            await peer.read_frame()

        await self.check(early_close, error="network")

    async def test_unsupported_language_never_contacts_provider(self):
        async def unexpected(peer):
            self.fail("Unsupported language reached the network")

        await self.check(unexpected, "google-live", target="xx", error="unsupported-language")
