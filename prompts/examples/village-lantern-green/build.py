"""Lantern Green: six colorful cottages around a fountain and a small orchard hill."""

import random

from mayacraft.sdk import parts
from mayacraft.sdk.canvas import Canvas


def _path(c: Canvas, x: int, z: int, length: int, width: int, rotation=0) -> None:
    """Stamp paving at ground level; rotation swaps a road's width and length."""
    paving = parts.road(length, width, block="stone_bricks", lines=False)
    c.stamp(paving, x, -1, z, rotate=rotation)


def _lamp(c: Canvas, x: int, z: int) -> None:
    """Use solid light blocks on short posts, avoiding support-sensitive lanterns."""
    c.box(x, 0, z, x, 2, z, "oak_fence")
    c.set(x, 3, z, "glowstone")
    c.set(x, 4, z, "spruce_planks")


def _orchard(c: Canvas) -> None:
    """Stamp a compact terraced hill, then anchor trunks using terrain heights."""
    hill = Canvas(17, 17, 8)
    hill.heightmap(lambda x, z: max(0, 4 - max(abs(x - 8), abs(z - 8)) // 2))
    # Discard buried foundation writes; skipped air preserves the existing ground.
    hill.clear((0, -16, 0, 16, -1, 16))
    c.stamp(hill, 54, 0, 3)
    # Each tree's local center is (2, 2); measuring there prevents floating trunks.
    for x, z, kind in [(56, 5, "oak"), (63, 9, "cherry"), (56, 12, "oak")]:
        ground = c.height_at(x + 2, z + 2)
        c.stamp(parts.tree(kind=kind, height=7), x, ground, z)
    # A one-block rise per terrace makes the hill reachable from the southern path.
    for z in range(15, 22):
        y = c.height_at(62, z) - 1
        c.box(61, y, z, 63, y, z, "stone_bricks")


def _cottages(c: Canvas) -> None:
    """Arrange the same square cottage footprint as a ring facing the green."""
    colors = ["pink", "yellow", "light_blue", "lime", "orange", "white"]
    random.shuffle(colors)
    # (x, z, rotation): north doors turn south; east/west doors turn inward.
    sites = [(20, 14, 180), (43, 14, 180), (8, 31, 90), (55, 31, 270), (20, 47, 0), (43, 47, 0)]
    for index, (x, z, rotation) in enumerate(sites):
        roof = "spruce_planks" if index % 2 else "dark_prismarine"
        cottage = parts.house(9, 9, 1, f"{colors[index]}_concrete", roof)
        # Explicit doorway air survives stamping; plain roof blocks rotate safely.
        c.stamp(cottage, x, 0, z, rotate=rotation, skip_air=False)
    # Door spurs join the square loop, with one solid doorstep at each house.
    for x in (24, 47):
        _path(c, x - 1, 23, 5, 3)
        _path(c, x - 1, 44, 3, 3)
        c.box(x - 1, -1, 23, x + 1, -1, 23, "cobblestone")
        c.box(x - 1, -1, 46, x + 1, -1, 46, "cobblestone")
    c.box(17, -1, 34, 17, -1, 36, "cobblestone")
    c.box(54, -1, 34, 54, -1, 36, "cobblestone")


def build(c: Canvas, brief: dict) -> None:
    """Build the village deterministically; e.g. build(Canvas(72, 72, 32), brief)."""
    random.seed(brief["seed"])
    # One visible grass layer keeps flat terrain cheap; only the hill needs depth.
    c.box(0, -1, 0, 71, -1, 71, "grass_block")
    _orchard(c)

    # A square path loop organizes the homes; crossed paths meet at a round plaza.
    for z in (26, 42):
        _path(c, 17, z, 38, 3, rotation=90)
    for x in (17, 52):
        _path(c, x, 26, 19, 3)
    _path(c, 33, 15, 53, 5)
    _path(c, 17, 34, 38, 3, rotation=90)
    _path(c, 52, 26, 12, 3, rotation=90)
    _path(c, 61, 21, 8, 3)
    c.disc(35, -1, 35, 10, "stone_bricks")
    c.disc(35, -1, 35, 6, "smooth_stone")
    _cottages(c)
    # The fountain part supplies its own basin and enclosed spout.
    c.stamp(parts.fountain(3), 32, 0, 32)
    c.stamp(
        parts.tower(3, 12, "stone_bricks", roof="dark_prismarine"),
        32,
        0,
        8,
        rotate=180,
        skip_air=False,
    )
    c.box(34, -1, 15, 36, -1, 15, "cobblestone")
    c.stamp(parts.gate(7, 5, "oak_log[axis=y]"), 31, 0, 64, skip_air=False)
    c.box(31, 6, 64, 39, 6, 64, "dark_prismarine")

    for x, z in [(29, 28), (41, 28), (29, 42), (41, 42), (30, 59), (40, 59)]:
        _lamp(c, x, z)
    # Low benches and flower-colored inlays leave the center easy to walk around.
    for x in (27, 42):
        c.box(x, 0, 33, x, 0, 37, "oak_planks")
    for x, z in [(19, 9), (45, 6), (6, 48), (56, 54)]:
        c.stamp(parts.tree(height=7), x, c.height_at(x + 2, z + 2), z)
    for x in (21, 48):
        c.box(x, 0, 59, x + 2, 0, 61, "moss_block")
        c.set(x + 1, 1, 60, "pink_concrete")
