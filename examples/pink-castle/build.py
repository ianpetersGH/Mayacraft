"""Pink Castle on a Hill: curtain wall, four towers and a keep, sized from the canvas."""

from mayacraft.sdk import parts
from mayacraft.sdk.canvas import Canvas

PINK, TRIM, BAND, ROOF = "pink_concrete", "white_concrete", "magenta_concrete", "purple_concrete"


def _hill(c: Canvas, cx: int, cz: int, top: int, flat: float, foot: float) -> None:
    """Raise a round hill: `top` blocks high out to radius `flat`, level ground from `foot`."""

    def height(x: int, z: int) -> int:
        distance = ((x - cx) ** 2 + (z - cz) ** 2) ** 0.5
        fall = min(1.0, max(0.0, (distance - flat) / (foot - flat)))
        return round(top * (1 - fall)) - 1  # -1 is the untouched ground surface

    # Shape the hill on its own canvas and keep only what rises above the ground, so the
    # world below stays untouched; one grass layer makes the flat ground show in the preview.
    hill = Canvas(c.width, c.depth, top + 1)
    hill.heightmap(height, fill="grass_block")
    hill.clear((0, -16, 0, c.width - 1, -1, c.depth - 1))
    c.box(0, -1, 0, c.width - 1, -1, c.depth - 1, "grass_block")
    c.stamp(hill, 0, 0, 0)


def _tower(c: Canvas, x: int, z: int, y: int, r: int, h: int, flag: int) -> None:
    """A solid round tower with a band, two windows, an overhanging cone and a flag."""
    c.cylinder(x, y, z, r, h, PINK)
    c.cylinder(x, y + h - 2, z, r, 1, BAND)
    for dx, dz in ((0, r), (r, 0)):  # the south and east faces show in the preview
        c.box(x + dx, y + h - 5, z + dz, x + dx, y + h - 4, z + dz, "glass")
    c.cylinder(x, y + h, z, r + 1, 1, TRIM)
    c.cone(x, y + h + 1, z, r + 1, r + 3, ROOF)
    if flag:
        c.stamp(parts.flag(flag, "magenta"), x, y + h + r + 3, z)


def _walls(c: Canvas, cx: int, cz: int, a: int, y: int, h: int) -> None:
    """Four walls of half-width `a` with a magenta course and white battlements."""
    sides = [
        (cx - a, cz - a, cx + a, cz - a),
        (cx - a, cz + a, cx + a, cz + a),
        (cx - a, cz - a, cx - a, cz + a),
        (cx + a, cz - a, cx + a, cz + a),
    ]
    for x0, z0, x1, z1 in sides:
        c.box(x0, y, z0, x1, y + h - 1, z1, PINK)
        c.box(x0, y + h - 2, z0, x1, y + h - 2, z1, BAND)
    for step in range(-a, a + 1, 2):
        for x, z in ((cx + step, cz - a), (cx + step, cz + a), (cx - a, cz + step)):
            c.set(x, y + h, z, TRIM)
        c.set(cx + a, y + h, cz + step, TRIM)


def _keep(c: Canvas, cx: int, cz: int, k: int, y: int, h: int, spire: int) -> None:
    """The square keep: window bands, battlements, a stepped roof and the tallest spire."""
    c.box(cx - k, y, cz - k, cx + k, y + h - 1, cz + k, PINK, hollow=True)
    c.clear((cx - k + 1, y, cz - k + 1, cx + k - 1, y + h - 2, cz + k - 1))
    for level in range(y + 3, y + h - 2, 4):
        c.box(cx - k, level - 1, cz - k, cx + k, level - 1, cz + k, BAND, hollow=True)
        for offset in range(-k + 2, k - 1, 2):
            c.set(cx + offset, level + 1, cz + k, "glass")
            c.set(cx + k, level + 1, cz + offset, "glass")
    c.clear((cx, y, cz + k, cx, y + 1, cz + k))  # the keep's door faces the gate
    for step in range(-k, k + 1, 2):
        for x, z in ((cx + step, cz - k), (cx + step, cz + k), (cx - k, cz + step)):
            c.set(x, y + h, z, TRIM)
        c.set(cx + k, y + h, cz + step, TRIM)
    c.pyramid(cx - k + 1, y + h, cz - k + 1, 2 * k - 1, max(1, k - 2), ROOF)
    _tower(c, cx, cz, y + h, max(1, k // 3), spire, flag=0)
    tip = y + h + spire + max(1, k // 3) + 3
    c.stamp(parts.flag(max(3, k), "pink"), cx, tip, cz)


def _gate_and_path(c: Canvas, cx: int, cz: int, a: int, k: int, y: int, h: int, g: int) -> None:
    """Open the south wall, light the gateway and pave from the keep down to the south edge."""
    top = y + min(h - 2, 3)
    c.clear((cx - g, y, cz + a, cx + g, top, cz + a))
    c.box(cx - g - 1, y, cz + a, cx - g - 1, top + 1, cz + a, TRIM)
    c.box(cx + g + 1, y, cz + a, cx + g + 1, top + 1, cz + a, TRIM)
    c.box(cx - g - 1, top + 1, cz + a, cx + g + 1, top + 1, cz + a, TRIM)
    for x in (cx - g - 1, cx + g + 1):
        c.set(x, y, cz + a + 1, "stone_bricks")
        c.set(x, y + 1, cz + a + 1, "glowstone")
    c.box(cx - g, y - 1, cz + k + 1, cx + g, y - 1, cz + a, "stone_bricks")  # the courtyard
    for z in range(cz + a + 1, c.depth):  # outside the wall the path follows the slope
        ground = c.height_at(cx, z) - 1
        c.box(cx - g, ground, z, cx + g, ground, z, "stone_bricks")


def _garden(c: Canvas, cx: int, cz: int, a: int, y: int) -> None:
    """Tulips along the inside of the wall and cherry trees on the low ground."""
    for step in range(-a + 2, a - 1, 2):
        if abs(step) > 2:
            c.set(cx + step, y, cz + a - 1, "pink_tulip" if step % 4 else "white_tulip")
    if min(c.width, c.depth) < 48:
        return
    for x, z in ((3, 4), (c.width - 9, 3), (4, c.depth - 10), (c.width - 10, c.depth - 9)):
        c.stamp(parts.tree(kind="cherry", height=7), x, c.height_at(x + 2, z + 2), z)


def build(c: Canvas, brief: dict) -> None:
    """Build the castle on its hill; e.g. build(Canvas(64, 64, 48), brief)."""
    size = min(c.width, c.depth)
    cx, cz = c.width // 2, c.depth // 2
    a = max(4, round(size * 0.22))  # half the castle's width
    radius = max(2, size // 16)  # corner towers
    wall = max(3, size // 9)
    _hill(c, cx, cz, top=max(2, size // 8), flat=a * 1.42 + radius + 1, foot=size * 0.49)
    y = c.height_at(cx, cz)

    keep = max(2, round(a * 0.45))  # half the keep's width
    _walls(c, cx, cz, a, y, wall)
    _keep(c, cx, cz, keep, y, wall + max(4, size // 7), max(3, size // 8))
    for x, z in ((cx - a, cz - a), (cx + a, cz - a), (cx - a, cz + a), (cx + a, cz + a)):
        _tower(c, x, z, y, radius, wall + max(3, size // 10), flag=4 if size >= 48 else 0)
    _gate_and_path(c, cx, cz, a, keep, y, wall, g=1 if size >= 48 else 0)
    _garden(c, cx, cz, a, y)
