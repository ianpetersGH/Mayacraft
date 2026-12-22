"""Palette summary tests: deterministic grouping, properties and behaviour notes."""

import re

from mayacraft.palette import Palette, PaletteEntry, PropMap, load_palette
from mayacraft.palette.summary import palette_summary


def _entry(name, tags=(), props=None):
    return PaletteEntry(name, f"minecraft:{name}", {}, props or {}, tags)


def _group_ids(text):
    groups = text.split("\n\nBehaviour:", 1)[0]
    # Property descriptions contain commas, so remove them before splitting IDs.
    groups = re.sub(r"\[[^]]*\]", "", groups)
    return [name for line in groups.splitlines() for name in line.split(": ", 1)[1].split(", ")]


def test_synthetic_exact_summary():
    palette = Palette(
        [
            _entry("z_unknown", ("novel", "colour:red")),
            _entry("plain"),
            _entry("wet", ("needs_water", "colour:blue")),
            _entry("liquid", ("fluid",)),
            _entry("falling", ("gravity", "stone")),
            _entry("torch", ("needs_support", "light")),
            _entry("pink", ("colour:pink",)),
            _entry(
                "oak_stairs",
                ("stairs", "wood", "colour:brown"),
                {
                    "half": PropMap("half", {"bottom": False, "top": True}),
                    "facing": PropMap("direction", {"east": 0, "west": 1, "south": 2, "north": 3}),
                },
            ),
        ]
    )
    assert palette_summary(palette) == (
        "wood: oak_stairs[facing=east|west|south|north, half=bottom|top]\n"
        "stone: falling\n"
        "fluid: liquid\n"
        "light: torch\n"
        "needs_water: wet\n"
        "novel: z_unknown\n"
        "untagged: plain\n"
        "colour:pink: pink\n\n"
        "Behaviour:\n"
        "gravity: falling — falls when anything nearby updates if nothing is under it\n"
        "needs_support: torch — pops off without the right block below "
        "(cactus also breaks next to solid blocks)\n"
        "fluid: liquid — flows out if not contained\n"
        "needs_water: wet — turns to dead coral away from water"
    )
    assert sorted(_group_ids(palette_summary(palette))) == sorted(e.id for e in palette)


def test_current_palette_coverage_and_budget():
    palette = load_palette()
    text = palette_summary(palette)
    ids = _group_ids(text)
    assert len(palette) == 320
    assert len(ids) == len(set(ids)) == len(palette)
    assert sorted(ids) == [entry.id for entry in palette]
    assert len(text) <= 32_000  # ~4 characters per token
    assert palette_summary() == text
