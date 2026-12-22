"""Car part: a coloured concrete car with four wheels and a glass cabin.

Four black wool tyres touch y=0, the first block above ground; the front faces -z.
Glass surrounds the cabin, with concrete lights and bumpers.
"""

from mayacraft.sdk.canvas import Canvas


def car(color: str) -> Canvas:
    """Build a <color>_concrete car.

    Footprint:
        Width 5, depth 9, height 5 blocks from (0, 0, 0).

    Example:
        parts.car("red")
    """
    body = f"{color}_concrete"
    canvas = Canvas(5, 9, 5)
    canvas.box(0, 1, 0, 4, 2, 8, body)
    canvas.box(1, 3, 2, 3, 4, 6, body)
    canvas.box(2, 3, 3, 2, 3, 5, "air")
    for z in (2, 6):
        canvas.box(1, 3, z, 3, 3, z, "glass")
    for x in (1, 3):
        for z in (3, 5):
            canvas.set(x, 3, z, "glass")
    for x in (0, 4):
        for z in (1, 7):
            canvas.box(x, 0, z, x, 1, z, "black_wool")
        canvas.set(x, 2, 0, "white_concrete")
        canvas.set(x, 2, 8, "red_concrete")
    for z in (0, 8):
        canvas.box(1, 1, z, 3, 1, z, "gray_concrete")
    return canvas
