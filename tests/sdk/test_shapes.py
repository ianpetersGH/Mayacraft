"""Tests for the pure-numpy shape masks: counts, symmetry, hollow shells, axes, line, prism."""

from __future__ import annotations

import math

import numpy as np
import pytest

from mayacraft.sdk import shapes

# Lattice-point counts of x²+y²+z² ≤ r² and x²+z² ≤ r² (Gauss sphere and circle problems).
SPHERE_COUNTS = {0: 1, 1: 7, 2: 33, 3: 123, 4: 257, 5: 515}
DISC_COUNTS = {0: 1, 1: 5, 2: 13, 3: 29, 4: 49, 5: 81}


def _faces(mask: np.ndarray) -> list[np.ndarray]:
    """The six face-neighbour views of `mask`, padded with False outside."""
    p = np.pad(mask, 1)
    core = tuple(slice(1, -1) for _ in range(mask.ndim))
    return [np.roll(p, s, axis=a)[core] for a in range(mask.ndim) for s in (-1, 1)]


def _reach_outside(wall: np.ndarray) -> np.ndarray:
    """Cells reachable from outside the box by face steps that never cross `wall`."""
    free = ~np.pad(wall, 1)
    seen = np.zeros_like(free)
    seen[(0,) * free.ndim] = True
    while True:
        grown = seen.copy()
        for a in range(free.ndim):
            for s in (-1, 1):
                grown |= np.roll(seen, s, axis=a)
        grown &= free
        if (grown == seen).all():
            return seen[tuple(slice(1, -1) for _ in range(wall.ndim))]
        seen = grown


def _assert_shell(solid: np.ndarray, hollow: np.ndarray) -> None:
    """`hollow` is a closed, one-block-thick shell that is a subset of `solid`."""
    assert hollow.shape == solid.shape
    assert not (hollow & ~solid).any(), "shell leaves the solid"
    interior = solid & ~hollow
    for face in _faces(solid):
        assert not (interior & ~face).any(), "interior cell touches the outside"
    touches_out = np.zeros_like(solid)
    for face in _faces(solid):
        touches_out |= ~face
    assert (hollow == solid & touches_out).all(), "shell thicker than one block"
    assert not (_reach_outside(hollow) & interior).any(), "shell is not closed"


@pytest.mark.parametrize("r", sorted(SPHERE_COUNTS))
def test_sphere_counts_and_box(r: int) -> None:
    off, m = shapes.sphere(10, 10, 10, r)
    assert off == (10 - r,) * 3 and m.shape == (2 * r + 1,) * 3
    assert m.dtype == bool and m.sum() == SPHERE_COUNTS[r]


@pytest.mark.parametrize("r", sorted(DISC_COUNTS))
def test_disc_counts(r: int) -> None:
    assert shapes.disc(0, 0, 0, r)[1].sum() == DISC_COUNTS[r]
    assert shapes.cylinder(0, 0, 0, r, 3)[1].sum() == 3 * DISC_COUNTS[r]


@pytest.mark.parametrize(
    ("mask", "volume"),
    [
        (shapes.sphere(0, 0, 0, 20)[1], 4 / 3 * math.pi * 20**3),
        (shapes.ellipsoid(0, 0, 0, 20, 12, 16)[1], 4 / 3 * math.pi * 20 * 12 * 16),
        (shapes.cylinder(0, 0, 0, 15, 10)[1], math.pi * 15**2 * 10),
        (shapes.ellipse(0, 0, 0, 30, 18)[1], math.pi * 30 * 18),
        (shapes.dome(0, 0, 0, 20, hollow=False)[1], 2 / 3 * math.pi * 20**3),
        (shapes.cone(0, 0, 0, 20, 41)[1], math.pi * 20**2 * 41 / 3),
    ],
)
def test_large_volume_within_tolerance(mask: np.ndarray, volume: float) -> None:
    """Voxel counts stay within 6% of the analytic volume (area for the flat ellipse)."""
    assert abs(mask.sum() - volume) / volume < 0.06


def test_docstring_examples() -> None:
    assert shapes.ellipsoid(10, 5, 10, 6, 3, 4)[1].shape == (13, 7, 9)
    assert shapes.cylinder(8, 0, 8, 3, 10)[1].shape == (7, 10, 7)
    assert shapes.dome(16, 12, 16, 6)[1].shape == (13, 7, 13)
    assert shapes.ellipse(10, 0, 10, 8, 4)[1].shape == (17, 1, 9)
    assert shapes.line((0, 0, 0), (9, 4, 0))[1].sum() == 10


