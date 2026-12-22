"""Palette id syntax: parses and formats `name[key=value,...]` block ids."""

from __future__ import annotations

import re
from dataclasses import dataclass

_ID_RE = re.compile(r"^([a-z0-9_]+)(?:\[(.*)\])?$")
_TOKEN_RE = re.compile(r"^[a-z0-9_]+$")


@dataclass(frozen=True)
class BlockId:
    """A Java-style block name with optional properties sorted by key."""

    name: str
    props: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "props", tuple(sorted(self.props)))

    def __str__(self) -> str:
        if not self.props:
            return self.name
        inner = ",".join(f"{key}={value}" for key, value in self.props)
        return f"{self.name}[{inner}]"


def parse_id(s: str) -> BlockId:
    """Parse name[key=value,...]; reject malformed ids or duplicate keys and sort properties."""
    match = _ID_RE.match(s.strip())
    if match is None:
        raise ValueError(f"malformed palette id {s!r}: expected 'name' or 'name[key=value,...]'")
    name, inner = match.group(1), match.group(2)
    if inner is None or not inner.strip():
        return BlockId(name)
    props: dict[str, str] = {}
    for part in inner.split(","):
        key, value = _parse_prop(part, s)
        if key in props:
            raise ValueError(f"palette id {s!r} repeats property {key!r}")
        props[key] = value
    return BlockId(name, tuple(props.items()))


def _parse_prop(part: str, s: str) -> tuple[str, str]:
    key, sep, value = (piece.strip() for piece in part.partition("="))
    if not sep or not _TOKEN_RE.match(key) or not _TOKEN_RE.match(value):
        raise ValueError(f"malformed property {part.strip()!r} in palette id {s!r}")
    return key, value
