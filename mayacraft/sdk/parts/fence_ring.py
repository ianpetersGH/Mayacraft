"""Fence ring part: a closed rectangular border with an untouched hollow interior.

No gate gap. The minimum corner is (0, 0, 0); y=0 is above ground.
Materials must be fence or solid palette ids needing neither support nor water.
"""

from mayacraft.sdk.canvas import Canvas


def fence_ring(w: int, d: int, block: str) -> Canvas:
    """Build a closed ring.

    Footprint:
        w by d by 1 blocks; integer w,d >= 3.

    Example:
        parts.fence_ring(9, 7, "oak_fence")
    """
    if any(n < 3 for n in (w, d)):
        raise ValueError("fence_ring requires integer w,d >= 3")
    canvas = Canvas(w, d, 1)
    canvas.box(0, 0, 0, w - 1, 0, 0, block)
    canvas.box(0, 0, d - 1, w - 1, 0, d - 1, block)
    canvas.box(0, 0, 1, 0, 0, d - 2, block)
    canvas.box(w - 1, 0, 1, w - 1, 0, d - 2, block)
    return canvas
