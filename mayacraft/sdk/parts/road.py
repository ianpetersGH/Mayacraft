"""Road and bridge parts: marked paving and a supported span with side rails."""

from mayacraft.sdk.canvas import Canvas


def _size(value: int, minimum: int, name: str) -> None:
    if value < minimum:
        raise ValueError(f"{name} must be an integer at least {minimum}")


def road(length: int, width: int, block: str = "gray_concrete", lines: bool = True) -> Canvas:
    """Build flat paving with an optional dashed yellow centre line.

    Footprint:
        width x length x 1 blocks (x, z, y), starting at (0, 0, 0).
        Positive integer sizes; width >= 3 with lines, otherwise >= 1.
        Dashes run along z at x=width//2, two blocks on and two off.

    Example:
        parts.road(16, 5)
        parts.road(8, 3, block="stone_bricks", lines=False)
    """
    _size(length, 1, "length")
    _size(width, 3 if lines else 1, "width")
    canvas = Canvas(width, length, 1)
    canvas.box(0, 0, 0, width - 1, 0, length - 1, block)
    if lines:
        for z in range(length):
            if z % 4 < 2:
                canvas.set(width // 2, 0, z, "yellow_concrete")
    return canvas


def bridge(length: int, width: int, deck: str, rail: str) -> Canvas:
    """Build a raised deck with side rails and full-width end supports.

    Footprint:
        width x length x 5 blocks (x, z, y), starting at (0, 0, 0).
        Integer length and width >= 3; deck at y=3, rails at y=4,
        supports at z=0 and z=length-1 from y=0 through y=2.

    Example:
        parts.bridge(12, 5, "oak_planks", "oak_fence")
    """
    _size(length, 3, "length")
    _size(width, 3, "width")
    canvas = Canvas(width, length, 5)
    canvas.box(0, 3, 0, width - 1, 3, length - 1, deck)
    for z in (0, length - 1):
        canvas.box(0, 0, z, width - 1, 2, z, deck)
    for x in (0, width - 1):
        canvas.box(x, 4, 0, x, 4, length - 1, rail)
    return canvas
