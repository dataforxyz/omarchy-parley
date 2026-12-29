"""Offline inference child. Run with -ISB and only the private wheels on sys.path."""

import ctypes
import json
import os
import signal
import sys
from pathlib import Path


# Intersection of Whisper language tokens and the M2M100 source vocabulary.
SOURCES = tuple("""af am ar az ba be bg bn br bs ca cs cy da de el en es et fa fi fr gl gu
ha he hi hr ht hu hy id is it ja ka kk km kn ko lb ln lo lt lv mg mk ml mn mr ms my ne nl
no oc pa pl ps pt ro ru sd si sk sl so sq sr su sv sw ta th tl tr uk ur uz vi yi yo zh""".split())
TARGETS = tuple(sorted((*SOURCES, *"ast ceb ff fy ga gd ig ilo jv lg or ss tn wo xh zu".split())))


def _parent_guard(parent):
    # Linux PR_SET_PDEATHSIG. Recheck after prctl to close the exec/startup race.
    if ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0) or os.getppid() != parent:
        raise SystemExit(1)


def _decoder():
    # Whisper vocabulary.txt uses GPT-2's reversible byte-to-printable-Unicode map.
    always = set(range(33, 127)) | set(range(161, 173)) | set(range(174, 256))
    mapping = {chr(i): i for i in always}
    others = (i for i in range(256) if i not in always)
    mapping.update((chr(256 + n), byte) for n, byte in enumerate(others))
    return mapping


class Models:
    def __init__(self, root, threads):
        import ctranslate2
        import numpy as np

        self.ct = ctranslate2
        self.np = np
        self.options = dict(device="cpu", compute_type="int8", inter_threads=1, intra_threads=threads)
        self.whisper = self.ct.models.Whisper(str(root / "small"), **self.options)
        with np.load(root / "small" / "mel_filters.npz") as filters:
            self.filters = filters["mel_80"]
        self.window = np.hanning(401)[:-1].astype("f")
        self.decoder = _decoder()
        self.mt = root / "mt"
        self.translator = None

    def _encode(self, pcm):
        np = self.np
        samples = np.frombuffer(pcm, "<i2").astype("f") / 32768
        # Reject clicks, very quiet audio and stationary noise that can slip
        # through the core's energy gate. Compare 20 ms frame powers.
        n = len(samples) // 320
        if n < 8:
            return None
        power = (samples[:n * 320].reshape(n, 320) ** 2).mean(axis=1)
        if (power > 0.003 ** 2).sum() < 6 or power.max() < 2 * power.mean():
            return None
        # Whisper log-mel frontend at 16 kHz. Six seconds cover a whole phrase
        # plus padding without paying for the usual 30 seconds on every pause.
        padded = np.pad(samples, (200, 96000 + 200 - len(samples)))
        frames = np.lib.stride_tricks.sliding_window_view(padded, 400)[:-1:160]
        spectrum = np.abs(np.fft.rfft(frames * self.window)) ** 2
        # Avoid NumPy's architecture-specific BLAS dispatch here. Its SVE
        # kernel produced invalid powers on an emulated ARM CPU.
        power = np.einsum("ij,kj->ik", self.filters, spectrum)
        mel = np.log10(np.maximum(power, 1e-10))
        normalized = (np.maximum(mel, mel.max() - 8) + 4) / 4
        features = self.ct.StorageView.from_array(np.ascontiguousarray(normalized[None]))
        return self.whisper.encode(features)

    def _speech(self, encoded, lang, task):
        prompt = ["<|startoftranscript|>", f"<|{lang}|>", f"<|{task}|>", "<|notimestamps|>"]
        result = self.whisper.generate(
            encoded, [prompt], beam_size=1, return_scores=True, return_no_speech_prob=True,
            max_length=96, no_repeat_ngram_size=4,
        )[0]
        tokens = result.sequences[0]
        if result.no_speech_prob > 0.6:
            return None
        if result.scores[0] < -1.0 or len(tokens) >= 90:
            return ""  # speech was likely present, but the guess is unsafe
        data = bytes(self.decoder[c] for token in tokens if not token.startswith("<|")
                     for c in token)
        return data.decode("utf-8", "replace").strip()

    def _translate(self, text, source, target):
        if self.translator is None:
            import sentencepiece

            self.tokenizer = sentencepiece.SentencePieceProcessor(
                model_file=str(self.mt / "sentencepiece.bpe.model"))
            self.translator = self.ct.Translator(str(self.mt), **self.options)
        tokens = [f"__{source}__", *self.tokenizer.encode(text, out_type=str), "</s>"]
        result = self.translator.translate_batch(
            [tokens], target_prefix=[[f"__{target}__"]], beam_size=1,
            max_decoding_length=96, no_repeat_ngram_size=4,
        )[0]
        return self.tokenizer.decode(result.hypotheses[0][1:]).strip() or None

    def infer(self, pcm, source, target, previous):
        encoded = self._encode(pcm)
        if encoded is None:
            return None
        if source == "auto":
            token, confidence = self.whisper.detect_language(encoded)[0][0]
            source = previous if previous and confidence < 0.7 else token[2:-2]
            if source not in SOURCES:
                return {"unsupported": True}
        text = self._speech(encoded, source, "transcribe")
        if text is None:
            return None
        if not text:
            return {"missed": True}
        translation = None
        if source == target:
            translation = text
        elif target == "en":
            translation = self._speech(encoded, source, "translate") or None
        elif target:
            translation = self._translate(text, source, target)
        return dict(source=text, target=translation, lang=source)


def main():
    _, parent, lib, models, threads = sys.argv
    _parent_guard(int(parent))
    os.nice(5)
    sys.path.append(lib)
    model = Models(Path(models), int(threads))
    print('{"ready":true}', flush=True)
    stream = sys.stdin.buffer
    while line := stream.readline(1024):
        header = json.loads(line)
        size = header.pop("bytes")
        if not 0 < size <= 6 * 32000 or size % 2:
            raise ValueError("Invalid audio size")
        pcm = stream.read(size)
        if len(pcm) != size:
            return
        print(json.dumps(model.infer(pcm, **header)), flush=True)


if __name__ == "__main__":
    main()
