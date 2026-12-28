"""Word-by-word Spanish and English captions for whatever this computer is playing.

Streams to OpenAI's gpt-realtime-translate. Audio is never saved. The text goes to transcripts/.
"""
import argparse
import asyncio
import base64
import json
import os
import shutil
import signal
import sys
import textwrap
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import websockets

URL = "wss://api.openai.com/v1/realtime/translations?model=gpt-realtime-translate"
RATE = 24000
CHUNK = RATE // 10 * 2  # 100 ms of 16-bit mono
IDLE_SECONDS = 30  # stop sending (and paying) after this much total silence


async def default_monitor():
    p = await asyncio.create_subprocess_exec("pactl", "get-default-sink", stdout=asyncio.subprocess.PIPE)
    name = (await p.communicate())[0].decode().strip()
    return name and name + ".monitor"


class Captions:
    def __init__(self, args):
        self.args = args
        self.text = {"es": "", "en": ""}      # everything on screen
        self.pending = {"es": "", "en": ""}   # not written to the transcript yet
        self.block_start = self.last_delta = None
        self.last_by_lang = {}
        self.status = "connecting"
        self.audio = asyncio.Queue()
        self.stop = asyncio.Event()
        self.recorder = None
        self.events = []
        folder = Path(__file__).resolve().parent / "transcripts"
        folder.mkdir(exist_ok=True, mode=0o700)
        self.path = folder / f"{datetime.now():%Y-%m-%d_%H%M%S}.txt"
        self.log = open(self.path, "a", buffering=1)

    # --- audio in -----------------------------------------------------------
    async def record(self):
        while not self.stop.is_set():
            device = self.args.device or await default_monitor()
            self.recorder = p = await asyncio.create_subprocess_exec(
                "parec", f"--device={device}", "--format=s16le", f"--rate={RATE}", "--channels=1",
                "--latency-msec=50", "--client-name=live-translate", stdout=asyncio.subprocess.PIPE)
            follow = asyncio.create_task(self.follow_device(p, device))
            quiet = 0.0
            try:
                while True:
                    data = await p.stdout.readexactly(CHUNK)
                    loud = np.abs(np.frombuffer(data, np.int16)).max() > 30
                    quiet = 0.0 if loud else quiet + 0.1
                    if quiet < IDLE_SECONDS:
                        self.audio.put_nowait(data)
            except asyncio.IncompleteReadError:
                pass
            follow.cancel()
            await asyncio.sleep(0.3)

    async def follow_device(self, p, device):
        """Restart the recorder when the default output changes, e.g. headphones."""
        while not self.args.device:
            await asyncio.sleep(1.5)
            if await default_monitor() not in ("", device):
                p.terminate()
                return

    # --- OpenAI -------------------------------------------------------------
    async def stream(self):
        headers = {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY'].strip()}"}
        while not self.stop.is_set():
            try:
                async with websockets.connect(URL, additional_headers=headers, max_size=None) as ws:
                    await ws.send(json.dumps({"type": "session.update", "session": {"audio": {
                        "input": {"transcription": {"model": "gpt-realtime-whisper"}},
                        "output": {"language": "en"}}}}))
                    # After an outage, skip to the last few seconds instead of lagging behind.
                    while self.audio.qsize() > 50:
                        self.audio.get_nowait()
                    sender = asyncio.create_task(self.send(ws))
                    try:
                        await self.receive(ws)
                    finally:
                        sender.cancel()
            except websockets.InvalidStatus as e:
                self.status = f"OpenAI refused the connection: HTTP {e.response.status_code}"
                if e.response.status_code in (400, 401, 403, 404):
                    self.fatal = f"{self.status} {e.response.body[:300]!r}"
                    self.stop.set()
                    return
            except (OSError, websockets.WebSocketException) as e:
                self.status = f"reconnecting ({type(e).__name__})"
            if not self.stop.is_set():
                self.draw()
                await asyncio.sleep(1)

    fatal = None

    async def send(self, ws):
        stopping = asyncio.create_task(self.stop.wait())
        while not self.stop.is_set():
            get = asyncio.create_task(self.audio.get())
            await asyncio.wait({get, stopping}, return_when=asyncio.FIRST_COMPLETED)
            if get.done():
                await ws.send(json.dumps({"type": "session.input_audio_buffer.append",
                                          "audio": base64.b64encode(get.result()).decode()}))
        await ws.send(json.dumps({"type": "session.close"}))

    async def receive(self, ws):
        async for message in ws:
            e = json.loads(message)
            kind = e["type"]
            if kind == "session.updated":
                self.status = "listening"
                self.draw()
            elif kind == "session.output_transcript.delta":
                self.add("en", e["delta"])
            elif kind == "session.input_transcript.delta":
                self.add("es", e["delta"])
            elif kind == "error":
                self.status = "error: " + str(e["error"].get("message"))[:200]
                self.log.write(f"[{self.status}]\n")
                self.draw()
            elif kind == "session.closed":
                return

    # --- text out -----------------------------------------------------------
    def add(self, lang, delta):
        now = time.monotonic()
        if self.last_delta and now - self.last_delta > 2.5:
            self.flush()
            for k in self.text:
                self.text[k] = self.text[k].rstrip() + "\n"
        if self.block_start is None:
            self.block_start = (now, datetime.now())
        # After a pause the next word can arrive without its leading space.
        if (now - self.last_by_lang.get(lang, now) > 1 and delta[:1].isalnum()
                and self.text[lang][-1:].isalnum()):
            delta = " " + delta
        self.last_delta = self.last_by_lang[lang] = now
        self.text[lang] = (self.text[lang] + delta)[-4000:]
        self.pending[lang] += delta
        self.events.append((time.time(), lang, delta))
        self.draw()

    def flush(self):
        """Write finished text to the transcript in the same format as live.py."""
        if self.block_start:
            self.log.write(f"[{self.block_start[1]:%H:%M:%S}] Them\n"
                           f"ES: {self.pending['es'].strip()}\nEN: {self.pending['en'].strip()}\n\n")
        self.pending = {"es": "", "en": ""}
        self.block_start = None

    async def autosave(self):
        while True:
            await asyncio.sleep(0.5)
            if self.block_start:
                now = time.monotonic()
                sentence = self.pending["en"].rstrip().endswith((".", "?", "!"))
                age = now - self.block_start[0]
                if now - self.last_delta > 2 or (age > 8 and sentence) or age > 20:
                    self.flush()

    def draw(self):
        if not sys.stdout.isatty():
            return
        cols, rows = shutil.get_terminal_size()
        each = max(1, (rows - 3) // 2)

        def tail(text):
            lines = [w for part in text.split("\n") for w in textwrap.wrap(part, cols - 1)]
            return (lines[-each:] + [""] * each)[:each]

        out = [f"\033[2mEspañol · {self.status}\033[0m"]
        out += [f"\033[36m{line}\033[0m" for line in tail(self.text["es"])]
        out += ["\033[2m" + "─" * (cols - 1) + "\033[0m"]
        out += [f"\033[1;97m{line}\033[0m" for line in tail(self.text["en"])]
        sys.stdout.write("\033[?25l\033[H" + "\033[K\r\n".join(out) + "\033[J")
        sys.stdout.flush()

    async def run(self):
        loop = asyncio.get_running_loop()
        for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            loop.add_signal_handler(s, self.stop.set)
        if sys.stdout.isatty():
            sys.stdout.write("\033[2J")
        self.draw()
        record = asyncio.create_task(self.record())
        save = asyncio.create_task(self.autosave())
        stream = asyncio.create_task(self.stream())
        await self.stop.wait()
        # Let OpenAI finish the last words before leaving.
        await asyncio.wait({stream}, timeout=4)
        for t in (record, save, stream):
            t.cancel()
        self.flush()
        self.log.close()
        empty = self.path.stat().st_size == 0
        if empty:
            self.path.unlink()  # so the newest file is always a real conversation
        if self.recorder and self.recorder.returncode is None:
            self.recorder.terminate()
        if self.args.events:
            Path(self.args.events).write_text(json.dumps(self.events))
        try:
            print(f"\033[?25h\n{self.fatal or ('Nothing was said.' if empty else f'Saved: {self.path}')}", flush=True)
        except OSError:
            pass  # the window is already gone
        os._exit(1 if self.fatal else 0)


p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--device", help="capture this source instead of the default output")
p.add_argument("--events", help="write the arrival time of every word to this file")
args = p.parse_args()
if not os.environ.get("OPENAI_API_KEY", "").strip():
    sys.exit("OPENAI_API_KEY is not set")


async def main():
    await Captions(args).run()


asyncio.run(main())
