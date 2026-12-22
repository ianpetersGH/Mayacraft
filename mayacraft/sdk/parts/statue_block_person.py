"""Statue part: a symmetric stone person with a block head and black concrete face.

The origin is the minimum corner; feet start at y=0. Legs occupy 3*h//8
rows, the head h//4, and the torso the remainder. Side arms finish one row
above the waist. The two legs have a one-block gap; the head is deeper
than the body; the face looks toward +z. All materials are solid palette
ids without support needs.
"""

from mayacraft.sdk.canvas import Canvas


def statue_block_person(h: int) -> Canvas:
    """Build a stone person.

    Footprint:
        4*u+1 by 2*u+1 by h blocks; u=h//8, integer h>=8.

    Example:
        parts.statue_block_person(16)
    """
    if h < 8:
        raise ValueError("statue height must be an integer at least 8")
    unit = h // 8
    width, depth = 4 * unit + 1, 2 * unit + 1
    legs, head = 3 * h // 8, h - h // 4
    canvas = Canvas(width, depth, h)
    for x in (unit, 2 * unit + 1):
        canvas.box(x, 0, 1, x + unit - 1, legs - 1, depth - 2, "stone")
    canvas.box(unit, legs, 1, 3 * unit, head - 1, depth - 2, "stone")
    for x in (0, 3 * unit + 1):
        canvas.box(x, legs + 1, 1, x + unit - 1, head - 1, depth - 2, "stone")
    canvas.box(unit, head, 0, 3 * unit, h - 1, depth - 1, "stone")
    eye_offset = max(1, unit // 2)
    for x in (2 * unit - eye_offset, 2 * unit + eye_offset):
        canvas.set(x, head + (h - head) // 2, depth - 1, "black_concrete")
    canvas.set(2 * unit, head, depth - 1, "black_concrete")
    return canvas
