"""Flag part: an upright oak fence pole with a coloured wool cloth.

Cloth is max(2, pole_h // 2) wide and max(1, pole_h // 3) tall, attached
at the pole top. The minimum corner is (0, 0, 0); y=0 is above ground.
"""

from mayacraft.sdk.canvas import Canvas


def flag(pole_h: int, color: str) -> Canvas:
    """Oak fence pole with a <color>_wool flag.

    Footprint:
        (1+max(2,pole_h//2)) x 1 x pole_h blocks; integer pole_h >= 3.

    Example:
        parts.flag(9, "red")
    """
    if pole_h < 3:
        raise ValueError("flag pole_h must be an integer at least 3")
    cloth_width = max(2, pole_h // 2)
    cloth_height = max(1, pole_h // 3)
    canvas = Canvas(1 + cloth_width, 1, pole_h)
    canvas.box(0, 0, 0, 0, pole_h - 1, 0, "oak_fence")
    canvas.box(1, pole_h - cloth_height, 0, cloth_width, pole_h - 1, 0, f"{color}_wool")
    return canvas
