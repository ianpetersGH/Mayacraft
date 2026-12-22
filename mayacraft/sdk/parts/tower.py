"""Tower part: a hollow round shaft with an air doorway and a cone roof."""

from mayacraft.sdk.canvas import Canvas


def tower(radius: int, height: int, wall: str, roof: str = "cone") -> Canvas:
    """Build a hollow round tower with a 1×2 ground doorway and a cone roof.

    Footprint:
        Width and depth are 2 * radius + 1; total height is height + radius + 1.
        Integer radius >= 1 and shaft height >= 2; min corner (0, 0, 0).
        Roof="cone" uses wall material; a palette roof id colors the cone.

    Example:
        parts.tower(5, 24, "pink_concrete", roof="purple_concrete")
        parts.tower(2, 6, "stone_bricks")
    """
    for name, value, minimum in (("radius", radius, 1), ("height", height, 2)):
        if value < minimum:
            raise ValueError(f"tower {name} must be an integer at least {minimum}")
    roof_block = wall if roof == "cone" else roof
    canvas = Canvas(2 * radius + 1, 2 * radius + 1, height + radius + 1)
    canvas.cylinder(radius, 0, radius, radius, height, wall, hollow=True)
    canvas.box(radius, 0, 0, radius, 1, 0, "air")
    canvas.cone(radius, height, radius, radius, radius + 1, roof_block)
    return canvas
