import asyncio
import contextlib
import ctypes
import os
import select
import signal
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from parley import local_worker
from parley.engines import local
from parley.engines.base import EngineConfig, EngineError

CHILD = Path(__file__).with_name("fake_child.py")
CONFIG = EngineConfig("translate", "auto", "en", "them")


async def fake_phrases(audio, rate, **options):
    async for chunk in audio:
        yield types.SimpleNamespace(pcm=chunk, start=1234.5, end=1235.0)


async def audio(*chunks):
    for chunk in chunks:
        yield chunk


class EngineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = local.Local()
        self.out = mock.Mock()
        self.enterContext(mock.patch.object(local.localsetup, "ready", return_value=True))
        self.enterContext(mock.patch.object(local_worker, "__file__", str(CHILD)))
        vad = types.SimpleNamespace(phrases=fake_phrases)
        self.enterContext(mock.patch.dict(sys.modules, {"parley.vad": vad}))
        self.addAsyncCleanup(self.engine.aclose)

    async def test_before_setup(self):
        with mock.patch.object(local.localsetup, "ready", return_value=False):
            self.assertEqual(self.engine.available(), "not-set-up")
            with self.assertRaises(EngineError) as error:
                await self.engine.run(CONFIG, audio(), self.out)
            self.assertTrue(error.exception.fatal)
            self.assertEqual(error.exception.code, "not-set-up")
            self.assertIsNone(self.engine._process)

    async def test_reuse_and_release(self):
        await self.engine.run(CONFIG, audio(b"hola", b"noise"), self.out)
        self.out.ready.assert_called_once_with()
        self.out.phrase.assert_called_once_with(1234.5, 1235.0, source="hola", target="hello", lang="es")
        worker = self.engine._process
        await self.engine.run(EngineConfig("transcribe", "es", "en", "me"), audio(b"uno"), self.out)
        self.out.phrase.assert_called_with(1234.5, 1235.0, source="uno", target=None, lang="es")
        self.assertIs(worker, self.engine._process)
        await self.engine.aclose()
        self.assertIsNotNone(worker.returncode)
        await self.engine.run(CONFIG, audio(b"dos"), self.out)
        self.assertIsNot(worker, self.engine._process)

    async def test_tracks_share_worker(self):
        other = mock.Mock()
        await asyncio.gather(
            self.engine.run(CONFIG, audio(b"uno"), self.out),
            self.engine.run(EngineConfig("translate", "es", "es", "me"), audio(b"dos"), other))
        self.assertEqual(self.out.phrase.call_args.kwargs["source"], "uno")
        self.assertEqual(other.phrase.call_args.kwargs["target"], "dos")

    async def test_two_runs_of_the_same_track_can_overlap(self):
        old, new = self.out, mock.Mock()
        await asyncio.gather(
            self.engine.run(CONFIG, audio(b"hola"), old),
            self.engine.run(EngineConfig("transcribe", "fr", "es", "them"), audio(b"salut"), new))
        old.phrase.assert_called_once_with(1234.5, 1235.0, source="hola", target="hello", lang="es")
        new.phrase.assert_called_once_with(1234.5, 1235.0, source="salut", target=None, lang="fr")

    async def test_partial_loss_warns_and_preserves_original(self):
        await self.engine.run(CONFIG, audio(b"uncertain", b"untranslated"), self.out)
        self.assertEqual([item.args[0] for item in self.out.warning.call_args_list], ["missed"] * 2)
        self.out.phrase.assert_called_once_with(1234.5, 1235.0, source="hola", target=None, lang="es")

    async def test_bad_config_and_automatic_detection(self):
        with self.assertRaises(EngineError) as error:
            await self.engine.run(EngineConfig("translate", "xx", "en", "them"), audio(), self.out)
        self.assertEqual(error.exception.code, "unsupported-language")
        await self.engine.run(CONFIG, audio(b"unsupported"), self.out)
        self.out.warning.assert_called_once()
        self.out.phrase.assert_not_called()

    async def test_crash_and_protocol_errors_then_restart(self):
        for command in (b"crash", b"broken", b"invalid", b"large"):
            with self.subTest(command=command):
                with self.assertRaises(EngineError) as error:
                    await asyncio.wait_for(self.engine.run(CONFIG, audio(command), self.out), 6)
                self.assertFalse(error.exception.fatal)
                self.assertIsNone(self.engine._process)
        self.out.phrase.assert_not_called()
        await self.engine.run(CONFIG, audio(b"hola"), self.out)
        self.out.phrase.assert_called_once()

    async def test_slow_start(self):
        await self.engine.run(CONFIG, audio(b"one", b"two", b"three"), self.out)
        self.out.warning.assert_not_called()
        self.assertEqual([c.kwargs["source"] for c in self.out.phrase.call_args_list], ["one", "two", "three"])

    async def test_drop_oldest(self):
        decoded = asyncio.Event()
        self.out.phrase.side_effect = lambda *args, **kwargs: decoded.set()

        async def burst():
            yield b"first"
            await decoded.wait()
            for i in range(10):
                yield str(i).encode()

        await self.engine.run(CONFIG, burst(), self.out)
        self.assertEqual([c.kwargs["source"] for c in self.out.phrase.call_args_list], ["first", "8", "9"])
        self.assertEqual(self.out.warning.call_args.args[0], "overloaded")

    async def test_cancel_mid_phrase(self):
        started = asyncio.Event()
        self.out.ready.side_effect = started.set
        task = asyncio.create_task(self.engine.run(CONFIG, audio(b"hang"), self.out))
        await asyncio.wait_for(started.wait(), 6)
        worker = self.engine._process
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(task, 2)
        self.assertIsNotNone(worker.returncode)

    async def test_drain_deadline(self):
        with self.assertRaises(EngineError):
            await asyncio.wait_for(self.engine.run(CONFIG, audio(b"hang"), self.out), 8)
        self.assertEqual(self.out.warning.call_args.args[0], "missed")
        self.assertIsNone(self.engine._process)


