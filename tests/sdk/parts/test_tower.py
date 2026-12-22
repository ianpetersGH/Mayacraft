"""Tower tests: round shaft, doorway, cone, materials and valid footprints."""

import numpy as np

from mayacraft.sdk import parts
from mayacraft.sdk.canvas import Y_OFFSET


def test_tower_hollow_round_shaft_and_air_door():
    canvas = parts.tower(4, 8, "pink_concrete", roof="purple_concrete")
    for y in range(8):
        assert canvas.get(4, y, 4) == "air"
        assert canvas.get(0, y, 4) == "pink_concrete"
        assert canvas.get(8, y, 4) == "pink_concrete"
        assert canvas.get(4, y, 8) == "pink_concrete"
        assert canvas.get(0, y, 0) == "air"
    for y in (0, 1):
        assert canvas.get(4, y, 0) == "air"
        assert canvas.voxels[4, y + Y_OFFSET, 0] != 0
        assert canvas.get(3, y, 1) == "pink_concrete"
        assert canvas.get(5, y, 1) == "pink_concrete"
    assert canvas.get(4, 2, 0) == "pink_concrete"


def test_tower_cone_roof_material_and_taper():
    canvas = parts.tower(4, 8, "pink_concrete", roof="purple_concrete")
    areas = []
    for y in range(8, canvas.height):
        coords = np.argwhere(canvas.voxels[:, y + Y_OFFSET, :] != 0)
        areas.append(len(coords))
        for x, z in coords:
            assert (x - 4) ** 2 + (z - 4) ** 2 <= 4**2
            assert canvas.get(int(x), y, int(z)) == "purple_concrete"
    assert areas == sorted(areas, reverse=True)
    assert areas[-1] == 1
    assert canvas.get(4, 12, 4) == "purple_concrete"
    assert canvas.get(0, 8, 4) == "purple_concrete"


def test_tower_default_roof_uses_wall_material():
    canvas = parts.tower(2, 5, "oak_log[axis=y]")
    assert canvas.get(2, 7, 2) == "oak_log[axis=y]"
    assert set(canvas.blocks[1:]) == {"oak_log[axis=y]", "air"}
