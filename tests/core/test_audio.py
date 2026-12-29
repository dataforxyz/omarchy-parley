import asyncio
import json
import math
import subprocess
import types
import unittest
from array import array
from contextlib import asynccontextmanager
from unittest.mock import patch

from parley import audio
from parley.audio import RATE, Feed, Resampler, capture, chunks
from parley.vad import rms
from private_audio import PrivateAudio, terminate


class Buffer(unittest.IsolatedAsyncioTestCase):
    async def test_gate_and_preroll(self):
        quiet = bytes(3200)
        sound = b"\x01\x10" * 1600
        states = []
        feed = Feed(states.append)
        feed.receive(sound)
        stream = chunks(feed.queue, lambda block: None)
        self.assertEqual(await anext(stream), sound)
        for _ in range(300):
            feed.receive(quiet)
            self.assertEqual(await anext(stream), quiet)
        for _ in range(899):
            feed.receive(quiet)
        self.assertTrue(feed.queue.empty())
        self.assertFalse(states)
        feed.receive(quiet)
        self.assertEqual(states, ["paused"])
        self.assertIsNone(feed.queue)
        self.assertEqual([block async for block in stream], [])
        feed.receive(sound)
        stream = chunks(feed.queue, lambda block: None)
        feed.end()
        self.assertEqual([block async for block in stream], [quiet] * 10 + [sound])

    async def test_room_noise_pauses_a_microphone_but_speech_does_not(self):
        noise = b"\x50\x00\xb0\xff" * 800   # rms 80
        speech = b"\x00\x08\x00\xf8" * 800
        states = []
        feed = Feed(states.append, noisy=True)
        for _ in range(1300):
            feed.receive(noise)
        self.assertEqual(states, ["paused"])
        feed.receive(speech)
        self.assertIsNotNone(feed.queue)
        for _ in range(130):  # a talker who pauses for breath
            for block in [speech] * 7 + [noise] * 3:
                feed.receive(block)
        self.assertEqual(states, ["paused"])
        self.assertLess(feed.quiet, 10)
        steady = Feed(states.append)  # computer audio keeps the fixed limit
        for _ in range(1300):
            steady.receive(noise)
        self.assertEqual(states, ["paused"])

    async def test_slow_connect_keeps_the_first_words(self):
        feed = Feed(self.fail, warning=self.fail)
        now = asyncio.get_running_loop().time()
        with patch("parley.audio.time.monotonic", return_value=now - 4):
            for i in range(40):
                feed.receive(bytes([i]) * 3200)
        stream = chunks(feed.queue, lambda block: None, warning=self.fail)
        feed.end()
        self.assertEqual([block[0] async for block in stream], list(range(40)))

    async def test_backlog_and_stale_warnings(self):
        warnings = []
        feed = Feed(self.fail, warning=warnings.append)
        with patch("parley.audio.time.monotonic", return_value=1):
            for _ in range(50):
                feed.receive(bytes(3200))
            self.assertEqual(feed.queue.qsize(), 50)
            for _ in range(251):
                feed.receive(b"\xff\x03" * 1600)
        self.assertEqual(feed.queue.qsize(), 300)
        self.assertEqual(warnings, ["missed"])
        feed.receive(b"\xff\x03")
        warnings.clear()
        stream = chunks(feed.queue, lambda block: None, warning=warnings.append)
        feed.end()
        self.assertEqual([block async for block in stream], [b"\xff\x03"])
        self.assertIn("missed", warnings)


