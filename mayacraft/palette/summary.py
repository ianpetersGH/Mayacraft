"""Palette summary: the compact block list with tags that the LLM prompts include."""

from __future__ import annotations

from mayacraft.palette import Palette, PaletteEntry, load_palette

# Materials precede shapes, then other tags alphabetically, then colour:* tags.
# Unknown tags participate in the alphabetical middle; tagless entries use untagged.
_PRIMARY_TAGS = (
    "wood",
    "stone",
    "metal",
    "concrete",
    "concrete_powder",
    "terracotta",
    "wool",
    "glass",
    "ice",
    "snow",
    "stairs",
    "slab",
    "fence",
    "carpet",
    "layer",
    "rod",
    "rail",
)
_BEHAVIOUR_WARNINGS = (
    ("gravity", "falls when anything nearby updates if nothing is under it"),
    (
        "needs_support",
        "pops off without the right block below (cactus also breaks next to solid blocks)",
    ),
    ("fluid", "flows out if not contained"),
    ("needs_water", "turns to dead coral away from water"),
)


def _describe(entry: PaletteEntry) -> str:
    properties = ", ".join(
        f"{key}={'|'.join(entry.props[key].values)}" for key in sorted(entry.props)
    )
    return entry.id + (f"[{properties}]" if properties else "")


def palette_summary(palette: Palette | None = None) -> str:
    """Render tagged blocks, property options and behaviour warnings for the LLM prompts."""
    if palette is None:
        palette = load_palette()
    tags = {tag for entry in palette for tag in entry.tags}
    remaining = (tags | {"untagged"}) - set(_PRIMARY_TAGS)
    order = (
        *_PRIMARY_TAGS,
        *sorted(tag for tag in remaining if not tag.startswith("colour:")),
        *sorted(tag for tag in remaining if tag.startswith("colour:")),
    )
    grouped: dict[str, list[str]] = {}
    for entry in palette:
        tag = next((tag for tag in order if tag in entry.tags), "untagged")
        grouped.setdefault(tag, []).append(_describe(entry))
    lines = [f"{tag}: {', '.join(grouped[tag])}" for tag in order if tag in grouped]
    lines.extend(("", "Behaviour:"))
    for tag, warning in _BEHAVIOUR_WARNINGS:
        ids = ", ".join(entry.id for entry in palette.by_tag(tag)) or "none"
        lines.append(f"{tag}: {ids} — {warning}")
    return "\n".join(lines)
