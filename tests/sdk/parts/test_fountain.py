"""Fountain tests: basin rim, contained water, central spout and footprints."""

import numpy as np
import pytest

from mayacraft.sdk import parts
from mayacraft.sdk.canvas import Y_OFFSET


@pytest.mark.parametrize("radius", [2, 3, 5, 8])
def test_fountain_footprint_and_basin(radius):
    canvas = parts.fountain(radius)
    for x in range(canvas.width):
        for z in range(canvas.depth):
            distance = (x - radius) ** 2 + (z - radius) ** 2
            if distance <= radius**2:
                assert canvas.get(x, 0, z) == "stone_bricks"
            if (radius - 1) ** 2 < distance <= radius**2:
                assert canvas.get(x, 1, z) == "stone_bricks"
            if distance > radius**2:
                assert canvas.get(x, 0, z) == "air"


@pytest.mark.parametrize("radius", [2, 3, 5])
def test_water_has_floor_and_containment_on_every_side(radius):
    canvas = parts.fountain(radius)
    water_cells = np.argwhere(canvas.voxels == canvas.blocks.index("water"))
    assert len(water_cells) > 1
    for x, stored_y, z in water_cells:
        y = int(stored_y) - Y_OFFSET
        assert canvas.get(int(x), y - 1, int(z)) == "stone_bricks"
        for dx, dz in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            assert canvas.get(int(x) + dx, y, int(z) + dz) in {"water", "stone_bricks"}
    assert set(canvas.blocks[1:]) == {"stone_bricks", "water"}


def test_central_spout_is_raised_above_pool():
    radius = 3
    canvas = parts.fountain(radius)
    assert canvas.get(radius, 1, radius) == canvas.get(radius, 2, radius) == "stone_bricks"
    assert canvas.get(radius, 3, radius) == "water"
    assert canvas.get(radius, 4, radius) == "air"
    for dx, dz in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        assert canvas.get(radius + dx, 3, radius + dz) == "stone_bricks"
