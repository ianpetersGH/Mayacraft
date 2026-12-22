"""Build a blue clubhouse garden with a contained fountain and paired oak trees."""

import random

from mayacraft.sdk import parts
from mayacraft.sdk.canvas import Canvas


def _flower_bed(c: Canvas, x: int, z: int) -> None:
    """Make a raised stone planter with supported, seeded flowers."""
    c.box(x, 0, z, x + 7, 1, z + 4, "stone_bricks")
    c.box(x + 1, 1, z + 1, x + 6, 1, z + 3, "grass_block")
    for dx in (1, 3, 5):
        for dz in (1, 3):
            c.set(x + dx, 2, z + dz, random.choice(("poppy", "dandelion", "cornflower")))


def _bench(c: Canvas, x: int, z: int) -> None:
    """Make a six-block seat with two feet and a wooden back."""
    for dx in (0, 5):
        c.box(x + dx, 1, z, x + dx, 1, z + 1, "stone_bricks")
    c.box(x, 2, z, x + 5, 2, z + 1, "oak_planks")
    c.box(x, 3, z, x + 5, 3, z, "oak_planks")


def build(c: Canvas, brief: dict) -> None:
    """Lay out the garden; e.g. build(Canvas(40, 34, 18), {"seed": 0})."""
    random.seed(brief["seed"])
    center = c.width // 2
    fountain_z = c.depth - 12
    # Inclusive corners make this one visible ground layer, with a solid foundation.
    c.box(0, -1, 0, c.width - 1, -1, c.depth - 1, "stone")
    c.box(0, 0, 0, c.width - 1, 0, c.depth - 1, "grass_block")

    c.disc(center, 0, fountain_z, 6, "stone_bricks")
    c.box(center - 1, 0, 12, center + 1, 0, c.depth - 2, "stone_bricks")
    c.box(center - 3, 0, 13, center + 3, 0, 14, "stone_bricks")
    # Air in the house must carve its room and doorway into the destination.
    clubhouse = parts.house(11, 9, 1, "blue_concrete", "oak_planks")
    c.stamp(clubhouse, center - 5, c.height_at(center, 4), 4, rotate=180, skip_air=False)
    fountain = parts.fountain(3)
    c.stamp(fountain, center - 3, c.height_at(center, fountain_z), fountain_z - 3)

    tree = parts.tree(kind="oak", height=9)
    for x in (5, c.width - 12):
        c.stamp(tree, x, c.height_at(x + 3, 8), 5)
    for x in (4, c.width - 12):
        _flower_bed(c, x, fountain_z - 3)
        _bench(c, x + 1, c.depth - 7)

    # A low border leaves a five-block entrance aligned with the path and spawn.
    c.line((1, 1, 1), (c.width - 2, 1, 1), "oak_fence")
    for x in (1, c.width - 2):
        c.line((x, 1, 1), (x, 1, c.depth - 2), "oak_fence")
    c.line((1, 1, c.depth - 2), (center - 3, 1, c.depth - 2), "oak_fence")
    c.line((center + 3, 1, c.depth - 2), (c.width - 2, 1, c.depth - 2), "oak_fence")
