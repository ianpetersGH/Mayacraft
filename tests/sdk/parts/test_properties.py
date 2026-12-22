"""Part properties: seeded documented boundaries, palette validity and stamp invariants."""

import ast
import inspect
import random
import string
from itertools import product

import numpy as np
import pytest

from mayacraft.palette import load_palette, parse_id
from mayacraft.sdk import parts
from mayacraft.sdk.canvas import Y_OFFSET, Canvas
from mayacraft.sdk.choices import DYE_COLOURS, WOODS

# (parameter names, minima, minimum/small/typical/largest documented example).
# No variable-size part documents an upper bound; examples are NOT maxima.
SIZES = {
    "bed": ((), (), [()]),
    "boat": ((), (), [()]),
    "bridge": (("length", "width"), (3, 3), [(3, 3), (4, 4), (8, 5), (12, 5)]),
    "building": (("w", "d", "floors"), (3, 3, 1), [(3, 3, 1), (4, 4, 2), (5, 5, 1), (9, 7, 3)]),
    "car": ((), (), [()]),
    "door": ((), (), [()]),
    "fence_ring": (("w", "d"), (3, 3), [(3, 3), (4, 4), (5, 4), (9, 7)]),
    "flag": (("pole_h",), (3,), [(3,), (4,), (6,), (9,)]),
    "fountain": (("radius",), (2,), [(2,), (3,), (4,), (5,)]),
    "gate": (("width", "height"), (1, 1), [(1, 1), (2, 2), (3, 3), (5, 4)]),
    "house": (("w", "d", "floors"), (3, 3, 1), [(3, 3, 1), (4, 4, 2), (6, 5, 2), (7, 6, 1)]),
    "road": (("length", "width"), (1, 3), [(1, 3), (2, 4), (8, 3), (16, 5)]),
    "sign_text": ((), (), [()]),
    "statue_block_person": (("h",), (8,), [(8,), (9,), (12,), (16,)]),
    "tower": (("radius", "height"), (1, 2), [(1, 2), (2, 3), (2, 6), (5, 24)]),
    "tree": (("height",), (3,), [(3,), (4,), (7,), (10,)]),
    "wall": (("length", "height"), (1, 2), [(1, 2), (2, 3), (6, 3), (9, 5)]),
}
FOOTPRINTS = {
    "bed": lambda a: (2, 1, 1) if a["facing"] in ("east", "west") else (1, 2, 1),
    "boat": lambda a: (7, 13, 10),
    "bridge": lambda a: (a["width"], a["length"], 5),
    "building": lambda a: (a["w"], a["d"], 4 * a["floors"] + int(a["flat_roof"])),
    "car": lambda a: (5, 9, 5),
    "door": lambda a: (1, 1, 2),
    "fence_ring": lambda a: (a["w"], a["d"], 1),
    "flag": lambda a: (1 + max(2, a["pole_h"] // 2), 1, a["pole_h"]),
    "fountain": lambda a: (2 * a["radius"] + 1, 2 * a["radius"] + 1, 4),
    "gate": lambda a: (a["width"] + 2, 1, a["height"] + 1),
    "house": lambda a: (
        a["w"],
        a["d"],
        4 * a["floors"] + ((a["w"] + 1) // 2 if a["style"] == "gable" else 1),
    ),
    "road": lambda a: (a["width"], a["length"], 1),
    "sign_text": lambda a: (4 * len(a["text"]) - 1, 1, 5),
    "statue_block_person": lambda a: (4 * (a["h"] // 8) + 1, 2 * (a["h"] // 8) + 1, a["h"]),
    "tower": lambda a: (2 * a["radius"] + 1, 2 * a["radius"] + 1, a["height"] + a["radius"] + 1),
    "tree": lambda a: (
        2 * max(1, a["height"] // 3) + 1,
        2 * max(1, a["height"] // 3) + 1,
        a["height"],
    ),
    "wall": lambda a: (a["length"], 1, a["height"]),
}
PALETTE = load_palette()
TEXTS = tuple(string.ascii_uppercase + string.digits + ".!?-:+") + (
    "AB",
    "HI!",
    "A B",
    " HI! ",
    " ",
    "  ",
    "   ",
    "    ",
)
FACINGS = ("north", "south", "east", "west")
OPTIONS = {
    "bed": [{"color": color, "facing": facing} for color in DYE_COLOURS for facing in FACINGS],
    "boat": [{"color": color} for color in DYE_COLOURS],
    "bridge": [{"deck": "oak_planks", "rail": "oak_fence"}],
    "building": [
        {"wall": "stone_bricks", "window": "glass", "flat_roof": flag} for flag in (False, True)
    ],
    "car": [{"color": color} for color in DYE_COLOURS],
    "fence_ring": [{"block": block} for block in ("oak_fence", "stone")],
    "flag": [{"color": color} for color in DYE_COLOURS],
    "door": [
        {"wood": wood, "facing": facing, "hinge": hinge}
        for wood in ("oak", "spruce", "birch", "dark_oak")
        for facing in FACINGS
        for hinge in ("left", "right")
    ],
    "fountain": [{}],
    "gate": [{"block": "stone_bricks"}],
    "house": [
        {"wall": "stone_bricks", "roof": "oak_planks", "style": style}
        for style in ("gable", "flat")
    ],
    "road": [{"block": "gray_concrete", "lines": flag} for flag in (False, True)],
    "sign_text": [{"text": text, "block": "red_wool"} for text in TEXTS],
    "statue_block_person": [{}],
    "tower": [{"wall": "stone_bricks", "roof": roof} for roof in ("cone", "purple_concrete")],
    "tree": [{"kind": kind} for kind in WOODS],
    "wall": [{"block": "stone_bricks", "crenellated": flag} for flag in (False, True)],
}


def _case(name, arguments):
    return name, arguments


def _example_case(info, example):
    call = ast.parse(example, mode="eval").body
    assert isinstance(call, ast.Call)
    assert ast.unparse(call.func) == f"parts.{info.name}"
    bound = inspect.signature(getattr(parts, info.name)).bind(
        *(ast.literal_eval(arg) for arg in call.args),
        **{arg.arg: ast.literal_eval(arg.value) for arg in call.keywords},
    )
    bound.apply_defaults()
    return _case(info.name, bound.arguments)


def _samples():
    cases = []
    for name, (parameters, minima, documented) in SIZES.items():
        rng = random.Random(f"part-boundaries:{name}")
        sizes = list(documented)
        if parameters:
            sizes.append(tuple(minimum + rng.randrange(1, 6) for minimum in minima))
        for dimensions, option in product(sizes, OPTIONS[name]):
            cases.append(_case(name, dict(zip(parameters, dimensions, strict=True)) | option))
    cases.append(_case("road", {"length": 1, "width": 1, "block": "stone", "lines": False}))
    cases.extend(
        _case(
            "wall",
            {"length": length, "height": 1, "block": "stone_bricks", "crenellated": False},
        )
        for length in (1, 2, 6)
    )
    # Exact material/option anchors, without expanding the size/option product.
    cases.extend(
        _example_case(info, example) for info in parts.catalogue() for example in info.examples
    )
    return cases


CASES = _samples()


def _footprint(name, arguments, canvas):
    expected = FOOTPRINTS[name](arguments)
    assert isinstance(canvas, Canvas)
    assert (canvas.width, canvas.depth, canvas.height) == expected
    assert canvas.voxels.shape == (expected[0], expected[2] + Y_OFFSET, expected[1])
    assert canvas.clipped == 0
    assert not np.any(canvas.voxels[:, :Y_OFFSET, :])
    # Sign lettering may have inset drawn bounds; its layout still starts at zero.
    if name != "sign_text":
        assert tuple(np.argwhere(canvas.voxels != 0).min(axis=0)) == (0, Y_OFFSET, 0)


def _nonempty(name, arguments, canvas):
    # Spaces only: assert the documented empty result.
    # Every string containing a glyph retains the strict nonempty assertion.
    if name == "sign_text" and set(arguments["text"]) == {" "}:
        assert canvas.count() == 0
    else:
        assert canvas.count() > 0


def _repeatable(name, arguments, canvas):
    other = getattr(parts, name)(**arguments)
    assert other is not canvas
    np.testing.assert_array_equal(canvas.voxels, other.voxels)
    assert canvas.blocks == other.blocks
    assert canvas.clipped == other.clipped


def _palette(name, arguments, canvas):
    for block in canvas.blocks[1:]:
        PALETTE.resolve(block)


def _stamp(name, arguments, canvas):
    width, depth, height = FOOTPRINTS[name](arguments)
    count = canvas.count()
    for rotate, mirror in product((0, 90, 180, 270), (False, True)):
        w, d = (depth, width) if rotate in (90, 270) else (width, depth)
        host = Canvas(w, d, height)
        host.stamp(canvas, 0, 0, 0, rotate=rotate, mirror=mirror)
        assert host.clipped == 0, (rotate, mirror)
        assert host.count() == count, (rotate, mirror)


def _support(name, arguments, canvas):
    sensitive_names = {e.id for tag in ("gravity", "needs_support") for e in PALETTE.by_tag(tag)}
    sensitive = np.array([bool(b) and parse_id(b).name in sensitive_names for b in canvas.blocks])
    air = np.array(
        [not b or "air" in PALETTE.get(b).tags or parse_id(b).name == "air" for b in canvas.blocks]
    )
    # Support is the cell directly below, not a neighbour or distant solid.
    # No part docstring explicitly requires ground placement: no ground exemptions.
    missing = sensitive[canvas.voxels[:, 1:, :]] & air[canvas.voxels[:, :-1, :]]
    assert not np.any(missing), np.argwhere(missing)[:10].tolist()


@pytest.mark.parametrize("name,arguments", CASES)
def test_part_properties(name, arguments):
    canvas = getattr(parts, name)(**arguments)
    for check in (_footprint, _nonempty, _repeatable, _palette, _stamp, _support):
        check(name, arguments, canvas)


def _invalid_cases():
    cases = []
    for name, (parameters, minima, _) in SIZES.items():
        # Last options select lines/crenellated=True, matching their stricter minima.
        base = dict(zip(parameters, minima, strict=True)) | OPTIONS[name][-1]
        for parameter, minimum in zip(parameters, minima, strict=True):
            for bad in (minimum - 1, -1):
                cases.append(_case(name, base | {parameter: bad}))
        if name == "house":
            cases.append(_case(name, base | {"style": "unknown_choice"}))
    for bad in ("", "a", "@", "\n"):
        cases.append(_case("sign_text", {"text": bad, "block": "stone"}))
    return cases


@pytest.mark.parametrize("name,arguments", _invalid_cases())
def test_invalid_arguments_raise_value_error(name, arguments):
    with pytest.raises(ValueError):
        getattr(parts, name)(**arguments)
