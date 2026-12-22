"""Small turtle statue: primitive shapes, seeded shell details, and a pixel flower."""

import random

from mayacraft.sdk.canvas import Canvas


def _shell_pattern(c: Canvas, cx: int, cz: int) -> None:
    """Recolour the top surface without adding floating decoration."""
    for dx in (-4, -2, 0, 2, 4):
        for dz in (-2, 0, 2):
            x, z = cx + dx, cz + dz
            top = c.height_at(x, z) - 1
            c.set(x, top, z, random.choice(["lime_concrete", "green_terracotta"]))


def build(c: Canvas, brief: dict) -> None:
    """Build the turtle; e.g. build(Canvas(22, 22, 14), {"seed": 0})."""
    random.seed(brief["seed"])
    cx, cz = c.width // 2, c.depth // 2 - 1

    # y=0 is above the basemap; ground at -1 keeps every foot grounded.
    c.box(1, -1, 1, c.width - 2, -1, c.depth - 2, "grass_block")
    for dx in (-7, 3):
        for dz in (-4, 2):
            c.box(cx + dx, 0, cz + dz, cx + dx + 4, 1, cz + dz + 2, "lime_concrete")
    c.line((cx, 1, cz - 7), (cx, 1, cz - 4), "lime_concrete")

    # Draw the shell before surface details; later writes replace earlier ones.
    c.ellipsoid(cx, 3, cz, 6, 3, 5, "green_concrete")
    c.ellipse(cx, 1, cz, 6, 5, "green_terracotta")
    _shell_pattern(c, cx, cz)
    c.ellipsoid(cx, 2, cz + 7, 2, 2, 3, "lime_concrete")
    for dx in (-1, 1):
        c.set(cx + dx, 3, cz + 9, "black_concrete")
    c.set(cx, 1, cz + 10, "black_concrete")

    # height_at returns the next free cell, so the stem starts on the shell.
    stem_y = c.height_at(cx, cz)
    c.box(cx, stem_y, cz, cx, stem_y + 1, cz, "green_concrete")
    c.pixels(
        ["..P..", ".PPP.", "PPYPP", ".PPP.", "..P.."],
        cx - 2,
        stem_y + 1,
        cz,
        plane="xy",
        legend={"P": "pink_concrete", "Y": "yellow_concrete"},
    )
