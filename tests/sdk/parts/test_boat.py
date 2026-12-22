"""Boat tests: fixed bounds, a symmetric hull, open deck and palette-coloured sail."""

import numpy as np

from mayacraft.sdk import parts
from mayacraft.sdk.canvas import Y_OFFSET


def test_hull_is_symmetric_and_tapers_at_both_ends():
    canvas = parts.boat("blue")
    hull = canvas.voxels[:, Y_OFFSET : Y_OFFSET + 3, :]
    np.testing.assert_array_equal(hull, hull[::-1, :, :])
    deck_widths = [sum(canvas.get(x, 1, z) == "oak_planks" for x in range(7)) for z in range(13)]
    assert deck_widths == [1, 3, 5, 7, 7, 7, 7, 7, 7, 7, 5, 3, 1]
    assert canvas.get(0, 0, 6) == "air"
    assert all(canvas.get(x, 0, 6) == "oak_planks" for x in range(1, 6))


def test_open_deck_has_a_floor_rim_and_supported_mast():
    canvas = parts.boat("red")
    for z in (3, 4, 5, 7, 8, 9):
        for x in range(1, 6):
            assert canvas.get(x, 1, z) == "oak_planks"
            assert all(canvas.get(x, y, z) == "air" for y in range(2, 10))
        assert canvas.get(0, 2, z) == canvas.get(6, 2, z) == "oak_planks"
    assert canvas.get(3, 1, 6) == "oak_planks"
    assert all(canvas.get(3, y, 6) == "oak_log" for y in range(2, 10))
    assert all(canvas.get(x, 8, 6) == "oak_planks" for x in (0, 1, 2, 4, 5, 6))
    assert all(canvas.get(x, y, 6) == "red_wool" for x in (1, 2, 4, 5) for y in range(4, 8))
