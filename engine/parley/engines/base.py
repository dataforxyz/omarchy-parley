"""The interface every engine implements. See docs/contract.md."""
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Protocol


class Chunk(bytes):
    """100 ms of audio that remembers when it was heard: `t` is the Unix time of its first sample."""

    t: float

    def __new__(cls, pcm, t):
        self = super().__new__(cls, pcm)
        self.t = t
        return self


@dataclass(frozen=True)
class EngineInfo:
    id: str
    label: str
    modes: tuple[str, ...]                 # "transcribe", "translate"
    cost_per_hour: dict[str, float | None]  # USD per hour of audio and track, by mode; None if free
    leaves_computer: bool                  # audio is sent to a third party
    sources: tuple[str, ...]               # BCP-47 codes, with "auto" first where detection works
    targets: tuple[str, ...]
    provider: str | None = None            # keyring account, e.g. "openai"; None needs no key
    rate: int = 24000                      # mono PCM16 sample rate the engine wants, 24000 or 16000
    notes: tuple[str, ...] = ()
    source_modes: tuple[str, ...] = ("transcribe", "translate")  # modes where `source` is used
    reports_sent: bool = False             # calls out.sent() instead of paying for all audio read


@dataclass(frozen=True)
class EngineConfig:
    mode: str
    source: str
    target: str
    track: str
    key: str | None = field(default=None, repr=False)


class EngineError(Exception):
    """`code` is one from docs/contract.md. A fatal error ends the session; others reconnect."""

    def __init__(self, code: str, detail: str = "", fatal: bool = False):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail, self.fatal = code, detail, fatal


class Output(Protocol):
    def ready(self) -> None:
        """The connection is up and audio is being understood."""

    def text(self, side: str, delta: str, lang: str | None = None) -> None:
        """Streaming text exactly as it arrived. The core joins, spaces and segments it."""

    def turn(self, side: str, turn: str, text: str, final: bool = False,
             lang: str | None = None, start: float | None = None,
             end: float | None = None) -> None:
        """The whole text so far of one provider turn, replacing what it said before.

        `turn` is the provider's id. The final text is authoritative, even when empty.
        Pass `start` and `end` together once the engine knows when the turn was spoken.
        """

    def phrase(self, start: float, end: float, source: str | None = None,
               target: str | None = None, lang: str | None = None) -> None:
        """A finished phrase. Source and target given together are saved as a matching pair."""

    def warning(self, code: str, detail: str = "") -> None:
        """A problem worth showing that does not stop this connection.

        "overloaded" when skipping audio to keep up, "missed" when speech may have been lost.
        """

    def sent(self, seconds: float) -> None:
        """Audio that was really uploaded, any added silence included. Only with `reports_sent`."""

    def handover(self) -> None:
        """This connection must end soon. The core ends `audio` here and starts another run()
        that continues from the very next chunk, while this one drains as usual."""


class Engine(Protocol):
    """May also define `async def aclose(self)` to release a loaded model. See docs/contract.md."""

    info: EngineInfo

    def available(self) -> str | None:
        """None when usable, else an error code such as "not-set-up". Fast, no network."""

    async def run(self, config: EngineConfig, audio: AsyncIterator[Chunk], out: Output) -> None:
        """One connection. `audio` yields 100 ms chunks in real time, silence included.

        When `audio` ends, flush, deliver the last words and return within 8 seconds.
        Raise EngineError on failure, including when the last words may not have arrived.
        Two runs of one track can overlap while one drains, so keep no state between runs.
        On cancellation, close at once and leave nothing running.
        """
