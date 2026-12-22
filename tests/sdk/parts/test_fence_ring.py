"""Fence ring tests: closed borders, untouched interiors and untouched interiors."""

import pytest

from mayacraft.sdk import parts
from mayacraft.sdk.canvas import Y_OFFSET


@pytest.mark.parametrize("w,d", [(3, 3), (3, 7), (8, 3), (9, 6)])
@pytest.mark.parametrize("block", ["oak_fence", "stone_bricks", "oak_log[axis=x]"])
def test_closed_ring_and_footprint(w, d, block):
    canvas = parts.fence_ring(w, d, block)
    assert canvas.count() == 2 * w + 2 * d - 4
    for x in range(w):
        for z in range(d):
            border = x in (0, w - 1) or z in (0, d - 1)
            assert canvas.get(x, 0, z) == (block if border else "air")
            assert bool(canvas.voxels[x, Y_OFFSET, z]) == border
