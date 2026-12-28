"""Engines, one per file. Any module here that defines ENGINE is offered to the user."""
import importlib
import pkgutil

from .base import Engine


def load() -> dict[str, Engine]:
    found = {}
    for module in pkgutil.iter_modules(__path__):
        if module.name == "base" or module.name.startswith("_"):
            continue
        engine = getattr(importlib.import_module(f"{__name__}.{module.name}"), "ENGINE", None)
        if engine is not None:
            found[engine.info.id] = engine
    return found
