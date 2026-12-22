"""Car tests: colour resolution, four ground-level wheels and a fixed glass cabin."""

import numpy as np
import pytest

from mayacraft.sdk import parts
from mayacraft.sdk.canvas import Y_OFFSET
from mayacraft.sdk.choices import DYE_COLOURS


@pytest.mark.parametrize("color", DYE_COLOURS)
def test_body_colour_uses_concrete_palette_id(color):
    canvas = parts.car(color)
    for position in ((2, 1, 4), (0, 2, 4), (4, 2, 4), (2, 4, 4), (1, 3, 4)):
        assert canvas.get(*position) == f"{color}_concrete"


def test_fixed_footprint_and_ground_clearance():
    canvas = parts.car("red")
    for x in range(5):
        for z in range(9):
            if (x, z) not in {(0, 1), (0, 7), (4, 1), (4, 7)}:
                assert canvas.get(x, 0, z) == "air"
    for x, z in ((0, 0), (4, 0), (0, 8), (4, 8)):
        assert canvas.get(x, 1, z) == "red_concrete"


def test_four_distinct_wheels_touch_ground_on_both_sides():
    canvas = parts.car("blue")
    tyre = canvas.blocks.index("black_wool")
    positions = np.argwhere(canvas.voxels == tyre)
    assert {(int(x), int(y) - Y_OFFSET, int(z)) for x, y, z in positions} == {
        (x, y, z) for x in (0, 4) for y in (0, 1) for z in (1, 7)
    }
    for x in (0, 4):
        for z in (1, 7):
            assert canvas.get(x, 2, z) == "blue_concrete"


def test_glass_windows_surround_an_empty_cabin_with_a_roof():
    canvas = parts.car("light_blue")
    for z in (2, 6):
        assert all(canvas.get(x, 3, z) == "glass" for x in (1, 2, 3))
    for x in (1, 3):
        assert all(canvas.get(x, 3, z) == "glass" for z in (3, 5))
        assert canvas.get(x, 3, 4) == "light_blue_concrete"
    for z in (3, 4, 5):
        assert canvas.get(2, 3, z) == "air"
    for x in (1, 2, 3):
        for z in range(2, 7):
            assert canvas.get(x, 4, z) == "light_blue_concrete"
    assert canvas.get(2, 3, 0) == canvas.get(2, 3, 8) == "air"


def test_lights_and_bumpers_mark_front_and_rear():
    canvas = parts.car("blue")
    for x in (0, 4):
        assert canvas.get(x, 2, 0) == "white_concrete"
        assert canvas.get(x, 2, 8) == "red_concrete"
    for x in (1, 2, 3):
        assert canvas.get(x, 1, 0) == canvas.get(x, 1, 8) == "gray_concrete"
