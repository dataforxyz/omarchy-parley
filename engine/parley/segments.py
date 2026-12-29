"""Turn independent source and target deltas into replaceable, then final, text."""
import re
from dataclasses import dataclass

from . import clock
from .engines.base import EngineConfig

_END = re.compile(r"""[.!?。？！؟]+["'”’»」』)]*""")
_ABBR = re.compile(
    r"(?i)\b(?:dr|mr|mrs|ms|sr|sra|srta|prof|st|etc|jr|vs|no|pág|ud|uds|[a-z])\.$"
)
_UNSPACED = re.compile(r"[\u0e00-\u0eff\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af]")

_LONGEST = 4000


def _boundary(text):
    for match in _END.finditer(text):
        end = match.end()
        if match.group() == ".":
            # A token may stop at the decimal point, before the next digit.
            if end < len(text) and text[end].isalnum():
                continue
            if end == len(text) and text[end - 2:end - 1].isdigit():
                continue
            if _ABBR.search(text[:end]):
                continue
        return end
    return None


def _pieces(text):
    """Readers refuse very long texts, so cut one rather than lose it."""
    while len(text) > _LONGEST:
        cut = text.rfind(" ", 1, _LONGEST) if " " in text[1:_LONGEST] else _LONGEST
        yield text[:cut]
        text = text[cut:].lstrip()
    yield text


def _needs_space(left, right, lang):
    if lang.split("-")[0].lower() in {"ja", "zh", "th", "lo", "yue"}:
        return False
    return left.isalnum() and right.isalnum() and not _UNSPACED.search(left + right)


@dataclass
class _Stream:
    lang: str
    text: str = ""
    seg: int = 0
    start: float = 0
    end: float = 0
    opened: float = 0
    last: float = 0


class Segments:
    """One Output per connection. Both counters are shared for the entire session."""

    def __init__(self, config: EngineConfig, emit, ready, seg_ids, pair_ids,
                 warning=None, handover=None, sent=None):
        self.track = config.track
        self.emit = emit
        self.ready = ready
        self.warning = warning
        self.handover = handover
        self.sent = sent
        self.turns = {}
        self.seg_ids = seg_ids
        self.pair_ids = pair_ids
        self.streams = {"source": _Stream(config.source), "target": _Stream(config.target)}
        self.first = self.cursor = self.end = None

    def heard(self, start, end):
        # Without word-level timestamps our best estimate is the most recent
        # audio consumed by this connection, including while it drains.
        if self.first is None:
            self.first = start
        self.cursor, self.end = start, end

    def _finish(self, side, stream):
        if stream.text.strip():
            for number, text in enumerate(_pieces(stream.text.strip())):
                self.emit("segment", seg=next(self.seg_ids) if number else stream.seg,
                          track=self.track, side=side, text=text,
                          start=stream.start, end=stream.end, lang=stream.lang)
        stream.text = ""

    def flush(self, *, due_only=False):
        now = clock.now()
        for side, stream in self.streams.items():
            if not due_only or now - stream.last >= 2 or now - stream.opened >= 20:
                self._finish(side, stream)

        if not due_only:
            for (side, _), stream in self.turns.items():
                self._finish(side, stream)
            self.turns.clear()

    def turn(self, side, turn, text, final=False, lang=None, start=None, end=None):
        key = (side, turn)
        now = clock.now()
        if key not in self.turns:
            if not text.strip():
                return
            self.turns[key] = _Stream(self.streams[side].lang, seg=next(self.seg_ids),
                                      start=now if self.cursor is None else self.cursor)
        stream = self.turns[key]
        stream.lang = lang or stream.lang
        stream.text = text.strip()
        stream.end = now if self.end is None else self.end
        if start is not None:
            stream.start, stream.end = start, end
        if final and stream.text:
            self._finish(side, stream)
        else:
            # An empty revision withdraws an earlier partial without saving it.
            self.emit("partial", seg=stream.seg, track=self.track, side=side,
                      start=stream.start, lang=stream.lang, text=stream.text[-_LONGEST:])
        if final:
            del self.turns[key]

    def text(self, side: str, delta: str, lang: str | None = None):
        if not delta:
            return
        self.flush(due_only=True)
        now = clock.now()
        stream = self.streams[side]
        if lang:
            stream.lang = lang
        if (stream.text and now - stream.last > 1
                and _needs_space(stream.text[-1], delta[0], stream.lang)):
            delta = " " + delta
        while delta:
            if not stream.text:
                delta = delta.lstrip()
                if not delta:
                    return
                stream.seg = next(self.seg_ids)
                stream.opened = now
                stream.start = now if self.cursor is None else self.cursor
            stream.text += delta
            stream.last = now
            stream.end = now if self.end is None else self.end
            cut = _boundary(stream.text)
            if cut is None:
                self.emit("partial", seg=stream.seg, track=self.track, side=side,
                          start=stream.start, lang=stream.lang, text=stream.text.rstrip()[-_LONGEST:])
                return
            stream.text, delta = stream.text[:cut], stream.text[cut:]
            self._finish(side, stream)

    def phrase(self, start: float, end: float, source: str | None = None,
               target: str | None = None, lang: str | None = None):
        if self.first is not None:
            start = min(self.end, max(self.first, start))
            end = min(self.end, max(start, end))
        texts = {"source": (source or "").strip(), "target": (target or "").strip()}
        pair = {"pair": next(self.pair_ids)} if all(texts.values()) else {}
        for side, text in texts.items():
            if text:
                language = lang if side == "source" and lang else self.streams[side].lang
                for piece in _pieces(text):
                    self.emit("segment", seg=next(self.seg_ids), track=self.track,
                              side=side, text=piece, start=start, end=end, lang=language, **pair)
