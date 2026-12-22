"""Flag tests: pole height, top attachment, colour resolution and footprints."""

import pytest

from mayacraft.sdk import parts


@pytest.mark.parametrize("pole_h", [3, 4, 6, 9, 16])
def test_pole_cloth_and_footprint(pole_h):
    canvas = parts.flag(pole_h, "light_blue")
    cloth_width, cloth_height = max(2, pole_h // 2), max(1, pole_h // 3)
    assert [canvas.get(0, y, 0) for y in range(pole_h)] == ["oak_fence"] * pole_h
    for x in range(1, cloth_width + 1):
        for y in range(pole_h):
            expected = "light_blue_wool" if y >= pole_h - cloth_height else "air"
            assert canvas.get(x, y, 0) == expected
    assert canvas.count() == pole_h + cloth_width * cloth_height
