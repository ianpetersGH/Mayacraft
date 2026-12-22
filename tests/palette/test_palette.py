"""Tests for palette loading, resolution to Bedrock and tag lookup."""

import json
from pathlib import Path

import pytest

from mayacraft.palette import Palette, load_palette, parse_id


@pytest.fixture(scope="module")
def palette() -> Palette:
    return load_palette()


def _write(path: Path, entries: list[dict]) -> None:
    path.write_text(json.dumps(entries), encoding="utf-8")


def test_default_data_dir_loads_basics(palette: Palette) -> None:
    assert len(palette) >= 30
    for name in ["air", "grass_block", "glass", "oak_stairs", "oak_slab", "oak_log", "water"]:
        assert name in palette
    assert "red_concrete" in palette


def test_every_entry_resolves_with_defaults(palette: Palette) -> None:
    for entry in palette.by_tag("solid") + palette.by_tag("fluid"):
        name, states = palette.resolve(entry.id)
        assert name.startswith("minecraft:")
        assert set(states) >= set(entry.states)


@pytest.mark.parametrize(
    ("block", "bedrock", "states"),
    [
        ("stone", "minecraft:stone", {}),
        ("red_concrete", "minecraft:red_concrete", {}),
        ("oak_log[axis=x]", "minecraft:oak_log", {"pillar_axis": "x"}),
        ("oak_log", "minecraft:oak_log", {"pillar_axis": "y"}),
        (
            "oak_stairs[facing=north,half=top]",
            "minecraft:oak_stairs",
            {"minecraft:corner": "none", "weirdo_direction": 3, "upside_down_bit": True},
        ),
        ("oak_slab[type=top]", "minecraft:oak_slab", {"minecraft:vertical_half": "top"}),
        ("water", "minecraft:water", {"liquid_depth": 0}),
    ],
)
def test_resolve(palette: Palette, block: str, bedrock: str, states: dict) -> None:
    assert palette.resolve(block) == (bedrock, states)
    assert palette.resolve(parse_id(block)) == (bedrock, states)


def test_get_ignores_props(palette: Palette) -> None:
    assert palette.get("oak_stairs[facing=east]").bedrock == "minecraft:oak_stairs"


def test_unknown_id_raises_value_error(palette: Palette) -> None:
    with pytest.raises(ValueError, match="unknown palette id 'furnace'"):
        palette.get("furnace")
    with pytest.raises(ValueError, match="furnace"):
        palette.resolve("furnace[facing=north]")


def test_unknown_property_raises(palette: Palette) -> None:
    with pytest.raises(ValueError, match="unknown properties \\['colour'\\]; allowed: axis"):
        palette.resolve("oak_log[colour=red]")
    with pytest.raises(ValueError, match="allowed: none"):
        palette.resolve("stone[axis=x]")


def test_unknown_value_raises(palette: Palette) -> None:
    with pytest.raises(ValueError, match="facing=up not allowed"):
        palette.resolve("oak_stairs[facing=up]")


def test_by_tag(palette: Palette) -> None:
    assert [e.id for e in palette.by_tag("fluid")] == ["lava", "water"]
    assert {"sand", "gravel"} <= {e.id for e in palette.by_tag("gravity")}
    assert "glass" in {e.id for e in palette.by_tag("transparent")}
    assert palette.by_tag("no_such_tag") == []


def test_loads_every_json_file_in_dir(tmp_path: Path) -> None:
    _write(tmp_path / "a.json", [{"id": "stone", "bedrock": "minecraft:stone", "tags": ["x"]}])
    _write(tmp_path / "b.json", [{"id": "dirt", "bedrock": "minecraft:dirt", "tags": ["x"]}])
    (tmp_path / "notes.txt").write_text("ignored")
    assert [e.id for e in load_palette(tmp_path).by_tag("x")] == ["dirt", "stone"]


def test_duplicate_id_across_files_fails(tmp_path: Path) -> None:
    _write(tmp_path / "a.json", [{"id": "stone", "bedrock": "minecraft:stone"}])
    _write(tmp_path / "b.json", [{"id": "stone", "bedrock": "minecraft:stone"}])
    with pytest.raises(ValueError, match="'stone' defined twice: a.json and b.json"):
        load_palette(tmp_path)


def test_a_file_that_is_not_a_list_fails(tmp_path: Path) -> None:
    (tmp_path / "bad.json").write_text(json.dumps({"id": "stone"}), encoding="utf-8")
    with pytest.raises(ValueError, match="bad.json"):
        load_palette(tmp_path)


def test_iter_yields_every_entry_sorted_by_id(palette: Palette) -> None:
    ids = [entry.id for entry in palette]
    assert len(ids) == len(palette)
    assert ids == sorted(ids)
    assert "oak_stairs" in ids


def test_variants_without_props_is_the_bare_id(palette: Palette) -> None:
    assert list(palette.get("stone").variants()) == ["stone"]


def test_variants_cover_every_property_combination(palette: Palette) -> None:
    variants = list(palette.get("oak_stairs").variants())
    assert len(variants) == 8
    assert len(set(variants)) == 8
    assert "oak_stairs[facing=north,half=top]" in variants
    assert list(palette.get("oak_log").variants()) == [
        "oak_log[axis=y]",
        "oak_log[axis=x]",
        "oak_log[axis=z]",
    ]


def test_every_variant_resolves(palette: Palette) -> None:
    for entry in palette:
        for variant in entry.variants():
            assert str(parse_id(variant)) == variant
            name, _ = palette.resolve(variant)
            assert name == entry.bedrock


def test_nbt_property_sets_block_entity_tags_not_states(palette: Palette) -> None:
    name, states = palette.resolve("bed[color=pink,facing=north,part=head]")
    assert name == "minecraft:bed"
    assert states == {"occupied_bit": False, "direction": 2, "head_piece_bit": True}
    assert palette.nbt("bed[color=pink,facing=north,part=head]") == {"color": 6}
    assert palette.nbt("bed") == {"color": 14}  # red, the first listed value
    assert palette.nbt("stone") == {}
    with pytest.raises(ValueError, match="color=teal not allowed"):
        palette.nbt("bed[color=teal]")
    with pytest.raises(ValueError, match="color=teal not allowed"):
        palette.resolve("bed[color=teal]")


def test_nbt_property_loads_from_json(tmp_path: Path) -> None:
    prop = {"nbt": "color", "values": {"red": 14, "blue": 11}}
    _write(tmp_path / "a.json", [{"id": "bed", "bedrock": "minecraft:bed", "props": {"c": prop}}])
    custom = load_palette(tmp_path)
    assert custom.get("bed").props["c"].nbt
    assert custom.resolve("bed[c=blue]") == ("minecraft:bed", {})
    assert custom.nbt("bed[c=blue]") == {"color": 11}
