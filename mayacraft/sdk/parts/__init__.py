"""Parts library: discovers part modules in this package and builds the catalogue."""

from __future__ import annotations

import importlib as _importlib
import inspect as _inspect
import pkgutil as _pkgutil
from dataclasses import dataclass


@dataclass(frozen=True)
class PartInfo:
    """Catalogue metadata for one public part generator."""

    name: str
    signature: str
    summary: str
    examples: tuple[str, ...]


def _discover():
    functions = {}
    modules = sorted(_pkgutil.iter_modules(__path__, __name__ + "."), key=lambda m: m.name)
    for found in modules:
        if found.name.rsplit(".", 1)[-1].startswith("_"):
            continue
        module = _importlib.import_module(found.name)
        for name, function in _inspect.getmembers(module, _inspect.isfunction):
            if name.startswith("_") or function.__module__ != module.__name__:
                continue
            functions[name] = function
    return functions


def _section(doc: str, title: str) -> str:
    marker = title + ":"
    if marker not in doc:
        return ""
    return doc.split(marker, 1)[1].strip().split("\n\n", 1)[0]


def catalogue() -> list[PartInfo]:
    """List discovered part signatures, summaries and example calls, sorted by name."""
    entries = []
    for name, function in sorted(_discover().items()):
        doc = _inspect.getdoc(function) or ""
        entries.append(
            PartInfo(
                name=name,
                signature=str(_inspect.signature(function)),
                summary=doc.splitlines()[0] if doc else "",
                examples=tuple(
                    line.strip()
                    for line in _section(doc, "Example").splitlines()
                    if line.strip().startswith(f"parts.{name}(")
                ),
            )
        )
    return entries


globals().update(_discover())
