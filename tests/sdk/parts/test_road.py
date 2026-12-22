"""Road and bridge tests: paving, markings, supported decks and input validation."""

import pytest

from mayacraft.sdk import parts


@pytest.mark.parametrize("length,width", [(1, 3), (9, 4), (16, 5)])
@pytest.mark.parametrize("lines", [False, True])
def test_road_surface_and_markings(length, width, lines):
    canvas = parts.road(length, width, lines=lines)
    for x in range(width):
        for z in range(length):
            marked = lines and x == width // 2 and z % 4 < 2
            assert canvas.get(x, 0, z) == ("yellow_concrete" if marked else "gray_concrete")
    assert canvas.count() == width * length


def test_unmarked_road_can_be_one_block_wide():
    canvas = parts.road(4, 1, "stone_bricks", False)
    assert canvas.count() == 4
    assert canvas.blocks[1:] == ["stone_bricks"]


@pytest.mark.parametrize("length,width", [(3, 3), (12, 5), (8, 4)])
def test_bridge_deck_rails_supports_and_footprint(length, width):
    canvas = parts.bridge(length, width, "oak_planks", "oak_fence")
    for x in range(width):
        for z in range(length):
            assert canvas.get(x, 3, z) == "oak_planks"
            assert canvas.get(x, 4, z) == ("oak_fence" if x in (0, width - 1) else "air")
            for y in range(3):
                assert canvas.get(x, y, z) == ("oak_planks" if z in (0, length - 1) else "air")
    assert canvas.count() == width * length + 6 * width + 2 * length
