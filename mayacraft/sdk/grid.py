"""Canvas storage helpers: voxel grid, palette, masks and transforms at indices (x, y + 16, z)."""

from __future__ import annotations

import numpy as np

from mayacraft.models import Vec3
from mayacraft.palette.ids import parse_id

MAX_BLOCKS = 65536  # uint16 voxel values


def intern(blocks: list[str], cache: dict[str, int], block: str) -> int:
    """Return the palette index, caching spellings and appending the canonical id if new."""
    value = cache.get(block)
    if value is not None:
        return value
    canonical = str(parse_id(block))
    if canonical in blocks[1:]:
        value = blocks.index(canonical, 1)
    else:
        if len(blocks) >= MAX_BLOCKS:
            raise ValueError(f"a canvas holds at most {MAX_BLOCKS - 1} different blocks")
        blocks.append(canonical)
        value = len(blocks) - 1
    cache[block] = value
    return value


def clip(shape: tuple[int, ...], start: Vec3, size: Vec3) -> tuple[tuple, tuple] | None:
    """Return intersecting (grid, box) slices, or None; coordinates are voxel indices."""
    dst, src = [], []
    for first, n, limit in zip(start, size, shape, strict=True):
        lo, hi = max(first, 0), min(first + n, limit)
        if hi <= lo:
            return None
        dst.append(slice(lo, hi))
        src.append(slice(lo - first, hi - first))
    return tuple(dst), tuple(src)


def write_mask(voxels: np.ndarray, start: Vec3, mask: np.ndarray, values: object) -> int:
    """Write values at mask cells from voxel index start; return the clipped cell count."""
    total = int(mask.sum())
    parts = clip(voxels.shape, start, mask.shape)
    if parts is None:
        return total
    dst, src = parts
    inside = mask[src]
    target = voxels[dst]
    target[inside] = np.asarray(values)[src][inside] if np.ndim(values) else values
    return total - int(inside.sum())


def write_box(voxels: np.ndarray, lo: Vec3, hi: Vec3, value: int, thickness: int | None) -> int:
    """Fill inclusive lo..hi (shell if thickness is set); return the clipped cell count."""
    size = tuple(b - a + 1 for a, b in zip(lo, hi, strict=True))
    total = int(np.prod(size))
    if thickness:
        total -= int(np.prod([max(0, s - 2 * thickness) for s in size]))
    parts = clip(voxels.shape, lo, size)
    if parts is None:
        return total
    dst, _ = parts
    if not thickness:
        voxels[dst] = value
        return total - voxels[dst].size
    axes = [np.arange(s.start, s.stop) for s in dst]
    inner = [
        (c >= a + thickness) & (c <= b - thickness) for c, a, b in zip(axes, lo, hi, strict=True)
    ]
    keep = ~(inner[0][:, None, None] & inner[1][None, :, None] & inner[2][None, None, :])
    voxels[dst][keep] = value
    return total - int(keep.sum())


def turn(voxels: np.ndarray, rotate: int, mirror: bool) -> np.ndarray:
    """Mirror x then rotate clockwise from above, re-anchoring the footprint at index zero."""
    if rotate not in (0, 90, 180, 270):
        raise ValueError(f"rotate must be 0, 90, 180 or 270, not {rotate!r}")
    out = voxels[::-1] if mirror else voxels
    for _ in range(rotate // 90):
        out = np.transpose(out, (2, 1, 0))[::-1]  # (x, z) -> (depth - 1 - z, x): east to south
    return out


def matches(blocks: list[str], old: str) -> np.ndarray:
    """Match palette values by bare name or exact properties; untouched value zero never matches."""
    want = parse_id(old)
    table = np.zeros(len(blocks), dtype=bool)
    for i, block in enumerate(blocks[1:], start=1):
        have = parse_id(block)
        table[i] = have == want if want.props else have.name == want.name
    return table


def placed(blocks: list[str]) -> np.ndarray:
    """Return a boolean palette lookup for placed blocks, excluding untouched and air."""
    return np.array([b not in ("", "air") for b in blocks], dtype=bool)
