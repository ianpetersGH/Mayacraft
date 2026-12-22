"""Fountain part: a round stone basin with a contained central water spout."""

from mayacraft.sdk.canvas import Canvas


def fountain(radius: int) -> Canvas:
    """Build a round basin and a raised, stone-lined water spout.

    Footprint:
        Width and depth are 2 * radius + 1 blocks; height is 4 blocks.
        Radius is an integer at least 2; the minimum corner is (0, 0, 0).

    Example:
        parts.fountain(3)
        parts.fountain(5)
    """
    if radius < 2:
        raise ValueError("fountain radius must be an integer at least 2")
    size = 2 * radius + 1
    canvas = Canvas(size, size, 4)
    for x in range(size):
        for z in range(size):
            distance = (x - radius) ** 2 + (z - radius) ** 2
            if distance > radius**2:
                continue
            canvas.set(x, 0, z, "stone_bricks")
            if distance <= (radius - 1) ** 2:
                canvas.set(x, 1, z, "water")
            else:
                canvas.set(x, 1, z, "stone_bricks")
    canvas.box(radius, 1, radius, radius, 2, radius, "stone_bricks")
    for dx, dz in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        canvas.box(radius + dx, 2, radius + dz, radius + dx, 3, radius + dz, "stone_bricks")
    canvas.set(radius, 3, radius, "water")
    return canvas
