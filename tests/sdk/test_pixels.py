"""Tests for pixel art masks: planes, legend, blanks, row order and errors."""

import ast
from pathlib import Path

import numpy as np
import pytest

from mayacraft.sdk import pixels
from mayacraft.sdk.pixels import pixel_masks
from mayacraft.sdk.shapes import Mask

LEGEND = {"R": "red_wool", "W": "white_wool"}


def cells(mask: Mask) -> set[tuple[int, int, int]]:
    """Canvas cells set in a mask."""
    (ox, oy, oz), m = mask
    return {(ox + int(i), oy + int(j), oz + int(k)) for i, j, k in zip(*np.nonzero(m), strict=True)}


def by_block(grid: list[str], plane: pixels.Plane, x: int = 0, y: int = 0, z: int = 0) -> dict:
    return {b: cells(m) for b, m in pixel_masks(grid, x, y, z, plane, LEGEND)}


def test_docstring_example() -> None:
    out = pixel_masks(["RR", "W."], 0, 0, 0, "xy", LEGEND)
    assert [(b, off) for b, (off, _) in out] == [("red_wool", (0, 1, 0)), ("white_wool", (0, 0, 0))]
    assert out[0][1][1].shape == (2, 1, 1)
    assert out[1][1][1].shape == (1, 1, 1)


def test_xy_first_row_is_top() -> None:
    got = by_block(["R..", "...", "..W"], "xy", 10, 5, 7)
    assert got["red_wool"] == {(10, 7, 7)}  # top-left
    assert got["white_wool"] == {(12, 5, 7)}  # bottom-right sits at (x, y)'s row


@pytest.mark.parametrize("plane", ["zy", "yz"])
def test_zy_columns_run_along_z(plane) -> None:
    got = by_block(["R.", ".W"], plane, 4, 2, 9)
    assert got["red_wool"] == {(4, 3, 9)}
    assert got["white_wool"] == {(4, 2, 10)}


def test_xz_first_row_is_north() -> None:
    got = by_block(["R.", ".W", "R."], "xz", 1, 6, 3)
    assert got["red_wool"] == {(1, 6, 3), (1, 6, 5)}
    assert got["white_wool"] == {(2, 6, 4)}


@pytest.mark.parametrize(
    ("plane", "shape"), [("xy", (3, 2, 1)), ("zy", (1, 2, 3)), ("xz", (3, 1, 2))]
)
def test_mask_shape_per_plane(plane: pixels.Plane, shape: tuple[int, int, int]) -> None:
    [(_, (_, mask))] = pixel_masks(["RRR", "R.R"], 0, 0, 0, plane, LEGEND)
    assert mask.shape == shape
    assert mask.dtype == bool
    assert mask.sum() == 5


def test_heart_on_xy() -> None:
    grid = [".R.R.", "RRRRR", ".RRR.", "..R.."]
    got = by_block(grid, "xy")
    assert len(got["red_wool"]) == 11
    assert (2, 0, 0) in got["red_wool"]  # the point is at the bottom
    assert (1, 3, 0) in got["red_wool"]  # the lobes are at the top


def test_blanks_skip_and_need_no_legend() -> None:
    assert pixel_masks(["  ..", ". . "], 0, 0, 0, "xy", {}) == []
    got = by_block([" R.", "R  "], "xy")
    assert got == {"red_wool": {(1, 1, 0), (0, 0, 0)}}


def test_order_of_first_appearance() -> None:
    out = pixel_masks(["..W", "RRW"], 0, 0, 0, "xy", LEGEND)
    assert [b for b, _ in out] == ["white_wool", "red_wool"]


def test_unknown_character_raises() -> None:
    with pytest.raises(ValueError, match="'G'.*row 1, column 2"):
        pixel_masks(["RR.", "R.G"], 0, 0, 0, "xy", LEGEND)


def test_ragged_rows_raise() -> None:
    with pytest.raises(ValueError, match="same length"):
        pixel_masks(["RRR", "RR"], 0, 0, 0, "xy", LEGEND)


def test_unknown_plane_raises() -> None:
    with pytest.raises(ValueError, match="plane"):
        pixel_masks(["R"], 0, 0, 0, "bad", LEGEND)  # type: ignore[arg-type]


def test_empty_grid() -> None:
    assert pixel_masks([], 0, 0, 0, "xy", LEGEND) == []


def test_module_never_imports_canvas() -> None:
    tree = ast.parse(Path(pixels.__file__).read_text())
    mods = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    assert not any("canvas" in m for m in mods)
