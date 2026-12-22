"""Wall parts: straight walls with optional crenellations and open gate frames."""

from mayacraft.sdk.canvas import Canvas


def _validate(first: int, height: int) -> None:
    if any(size < 1 for size in (first, height)):
        raise ValueError("part dimensions must be positive integers")


def wall(length: int, height: int, block: str, crenellated: bool = True) -> Canvas:
    """Build a straight wall with alternating top-row battlements.

    Footprint:
        length x 1 x height blocks (positive integers), starting at (0, 0, 0).
        Height is a positive integer; uncrenellated walls may be 1 block high.
        Crenellated walls require height >= 2; battlements occupy even x positions
        on the top row at y=height-1.

    Example:
        parts.wall(9, 5, "stone_bricks")
        parts.wall(6, 3, "pink_concrete", crenellated=False)
    """
    _validate(length, height)
    if crenellated and height < 2:
        raise ValueError("crenellated wall height must be at least 2")
    canvas = Canvas(length, 1, height)
    canvas.box(0, 0, 0, length - 1, height - 1, 0, block)
    if crenellated:
        for x in range(1, length, 2):
            canvas.set(x, height - 1, 0, "air")
    return canvas


def gate(width: int, height: int, block: str) -> Canvas:
    """Build two posts and a lintel around an air opening.

    Footprint:
        (width + 2) x 1 x (height + 1) blocks, starting at (0, 0, 0).
        The clear opening is width x height blocks; both are positive integers.

    Example:
        parts.gate(5, 4, "stone_bricks")
    """
    _validate(width, height)
    canvas = Canvas(width + 2, 1, height + 1)
    canvas.box(0, 0, 0, width + 1, height, 0, block)
    canvas.box(1, 0, 0, width, height - 1, 0, "air")
    return canvas
