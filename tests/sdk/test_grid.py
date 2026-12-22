"""Tests for the canvas storage helpers: interning, clipping, box writes, turns, matching."""

from __future__ import annotations

import numpy as np
import pytest

from mayacraft.sdk import grid


def test_intern_canonicalises_and_reuses_values() -> None:
    blocks, cache = [""], {}
    assert grid.intern(blocks, cache, "oak_stairs[half=bottom,facing=north]") == 1
    assert grid.intern(blocks, cache, "oak_stairs[facing=north,half=bottom]") == 1
    assert grid.intern(blocks, cache, "stone") == 2
    assert blocks == ["", "oak_stairs[facing=north,half=bottom]", "stone"]


def test_intern_rejects_malformed_ids() -> None:
    with pytest.raises(ValueError):
        grid.intern([""], {}, "Not An Id!")


def test_clip_returns_inside_part_or_none() -> None:
    dst, src = grid.clip((4, 4, 4), (-1, 3, 0), (2, 2, 2))
    assert dst == (slice(0, 1), slice(3, 4), slice(0, 2))
    assert src == (slice(1, 2), slice(0, 1), slice(0, 2))
    assert grid.clip((4, 4, 4), (10, 0, 0), (2, 2, 2)) is None


def test_write_mask_counts_outside_cells_and_takes_arrays() -> None:
    voxels = np.zeros((2, 2, 2), dtype=np.uint16)
    mask = np.ones((2, 1, 1), dtype=bool)
    assert grid.write_mask(voxels, (1, 0, 0), mask, 5) == 1
    assert voxels[1, 0, 0] == 5
    values = np.array([[[7]], [[8]]], dtype=np.uint16)
    assert grid.write_mask(voxels, (0, 1, 1), mask, values) == 0
    assert voxels[0, 1, 1] == 7 and voxels[1, 1, 1] == 8
    assert grid.write_mask(voxels, (9, 9, 9), mask, 1) == 2


def test_write_box_outside_counts_shell_cells() -> None:
    voxels = np.zeros((2, 2, 2), dtype=np.uint16)
    assert grid.write_box(voxels, (10, 10, 10), (13, 13, 13), 1, None) == 64
    assert grid.write_box(voxels, (10, 10, 10), (13, 13, 13), 1, 1) == 56
    assert grid.write_box(voxels, (10, 10, 10), (13, 13, 13), 1, 2) == 64


def test_write_box_huge_box_only_costs_inside() -> None:
    voxels = np.zeros((4, 4, 4), dtype=np.uint16)
    lo, hi = (-1000, -1000, -1000), (1000, 1000, 1000)
    clipped = grid.write_box(voxels, lo, hi, 3, None)
    assert (voxels == 3).all()
    assert clipped == 2001**3 - 64


def test_turn_rotates_clockwise_from_above() -> None:
    v = np.zeros((3, 1, 2), dtype=np.uint16)
    v[:, 0, 0] = [1, 2, 3]
    assert grid.turn(v, 90, False)[1, 0, :].tolist() == [1, 2, 3]
    assert grid.turn(v, 360 - 90, False).shape == (2, 1, 3)
    with pytest.raises(ValueError):
        grid.turn(v, 45, False)


def test_matches_bare_name_and_exact_id() -> None:
    blocks = ["", "oak_stairs[facing=north]", "oak_stairs[facing=south]", "stone"]
    assert grid.matches(blocks, "oak_stairs").tolist() == [False, True, True, False]
    assert grid.matches(blocks, "oak_stairs[facing=south]").tolist() == [False, False, True, False]
    assert grid.placed(["", "air", "stone"]).tolist() == [False, False, True]
