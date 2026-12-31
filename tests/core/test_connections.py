"""Drive capture one numbered block at a time. No wall-clock waits or devices."""
import asyncio
import json
import struct
import subprocess
import time
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from parley import audio, core, engines, keys, sessions, settings
from parley.engines.base import Chunk, EngineError, EngineInfo
from support import CLI, PrivateHome


class Fake:
    def __init__(self, name):
        self.info = EngineInfo(name, name, ("translate", "transcribe"),
                               {"translate": 36, "transcribe": 72}, False,
                               ("auto", "es"), ("en", "fr"), provider=name, rate=16000)
        self.calls = []
        self.closed = []
        self.offline = False

    def available(self):
        return None

    async def run(self, cfg, stream, out):
        call = SimpleNamespace(out=out, cfg=cfg, blocks=[], times=[], drained=False, done=False,
                               release=asyncio.Event(), fail=False)
        self.calls.append(call)
        try:
            if self.offline:
                raise EngineError("network")
            out.ready()
            async for block in stream:
                assert len(block) == self.info.rate // 5
                # The middle, because resampling smooths the edges between blocks.
                call.times.append(getattr(block, "t", None))
                call.blocks.append(struct.unpack_from("<h", block, len(block) // 2)[0])
                if call.fail:
                    raise EngineError("network")
            call.drained = True
            await call.release.wait()
            if call.fail:
                raise EngineError("network", cfg.key)
        finally:
            call.done = True

    async def aclose(self):
        self.closed.append(all(c.done for c in self.calls))


class Scripted(PrivateHome, unittest.IsolatedAsyncioTestCase):
    save_audio = False

    async def asyncSetUp(self):
        self.first = Fake("openai-live")
        self.next = Fake("next")
        self.sources = {}
        self.greet = True  # each recorder starts with one block
        self.log = []
        self.lookup = asyncio.Event()
        self.unlock = asyncio.Event()

        async def key(provider):
            if provider == "next":
                self.lookup.set()
                await self.unlock.wait()
            return "set", provider + "-secret"

        async def capture(track, rate, device, receive, switched):
            assert track not in self.sources
            self.sources[track] = (rate, receive)
            try:
                if self.greet:
                    self.send(100, track)
                await asyncio.Future()
            finally:
                self.sources.pop(track)

        self.enterContext(patch.object(keys, "lookup", key))
        self.enterContext(patch.object(audio, "capture", capture))
        self.enterContext(patch.object(engines, "load", return_value={
            engine.info.id: engine for engine in (self.first, self.next)}))
        self.session = core.Session(settings.DEFAULTS | {"saveAudio": self.save_audio}, None,
                                    SimpleOutput(self.log.append))
        self.session.announce("session.started")
        self.task = asyncio.create_task(self.session.run())
        self.addAsyncCleanup(self.finish)
        await self.until(lambda: self.first.calls and self.first.calls[0].blocks)

    async def finish(self):
        self.unlock.set()
        for engine in self.first, self.next:
            for call in engine.calls:
                call.release.set()
        if not self.session.reason:
            self.session.stop()
        await asyncio.wait_for(self.task, 2)
        self.session.journal.close()

    async def until(self, check):
        for _ in range(100):
            if check():
                return
            await asyncio.sleep(0)
        self.fail(f"condition not reached, events {self.log}")

    def send(self, sample, track="them"):
        rate, receive = self.sources[track]
        receive(struct.pack("<h", sample) * (rate // 10))

    async def switched(self, engine):
        """The engine is in use and has a recorder of its own."""
        await self.until(lambda: self.session.engine is engine and "them" in self.sources
                         and len(self.session.tracks["them"].captures) == 1)

    def change(self, **changes):
        self.assertTrue(self.session.command(dict(cmd="configure", **changes))["ok"])


class Switches(Scripted):
    async def test_engine_switch_discards_private_retry_queue(self):
        # The private engine is offline and has never read the buffered words.
        self.next.info = replace(self.next.info, leaves_computer=False)
        self.next.offline = True
        self.unlock.set()
        self.greet = False
        self.change(engine="next")
        await self.switched(self.next)
        self.send(777)
        await self.until(lambda: self.session.state == "reconnecting")
        self.change(engine="openai-live")
        await self.switched(self.first)
        self.send(222)
        await self.until(lambda: len(self.first.calls) == 2 and self.first.calls[1].blocks)
        self.assertEqual(self.first.calls[1].blocks, [222])
        self.assertTrue(any(e.get("code") == "missed" for e in self.log))

    async def test_each_provider_gets_its_own_recorder(self):
        old, (_, before) = self.first.calls[0], self.sources["them"]
        self.greet = False
        self.unlock.set()
        self.change(engine="next")
        await self.until(lambda: self.session.engine is self.next)
        before(struct.pack("<h", 777) * 2400)  # still inside the old recorder
        await self.switched(self.next)
        self.send(222)
        await self.until(lambda: old.drained and self.next.calls and self.next.calls[0].blocks)
        self.assertEqual((old.blocks, self.next.calls[0].blocks), ([100], [222]))
        for _ in range(20):
            engine = self.first if self.session.engine is self.next else self.next
            self.change(engine=engine.info.id)
            await self.switched(engine)
        self.send(333)
        await self.until(lambda: any(333 in c.blocks for c in self.next.calls))
        self.assertEqual(sorted(b for c in self.first.calls + self.next.calls for b in c.blocks),
                         [100, 222, 333])
        self.assertEqual(len(self.session.tracks["them"].captures), 1)

    async def test_change_of_provider_is_only_a_gap_when_somebody_speaks(self):
        self.greet = False
        self.unlock.set()
        for sample, complete in ((0, True), (5000, False)):
            for _ in range(5):
                self.send(sample)
            engine = self.next if self.session.engine is self.first else self.first
            self.change(engine=engine.info.id)
            await self.switched(engine)
            self.assertEqual(self.session.missed_at is None, complete)

    async def test_late_refusal_leaves_a_newer_choice_alone(self):
        self.greet = False
        self.first.info = replace(self.first.info, modes=("translate",))

        async def missing(provider):
            self.lookup.set()
            await self.unlock.wait()
            return "missing", None

        with patch.object(keys, "lookup", missing):
            self.change(engine="next", request=1)
            await self.until(self.lookup.is_set)
            self.change(engine="openai-live", target="fr", request=2)
            self.unlock.set()
            await self.until(lambda: self.session.current["target"] == "fr")
            self.assertFalse(any(e["type"] == "error" for e in self.log))
            self.assertEqual([(e["engine"], e["request"]) for e in self.log if e["type"] == "config"],
                             [("openai-live", 2)])
            self.change(engine="next", request=3)
            await self.until(lambda: self.log[-1].get("request") == 3)
        self.assertEqual([e["code"] for e in self.log if e["type"] == "error"], ["no-key"])
        self.assertEqual(self.log[-1]["engine"], "openai-live")

    async def test_silence_waiting_for_a_retry_is_not_missed_speech(self):
        self.first.calls[0].fail = True
        self.send(0)
        await self.until(lambda: self.session.state == "reconnecting")
        self.session.missed_at = None  # only what happens from here on
        for _ in range(3):
            self.send(10)
        self.session.stop()
        await self.task
        self.assertTrue(self.log[-1]["complete"])

    async def test_same_provider_keeps_the_recorder(self):
        self.next.info = replace(self.next.info, provider="openai-live")
        capture = self.session.tracks["them"].capture
        self.change(engine="next")
        await self.switched(self.next)
        self.send(222)
        await self.until(lambda: self.next.calls and self.next.calls[0].blocks)
        self.assertEqual(self.next.calls[0].blocks, [222])
        self.assertIs(self.session.tracks["them"].capture, capture)
        self.assertIsNone(self.session.missed_at)

    async def test_refused_key_after_a_change_reports_unheard_speech(self):
        async def refuse(cfg, stream, out):
            await refused.wait()
            raise EngineError("bad-key", fatal=True)

        refused = asyncio.Event()
        self.next.run = refuse
        self.unlock.set()
        self.greet = False
        for _ in range(3):
            self.send(0)  # nobody speaks at the change itself
        self.first.calls[0].release.set()
        self.change(engine="next")
        await self.switched(self.next)
        self.send(5000)
        refused.set()
        await self.task
        self.assertFalse(self.log[-1]["complete"])
        self.assertTrue(any(e.get("code") == "missed" for e in self.log))

    async def test_engine_switch_clears_lead_in_even_when_paused(self):
        with patch.object(audio, "_MUTE", 0), patch.object(audio, "_PAUSE", 2):
            self.send(20)
            self.send(20)
            self.send(20)
            self.assertEqual(self.session.state, "paused")
            self.unlock.set()
            self.greet = False
            self.change(engine="next")
            await self.switched(self.next)
            self.send(333)
            await self.until(lambda: self.next.calls and self.next.calls[0].blocks)
            self.assertEqual(self.next.calls[0].blocks, [333])
            self.assertFalse(any(e.get("code") == "missed" for e in self.log))

    async def test_mic_off_during_lookup(self):
        self.change(mic=True)
        await self.until(lambda: len(self.first.calls) == 2)
        self.change(engine="next")
        await self.until(self.lookup.is_set)
        self.change(mic=False)
        await self.until(lambda: "me" not in self.sources and self.first.calls[1].drained)
        await self.until(lambda: any(e["type"] == "config" and not e["mic"] for e in self.log))
        self.unlock.set()
        await self.until(lambda: self.session.current["engine"] == "next")
        self.assertFalse(self.session.current["mic"])
        self.assertNotIn("me", self.sources)
        self.assertFalse(any(c.cfg.track == "me" for c in self.next.calls))

    async def test_rapid_mic_on_off_on_while_draining(self):
        self.change(mic=True)
        await self.until(lambda: len(self.first.calls) == 2)
        self.change(mic=False)
        self.change(mic=True)
        await self.until(lambda: self.first.calls[1].drained and len(self.first.calls) == 3)
        self.assertEqual([e["mic"] for e in self.log if e["type"] == "config"], [True, False, True])
        self.assertEqual(set(self.sources), {"me", "them"})

    async def test_unsupported_change_cannot_restore_mic(self):
        self.change(mic=True)
        await self.until(lambda: len(self.first.calls) == 2)
        self.change(mic=False, target="de")
        await self.until(lambda: "me" not in self.sources and not self.session.current["mic"])
        self.change(target="fr")
        await self.until(lambda: self.session.current["target"] == "fr")
        self.assertFalse(self.session.current["mic"])

    async def test_change_rates_while_prior_engine_drains(self):
        self.next.info = replace(self.next.info, rate=24000)
        old = self.first.calls[0]
        self.change(engine="next")
        await self.until(self.lookup.is_set)
        self.send(101)
        self.greet = False
        self.unlock.set()
        await self.switched(self.next)
        self.send(102)
        await self.until(lambda: old.drained and self.next.calls[0].blocks)
        self.assertFalse(self.first.closed)
        self.assertEqual(old.blocks, [100, 101])
        self.assertEqual(self.next.calls[0].blocks, [102])
        old.out.text("source", "openai-live-secret next-secret.")
        self.assertNotIn("secret", str(self.log))
        old.release.set()
        await self.until(lambda: self.first.closed)
        self.assertEqual(self.first.closed, [True])

    async def test_handover_transfers_unread_blocks_and_late_words(self):
        old = self.first.calls[0]
        self.send(101)
        old.out.handover()
        self.send(102)
        await self.until(lambda: old.drained and len(self.first.calls) == 2)
        new = self.first.calls[1]
        await self.until(lambda: len(new.blocks) == 2)
        self.assertEqual((old.blocks, new.blocks), ([100], [101, 102]))
        new.out.text("source", "Later.")
        old.out.text("source", "Earlier.")
        self.assertNotIn("reconnecting", str(self.log))
        self.assertEqual([e["text"] for e in self.log if e["type"] == "segment"],
                         ["Later.", "Earlier."])

    async def test_spoken_order_during_real_overlap(self):
        old = self.first.calls[0]
        self.send(101)
        await self.until(lambda: len(old.blocks) == 2)
        self.change(target="fr")
        await self.until(lambda: old.drained and len(self.first.calls) == 2)
        new = self.first.calls[1]
        self.send(102)
        await self.until(lambda: new.blocks)
        self.assertFalse(old.done)
        new.out.turn("source", "a", "Yes")
        new.out.turn("source", "a", "Yes, Friday.", final=True)
        old.out.text("source", "Can you")
        old.out.text("source", " deliver?")
        for run in (old, new):
            run.release.set()
        self.session.stop()
        await self.task
        events = [e for e in self.log if e["type"] in ("partial", "segment")]
        self.assertEqual([e["text"] for e in events if e["type"] == "segment"],
                         ["Yes, Friday.", "Can you deliver?"])
        for e, call in zip(events, (new, new, old, old), strict=True):
            self.assertIn("start", e)
            self.assertGreaterEqual(e["start"], call.times[0])
            self.assertLessEqual(e.get("end", e["start"]), call.times[-1] + .1)
        self.assertLess(events[-1]["start"], events[0]["start"])
        transcript = (self.session.journal.path / "transcript.txt").read_text()
        self.assertLess(transcript.index("Can you deliver?"), transcript.index("Yes, Friday."))
        data = json.loads(subprocess.check_output([CLI, "tail", "--json"], timeout=30))
        self.assertEqual([e["text"] for e in data["segments"]],
                         ["Can you deliver?", "Yes, Friday."])

    async def test_resampled_chunks_keep_capture_times(self):
        rate, receive = self.sources["them"]
        start = time.time() + 1
        receive(Chunk(bytes(rate // 5), start))
        await self.until(lambda: len(self.first.calls[0].times) == 2)
        self.assertEqual(self.first.calls[0].times[-1], start)

    async def test_turn_revisions_deletion_and_flush(self):
        out = self.first.calls[0].out
        out.turn("source", "a", "can")
        first = self.log[-1]["seg"]
        out.turn("source", "a", "can't", final=True, lang="es")
        self.assertEqual(self.log[-1]["seg"], first)
        out.turn("source", "b", "wait", final=True)
        out.turn("target", "a", "oops")
        out.turn("target", "a", "", final=True)
        self.assertFalse(self.session.partials)
        out.turn("source", "c", "still speaking")
        self.session.stop()
        self.first.calls[0].release.set()
        await self.task
        saved = [e for e in sessions.events(self.session.journal.id) if e["type"] == "segment"]
        self.assertEqual([e["text"] for e in saved], ["can't", "wait", "still speaking"])
        self.assertEqual(saved[0]["lang"], "es")
        self.assertEqual(len({e["seg"] for e in saved}), 3)

    async def test_drain_failure_and_forced_stop_of_retired_connection(self):
        old = self.first.calls[0]
        self.change(target="fr")
        await self.until(lambda: old.drained and len(self.first.calls) == 2)
        new = self.first.calls[1]
        new.fail = True
        new.release.set()
        self.session.stop()
        await self.until(lambda: any(e.get("code") == "missed" for e in self.log))
        self.assertTrue(new.done)
        self.session.stop()
        await asyncio.wait_for(self.task, 1)
        self.assertTrue(old.done)
        self.assertFalse(self.log[-1]["complete"])
        self.assertEqual(sum(e.get("code") == "missed" for e in self.log), 1)
        self.assertEqual(self.first.closed, [True])

    async def test_device_loss_is_not_silent(self):
        self.sources["them"][1](None)
        self.assertIsNotNone(self.session.missed_at)
        self.assertTrue(any(e.get("code") == "missed" for e in self.log))

    async def test_unplanned_disconnect(self):
        old = self.first.calls[0]
        old.fail = True
        self.send(101)
        await self.until(lambda: any(e.get("code") == "missed" for e in self.log))
        self.assertTrue(old.done)

    async def test_unsent_backlog_on_stop(self):
        self.next.offline = True
        self.unlock.set()
        self.first.calls[0].release.set()
        self.change(engine="next")
        await self.switched(self.next)
        await self.until(lambda: self.session.state == "reconnecting")
        self.session.missed_at = None  # only what happens from here on
        self.send(102)
        self.session.stop()
        await self.task
        self.assertFalse(self.log[-1]["complete"])

    async def test_deadline(self):
        with patch.object(core, "_DRAIN", .01):
            self.session.stop()
            await self.task
        self.assertFalse(self.log[-1]["complete"])
        self.assertTrue(any(e.get("code") == "missed" for e in self.log))

    async def test_account_per_engine_and_elapsed_time(self):
        self.next.info = replace(self.next.info, reports_sent=True)
        self.unlock.set()
        self.greet = False
        self.first.calls[0].release.set()
        self.change(engine="next", mode="transcribe")
        await self.switched(self.next)
        self.send(101)
        await self.until(lambda: self.next.calls and self.next.calls[0].blocks)
        self.next.calls[0].out.sent(1.25)
        self.assertAlmostEqual(self.session.usage()["seconds"], 1.35)
        self.assertAlmostEqual(self.session.usage()["cost"], .026)
        self.assertIn("duration", self.session.usage())

    async def test_ignored_source_hint_is_not_a_language_label(self):
        self.next.info = replace(self.next.info, source_modes=("transcribe",))
        self.unlock.set()
        self.change(engine="next", source="es")
        await self.switched(self.next)
        self.send(501)
        await self.until(lambda: self.next.calls and self.next.calls[0].blocks)
        out = self.next.calls[0].out
        out.text("source", "Hello")
        out.text("source", ".")
        out.turn("source", "a", "Hi", final=True)
        out.phrase(0, 1, "Goodbye")
        out.turn("source", "b", "Yes", final=True, lang="en")
        self.assertEqual([e.get("lang") for e in self.log if e["type"] == "segment"],
                         ["auto", "auto", "auto", "en"])
        self.assertEqual(next(e for e in self.log if e["type"] == "partial")["lang"], "auto")
        self.assertEqual(self.session.current["source"], "es")

    async def test_reported_audio_counts_uploads_only_even_during_drain(self):
        self.next.info = replace(self.next.info, reports_sent=True)
        self.unlock.set()
        self.greet = False
        self.first.calls[0].release.set()
        self.change(engine="next")
        await self.switched(self.next)
        for sample in range(200, 210):
            self.send(sample)
        await self.until(lambda: self.next.calls and len(self.next.calls[0].blocks) == 10)
        self.assertAlmostEqual(self.session.usage()["seconds"], .1)
        live = self.next.calls[0]
        live.out.sent(.4)
        self.session.stop()
        await self.until(lambda: live.drained)
        live.out.sent(.15)
        live.release.set()
        await self.task
        self.assertAlmostEqual(self.log[-1]["seconds"], .65)
        self.assertAlmostEqual(self.log[-1]["cost"], .0065)

    async def test_source_ignored(self):
        self.first.info = replace(self.first.info, source_modes=("transcribe",))
        self.change(source="es")
        await self.until(lambda: self.session.current["source"] == "es")
        self.assertFalse(self.first.calls[0].drained)
        self.assertEqual(len(self.first.calls), 1)


class SimpleOutput:
    def __init__(self, write):
        self.write = write

    def __call__(self, item):
        self.write(item)

    def broken(self):
        return False