def test_cone_layers_taper_to_one_cell() -> None:
    off, m = shapes.cone(8, 10, 8, 4, 6)
    assert off == (4, 10, 4)
    assert list(m.sum(axis=(0, 2))) == [49, 29, 13, 13, 5, 1]  # radii 4, 3, 2, 2, 1, 0


@pytest.mark.parametrize(("base", "layers"), [(9, [81, 49, 25, 9, 1]), (8, [64, 36, 16, 4])])
def test_pyramid_layers(base: int, layers: list[int]) -> None:
    off, m = shapes.pyramid(3, 1, 2, base, 10)
    assert off == (3, 1, 2) and list(m.sum(axis=(0, 2))) == layers
    assert list(shapes.pyramid(0, 0, 0, base, 2)[1].sum(axis=(0, 2))) == layers[:2]


@pytest.mark.parametrize(
    ("mask", "flips", "swap_xz"),
    [
        (shapes.sphere(0, 0, 0, 6)[1], (0, 1, 2), True),
        (shapes.ellipsoid(0, 0, 0, 7, 4, 5)[1], (0, 1, 2), False),
        (shapes.cylinder(0, 0, 0, 5, 4)[1], (0, 2), True),
        (shapes.cone(0, 0, 0, 6, 7)[1], (0, 2), True),
        (shapes.pyramid(0, 0, 0, 11, 6)[1], (0, 2), True),
        (shapes.dome(0, 0, 0, 7)[1], (0, 2), True),
        (shapes.disc(0, 0, 0, 7)[1], (0, 2), True),
        (shapes.ellipse(0, 0, 0, 7, 3)[1], (0, 2), False),
        (shapes.prism([(0, 0), (10, 0), (5, 8)], 0, 2)[1], (0,), False),
    ],
)
def test_symmetry(mask: np.ndarray, flips: tuple[int, ...], swap_xz: bool) -> None:
    for axis in flips:
        assert (np.flip(mask, axis) == mask).all()
    if swap_xz:
        assert (mask.transpose(2, 1, 0) == mask).all()


@pytest.mark.parametrize(
    "make",
    [
        lambda h: shapes.sphere(5, 5, 5, 5, hollow=h),
        lambda h: shapes.sphere(0, 0, 0, 1, hollow=h),
        lambda h: shapes.ellipsoid(0, 0, 0, 8, 3, 5, hollow=h),
        lambda h: shapes.cone(0, 0, 0, 6, 9, hollow=h),
        lambda h: shapes.pyramid(0, 0, 0, 13, 7, hollow=h),
    ],
)
def test_hollow_is_closed_one_thick_subset(make) -> None:
    (o1, solid), (o2, hollow) = make(False), make(True)
    _assert_shell(solid, hollow)
    assert o1 == o2 and (hollow.sum() < solid.sum() or solid.sum() <= 7)


@pytest.mark.parametrize("axis", ["x", "y", "z"])
def test_hollow_cylinder_is_open_tube(axis: str) -> None:
    solid = shapes.cylinder(0, 0, 0, 6, 5, axis=axis)[1]
    tube = shapes.cylinder(0, 0, 0, 6, 5, hollow=True, axis=axis)[1]
    k = "xyz".index(axis)
    ring, disc = np.take(tube, 0, axis=k), np.take(solid, 0, axis=k)
    for i in range(5):
        assert (np.take(tube, i, axis=k) == ring).all()
    _assert_shell(disc, ring)


def test_hollow_dome_is_open_sphere_shell() -> None:
    solid = shapes.dome(0, 0, 0, 6, hollow=False)[1]
    shell = shapes.dome(0, 0, 0, 6)[1]
    assert (shell == shapes.sphere(0, 0, 0, 6, hollow=True)[1][:, 6:, :]).all()
    assert not (shell & ~solid).any() and shell.sum() < solid.sum()
    floored = np.concatenate([np.ones_like(shell[:, :1, :]), shell], axis=1)
    inside = np.concatenate([np.zeros_like(solid[:, :1, :]), solid & ~shell], axis=1)
    assert not (_reach_outside(floored) & inside).any(), "dome leaks above its base"


@pytest.mark.parametrize("axis", ["x", "y", "z"])
def test_cylinder_axes(axis: str) -> None:
    off, m = shapes.cylinder(10, 20, 30, 3, 8, axis=axis)
    k = "xyz".index(axis)
    expect_off = [c - 3 for c in (10, 20, 30)]
    expect_off[k] = (10, 20, 30)[k]
    assert off == tuple(expect_off)
    assert m.shape[k] == 8 and m.sum() == 8 * DISC_COUNTS[3]
    assert (np.moveaxis(m, k, 1) == shapes.cylinder(0, 0, 0, 3, 8)[1]).all()


