"""Block palette: loads the per-family JSON files and looks blocks up by id or tag."""

from __future__ import annotations

import itertools
import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mayacraft.palette.ids import BlockId, parse_id

__all__ = ["BlockId", "Palette", "PaletteEntry", "PropMap", "load_palette", "parse_id"]

DATA_DIR = Path(__file__).parent / "data"

StateValue = str | int | bool


@dataclass(frozen=True)
class PropMap:
    """Map Java property values to Bedrock states or NBT; the first value is the default."""

    state: str
    values: dict[str, StateValue]
    nbt: bool = False

    @property
    def default(self) -> str:
        """The Java value used when an id omits this property, e.g. `"bottom"` for a slab."""
        return next(iter(self.values))


@dataclass(frozen=True)
class PaletteEntry:
    """One block definition: Bedrock name, fixed states, properties, tags and colour."""

    id: str
    bedrock: str
    states: dict[str, StateValue]
    props: dict[str, PropMap]
    tags: tuple[str, ...]
    color: tuple[int, int, int] | None = None
    source: str = ""

    def variants(self) -> Iterator[str]:
        """Yield canonical property combinations, or the bare id if there are no properties."""
        keys = sorted(self.props)
        for values in itertools.product(*(self.props[key].values for key in keys)):
            yield str(BlockId(self.id, tuple(zip(keys, values, strict=True))))


class Palette:
    """Look up palette ids/tags and resolve them to Bedrock states and block-entity tags."""

    def __init__(self, entries: list[PaletteEntry]) -> None:
        self._entries: dict[str, PaletteEntry] = {}
        for entry in entries:
            if entry.id in self._entries:
                first = self._entries[entry.id].source
                raise ValueError(
                    f"palette id {entry.id!r} defined twice: {first} and {entry.source}"
                )
            self._entries[entry.id] = entry

    def __len__(self) -> int:
        return len(self._entries)

    def __iter__(self) -> Iterator[PaletteEntry]:
        """Iterate over entries sorted by id."""
        return iter(sorted(self._entries.values(), key=lambda e: e.id))

    def __contains__(self, block: object) -> bool:
        name = block.name if isinstance(block, BlockId) else str(block)
        return name in self._entries

    def get(self, block: str | BlockId) -> PaletteEntry:
        """Return the named entry, ignoring id properties; raise ValueError for an unknown id."""
        bid = parse_id(block) if isinstance(block, str) else block
        try:
            return self._entries[bid.name]
        except KeyError:
            raise ValueError(f"unknown palette id {bid.name!r}") from None

    def resolve(self, block: str | BlockId) -> tuple[str, dict[str, StateValue]]:
        """Resolve to Bedrock name/states with defaults; reject unknown ids, properties or values.

        `palette.resolve("oak_log[axis=x]")` -> ("minecraft:oak_log", {"pillar_axis": "x"}).
        """
        bid = parse_id(block) if isinstance(block, str) else block
        entry = self.get(bid)
        states = dict(entry.states)
        for prop, value in self._values(bid, entry):
            if not prop.nbt:
                states[prop.state] = value
        return entry.bedrock, states

    def nbt(self, block: str | BlockId) -> dict[str, StateValue]:
        """Return block-entity tags (usually empty), validating the id as resolve does."""
        bid = parse_id(block) if isinstance(block, str) else block
        return {p.state: v for p, v in self._values(bid, self.get(bid)) if p.nbt}

    @staticmethod
    def _values(bid: BlockId, entry: PaletteEntry) -> Iterator[tuple[PropMap, StateValue]]:
        given = dict(bid.props)
        unknown = sorted(set(given) - set(entry.props))
        if unknown:
            allowed = ", ".join(sorted(entry.props)) or "none"
            raise ValueError(
                f"palette id {str(bid)!r}: unknown properties {unknown}; allowed: {allowed}"
            )
        for key, prop in entry.props.items():
            value = given.get(key, prop.default)
            if value not in prop.values:
                options = ", ".join(prop.values)
                raise ValueError(
                    f"palette id {str(bid)!r}: {key}={value} not allowed; use one of {options}"
                )
            yield prop, prop.values[value]

    def by_tag(self, tag: str) -> list[PaletteEntry]:
        """Return entries carrying tag, sorted by id; empty if none do."""
        return sorted((e for e in self._entries.values() if tag in e.tags), key=lambda e: e.id)


def load_palette(data_dir: Path | str | None = None) -> Palette:
    """Load family JSON (default: package data/); reject malformed entries or duplicate ids."""
    directory = Path(data_dir) if data_dir is not None else DATA_DIR
    entries: list[PaletteEntry] = []
    for path in sorted(directory.glob("*.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise ValueError(f"{path.name}: expected a JSON list of palette entries")
        entries.extend(_entry_from_json(item, path.name) for item in raw)
    return Palette(entries)


def _entry_from_json(raw: dict[str, Any], source: str) -> PaletteEntry:
    props = {
        key: PropMap(
            state=spec["nbt"] if "nbt" in spec else spec["state"],
            values=dict(spec["values"]),
            nbt="nbt" in spec,
        )
        for key, spec in raw.get("props", {}).items()
    }
    color = raw.get("color")
    return PaletteEntry(
        id=raw["id"],
        bedrock=raw["bedrock"],
        states=dict(raw.get("states", {})),
        props=props,
        tags=tuple(raw.get("tags", ())),
        color=tuple(color) if color is not None else None,
        source=source,
    )
