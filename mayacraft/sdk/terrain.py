"""Terrain heights: per-column canvas-local top-block y values for Canvas.heightmap."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

FILL_DEPTH = 3  # cells of `fill` under the `top` block
MIN_Y = -16  # lowest canvas-local y (bottom of the basemap dig depth)
HeightFn = Callable[[int, int], float]
HeightSource = HeightFn | np.ndarray


def heights(source: HeightSource, width: int, depth: int, height: int) -> np.ndarray:
    """Return integer (width, depth) heights indexed [x, z] from f(x, z) or an array.

    Round halves up and clip to [-16, height-1]; reject wrong shapes and non-finite values.
    """
    if callable(source):
        raw = np.array(
            [[float(source(x, z)) for z in range(depth)] for x in range(width)], dtype=float
        ).reshape(width, depth)
    else:
        raw = np.asarray(source, dtype=float)
        if raw.shape != (width, depth):
            raise ValueError(f"heightmap array has shape {raw.shape}, expected {(width, depth)}")
    if not np.isfinite(raw).all():
        raise ValueError("heightmap values must be finite numbers")
    rounded = np.floor(raw + 0.5)
    return np.clip(rounded, MIN_Y, height - 1).astype(np.int64)
