"""Shape masks: pure-numpy voxel masks (sphere, cylinder, cone, line, ...) that Canvas applies.

Contract: this module is pure numpy and never imports Canvas. Every function returns a `Mask`:
`(offset, mask)`, where `mask` is a boolean array of shape `(sx, sy, sz)` indexed `[x][y][z]` and
`offset` is the canvas-local `(x, y, z)` of `mask[0, 0, 0]`. Cell `mask[i, j, k]` is canvas cell
`(offset[0] + i, offset[1] + j, offset[2] + k)`. Masks may extend past the canvas; Canvas clips.

Rounding rules shared by every round shape: centres are integer cells, and a cell is inside when
the distance between cell centres is ≤ the radius, so a sphere of radius `r` is `2r + 1` wide.
`hollow=True` keeps only the cells of the solid that have a face-neighbour (6-connected) outside
it, so walls are one block thick. A radius of 0 is one cell; negative sizes raise ValueError.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

import numpy as np

from mayacraft.models import Vec3

Mask = tuple[Vec3, np.ndarray]
Axis = Literal["x", "y", "z"]
_AXES = ("x", "y", "z")


def line(p0: Vec3, p1: Vec3, thickness: int = 1) -> Mask:
    """Straight 3-D line from p0 to p1, both ends included (3-D Bresenham).

    With `thickness` t > 1 every line cell becomes a t×t×t cube centred on it (the extra cell
    goes to the + side when t is even).

    Example: `line((0, 0, 0), (9, 4, 0))` -> 10 cells, one per x.
    """
    _check(thickness - 1)
    a, b = np.array(p0), np.array(p1)
    n = int(np.abs(b - a).max())
    t = np.arange(n + 1)[:, None]
    pts = a + ((2 * t * (b - a) + n) // (2 * n) if n else 0 * t)
    lo = pts.min(axis=0) - (thickness - 1) // 2
    shape = pts.max(axis=0) - pts.min(axis=0) + thickness
    mask = np.zeros(tuple(shape), dtype=bool)
    rel = pts - pts.min(axis=0)
    for d in np.ndindex(thickness, thickness, thickness):
        i = rel + d
        mask[i[:, 0], i[:, 1], i[:, 2]] = True
    return _offset(lo), mask


def sphere(cx: int, cy: int, cz: int, r: int, hollow: bool = False) -> Mask:
    """Ball of radius r centred on (cx, cy, cz); `hollow` keeps the one-block shell.

    Example: `sphere(10, 10, 10, 5)` -> offset (5, 5, 5), mask shape (11, 11, 11).
    """
    return ellipsoid(cx, cy, cz, r, r, r, hollow)


def ellipsoid(cx: int, cy: int, cz: int, rx: int, ry: int, rz: int, hollow: bool = False) -> Mask:
    """Ellipsoid with radii rx, ry, rz centred on (cx, cy, cz): (dx/rx)²+(dy/ry)²+(dz/rz)² ≤ 1.

    Example: `ellipsoid(10, 5, 10, 6, 3, 4)` -> mask shape (13, 7, 9).
    """
    _check(rx, ry, rz)
    solid = _round(rx, ry, rz)
    return (cx - rx, cy - ry, cz - rz), _shell(solid) if hollow else solid


def cylinder(
    cx: int, y0: int, cz: int, r: int, h: int, hollow: bool = False, axis: Axis = "y"
) -> Mask:
    """Cylinder of radius r and length h; (cx, y0, cz) is the centre of its start face.

    It extends h cells along +axis from the start face (axis "y": y0 .. y0+h-1). `hollow`
    makes a tube: open ends, one-block side wall.

    Example: `cylinder(8, 0, 8, 3, 10)` -> a tower 7 wide and 10 tall standing on y=0.
    """
    _check(r, h)
    k = _AXES.index(axis)
    flat = _shell(_round(r, r)) if hollow else _round(r, r)
    mask = np.repeat(np.expand_dims(flat, k), h, axis=k)
    off = [c - r for c in (cx, y0, cz)]
    off[k] = (cx, y0, cz)[k]
    return _offset(off), mask


def cone(cx: int, y0: int, cz: int, r: int, h: int, hollow: bool = False) -> Mask:
    """Upright cone: base disc of radius r at y0, centred on (cx, cz), tapering to one cell at
    y0+h-1 (the radius at layer i is r * (h - 1 - i) / (h - 1), rounded to the nearest int).

    Example: `cone(8, 10, 8, 4, 6)` -> a pointed roof from y=10 to y=15.
    """
    _check(r, h)
    i = np.arange(h)
    radii = np.floor(r * (h - 1 - i) / max(h - 1, 1) + 0.5)
    d2 = np.arange(-r, r + 1) ** 2
    solid = d2[:, None, None] + d2[None, None, :] <= (radii**2)[None, :, None]
    return (cx - r, y0, cz - r), _shell(solid) if hollow else solid


def pyramid(x0: int, y0: int, z0: int, base: int, h: int, hollow: bool = False) -> Mask:
    """Stepped square pyramid: layer i (y0+i) is the square inset by i cells on every side of the
    base square with corner (x0, z0) and side `base`; it stops after h layers or a 1-2 cell top.

    Example: `pyramid(0, 0, 0, 9, 5)` -> layers 9×9, 7×7, 5×5, 3×3, 1×1.
    """
    _check(base, h)
    i = np.arange(min(h, (base + 1) // 2))[None, :]
    d = np.arange(base)[:, None]
    side = (d >= i) & (d <= base - 1 - i)
    solid = side[:, :, None] & side[None, :, :].transpose(0, 2, 1)
    return (x0, y0, z0), _shell(solid) if hollow else solid


def dome(cx: int, y0: int, cz: int, r: int, hollow: bool = True) -> Mask:
    """Upper half of a sphere of radius r whose centre is (cx, y0, cz): cells y0 .. y0+r.

    Hollow by default (a roof: the sphere's shell, open at the base); `hollow=False` gives a
    solid mound.

    Example: `dome(16, 12, 16, 6)` -> a shell 13 wide and 7 tall sitting on y=12.
    """
    _, ball = sphere(cx, y0, cz, r, hollow)
    return (cx - r, y0, cz - r), ball[:, r:, :]


def disc(cx: int, y: int, cz: int, r: int, axis: Axis = "y") -> Mask:
    """Flat filled circle of radius r, one cell thick, centred on (cx, y, cz), perpendicular to
    `axis` ("y": lying flat; "x" or "z": standing up).

    Example: `disc(8, 0, 8, 5)` -> a round plaza 11 wide at y=0.
    """
    return ellipse(cx, y, cz, r, r, axis)


def ellipse(cx: int, y: int, cz: int, ra: int, rb: int, axis: Axis = "y") -> Mask:
    """Flat filled ellipse, one cell thick, perpendicular to `axis`. `ra` and `rb` are the radii
    along the two other axes in x, y, z order (axis "y": ra along x, rb along z).

    Example: `ellipse(10, 0, 10, 8, 4)` -> an oval pond 17 by 9 at y=0.
    """
    _check(ra, rb)
    k = _AXES.index(axis)
    mask = np.expand_dims(_round(ra, rb), k)
    centre = (cx, y, cz)
    off = [
        centre[j] - rad for j, rad in zip([a for a in range(3) if a != k], (ra, rb), strict=True)
    ]
    off.insert(k, centre[k])
    return _offset(off), mask


def prism(polygon_xz: Sequence[tuple[int, int]], y0: int, h: int) -> Mask:
    """Vertical prism: the polygon (vertices (x, z) in order, edges included) extruded from y0
    through y0+h-1. A cell is inside when its centre lies in or on the polygon.

    Example: `prism([(0, 0), (10, 0), (5, 8)], 0, 1)` -> a triangular plaza at y=0.
    """
    _check(h)
    if not polygon_xz:
        raise ValueError("prism needs at least one vertex")
    v = np.array(polygon_xz)
    lo, hi = v.min(axis=0), v.max(axis=0)
    px = np.arange(lo[0], hi[0] + 1)[:, None]
    pz = np.arange(lo[1], hi[1] + 1)[None, :]
    inside = np.zeros((px.size, pz.size), dtype=bool)
    for (xi, zi), (xj, zj) in zip(v, np.roll(v, -1, axis=0), strict=True):
        inside ^= _crosses(px, pz, xi, zi, xj, zj)
    for (xi, zi), (xj, zj) in zip(v, np.roll(v, -1, axis=0), strict=True):
        inside |= _on_segment(px, pz, xi, zi, xj, zj)
    return (int(lo[0]), y0, int(lo[1])), np.repeat(inside[:, None, :], h, axis=1)


def _check(*sizes: int) -> None:
    if any(n < 0 for n in sizes):
        raise ValueError(f"shape sizes must be >= 0, got {sizes}")


def _offset(values: Sequence[int] | np.ndarray) -> Vec3:
    x, y, z = (int(v) for v in values)
    return x, y, z


def _round(*radii: int) -> np.ndarray:
    """Centred ellipse/ellipsoid mask, one axis per radius; radius zero is one cell wide."""
    total = np.zeros((1,) * len(radii))
    for k, r in enumerate(radii):
        d = np.arange(-r, r + 1, dtype=float)
        term = (d / r) ** 2 if r else np.zeros(1)
        total = total + term.reshape([-1 if j == k else 1 for j in range(len(radii))])
    return total <= 1 + 1e-9


def _shell(solid: np.ndarray) -> np.ndarray:
    """Cells of solid with a face-neighbour outside it, in any number of dimensions."""
    padded = np.pad(solid, 1)
    core = tuple(slice(1, -1) for _ in range(solid.ndim))
    interior = solid.copy()
    for axis in range(solid.ndim):
        for step in (-1, 1):
            interior &= np.roll(padded, step, axis=axis)[core]
    return solid & ~interior


def _crosses(px: np.ndarray, pz: np.ndarray, xi: int, zi: int, xj: int, zj: int) -> np.ndarray:
    """Even-odd rule: does a +x ray from (px, pz) cross edge (xi, zi)-(xj, zj)?"""
    straddles = (zi > pz) != (zj > pz)
    with np.errstate(divide="ignore", invalid="ignore"):
        x_at = xi + (xj - xi) * (pz - zi) / (zj - zi)
    return straddles & (px < x_at)


def _on_segment(px: np.ndarray, pz: np.ndarray, xi: int, zi: int, xj: int, zj: int) -> np.ndarray:
    """Whether point (px, pz) lies on segment (xi, zi)-(xj, zj)."""
    collinear = (xj - xi) * (pz - zi) - (zj - zi) * (px - xi) == 0
    in_x = (min(xi, xj) <= px) & (px <= max(xi, xj))
    in_z = (min(zi, zj) <= pz) & (pz <= max(zi, zj))
    return collinear & in_x & in_z
