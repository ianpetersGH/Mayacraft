"""Boat part: a tapered oak hull with an open deck and a coloured square sail.

The long axis is z; the hull is symmetric across x=3 and includes no water.
"""

from mayacraft.sdk.canvas import Canvas


def boat(color: str) -> Canvas:
    """Oak boat with an open deck, mast and <color>_wool sail.

    Footprint:
        7 by 13 by 10 blocks (w,d,h); min (0,0,0), y=0 above ground.

    Example:
        parts.boat("red")
    """
    canvas = Canvas(7, 13, 10)
    for z in range(13):
        inset = max(0, 3 - min(z, 12 - z))
        keel = min(3, inset + 1)
        canvas.box(keel, 0, z, 6 - keel, 0, z, "oak_planks")
        canvas.box(inset, 1, z, 6 - inset, 1, z, "oak_planks")
        canvas.set(inset, 2, z, "oak_planks")
        canvas.set(6 - inset, 2, z, "oak_planks")
        if inset < 3:
            canvas.box(inset + 1, 2, z, 5 - inset, 9, z, "air")
    canvas.box(1, 4, 6, 5, 7, 6, f"{color}_wool")
    canvas.box(0, 8, 6, 6, 8, 6, "oak_planks")
    canvas.box(3, 2, 6, 3, 9, 6, "oak_log")
    return canvas