class CaptureClock(unittest.IsolatedAsyncioTestCase):
    async def times(self, now, slept=None, waited=None):
        proc = types.SimpleNamespace(stdout=asyncio.StreamReader())
        proc.stdout.feed_data(bytes(RATE // 10 * 2 * len(now)))
        proc.stdout.feed_eof()

        @asynccontextmanager
        async def child(*args):
            yield proc

        blocks = []

        def each(values):
            return lambda: values[min(len(blocks), len(values) - 1)]

        with patch.object(audio, "_child", child), \
                patch.object(audio.clock, "now", each([t + .1 for t in now])), \
                patch.object(audio.clock, "slept", each(slept or [0])), \
                patch.object(audio, "time", types.SimpleNamespace(monotonic=each(waited or [0]))):
            with self.assertRaises(asyncio.IncompleteReadError):
                await audio._record("a", RATE, asyncio.Event(), blocks.append)
        return [round(block.t, 2) for block in blocks]

    async def test_times_follow_the_clock_after_sleep(self):
        self.assertEqual(await self.times([100, 100.6, 100.2, 3700, 3700.1], [0, 0, 0, 3599, 3599]),
                         [100, 100.1, 100.2, 3700, 3700.1])

    async def test_a_busy_moment_never_puts_sound_in_the_future(self):
        # 2.4 s without reading, then the backlog at once: every block keeps its own time.
        backlog = [102.4] * 24 + [102.5, 102.6]
        times = await self.times([100, *backlog])
        for number, (stamp, now) in enumerate(zip(times, [100, *backlog], strict=True)):
            self.assertAlmostEqual(stamp, 100 + number / 10, delta=.02)
            self.assertLessEqual(stamp, now + .02)

    async def test_lost_sound_moves_the_times_on(self):
        now = [100] + [105 + i / 10 for i in range(40)]
        times = await self.times(now, waited=[t - 100 for t in now])
        self.assertAlmostEqual(times[1], 100.1, delta=.01)
        self.assertAlmostEqual(times[-1], now[-1], delta=.01)

    async def test_times_ignore_a_corrected_system_clock(self):
        before = audio.clock.now()
        with patch("time.time", return_value=before - 3600):
            self.assertAlmostEqual(audio.clock.now(), before, delta=60)
            self.assertGreaterEqual(audio.clock.now(), before)


class Devices(PrivateAudio, unittest.IsolatedAsyncioTestCase):
    async def test_device_switch_and_server_restart(self):
        self.pactl("load-module", "module-null-sink", "sink_name=b")
        self.pactl("load-module", "module-remap-source", "master=b.monitor", "source_name=mic_b")
        self.wait_for(lambda: "mic_b" in self.pactl("list", "short", "sources"))
        self.pactl("set-default-sink", "a")
        them, me = asyncio.Queue(), asyncio.Queue()
        tasks = [asyncio.create_task(capture(track, 16000, None, queue.put_nowait))
                 for track, queue in (("them", them), ("me", me))]

        async def expect(queue, predicate):
            async with asyncio.timeout(30):
                while not predicate(await queue.get()):
                    pass

        async def routed(sink):
            sources = json.loads(self.pactl("-f", "json", "list", "sources"))
            names = {s["index"]: s["name"] for s in sources}
            async with asyncio.timeout(30):
                while True:
                    streams = json.loads(self.pactl("-f", "json", "list", "source-outputs"))
                    targets = [names.get(s["source"]) for s in streams
                               if s["properties"].get("application.name") == "Parley"]
                    if set(targets) == {sink + ".monitor", "mic_" + sink}:
                        return
                    await asyncio.sleep(.25)

        try:
            for queue in (them, me):
                await expect(queue, lambda block: block and rms(block) < 32)
            await routed("a")
            self.pactl("set-default-sink", "b")
            self.pactl("set-default-source", "mic_b")
            await routed("b")
            player = subprocess.Popen(["paplay", "--device=b", "--raw", "--format=s16le",
                                       "--channels=1", "--rate=16000"], stdin=subprocess.PIPE)
            self.addCleanup(player.stdin.close)
            self.addCleanup(terminate, player)
            tone = (b"\0\x20" * 8 + b"\0\xe0" * 8) * 4000
            playback = asyncio.create_task(asyncio.to_thread(player.communicate, tone))
            for queue in (them, me):
                await expect(queue, lambda block: block and rms(block) > 300)
            terminate(player)
            await playback
            for daemon in reversed(self.daemons):
                terminate(daemon)
            for queue in (them, me):
                await expect(queue, lambda block: block is None)
            await asyncio.to_thread(self.server)
            for queue in (them, me):
                await expect(queue, lambda block: block and len(block) == 3200)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


class Resampling(unittest.TestCase):
    def level(self, hertz):
        """Loudness of a tone after conversion to 16 kHz, compared with before."""
        tone = [int(12000 * math.sin(2 * math.pi * hertz * i / RATE)) for i in range(RATE)]
        resample, pcm = Resampler(), array("h", tone).tobytes()
        output = array("h", b"".join(resample(pcm[i:i + 4800]) for i in range(0, len(pcm), 4800)))
        self.assertEqual(len(output), 16000)
        return math.sqrt(sum(v * v for v in output) / len(output)) / (12000 / math.sqrt(2))

    def test_speech_passes_and_higher_sounds_do_not_fold_into_it(self):
        self.assertAlmostEqual(self.level(1000), 1, delta=.02)
        self.assertAlmostEqual(self.level(5000), 1, delta=.02)
        self.assertLess(self.level(10000), .01)

    def test_loudest_sound_does_not_overflow(self):
        square = array("h", ([32767] * 7 + [-32768] * 7) * 171 + [0] * 6).tobytes()
        self.assertGreater(max(array("h", Resampler()(square))), 32000)
