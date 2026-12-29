"""Relate offline speech intervals to captions and earlier speaker labels."""

import bisect
import collections
import math


class Timeline:
    def __init__(self, turns):
        self.turns = turns
        self.ends = []
        self.starts = []
        self.stops = []
        for turn in turns:
            start, end = turn["start"], turn["end"]
            self.ends.append(max(end, self.ends[-1]) if self.ends else end)
            # Only pauses give us timing anchors. A speaker change need not
            # coincide with the provider sending a new piece of text.
            if self.stops and start <= self.stops[-1] + 0.3:
                self.stops[-1] = max(end, self.stops[-1])
            else:
                self.starts.append(start)
                self.stops.append(end)

    def overlap(self, start, end):
        hits = collections.Counter()
        for i in range(bisect.bisect_right(self.ends, start), len(self.turns)):
            turn = self.turns[i]
            if turn["start"] >= end:
                break
            hits[turn["speaker"]] += max(0, min(end, turn["end"]) - max(start, turn["start"]))
        return hits

    def winner(self, start, end):
        hits = self.overlap(start, end)
        if hits:
            who, seconds = hits.most_common(1)[0]
            # Require substantial coverage and a clear majority even when two
            # voices overlap. Never assign a caption on a tie.
            if seconds >= 0.55 * (end - start) and seconds >= 0.75 * hits.total():
                return who

    @staticmethod
    def _near(points, when):
        i = bisect.bisect_left(points, when)
        distance = min(abs(points[min(i, len(points) - 1)] - when),
                       abs(points[max(0, i - 1)] - when))
        return max(0, 1 - distance / 0.8)

    def delays(self, segments):
        """Fit one lag per track, provider and side, retaining competing fits."""
        if not self.starts or len(segments) < 2:
            return ()
        sample = segments[::max(1, len(segments) // 200)]
        scores = {}
        for tick in range(1, 31):
            lag = tick * 0.2
            score = 0
            for _, first, last in sample:
                # An instantaneous final usually marks the end of an utterance.
                stop = self._near(self.stops, last - lag)
                if last - first < 0.2:
                    score += stop
                else:
                    score += (self._near(self.starts, first - lag) + stop) / 2
            scores[lag] = score / len(sample)
        best = max(scores.values())
        if best < 0.4:
            return ()
        # Do not break a tie by choosing the shortest lag. The speaker has
        # to agree across plausible offsets, including modest timing jitter.
        return {lag + jitter for lag, score in scores.items() if score >= best - 0.08
                for jitter in (-0.25, 0, 0.25)}


def match(tracks, segments, changes):
    timelines = {track: Timeline(turns) for track, turns in tracks.items()}
    changes = sorted(changes)
    delayed = collections.defaultdict(list)
    matches = {}
    for seg, track, side, first, last, paired in segments:
        if track not in timelines or not (math.isfinite(first) and 0 <= last - first <= 30):
            continue
        change = bisect.bisect_right(changes, first, key=lambda change: change[0]) - 1
        engine = changes[change][1] if change >= 0 else ""
        if not paired and engine not in ("local", "openai-phrases"):
            delayed[track, side, engine].append((seg, first, last))
        elif last > first:
            if speaker := timelines[track].winner(first, last):
                matches[str(seg)] = speaker

    for (track, _, _), group in delayed.items():
        timeline = timelines[track]
        delays = timeline.delays(group)
        for seg, first, last in group:
            first = min(first, last - 0.75)
            votes = collections.Counter(timeline.winner(first - lag, last - lag) for lag in delays)
            # Jitter can push a short caption into silence. Allow some missing
            # votes but never accept competing voices.
            votes.pop(None, None)
            if len(votes) == 1 and votes.total() >= 2 * len(delays) / 3:
                matches[str(seg)] = next(iter(votes))
    return matches


def retain_names(old, tracks):
    """Keep a name only on a unique, two-way match on the same recording."""
    names = {}
    for track, new_turns in tracks.items():
        timeline = Timeline(new_turns)
        lengths = collections.Counter()
        for turn in new_turns:
            lengths[turn["speaker"]] += turn["end"] - turn["start"]
        shared = collections.defaultdict(collections.Counter)
        previous = collections.Counter()
        for turn in old["tracks"].get(track, ()):
            who = str(turn["speaker"])
            previous[who] += turn["end"] - turn["start"]
            shared[who].update(timeline.overlap(turn["start"], turn["end"]))
        for who, name in old["names"].items():
            candidates = [new for new, duration in shared[who].items()
                          if duration >= max(0.6, 0.75 * previous[who], 0.75 * lengths[new])]
            if len(candidates) == 1:
                new = candidates[0]
                if all(other == who or times[new] < 0.25 * lengths[new]
                       for other, times in shared.items()):
                    names[str(new)] = name
    return names
