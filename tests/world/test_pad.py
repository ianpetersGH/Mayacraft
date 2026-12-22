"""Pad: the canvas that levels natural terrain under a footprint and slopes its margin."""

import numpy as np
import pytest

from mayacraft.models import WorldSettings
from mayacraft.sdk.canvas import Y_OFFSET, Canvas
from mayacraft.world.basemaps import get_basemap
from mayacraft.world.bundle import write_bundle
from mayacraft.world.exporter import Exporter
from mayacraft.world.pad import pad_canvas
from mayacraft.world.site import NOT_GROUND, Terrain, choose_site, pad_level
from tests.world.test_site import terrain


def cell(canvas, origin, x, y, z):
    """The pad's palette id at world (x, y, z); "" where it leaves the world untouched."""
    i, k = x - origin[0], z - origin[2]
    return canvas.blocks[canvas.voxels[i, y - origin[1] + Y_OFFSET, k]]


def column(canvas, origin, x, z, ys):
    return [cell(canvas, origin, x, y, z) for y in ys]


def test_footprint_is_levelled_and_cleared():
    ground = np.full((12, 12), 63)
    top = ground.copy()
    ground[4, 4], top[4, 4] = 66, 66  # a hump to cut
    ground[5, 5] = top[5, 5] = 60  # a dip to fill
    top[6, 6] = 70  # a tree on flat ground
    canvas, origin = pad_canvas(terrain(ground, top=top), 4, 4, 4, 4, level=64, margin=2)
    assert origin == (2, 60 + Y_OFFSET, 2)
    assert column(canvas, origin, 4, 4, range(62, 68)) == ["", "grass_block"] + ["air"] * 3 + [""]
    assert column(canvas, origin, 5, 5, range(60, 65)) == ["", "dirt", "dirt", "grass_block", ""]
    assert column(canvas, origin, 6, 6, range(63, 71)) == ["grass_block"] + ["air"] * 7
    assert column(canvas, origin, 7, 7, range(62, 65)) == ["", "grass_block", ""]


def test_margin_slopes_to_the_natural_ground():
    ground = np.full((12, 12), 70)
    ground[3:9, 3:9] = 63  # a basin around the footprint (4..7)
    canvas, origin = pad_canvas(terrain(ground), 4, 4, 4, 4, level=64, margin=2)
    surfaces = []
    for x in (4, 3, 2):  # footprint edge, margin 1, margin 2
        blocks = column(canvas, origin, x, 5, range(60, 72))
        surfaces.append(60 + blocks.index("grass_block"))
    assert surfaces == [63, 63, 68]  # 63 + (70 - 63) * 2 / 3 rounds to 68
    assert column(canvas, origin, 2, 5, range(68, 71)) == ["grass_block", "air", "air"]


def test_wet_margin_keeps_its_water_and_materials_follow_the_ground():
    ground = np.full((10, 10), 60)
    top = np.full((10, 10), 60)
    wet = np.zeros((10, 10), bool)
    top[:, :2], wet[:, :2] = 66, True  # water over z = 0 and 1, the footprint's margin
    names = np.full((10, 10), "minecraft:sand", object)
    names[:, 5:] = "minecraft:stone"
    t = terrain(ground, top=top, wet=wet, names=names)
    canvas, origin = pad_canvas(t, 3, 2, 4, 4, level=65, margin=2)
    # Margin 1: the surface rises to 63 (64 - 4 / 3, rounded); the water above it stays.
    water = column(canvas, origin, 4, 1, range(60, 67))
    assert water == ["", "sandstone", "sandstone", "sand", "", "", ""]
    assert column(canvas, origin, 4, 2, range(60, 66)) == ["", *["sandstone"] * 3, "sand", ""]
    assert column(canvas, origin, 4, 5, range(60, 66)) == ["", *["stone"] * 4, ""]


@pytest.mark.exporter
def test_pad_levels_a_real_world(exporter_bin, tmp_path):
    exporter = Exporter(exporter_bin)
    world = exporter.new_world(tmp_path / "world", settings=WorldSettings())
    hill = Canvas(20, 20, 12)
    hill.heightmap(lambda x, z: max(0, 6 - abs(x - 14)), top="grass_block")  # a ridge at x=14
    hill.box(4, 0, 4, 4, 5, 4, "oak_log[axis=y]")  # a trunk and its canopy
    hill.box(3, 6, 3, 5, 7, 5, "oak_leaves")
    ground = get_basemap().ground()
    exporter.write(world, write_bundle(hill, tmp_path / "hill", origin=(0, -40, 0),
                                       basemap="grass", ground=ground))  # fmt: skip
    area = (0, 0, 19, 19)
    land = Terrain.read(exporter.heights(world, area, NOT_GROUND), area)
    assert land.ground[4, 4] == -41 and land.top[4, 4] == -33
    x, z = choose_site(land, 6, 6, margin=2, near=(4, 4))
    level = pad_level(land, x, z, 6, 6)
    assert level == -39  # the heightmap's grass sits at local y 0, world -40
    pad, origin = pad_canvas(land, x, z, 6, 6, level, 2)
    bundle = write_bundle(pad, tmp_path / "pad", origin=origin, basemap="grass", ground=ground)
    exporter.write(world, bundle)
    exporter.verify(world, bundle)
    after = Terrain.read(exporter.heights(world, area, NOT_GROUND), area)
    footprint = (slice(x, x + 6), slice(z, z + 6))
    assert (after.top[footprint] == level - 1).all()
    assert (after.ground[footprint] == level - 1).all()