@pytest.mark.parametrize("axis", ["x", "y", "z"])
def test_disc_and_ellipse_axes(axis: str) -> None:
    k = "xyz".index(axis)
    off, m = shapes.disc(10, 20, 30, 4, axis=axis)
    assert m.shape[k] == 1 and off[k] == (10, 20, 30)[k] and m.sum() == DISC_COUNTS[4]
    off, m = shapes.ellipse(10, 20, 30, 5, 2, axis=axis)
    others = [a for a in range(3) if a != k]
    assert [m.shape[a] for a in others] == [11, 5]
    assert [off[a] for a in others] == [(10, 20, 30)[others[0]] - 5, (10, 20, 30)[others[1]] - 2]


@pytest.mark.parametrize(
    ("p0", "p1"),
    [
        *[((0, 0, 0), (9, 4, 0)), ((3, -2, 7), (-5, 9, 1))],
        *[((0, 0, 0), (0, 0, 0)), ((1, 1, 1), (6, 6, 6))],
    ],
)
def test_line_connected_with_endpoints(p0, p1) -> None:
    off, m = shapes.line(p0, p1)
    cells = {tuple(int(v) for v in c) for c in np.argwhere(m) + off}
    assert p0 in cells and p1 in cells
    assert len(cells) == max(abs(a - b) for a, b in zip(p0, p1, strict=True)) + 1
    seen, todo = {p0}, [p0]
    while todo:  # 26-neighbour flood fill from p0 must reach every cell
        c = todo.pop()
        near = {n for n in cells if max(abs(a - b) for a, b in zip(c, n, strict=True)) == 1} - seen
        seen |= near
        todo.extend(near)
    assert seen == cells
    assert len(cells) == shapes.line(p1, p0)[1].sum()


def test_line_thickness() -> None:
    off, m = shapes.line((0, 0, 0), (0, 5, 0), thickness=2)
    assert off == (0, 0, 0) and m.shape == (2, 7, 2) and m.all()
    off, m = shapes.line((5, 5, 5), (5, 5, 5), thickness=3)
    assert off == (4, 4, 4) and m.shape == (3, 3, 3) and m.all()


def test_prism_concave_u_shape() -> None:
    u = [(0, 0), (6, 0), (6, 6), (4, 6), (4, 2), (2, 2), (2, 6), (0, 6)]
    off, m = shapes.prism(u, 2, 3)
    assert off == (0, 2, 0) and m.shape == (7, 3, 7)
    expect = np.ones((7, 7), dtype=bool)
    expect[3, 3:] = False  # the notch between the arms; its edges stay filled
    for layer in range(3):
        assert (m[:, layer, :] == expect).all()


def test_prism_concave_chevron_and_triangle() -> None:
    off, m = shapes.prism([(0, 0), (4, 2), (8, 0), (4, 8)], 0, 1)
    cell = {tuple(int(v) for v in c) for c in np.argwhere(m[:, 0, :]) + (off[0], off[2])}
    assert (4, 1) not in cell and (4, 2) in cell and (4, 8) in cell and (0, 0) in cell
    assert (1, 0) not in cell and (2, 1) in cell
    tri = shapes.prism([(0, 0), (10, 0), (5, 8)], 0, 1)[1][:, 0, :]
    assert tri[:, 0].all() and tri[5, 8] and tri.sum() == 47


@pytest.mark.parametrize(
    "call",
    [
        lambda: shapes.sphere(0, 0, 0, -1),
        lambda: shapes.ellipsoid(0, 0, 0, 1, -2, 1),
        lambda: shapes.cylinder(0, 0, 0, 2, -1),
        lambda: shapes.cone(0, 0, 0, -1, 3),
        lambda: shapes.pyramid(0, 0, 0, 5, -1),
        lambda: shapes.dome(0, 0, 0, -3),
        lambda: shapes.disc(0, 0, 0, -1),
        lambda: shapes.ellipse(0, 0, 0, 2, -1),
        lambda: shapes.prism([(0, 0), (1, 1)], 0, -1),
        lambda: shapes.prism([], 0, 1),
        lambda: shapes.line((0, 0, 0), (1, 1, 1), thickness=0),
    ],
)
def test_negative_sizes_raise(call) -> None:
    with pytest.raises(ValueError):
        call()