class WorkerTests(unittest.TestCase):
    def test_same_language_bypasses_translation(self):
        model = local_worker.Models.__new__(local_worker.Models)
        model._encode = mock.Mock(return_value=object())
        model._speech = mock.Mock(return_value="hola")
        model._translate = mock.Mock()
        result = model.infer(b"audio", "es", "es", None)
        self.assertEqual(result, dict(source="hola", target="hola", lang="es"))
        model._speech.assert_called_once()
        model._translate.assert_not_called()

    def test_killed_parent(self):
        # Become the orphan's reaper for this test so even containers with a
        # minimal PID 1 don't accumulate zombies.
        libc = ctypes.CDLL(None)
        old = ctypes.c_int()
        self.assertEqual(libc.prctl(37, ctypes.byref(old), 0, 0, 0), 0)
        self.assertEqual(libc.prctl(36, 1, 0, 0, 0), 0)
        self.addCleanup(libc.prctl, 36, old.value, 0, 0, 0)
        script = """
import os, subprocess, sys
p = subprocess.Popen([sys.executable, "-ISB", sys.argv[1], str(os.getpid())])
print(p.pid, flush=True)
p.wait()
"""
        # This test retains the writing end of stdin. A worker depending only
        # on pipe EOF would stay alive after SIGKILL.
        with subprocess.Popen([sys.executable, "-c", script, str(CHILD)],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0) as parent:
            try:
                pid = int(parent.stdout.readline())
                self.assertEqual(parent.stdout.readline().strip(), b'{"ready":true}')
                fd = os.pidfd_open(pid)
                self.addCleanup(os.close, fd)
                parent.kill()
                parent.wait(timeout=3)
                self.assertTrue(select.select([fd], [], [], 3)[0])
                self.assertEqual(os.waitpid(pid, 0)[1], signal.SIGKILL)
            finally:
                parent.kill()
                with contextlib.suppress(BrokenPipeError):
                    parent.stdin.close()
