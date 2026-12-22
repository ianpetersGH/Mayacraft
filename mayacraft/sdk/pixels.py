"""Pixel art: pure-numpy masks from a character grid and legend, drawn on one canvas plane.

Contract: this module is pure numpy and never imports Canvas; it returns `(block, Mask)` pairs
(`Mask` as in `mayacraft.sdk.shapes`) that Canvas applies in order.

Grid layout: `grid` is a list of equal-length strings; row 0 is the **top** (or, on the "xz"
plane, the north) row, and column 0 is the leftmost character. Planes, with (x, y, z) the
position of the bottom-left character (top-left on "xz"):

- "xy": column c -> x + c, row r -> y + (rows - 1 - r), at fixed z (read from the south).
- "zy": column c -> z + c, row r -> y + (rows - 1 - r), at fixed x (read from the west).
- "xz": column c -> x + c, row r -> z + r, at fixed y (read from above, north up).
"""

from __future__ import annotations

from typing import Literal

import numpy as np

from mayacraft.sdk.shapes import Mask

Plane = Literal["xy", "zy", "xz", "yz"]
BLANK = " ."  # characters that never draw and need no legend entry


def pixel_masks(
    grid: list[str], x: int, y: int, z: int, plane: Plane, legend: dict[str, str]
) -> list[tuple[str, Mask]]:
    """Return (block, Mask) pairs in first-appearance order; spaces/dots are skipped.

    Reject ragged rows, unknown planes or missing legend characters; yz aliases zy.
    """
    if plane == "yz":
        plane = "zy"
    if plane not in _AXES:
        raise ValueError(f"unknown plane {plane!r}; use one of {sorted(_AXES)}")
    chars = _grid_chars(grid, legend)
    if not chars:
        return []
    plane_cells = _plane_cells(grid, plane)  # [col][row-up-or-down] char grid
    return [(legend[ch], _char_mask(plane_cells == ch, x, y, z, plane)) for ch in chars]


# For each plane: which canvas axes the grid's columns and rows run along.
_AXES: dict[str, tuple[int, int]] = {"xy": (0, 1), "zy": (2, 1), "xz": (0, 2)}


def _grid_chars(grid: list[str], legend: dict[str, str]) -> list[str]:
    if any(len(row) != len(grid[0]) for row in grid):
        raise ValueError("pixel grid rows must all have the same length")
    chars: list[str] = []
    for r, row in enumerate(grid):
        for c, ch in enumerate(row):
            if ch in BLANK or ch in chars:
                continue
            if ch not in legend:
                raise ValueError(f"pixel character {ch!r} at row {r}, column {c} not in legend")
            chars.append(ch)
    return chars


def _plane_cells(grid: list[str], plane: Plane) -> np.ndarray:
    cells = np.array([list(row) for row in grid], dtype="<U1").reshape(len(grid), -1)
    if plane != "xz":
        cells = cells[::-1]  # row 0 is the top: flip so v grows upward
    return cells.T


def _char_mask(hits: np.ndarray, x: int, y: int, z: int, plane: Plane) -> Mask:
    cols, vs = np.nonzero(hits)
    c0, v0 = int(cols.min()), int(vs.min())
    flat = hits[c0 : int(cols.max()) + 1, v0 : int(vs.max()) + 1]
    u_axis, v_axis = _AXES[plane]
    shape = [1, 1, 1]
    shape[u_axis], shape[v_axis] = flat.shape
    offset = [x, y, z]
    offset[u_axis] += c0
    offset[v_axis] += v0
    mask = flat.reshape(shape) if u_axis < v_axis else flat.T.reshape(shape)
    return (offset[0], offset[1], offset[2]), mask
