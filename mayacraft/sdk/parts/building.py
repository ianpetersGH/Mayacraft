"""Building part: rectangular storeys with window bands and an optional flat roof."""

from mayacraft.sdk.canvas import Canvas


def building(w: int, d: int, floors: int, wall: str, window: str, flat_roof: bool = True) -> Canvas:
    """Build four-block storeys with two window rows and a centered front entrance.

    Footprint:
        w × d × (4 * floors + int(flat_roof)) blocks, starting at (0, 0, 0).
        Integer w/d >= 3, floors >= 1; slabs at y=4*i, windows at y=4*i+1,+2.
        Front (z=0) entrance is 1×2 air at y=1,2; flat_roof=False leaves the top open.

    Example:
        parts.building(9, 7, 3, "stone_bricks", "glass")
        parts.building(5, 5, 1, "white_concrete", "glass", flat_roof=False)
    """
    for name, value, minimum in (("w", w, 3), ("d", d, 3), ("floors", floors, 1)):
        if value < minimum:
            raise ValueError(f"{name} must be an integer at least {minimum}")
    height = 4 * floors + int(flat_roof)
    canvas = Canvas(w, d, height)
    canvas.box(0, 0, 0, w - 1, 4 * floors - 1, d - 1, wall)
    canvas.box(1, 1, 1, w - 2, height - 1, d - 2, "air")
    for floor in range(floors):
        y = 4 * floor
        canvas.box(0, y, 0, w - 1, y, d - 1, wall)
        for row in (y + 1, y + 2):
            canvas.box(1, row, 0, w - 2, row, 0, window)
            canvas.box(1, row, d - 1, w - 2, row, d - 1, window)
            canvas.box(0, row, 1, 0, row, d - 2, window)
            canvas.box(w - 1, row, 1, w - 1, row, d - 2, window)
    canvas.box(w // 2, 1, 0, w // 2, 2, 0, "air")
    if flat_roof:
        canvas.box(0, height - 1, 0, w - 1, height - 1, d - 1, wall)
    return canvas
