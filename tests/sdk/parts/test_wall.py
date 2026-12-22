"""Wall and gate tests: dimensions, battlement spacing and carved openings."""

import numpy as np
import pytest

from mayacraft.sdk import parts
from mayacraft.sdk.canvas import Y_OFFSET


@pytest.mark.parametrize("length,height", [(1, 2), (2, 3), (7, 5), (8, 4)])
@pytest.mark.parametrize("crenellated", [True, False])
def test_wall_footprint_counts_and_spacing(length, height, crenellated):
    canvas = parts.wall(length, height, "stone_bricks", crenellated)
    assert canvas.count() == length * height - (length // 2 if crenellated else 0)
    for x in range(length):
        for y in range(height):
            expected = "air" if crenellated and y == height - 1 and x % 2 else "stone_bricks"
            assert canvas.get(x, y, 0) == expected


@pytest.mark.parametrize("width,height", [(1, 1), (2, 3), (5, 4), (6, 5)])
def test_gate_opening_frame_and_footprint(width, height):
    canvas = parts.gate(width, height, "stone_bricks")
    assert canvas.count() == 2 * height + width + 2
    air_id = canvas.blocks.index("air")
    assert np.all(canvas.voxels[1 : width + 1, Y_OFFSET : Y_OFFSET + height, 0] == air_id)
    for x in range(width + 2):
        assert canvas.get(x, height, 0) == "stone_bricks"
    for y in range(height):
        assert canvas.get(0, y, 0) == canvas.get(width + 1, y, 0) == "stone_bricks"
