"""Furniture parts: a real two-block bed and a two-block wooden door, halves matched.

Stamp them unrotated and choose `facing` instead: stamp rotation does not turn block states.
"""

from mayacraft.sdk.canvas import Canvas

_STEP = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}


def _choice(kind: str, value: object, options) -> str:
    if not isinstance(value, str) or value not in options:
        raise ValueError(f"unknown {kind} {value!r}; use one of: {', '.join(options)}")
    return value


def bed(color: str = "red", facing: str = "north") -> Canvas:
    """Bed a player can sleep in; its head is at the `facing` end (north: head z=0, foot z=1).

    Footprint:
        1 x 2 x 1 facing north or south; 2 x 1 x 1 facing east or west.

    Example:
        parts.bed("pink", "north")
    """
    dx, dz = _STEP[_choice("facing", facing, _STEP)]
    canvas = Canvas(1 + abs(dx), 1 + abs(dz), 1)
    head = (max(dx, 0), max(dz, 0))
    foot = (max(-dx, 0), max(-dz, 0))
    for part, (x, z) in (("head", head), ("foot", foot)):
        canvas.set(x, 0, z, f"bed[color={color},facing={facing},part={part}]")
    return canvas


def door(wood: str = "oak", facing: str = "south", hinge: str = "left") -> Canvas:
    """Wooden door that opens, both halves; `facing` is the way out (south wall: south).

    Footprint:
        1 x 1 x 2 blocks; the doorway is 1 wide and 2 tall.

    Example:
        parts.door("spruce", "south")
    """
    canvas = Canvas(1, 1, 2)
    for y, half in ((0, "lower"), (1, "upper")):
        canvas.set(0, y, 0, f"{wood}_door[facing={facing},half={half},hinge={hinge}]")
    return canvas
