"""Pad: levels natural terrain under a build and slopes its margins into the surroundings."""

from __future__ import annotations

import numpy as np

from mayacraft.models import Vec3
from mayacraft.sdk.canvas import Y_OFFSET, Canvas
from mayacraft.world.site import Terrain

# Canvas palette of a pad: voxel value -> palette id (0 is untouched).
_BLOCKS = ["", "air", "grass_block", "dirt", "sand", "sandstone", "stone", "snow_block"]
AIR = 1
_KINDS = (  # (name fragments, surface value, fill value), first match wins; else grass on dirt
    (("sand",), 4, 5),
    (("stone", "deepslate", "andesite", "diorite", "granite", "tuff", "calcite", "gravel"), 6, 6),
    (("snow", "ice"), 7, 3),
)


def pad_canvas(
    terrain: Terrain, x: int, z: int, width: int, depth: int, level: int, margin: int
) -> tuple[Canvas, Vec3]:
    """Return (canvas, origin) for a width x depth pad at (x, level, z), plus sloped margins."""
    i, j = x - margin - terrain.x0, z - margin - terrain.z0
    span_x, span_z = width + 2 * margin, depth + 2 * margin
    area = (slice(i, i + span_x), slice(j, j + span_z))
    ground, top, wet = terrain.ground[area], terrain.top[area], terrain.wet[area]
    surface = _surface(ground, level - 1, margin, width, depth)
    low = int(min(ground.min(), surface.min()))
    high = int(max(top.max(), surface.max()))
    ys = np.arange(low, high + 1)[None, :, None]
    g, s, t = ground[:, None, :], surface[:, None, :], top[:, None, :]
    face, fill = _materials(terrain.ground_names[area])
    voxels = np.zeros((span_x, ys.shape[1], span_z), np.uint16)
    voxels[:] = np.where(ys < s, np.where(ys > g, fill[:, None, :], 0), 0)
    voxels[:] = np.where(ys == s, face[:, None, :], voxels)
    inside = _distance(margin, width, depth) == 0
    clear = (ys > s) & (ys <= np.maximum(t, s)) & (inside | ~wet)[:, None, :]
    voxels[clear] = AIR
    canvas = Canvas(span_x, span_z, max(1, ys.shape[1] - Y_OFFSET))
    canvas.blocks = list(_BLOCKS)
    canvas.voxels[:, : ys.shape[1], :] = voxels
    return canvas, (x - margin, low + Y_OFFSET, z - margin)


def _distance(margin: int, width: int, depth: int) -> np.ndarray:
    """Each column's Chebyshev distance to the footprint (0 inside it)."""

    def axis(size: int) -> np.ndarray:
        n = np.arange(size + 2 * margin)
        return np.maximum(np.maximum(margin - n, n - (margin + size - 1)), 0)

    return np.maximum(axis(width)[:, None], axis(depth)[None, :])


def _surface(ground: np.ndarray, pad: int, margin: int, width: int, depth: int) -> np.ndarray:
    """The new surface y: `pad` in the footprint, sloping linearly to the ground at the edge."""
    share = _distance(margin, width, depth) / (margin + 1)
    return np.rint(pad + (ground - pad) * share).astype(np.int32)


def _materials(names: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    unique, index = np.unique(names.astype(str), return_inverse=True)
    face, fill = np.full(unique.shape, 2, np.uint16), np.full(unique.shape, 3, np.uint16)
    for k, name in enumerate(unique):
        for fragments, surface, below in _KINDS:
            if any(part in name for part in fragments):
                face[k], fill[k] = surface, below
                break
    return face[index].reshape(names.shape), fill[index].reshape(names.shape)
