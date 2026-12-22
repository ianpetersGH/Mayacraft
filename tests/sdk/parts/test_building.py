"""Building tests: storeys, window bands, air entrance, roof and roofs."""

import pytest

from mayacraft.sdk import parts


@pytest.mark.parametrize("w,d,floors", [(3, 3, 1), (6, 5, 2), (9, 7, 4)])
@pytest.mark.parametrize("flat_roof", [False, True])
def test_storeys_windows_entrance_and_footprint(w, d, floors, flat_roof):
    canvas = parts.building(w, d, floors, "stone_bricks", "glass", flat_roof)
    for floor in range(floors):
        y = 4 * floor
        assert all(canvas.get(x, y, z) == "stone_bricks" for x in range(w) for z in range(d))
        for row in (y + 1, y + 2):
            assert all(canvas.get(x, row, d - 1) == "glass" for x in range(1, w - 1))
            assert all(canvas.get(0, row, z) == "glass" for z in range(1, d - 1))
            assert all(canvas.get(w - 1, row, z) == "glass" for z in range(1, d - 1))
            for x in range(1, w - 1):
                expected = "air" if floor == 0 and x == w // 2 else "glass"
                assert canvas.get(x, row, 0) == expected
        assert canvas.get(0, y + 3, 0) == "stone_bricks"
        assert canvas.get(1, y + 3, 1) == "air"
    assert canvas.get(w // 2, 0, 0) == "stone_bricks"
    assert canvas.get(w // 2, 3, 0) == "stone_bricks"
    if flat_roof:
        assert all(
            canvas.get(x, canvas.height - 1, z) == "stone_bricks"
            for x in range(w)
            for z in range(d)
        )
    else:
        assert canvas.get(1, canvas.height - 1, 1) == "air"
