"""Isolated, single-threaded offline diarization of one already-open recording."""

import array
import errno
import json
import math
import os
import re
import sys
from pathlib import Path

RATE = 16000
HEADER = 44


def windows(fd, frames):
    """Yield disjoint 8 s intervals, each with up to 1 s of context at each end."""
    # Anchor windows to the sample clock, so filesystem allocation boundaries
    # and copying a sparse WAV to a dense file cannot change the result.
    step = 8 * RATE
    left = 0
    while left < frames:
        try:
            data = os.lseek(fd, HEADER + 2 * left, os.SEEK_DATA)
            left = (data - HEADER) // (2 * step) * step
        except OSError as exc:
            if exc.errno == errno.ENXIO:
                break
            if exc.errno != errno.EINVAL:
                raise
            # Without SEEK_DATA fall back to bounded sequential reads.
        right = min(frames, left + step)
        offset = max(0, left - RATE)
        size = (min(frames, right + RATE) - offset) * 2
        raw = os.pread(fd, size, HEADER + offset * 2)
        if len(raw) != size:
            raise ValueError("Recording was cut short")
        yield left, right, offset, raw
        left = right


def _unit(vector):
    length = math.hypot(*vector)
    if length and math.isfinite(length):
        return [x / length for x in vector]


class Voice:
    """A duration-weighted voice centroid, without retaining audio or a vector per turn."""

    def __init__(self, vector, start, end):
        self.center = vector
        self.weight = end - start
        self.turns = [(start, end)]

    def absorb(self, other):
        self.center = _unit([x * self.weight + y * other.weight
                             for x, y in zip(self.center, other.center)]) or self.center
        self.weight += other.weight
        self.turns.extend(other.turns)


def _merge_closest(voices, minimum):
    score, a, b = max((math.sumprod(u.center, v.center), i, j)
                      for i, u in enumerate(voices) for j, v in enumerate(voices[:i]))
    if score < minimum:
        return False
    voices[b].absorb(voices.pop(a))
    return True


def _assign(voices, voice, count):
    # Keep provisional clusters for uncertain turns. The final merge can join
    # them after more speech. Bound the bank even on a multi-hour, noisy call.
    score, nearest = max(((math.sumprod(v.center, voice.center), i)
                          for i, v in enumerate(voices)), default=(-1, None))
    if len(voices) >= count and score >= 0.45:
        voices[nearest].absorb(voice)
    else:
        voices.append(voice)
        if len(voices) > 32:
            _merge_closest(voices, -2)


def _finish(voices, count):
    while len(voices) > max(1, count):
        if not _merge_closest(voices, -2 if count else 0.37):
            break
    turns = []
    voices.sort(key=lambda v: min(v.turns))
    for index, voice in enumerate(voices, 1):
        merged = []
        for start, end in sorted(voice.turns):
            if merged and start <= merged[-1][1] + 0.12:
                merged[-1][1] = max(end, merged[-1][1])
            else:
                merged.append([start, end, index])
        turns.extend(merged)
    return sorted(turns)


def _regions(raw, turns):
    # Never let the neural detector bridge a recording hole or a muted mic.
    # Split before extracting a voice, since the next speaker can be different.
    # Keep only gaps of at least 300 ms. Shorter zero runs are common in PCM.
    gaps = [m for m in re.finditer(rb"\x00{32,}", raw) if m.end() - m.start() >= 9600]
    for turn in turns:
        start = max(0, round(turn.start * RATE))
        end = min(len(raw) // 2, round(turn.end * RATE))
        for gap in gaps:
            if gap.start() >= end * 2:
                break
            if gap.end() > start * 2:
                if gap.start() // 2 > start:
                    yield start, gap.start() // 2
                start = (gap.end() + 1) // 2
        if end > start:
            yield start, end


class Analyzer:
    def __init__(self, models, single):
        import sherpa_onnx as sherpa

        # A single pyannote window gives local speech turns, including overlaps.
        # Its speaker indices are only valid within that window.
        segmentation = sherpa.OfflineSpeakerSegmentationPyannoteModelConfig(
            model=str(models / "segmentation.onnx"))
        embedding = sherpa.SpeakerEmbeddingExtractorConfig(
            model=str(models / "speaker.onnx"), num_threads=1)
        config = sherpa.OfflineSpeakerDiarizationConfig(
            segmentation=sherpa.OfflineSpeakerSegmentationModelConfig(
                pyannote=segmentation, num_threads=1),
            embedding=embedding, clustering=sherpa.FastClusteringConfig(threshold=0.5),
            min_duration_on=0.17, min_duration_off=0.15)
        self.detector = sherpa.OfflineSpeakerDiarization(config)
        self.extractor = None if single else sherpa.SpeakerEmbeddingExtractor(embedding)

    def turns(self, raw):
        audio = array.array("f", (x / 32768 for x in memoryview(raw).cast("h")))
        detected = self.detector.process(audio).sort_by_start_time()
        for start, end in _regions(raw, detected):
            if end - start < RATE // 6:
                continue
            vector = [1.0]
            if self.extractor:
                stream = self.extractor.create_stream()
                stream.accept_waveform(RATE, audio[start:end])
                if not self.extractor.is_ready(stream):
                    continue
                vector = _unit(self.extractor.compute(stream))
            if vector:
                yield start, end, vector


def analyze(fd, frames, count, analyzer, progress):
    voices = []
    for left, right, offset, raw in windows(fd, frames):
        if raw.strip(b"\0"):
            for first, last, vector in analyzer.turns(raw):
                start = max(left, offset + first)
                end = min(right, offset + last)
                if end > start:
                    _assign(voices, Voice(vector, start / RATE, end / RATE), count)
        progress(right / RATE)
    return _finish(voices, count)


def main():
    _, parent, lib, models, fd, frames, count = sys.argv
    sys.path.insert(0, str(Path(__file__).parent))
    from local_worker import _parent_guard

    _parent_guard(int(parent))
    os.nice(8)
    sys.path.append(lib)
    analyzer = Analyzer(Path(models), int(count) == 1)
    result = analyze(int(fd), int(frames), int(count), analyzer,
                     lambda seconds: print(seconds, flush=True))
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
