"""The interface every engine implements. See docs/contract.md."""
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Protocol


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
    rate: int = 24000                      # mono PCM16 sample rate the engine wants
    notes: tuple[str, ...] = ()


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

    def phrase(self, start: float, end: float, source: str | None = None,
               target: str | None = None, lang: str | None = None) -> None:
        """A finished phrase. Source and target given together are saved as a matching pair."""

    def warning(self, code: str, detail: str = "") -> None:
        """A problem worth showing that does not stop this connection, such as "overloaded"."""


class Engine(Protocol):
    """May also define `async def aclose(self)` to release a loaded model. See docs/contract.md."""

    info: EngineInfo

    def available(self) -> str | None:
        """None when usable, else an error code such as "not-set-up". Fast, no network."""

    async def run(self, config: EngineConfig, audio: AsyncIterator[bytes], out: Output) -> None:
        """One connection. `audio` yields 100 ms chunks in real time, silence included.

        When `audio` ends, flush, deliver the last words and return within 8 seconds.
        Raise EngineError on failure. On cancellation, close at once and leave nothing running.
        """
