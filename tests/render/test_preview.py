"""Preview image tests: visible geometry, palette colours, occlusion and large-canvas cost."""

from __future__ import annotations

from pathlib import Path
from time import perf_counter

import numpy as np
import pytest
from PIL import Image, ImageDraw

from mayacraft.palette import Palette, PaletteEntry
from mayacraft.render.preview import BACKGROUND, render_preview
from mayacraft.sdk.canvas import Y_OFFSET, Canvas


def _pixels(canvas: Canvas, path: Path, palette: Palette | None = None) -> np.ndarray:
    assert render_preview(canvas, path, palette) == path
    with Image.open(path) as image:
        assert image.format == "PNG" and image.mode == "RGB" and image.size == (1024, 1024)
        return np.array(image)


def test_sphere_is_visible_and_canvas_is_unchanged(tmp_path: Path) -> None:
    canvas = Canvas(32, 32, 32)
    canvas.sphere(16, 12, 16, 10, "pink_concrete")
    before = canvas.voxels.copy()
    pixels = _pixels(canvas, tmp_path / "nested" / "sphere.png")
    foreground = np.any(pixels != BACKGROUND, axis=2)
    assert foreground.sum() > 100_000
    rows, columns = np.nonzero(foreground)
    assert rows.min() >= 30 and rows.max() < 994
    assert columns.min() >= 30 and columns.max() < 994
    assert np.any(np.all(pixels == (214, 101, 143), axis=2))
    np.testing.assert_array_equal(canvas.voxels, before)


def test_air_and_untouched_space_do_not_change_the_preview(tmp_path: Path) -> None:
    small = Canvas(1, 1, 1)
    small.set(0, 0, 0, "oak_log[axis=x]")
    large = Canvas(40, 40, 40)
    large.box(0, -16, 0, 39, 39, 39, "air")
    large.set(20, 0, 20, "oak_log[axis=x]")
    untouched = Canvas(40, 40, 40)
    untouched.set(20, 0, 20, "oak_log[axis=x]")
    expected = _pixels(small, tmp_path / "small.png")
    np.testing.assert_array_equal(_pixels(large, tmp_path / "air.png"), expected)
    np.testing.assert_array_equal(_pixels(untouched, tmp_path / "untouched.png"), expected)


@pytest.mark.parametrize("air", [False, True])
def test_empty_canvas_is_blank(tmp_path: Path, air: bool) -> None:
    canvas = Canvas(8, 8, 8)
    if air:
        canvas.box(0, -16, 0, 7, 7, 7, "air")
    assert np.all(_pixels(canvas, tmp_path / "empty.png") == BACKGROUND)


def test_negative_y_uses_the_same_coordinate_frame(tmp_path: Path) -> None:
    above = Canvas(4, 4, 4)
    above.box(0, 0, 0, 3, 3, 3, "blue_concrete")
    below = Canvas(4, 4, 4)
    below.box(0, -16, 0, 3, -13, 3, "blue_concrete")
    np.testing.assert_array_equal(
        _pixels(above, tmp_path / "above.png"), _pixels(below, tmp_path / "below.png")
    )


def test_internal_blocks_are_hidden(tmp_path: Path) -> None:
    canvas = Canvas(5, 5, 5)
    canvas.box(0, 0, 0, 4, 4, 4, "blue_concrete")
    exterior = _pixels(canvas, tmp_path / "exterior.png")
    canvas.set(2, 2, 2, "pink_concrete")
    np.testing.assert_array_equal(_pixels(canvas, tmp_path / "interior.png"), exterior)


@pytest.mark.parametrize("shape", ["box", "sphere"])
def test_solid_shapes_have_no_background_seams(tmp_path: Path, shape: str) -> None:
    canvas = Canvas(40, 40, 40)
    if shape == "box":
        canvas.box(0, 0, 0, 12, 16, 10, "pink_concrete")
    else:
        canvas.sphere(20, 16, 20, 14, "pink_concrete")
    foreground = np.any(_pixels(canvas, tmp_path / "shape.png") != BACKGROUND, axis=2)
    mask = Image.fromarray(foreground.astype(np.uint8)).copy()
    ImageDraw.floodfill(mask, (0, 0), 2)
    assert np.all(np.array(mask) != 0), "enclosed background seam inside solid shape"


def test_nearer_block_hides_one_along_the_same_viewing_ray(tmp_path: Path) -> None:
    canvas = Canvas(4, 4, 4)
    canvas.set(0, 0, 0, "pink_concrete")
    canvas.set(2, 2, 2, "blue_concrete")
    overlap = _pixels(canvas, tmp_path / "overlap.png")
    canvas.set(0, 0, 0, "air")
    np.testing.assert_array_equal(_pixels(canvas, tmp_path / "near.png"), overlap)


def test_supplied_palette_and_missing_colour(tmp_path: Path) -> None:
    palette = Palette([PaletteEntry("custom", "minecraft:stone", {}, {}, (), color=(11, 151, 81))])
    canvas = Canvas(1, 1, 1)
    canvas.set(0, 0, 0, "custom")
    pixels = _pixels(canvas, tmp_path / "custom.png", palette)
    assert np.any(np.all(pixels == (11, 151, 81), axis=2))
    grey = Palette([PaletteEntry("custom", "minecraft:stone", {}, {}, ())])
    assert np.any(np.all(_pixels(canvas, tmp_path / "grey.png", grey) == (160, 160, 160), axis=2))


@pytest.mark.parametrize("keep_block", [False, True])
def test_clear_with_custom_palette_without_air(tmp_path: Path, keep_block: bool) -> None:
    palette = Palette([PaletteEntry("custom", "minecraft:stone", {}, {}, (), color=(11, 151, 81))])
    canvas = Canvas(3, 3, 3)
    canvas.set(1, 0, 1, "custom")
    expected = _pixels(canvas, tmp_path / "before.png", palette)
    canvas.clear((0, -16, 0, 2, 2, 2))
    if keep_block:
        canvas.set(1, 0, 1, "custom")
    actual = _pixels(canvas, tmp_path / "cleared.png", palette)
    if keep_block:
        np.testing.assert_array_equal(actual, expected)
    else:
        assert np.all(actual == BACKGROUND)


@pytest.mark.parametrize("checkerboard", [False, True])
def test_five_million_placed_blocks_render_within_a_minute(
    tmp_path: Path, checkerboard: bool
) -> None:
    height = 250 if checkerboard else 125
    canvas = Canvas(200, 200, height)
    canvas.box(0, 0, 0, 199, height - 1, 199, "stone")
    if checkerboard:
        x, y, z = np.ogrid[:200, :height, :200]
        canvas.voxels[:, Y_OFFSET:, :] *= (x + y + z) % 2 == 0
    assert canvas.count() == 5_000_000
    started = perf_counter()
    pixels = _pixels(canvas, tmp_path / "large.png")
    elapsed = perf_counter() - started
    assert elapsed < 60, f"5M-block render took {elapsed:.2f}s"
    assert np.any(pixels != BACKGROUND)
