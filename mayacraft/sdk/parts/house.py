"""House part: rectangular rooms with four-block storeys and fitted roofs."""

from mayacraft.sdk.canvas import Canvas


def house(w: int, d: int, floors: int, wall: str, roof: str, style: str = "gable") -> Canvas:
    """Build a house with a ground-level doorway and a gable or flat roof.

    Footprint:
        w by d blocks; height is 4 * floors + (w + 1) // 2 for gable,
        or 4 * floors + 1 for flat. Integer w,d >= 3 and floors >= 1.
        Each floor has 4 wall blocks; the minimum corner is (0,0,0).

    Example:
        parts.house(7, 6, 1, "stone_bricks", "oak_planks")
        parts.house(6, 5, 2, "white_concrete", "stone", style="flat")
    """
    if any(n < low for n, low in ((w, 3), (d, 3), (floors, 1))):
        raise ValueError("house requires integer w,d >= 3 and floors >= 1")
    if style not in ("gable", "flat"):
        raise ValueError("house style must be 'gable' or 'flat'")
    wall_height = 4 * floors
    roof_height = (w + 1) // 2 if style == "gable" else 1
    canvas = Canvas(w, d, wall_height + roof_height)
    canvas.box(0, 0, 0, w - 1, wall_height - 1, d - 1, wall, hollow=True)
    canvas.box(1, 0, 1, w - 2, wall_height - 1, d - 2, "air")
    for floor in range(1, floors):
        canvas.box(1, 4 * floor - 1, 1, w - 2, 4 * floor - 1, d - 2, wall)
    canvas.box(w // 2, 0, 0, w // 2, 1, 0, "air")
    for x in range(w):
        rise = min(x, w - 1 - x) if style == "gable" else 0
        if rise:
            canvas.box(x, wall_height, 0, x, wall_height + rise - 1, 0, wall)
            canvas.box(x, wall_height, d - 1, x, wall_height + rise - 1, d - 1, wall)
        canvas.box(x, wall_height + rise, 0, x, wall_height + rise, d - 1, roof)
    return canvas
