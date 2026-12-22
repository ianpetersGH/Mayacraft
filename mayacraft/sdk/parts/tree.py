"""Tree part: a palette-backed trunk with a compact layered leaf canopy."""

from mayacraft.sdk.canvas import Canvas


def tree(kind: str = "oak", height: int = 7) -> Canvas:
    """Build a tree with a straight trunk and a three-layer leaf canopy.

    Footprint:
        Width and depth are 2 * max(1, height // 3) + 1 blocks; height is
        exactly height blocks (integer, at least 3). The footprint starts
        at (0, 0, 0); y=0 is the first block above ground.

    Example:
        parts.tree()
        parts.tree(kind="oak", height=10)
    """
    if height < 3:
        raise ValueError("tree height must be an integer at least 3")
    radius = max(1, height // 3)
    canvas = Canvas(2 * radius + 1, 2 * radius + 1, height)
    canvas.box(radius, 0, radius, radius, height - 2, radius, f"{kind}_log")
    for y in range(height - 3, height):
        reach = radius if y < height - 1 else radius - 1
        for x in range(radius - reach, radius + reach + 1):
            for z in range(radius - reach, radius + reach + 1):
                if x == radius and z == radius and y < height - 1:
                    continue
                if reach > 0 and abs(x - radius) == reach and abs(z - radius) == reach:
                    continue
                canvas.set(x, y, z, f"{kind}_leaves")
    return canvas
