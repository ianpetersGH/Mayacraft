"""House tests: fitted roofs, four-block storeys, doorways and roofs."""

import numpy as np
import pytest

from mayacraft.sdk import parts


@pytest.mark.parametrize("w,d,floors", [(3, 3, 1), (6, 5, 2), (7, 9, 3)])
@pytest.mark.parametrize("style", ["gable", "flat"])
def test_footprint_walls_door_and_roof(w, d, floors, style):
    canvas = parts.house(w, d, floors, "stone_bricks", "oak_planks", style)
    wall_height = 4 * floors
    (w + 1) // 2 if style == "gable" else 1
    for y in range(wall_height):
        assert canvas.get(0, y, 0) == "stone_bricks"
        assert canvas.get(w - 1, y, d - 1) == "stone_bricks"
        assert canvas.get(w // 2, y, 0) == ("air" if y < 2 else "stone_bricks")
    for floor in range(1, floors):
        assert canvas.get(1, 4 * floor - 1, 1) == "stone_bricks"
        assert canvas.get(1, 4 * floor, 1) == "air"
    roof_cells = np.argwhere(canvas.voxels == canvas.blocks.index("oak_planks"))
    assert len(roof_cells) == w * d
    for x in range(w):
        rise = min(x, w - 1 - x) if style == "gable" else 0
        for z in range(d):
            assert canvas.get(x, wall_height + rise, z) == "oak_planks"
    assert canvas.get(1, 0, 1) == "air"
