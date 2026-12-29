"""The real program, from sound to saved transcript, with only the provider faked."""
import json
import os
import select
import subprocess
import sys
import time
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TESTS / "core"))
from private_audio import PrivateAudio, terminate
from support import CLI

FIXTURE = TESTS / "fixtures/es-phone-call.wav"
KEY = "test-key-that-must-not-leak"


class Call(PrivateAudio, unittest.TestCase):
    def play(self, engine, mode="translate"):
        server = subprocess.Popen([sys.executable, TESTS / "cloud/fake.py"], stdout=subprocess.PIPE, text=True)
        self.addCleanup(server.stdout.close)
        self.addCleanup(terminate, server)
        base = f"http://127.0.0.1:{int(server.stdout.readline())}"
        os.environ.update(PARLEY_OPENAI_BASE=base, PARLEY_GOOGLE_BASE=base)
        self.script("secret-tool", f"echo {KEY}")
        self.proc = subprocess.Popen(
            [CLI, "listen", "--json", "--engine", engine, "--mode", mode, "--source", "auto", "--target", "en"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        for file in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            self.addCleanup(file.close)
        self.addCleanup(terminate, self.proc)
        seen = []
        while not seen or seen[-1].get("state") != "listening":
            self.assertTrue(select.select([self.proc.stdout], [], [], 30)[0], seen)
            line = self.proc.stdout.readline()
            self.assertTrue(line, seen)
            seen.append(json.loads(line))
        started = time.time()
        subprocess.run(["paplay", "--device=a", str(FIXTURE)], check=True, timeout=90)
        tail = subprocess.run([CLI, "tail", "--json"], capture_output=True, text=True, timeout=30)
        self.assertTrue(json.loads(tail.stdout)["live"])
        self.assertTrue(json.loads(tail.stdout)["segments"])
        time.sleep(1)  # the last words are still in the recorder
        self.proc.stdin.write(b'{"cmd":"stop"}\n')
        output, errors = self.proc.communicate(timeout=60)
        self.assertEqual((self.proc.returncode, errors), (0, b""))
        seen += [json.loads(line) for line in output.splitlines()]
        self.assertFalse([e for e in seen if e["type"] == "error"])
        self.assertNotIn(KEY, json.dumps(seen))
        first = next(e["t"] for e in seen if e["type"] in ("partial", "segment")) - started
        end = seen[-1]
        self.assertEqual((end["type"], end["reason"], end["saved"]), ("session.ended", "stopped", True))
        self.assertGreater(end["duration"], 27)
        self.assertTrue(end["complete"])
        self.assertGreater(end["cost"], 0)
        # Speech runs to the end of the recording, so the last caption must too.
        self.assertGreater(max(e["end"] for e in seen if e["type"] == "segment") - started, 27)
        folder = Path(seen[0]["path"])
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["events.jsonl", "transcript.txt"])
        self.assertNotIn(KEY, (folder / "events.jsonl").read_text())
        text = {side: " ".join(e["text"] for e in seen if e["type"] == "segment" and e["side"] == side)
                for side in ("source", "target")}
        return text, first, (folder / "transcript.txt").read_text()

    def check(self, engine, first_words):
        text, first, transcript = self.play(engine)
        for word in ("contrato", "quince de enero", "treinta por ciento"):
            self.assertIn(word, text["source"])
        for word in ("contract", "January fifteenth", "thirty percent"):
            self.assertIn(word, text["target"])
        self.assertIn("prefer forty", text["target"][-40:])  # nothing lost while stopping
        self.assertLess(first, first_words)
        self.assertIn("Them · Translation (en)", transcript)

    def test_openai_live(self):
        self.check("openai-live", 5)

    def test_google_live(self):
        self.check("google-live", 5)

    def test_openai_phrases(self):
        self.check("openai-phrases", 14)

    def test_transcribe_only(self):
        text, first, transcript = self.play("openai-live", "transcribe")
        self.assertIn("quince de enero", text["source"])
        self.assertIn("cuarenta", text["source"][-20:])
        self.assertEqual(text["target"], "")
        self.assertLess(first, 5)


if __name__ == "__main__":
    unittest.main()
