"""Sign text tests: glyph shapes, south-facing layout, spacing and material safety."""

import importlib
import string

import numpy as np
import pytest

from mayacraft.sdk import parts
from mayacraft.sdk.canvas import Canvas

sign_module = importlib.import_module("mayacraft.sdk.parts.sign_text")


def _rows(canvas):
    return [
        "".join("#" if canvas.get(x, y, 0) != "air" else "." for x in range(canvas.width))
        for y in range(4, -1, -1)
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("A", [".#.", "#.#", "###", "#.#", "#.#"]),
        ("F", ["###", "#..", "###", "#..", "#.."]),
        ("L", ["#..", "#..", "#..", "#..", "###"]),
        ("R", ["##.", "#.#", "##.", "#.#", "#.#"]),
        ("0", ["###", "#.#", "#.#", "#.#", "###"]),
        ("1", [".#.", "##.", ".#.", ".#.", "###"]),
        ("2", ["###", "..#", ".#.", "#..", "###"]),
        ("7", ["###", "..#", "..#", ".#.", ".#."]),
        (".", ["...", "...", "...", "...", ".#."]),
        ("!", [".#.", ".#.", ".#.", "...", ".#."]),
        ("?", ["###", "..#", ".#.", "...", ".#."]),
        ("-", ["...", "...", "###", "...", "..."]),
        (":", ["...", ".#.", "...", ".#.", "..."]),
        ("+", ["...", ".#.", "###", ".#.", "..."]),
        (" ", ["...", "...", "...", "...", "..."]),
    ],
)
def test_recognizable_glyphs(text, expected):
    canvas = parts.sign_text(text, "red_concrete")
    assert _rows(canvas) == expected
    assert canvas.count() == sum(row.count("#") for row in expected)


def test_embedded_font_covers_alphabet_digits_space_and_punctuation():
    required = set(string.ascii_uppercase + string.digits + " .!?-:+")
    assert set(sign_module._FONT) == required
    for glyph, rows in sign_module._FONT.items():
        assert len(rows) == 5 and set(rows) <= set("01234567")
        canvas = parts.sign_text(glyph, "stone")
        assert canvas.count() > 0 if glyph != " " else canvas.count() == 0


def test_south_facing_upright_layout_and_one_column_between_letters():
    canvas = parts.sign_text("FL", "blue_wool")
    # Viewed from +z (south), east (+x) is right and +y is up.
    assert _rows(canvas) == ["###.#..", "#...#..", "###.#..", "#...#..", "#...###"]
    assert not np.any(canvas.voxels[3])


@pytest.mark.parametrize("text", [" A", "A ", " A ", "A A", " ", "   "])
def test_spaces_preserve_layout_width_without_placing_blocks(text):
    canvas = parts.sign_text(text, "stone")
    assert canvas.width == 4 * len(text) - 1
    for index, glyph in enumerate(text):
        if glyph == " ":
            assert not np.any(canvas.voxels[4 * index : 4 * index + 3])
    assert canvas.count() == 10 * text.count("A")


def test_blanks_remain_untouched_when_stamping():
    text = parts.sign_text("F", "red_concrete")
    target = Canvas(5, 1, 7)
    target.box(0, 0, 0, 4, 6, 0, "stone")
    target.stamp(text, 1, 1, 0, skip_air=False)
    assert target.get(1, 5, 0) == "red_concrete"
    assert target.get(3, 1, 0) == "stone"


@pytest.mark.parametrize("text", ["", None, 13, [], True])
def test_invalid_text_size_and_type_raise_value_error(text):
    with pytest.raises(ValueError, match="nonempty text"):
        parts.sign_text(text, "stone")


@pytest.mark.parametrize("text", ["hello", "A\nB", "A\tB", "@", "é", "🙂"])
def test_unsupported_characters_raise_value_error(text):
    with pytest.raises(ValueError, match="unsupported sign_text characters"):
        parts.sign_text(text, "stone")
