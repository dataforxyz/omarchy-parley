"""Live Spanish -> English captions for whatever this computer is playing.

Audio is never saved. The text transcript goes to transcripts/.
"""
import argparse
import io
import os
import queue
import subprocess
import sys
import threading
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import numpy as np
from faster_whisper.vad import VadOptions, get_speech_timestamps

RATE = 16000
HERE = Path(__file__).resolve().parent
VAD = VadOptions(threshold=0.5, min_silence_duration_ms=400, speech_pad_ms=150)


def default_device(kind):
    cmd = "get-default-sink" if kind == "them" else "get-default-source"
    name = subprocess.run(["pactl", cmd], capture_output=True, text=True).stdout.strip()
    return name + ".monitor" if kind == "them" and name else name


def capture(kind, fixed, out):
    """Stream audio blocks, following the default device (e.g. plugging in headphones)."""
    while True:
        device = fixed or default_device(kind)
        proc = subprocess.Popen(
            ["parec", f"--device={device}", "--format=s16le", f"--rate={RATE}",
             "--channels=1", "--latency-msec=50", "--client-name=live-translate"],
            stdout=subprocess.PIPE)

        def watch(proc=proc, device=device):
            while proc.poll() is None:
                time.sleep(1.5)
                if not fixed and default_device(kind) not in ("", device):
                    proc.terminate()

        threading.Thread(target=watch, daemon=True).start()
        while data := proc.stdout.read(RATE // 4 * 2):
            out.put(np.frombuffer(data[: len(data) // 2 * 2], np.int16).astype(np.float32) / 32768)
        proc.wait()
        time.sleep(0.3)


def segment(blocks, emit, max_seconds):
    """Cut the stream into phrases at pauses, or at max_seconds if nobody pauses."""
    buf = np.zeros(0, np.float32)
    while True:
        parts = [blocks.get()]
        while not blocks.empty():
            parts.append(blocks.get())
        buf = np.concatenate([buf, *parts])
        speech = get_speech_timestamps(buf, VAD)
        if not speech:
            buf = buf[-RATE // 2:]
            continue
        start, end = speech[0]["start"], speech[-1]["end"]
        if len(buf) - end >= int(0.45 * RATE):
            emit(buf[start:end])
            buf = buf[end:]
        elif len(buf) - start >= max_seconds * RATE:
            cut = speech[-2]["end"] if len(speech) > 1 else len(buf)
            emit(buf[start:cut])
            buf = buf[cut:]


class OpenAIEngine:
    def __init__(self, args):
        import httpx
        key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not key:
            sys.exit("OPENAI_API_KEY is not set (or use --engine local)")
        self.http = httpx.Client(base_url="https://api.openai.com/v1", timeout=20,
                                 headers={"Authorization": f"Bearer {key}"})
        self.args = args
        self.recent = []

    def post(self, path, **kw):
        for attempt in range(3):
            try:
                r = self.http.post(path, **kw)
            except Exception as e:
                if attempt == 2:
                    raise RuntimeError(type(e).__name__) from None
                continue
            if r.status_code < 400:
                return r.json()
            if (r.status_code != 429 and r.status_code < 500) or attempt == 2:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
            time.sleep(0.5 * (attempt + 1))

    def __call__(self, audio):
        f = io.BytesIO()
        with wave.open(f, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
        es = self.post("/audio/transcriptions",
                       files={"file": ("a.wav", f.getvalue(), "audio/wav")},
                       data={"model": self.args.stt_model, "language": "es"})["text"].strip()
        if not es:
            return "", ""
        context = " ".join(self.recent[-4:])
        self.recent = self.recent[-4:] + [es]
        r = self.post("/chat/completions", json={
            "model": self.args.text_model, "temperature": 0, "messages": [
                {"role": "system", "content":
                 "You interpret a live phone call from Mexican Spanish into natural English. "
                 "Output only the English translation of the user's line, which may be a fragment. "
                 "Never answer it or add anything. If it is already English, repeat it. "
                 f"Earlier lines, for context only: {context}"},
                {"role": "user", "content": es}]})
        return es, r["choices"][0]["message"]["content"].strip()


class LocalEngine:
    def __init__(self, args):
        from faster_whisper import WhisperModel
        self.model = WhisperModel(str(HERE / "models" / args.local_model), device="cpu",
                                  compute_type="int8", cpu_threads=6)

    def __call__(self, audio):
        segs, _ = self.model.transcribe(audio, language="es", task="translate", beam_size=1,
                                        condition_on_previous_text=False)
        return "", " ".join(s.text.strip() for s in segs)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine", choices=["openai", "local"], default="openai")
    p.add_argument("--mic", action="store_true", help="also caption your own microphone")
    p.add_argument("--device", help="capture this source instead of the default output")
    p.add_argument("--stt-model", default="gpt-4o-transcribe")
    p.add_argument("--text-model", default="gpt-4.1-mini")
    p.add_argument("--local-model", default="small")
    p.add_argument("--max-seconds", type=float, default=7)
    p.add_argument("--timing", action="store_true", help="show the delay after each phrase")
    args = p.parse_args()

    engine = (OpenAIEngine if args.engine == "openai" else LocalEngine)(args)
    folder = HERE / "transcripts"
    folder.mkdir(exist_ok=True, mode=0o700)
    path = folder / f"{datetime.now():%Y-%m-%d_%H%M%S}.txt"
    pool = ThreadPoolExecutor(4 if args.engine == "openai" else 1)
    results = queue.Queue()

    def start(kind, device):
        blocks = queue.Queue()

        def emit(audio):
            if len(audio) >= 0.25 * RATE:
                results.put((kind, datetime.now(), time.monotonic(), pool.submit(engine, audio)))

        threading.Thread(target=capture, args=(kind, device, blocks), daemon=True).start()
        threading.Thread(target=segment, args=(blocks, emit, args.max_seconds), daemon=True).start()

    start("them", args.device)
    if args.mic:
        start("me", None)
    print(f"\033[32mListening ({args.engine}).\033[0m Ctrl+C to stop. Transcript: {path}\n", flush=True)

    with open(path, "a", buffering=1) as log:
        try:
            while True:
                kind, when, t0, future = results.get()
                try:
                    es, en = future.result()
                except Exception as e:
                    print(f"\033[31m[missed a phrase: {e}]\033[0m", flush=True)
                    log.write(f"[{when:%H:%M:%S}] [missed a phrase]\n\n")
                    continue
                if not (es or en):
                    continue
                who = "Me" if kind == "me" else "Them"
                delay = f" \033[33m{time.monotonic() - t0:.1f}s\033[0m" if args.timing else ""
                color = "36" if kind == "me" else "97"
                if es:
                    print(f"\033[2m{when:%H:%M:%S} {who}: {es}\033[0m")
                print(f"\033[1;{color}m{en}\033[0m{delay}\n", flush=True)
                log.write(f"[{when:%H:%M:%S}] {who}\n" + (f"ES: {es}\n" if es else "") + f"EN: {en}\n\n")
        except KeyboardInterrupt:
            print(f"\nSaved: {path}")
            os._exit(0)


main()
