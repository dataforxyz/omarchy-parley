"""Engines, one per file. Any module here that defines ENGINE is offered to the user."""
import importlib
import pkgutil

from .base import Engine, EngineError


def validate(info, mode, source, target):
    if (mode not in info.modes or
            (mode in info.source_modes and source not in info.sources) or
            (mode == "translate" and target not in info.targets)):
        raise EngineError("unsupported-language")


def load() -> dict[str, Engine]:
    found = {}
    for module in pkgutil.iter_modules(__path__):
        if module.name == "base" or module.name.startswith("_"):
            continue
        engine = getattr(importlib.import_module(f"{__name__}.{module.name}"), "ENGINE", None)
        if engine is not None:
            found[engine.info.id] = engine
    return found
