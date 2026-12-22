"""Site: terrain arrays from a heights report, site choice and pad level."""

import re

import numpy as np
import pytest

from mayacraft.world.site import NOT_GROUND, Terrain, choose_site, pad_level


def terrain(ground, *, top=None, wet=None, names=None, x0=0, z0=0, known=None):
    """A Terrain from arrays; top defaults to ground, names to grass, all columns known."""
    ground = np.asarray(ground, np.int32)
    shape = ground.shape
    return Terrain(
        x0,
        z0,
        ground if top is None else np.asarray(top, np.int32),
        ground,
        np.full(shape, "minecraft:grass_block", object) if names is None else names,
        np.zeros(shape, bool) if wet is None else wet,
        np.ones(shape, bool) if known is None else known,
    )


def test_read_heights_report():
    report = {
        "columns": [
            [10, 20, 70, "minecraft:oak_leaves", 64, "minecraft:grass_block"],
            [11, 20, 62, "minecraft:water", 55, "minecraft:sand"],
        ],
        "missing_chunks": [],
    }
    t = Terrain.read(report, (10, 20, 12, 20))
    assert (t.x0, t.z0, t.top.shape) == (10, 20, (3, 1))
    assert t.top[:, 0].tolist() == [70, 62, -64]
    assert t.ground[:, 0].tolist() == [64, 55, -64]
    assert t.ground_names[:, 0].tolist() == ["minecraft:grass_block", "minecraft:sand", ""]
    assert t.wet[:, 0].tolist() == [False, True, False]
    assert t.known[:, 0].tolist() == [True, True, False]


@pytest.mark.parametrize(
    "name",
    ["oak_leaves", "cherry_leaves", "oak_log", "short_grass", "tall_grass", "fern", "poppy",
     "rose_bush", "vine", "snow_layer", "water", "flowing_water", "seagrass", "moss_carpet",
     "red_mushroom", "sugar_cane", "lily_pad"],
)  # fmt: skip
def test_not_ground_passes_plants_trees_and_water(name):
    assert re.search(NOT_GROUND, f"minecraft:{name}")


@pytest.mark.parametrize(
    "name",
    ["grass_block", "dirt", "stone", "sand", "red_sand", "sandstone", "gravel", "snow_block",
     "moss_block", "deepslate", "podzol", "mud", "clay", "dirt_path"],
)  # fmt: skip
def test_not_ground_stops_at_ground(name):
    assert not re.search(NOT_GROUND, f"minecraft:{name}")


def test_choose_site_prefers_smooth_dry_ground():
    rng = np.random.default_rng(7)
    ground = np.full((60, 60), 64)
    ground[:30, :] += rng.integers(0, 12, (30, 60))  # rough hills in the west
    wet = np.zeros((60, 60), bool)
    wet[30:, :30] = True  # a lake in the north-east
    x, z = choose_site(terrain(ground, wet=wet), 12, 12, margin=3, near=(0, 0))
    assert x >= 30 and z >= 30
    assert x + 12 + 3 <= 60 and z + 12 + 3 <= 60


def test_choose_site_breaks_ties_towards_near():
    flat = terrain(np.full((40, 40), 64), x0=-20, z0=100)
    assert choose_site(flat, 10, 10, margin=2, near=(-200, 0)) == (-18, 102)
    assert choose_site(flat, 10, 10, margin=2, near=(200, 400)) == (8, 128)
    centre = choose_site(flat, 10, 10, margin=2, near=(0, 120))
    assert centre == (-5, 115)


def test_choose_site_needs_known_room():
    with pytest.raises(ValueError, match="does not fit"):
        choose_site(terrain(np.full((10, 10), 64)), 8, 8, margin=2, near=(0, 0))
    known = np.zeros((30, 30), bool)
    known[:15, :] = True
    with pytest.raises(ValueError, match="generated chunks"):
        choose_site(terrain(np.full((30, 30), 64), known=known), 20, 20, margin=2, near=(0, 0))


def test_pad_level_is_above_the_median_dry_ground():
    ground = np.array([[60, 62, 70], [61, 62, 63], [40, 40, 40]])
    wet = np.zeros((3, 3), bool)
    wet[2, :] = True
    t = terrain(ground, wet=wet, x0=5, z0=7)
    assert pad_level(t, 5, 7, 2, 3) == 63  # median of 60, 62, 70, 61, 62, 63 -> 62
    assert pad_level(t, 7, 7, 1, 3) == 41  # wet surface and ground are both at 40


def test_pad_level_keeps_an_ocean_build_above_water():
    ground = np.full((20, 20), 48)
    t = terrain(ground, top=np.full((20, 20), 62), wet=np.ones((20, 20), bool))
    assert pad_level(t, 0, 0, 20, 20) == 63


def test_pad_level_keeps_a_mixed_shore_above_water_without_using_treetops():
    ground = np.array([[60, 60], [48, 48]])
    t = terrain(ground, top=[[90, 90], [62, 62]], wet=np.array([[False, False], [True, True]]))
    assert pad_level(t, 0, 0, 2, 2) == 63
