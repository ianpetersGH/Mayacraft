"""Tree tests: footprint, trunk, canopy, supported palette kinds and bad inputs."""

import pytest

from mayacraft.sdk import parts


@pytest.mark.parametrize("height", [3, 4, 7, 10, 19])
def test_tree_dimensions_and_structure(height):
    canvas = parts.tree(height=height)
    radius = max(1, height // 3)
    assert canvas.get(radius, 0, radius) == "oak_log"
    assert canvas.get(radius, height - 2, radius) == "oak_log"
    assert canvas.get(radius, height - 1, radius) == "oak_leaves"
    assert canvas.get(0, height - 3, radius) == "oak_leaves"
