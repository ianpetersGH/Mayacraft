"""Basemap table checks: layer counts, heights, biomes and resolved default states."""

import pytest

from mayacraft.world.basemaps import BASEMAPS, get_basemap

VARIANTS = [
    ("grass", (("bedrock", 1), ("stone", 20), ("dirt", 2), ("grass_block", 1)), 1, "plains", 0),
    ("sand", (("bedrock", 1), ("stone", 20), ("sandstone", 2), ("sand", 1)), 2, "desert", 0),
    (
        "snow",
        (("bedrock", 1), ("stone", 20), ("dirt", 2), ("snow_block", 1)),
        12,
        "snowy plains",
        0,
    ),
    ("stone", (("bedrock", 1), ("stone", 23)), 1, "plains", 0),
    ("water", (("bedrock", 1), ("stone", 20), ("sand", 3), ("water", 6)), 0, "ocean", 6),
]


@pytest.mark.parametrize("name,layers,biome_id,biome_name,water_depth", VARIANTS)
def test_variants(name, layers, biome_id, biome_name, water_depth):
    terrain = get_basemap(name)
    assert terrain.layers == layers
    assert terrain.surface_y == -40
    assert terrain.first_air_y == -40 + water_depth
    assert terrain.water_depth == water_depth
    assert sum(count for block, count in layers if block != "water") == 24
    ground = terrain.ground()
    assert ground["biome"] == {"id": biome_id, "name": biome_name}
    expected = []
    for block, count in layers:
        name = "snow" if block == "snow_block" else block
        states = {"infiniburn_bit": False} if block == "bedrock" else {}
        if block == "water":
            states = {"liquid_depth": 0}
        expected.append({"name": f"minecraft:{name}", "states": states, "count": count})
    assert ground["layers"] == expected


def test_defaults_and_unknown_basemap():
    assert set(BASEMAPS) == {"grass", "sand", "snow", "stone", "water"}
    assert get_basemap() is BASEMAPS["grass"]
    with pytest.raises(ValueError, match="unknown basemap: 'lava'"):
        get_basemap("lava")


def test_resolved_ground_cannot_mutate_later_exports():
    ground = get_basemap().ground()
    ground["layers"][0]["states"]["infiniburn_bit"] = True
    ground["layers"].clear()
    ground["biome"]["id"] = 999
    fresh = get_basemap().ground()
    assert fresh["layers"][0]["states"] == {"infiniburn_bit": False}
    assert len(fresh["layers"]) == 4
    assert fresh["biome"]["id"] == 1
