"""Statue tests: exact footprints, body proportions, symmetry and the Canvas contract."""

import numpy as np
import pytest

from mayacraft.sdk import parts
from mayacraft.sdk.canvas import Y_OFFSET


@pytest.mark.parametrize("height", [8, 9, 15, 16, 23, 24, 33])
def test_head_torso_arms_and_two_separate_legs(height):
    canvas = parts.statue_block_person(height)
    solid = canvas.voxels[:, Y_OFFSET:, :] != 0
    center = canvas.width // 2
    head_rows = np.flatnonzero(np.any(solid[:, :, 0], axis=0))
    assert len(head_rows) == height // 4
    assert head_rows[-1] == height - 1
    np.testing.assert_array_equal(head_rows, np.arange(head_rows[0], height))

    # The head is a solid cuboid, wider and deeper than either leg.
    head = solid[:, head_rows[0] :, :]
    head_columns = np.flatnonzero(head[:, 0, 0])
    assert len(head_columns) == canvas.depth
    assert np.all(head[head_columns, :, :])
    assert not head[: head_columns[0], :, :].any()
    assert not head[head_columns[-1] + 1 :, :, :].any()

    # Ground-level legs are two equal solid columns, with the center gap
    # continuing up to a narrower, connected waist at 3/8 of the height.
    legs_height = 3 * height // 8
    foot_columns = np.flatnonzero(np.any(solid[:, 0, :], axis=1))
    left, right = foot_columns[foot_columns < center], foot_columns[foot_columns > center]
    assert len(left) == len(right) > 0
    assert len(head_columns) > len(left)
    assert np.all(np.diff(left) == 1) and np.all(np.diff(right) == 1)
    assert right[0] - left[-1] == 2
    assert not solid[center, :legs_height, :].any()
    for y in range(legs_height):
        np.testing.assert_array_equal(solid[:, y, :], solid[:, 0, :])
    waist = np.flatnonzero(np.any(solid[:, legs_height, :], axis=1))
    np.testing.assert_array_equal(waist, head_columns)
    assert solid[center, legs_height : head_rows[0], 1:-1].all()

    # Both side arms hang from the shoulders to one row above the waist;
    # they widen the torso but finish below the narrower head.
    arms = solid[0, :, :].any(axis=1)
    arm_rows = np.flatnonzero(arms)
    np.testing.assert_array_equal(arm_rows, np.arange(legs_height + 1, head_rows[0]))
    assert len(arm_rows) >= 2
    assert solid[:, arm_rows, 1:-1].all()
    assert not solid[:, : head_rows[0], 0].any()
    assert not solid[:, : head_rows[0], -1].any()


@pytest.mark.parametrize("height", [8, 9, 15, 16, 23, 24, 33])
def test_left_right_symmetry_including_face(height):
    canvas = parts.statue_block_person(height)
    np.testing.assert_array_equal(canvas.voxels, canvas.voxels[::-1, :, :])
    face = np.argwhere(canvas.voxels == canvas.blocks.index("black_concrete"))
    assert len(face) == 3
    assert np.all(face[:, 2] == canvas.depth - 1)
    assert len(np.unique(face[:, 1])) == 2
    mouth = face[np.argmin(face[:, 1])]
    eyes = face[face[:, 1] > mouth[1]]
    assert mouth[0] == canvas.width // 2
    assert len(eyes) == 2 and eyes[0, 0] < mouth[0] < eyes[1, 0]
