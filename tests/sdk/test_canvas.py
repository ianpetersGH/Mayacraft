"""Tests for Canvas: storage, set/get, box, stamp, replace, clear, count, height_at and npz."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from mayacraft.sdk import pixels, shapes, terrain
from mayacraft.sdk.canvas import Canvas


def test_new_canvas_is_untouched() -> None:
    c = Canvas(4, 3, 5)
    assert c.voxels.shape == (4, 21, 3) and c.voxels.dtype == np.uint16
    assert c.blocks == [""] and c.clipped == 0 and c.count() == 0
    with pytest.raises(ValueError):
        Canvas(0, 3, 5)


def test_untouched_vs_air() -> None:
    c = Canvas(4, 4, 4)
    c.set(1, 0, 1, "air")
    assert c.get(1, 0, 1) == "air" and c.get(2, 0, 2) == "air"
    assert c.count() == 0
    assert c.blocks[c.voxels[1, 16, 1]] == "air"  # recorded, unlike untouched
    assert c.voxels[2, 16, 2] == 0


def test_set_get_canonicalises_and_rejects_bad_ids() -> None:
    c = Canvas(4, 4, 4)
    c.set(0, -16, 0, "oak_stairs[half=top,facing=east]")
    assert c.get(0, -16, 0) == "oak_stairs[facing=east,half=top]"
    with pytest.raises(ValueError):
        c.set(0, 0, 0, "Bad Id")


def test_clipping_counts_skipped_writes() -> None:
    c = Canvas(4, 4, 4)
    for x, y, z in [(-1, 0, 0), (4, 0, 0), (0, 4, 0), (0, -17, 0), (0, 0, 4)]:
        c.set(x, y, z, "stone")
    assert c.clipped == 5 and c.count() == 0
    assert c.get(-1, 0, 0) == "air" and c.get(0, 99, 0) == "air"
    c.box(2, 0, 2, 5, 0, 5, "stone")  # 16 cells, 4 inside
    assert c.clipped == 5 + 12 and c.count() == 4


def test_box_solid_hollow_and_thickness() -> None:
    c = Canvas(10, 10, 10)
    c.box(5, 5, 5, 1, 1, 1, "stone")  # corners in any order
    assert c.count() == 125
    c = Canvas(10, 10, 10)
    c.box(0, 0, 0, 4, 4, 4, "stone", hollow=True)
    assert c.count() == 125 - 27 and c.get(2, 2, 2) == "air" and c.get(0, 2, 2) == "stone"
    c = Canvas(10, 10, 10)
    c.box(0, 0, 0, 5, 5, 5, "stone", hollow=True, thickness=2)
    assert c.count() == 216 - 8 and c.get(1, 1, 1) == "stone" and c.get(2, 2, 2) == "air"
    with pytest.raises(ValueError):
        c.box(0, 0, 0, 1, 1, 1, "stone", thickness=0)


def _l_shape() -> Canvas:
    """A 3x1x2 piece: a, b, c along +x at z=0 and d south of a; one explicit air cell."""
    other = Canvas(3, 2, 1)
    for x, name in enumerate(["red_wool", "blue_wool", "lime_wool"]):
        other.set(x, 0, 0, name)
    other.set(0, 0, 1, "white_wool")
    other.set(2, 0, 1, "air")
    return other


@pytest.mark.parametrize(
    ("rotate", "mirror", "expected"),
    [
        (0, False, {(0, 0): "red", (1, 0): "blue", (2, 0): "lime", (0, 1): "white"}),
        (90, False, {(1, 0): "red", (1, 1): "blue", (1, 2): "lime", (0, 0): "white"}),
        (180, False, {(2, 1): "red", (1, 1): "blue", (0, 1): "lime", (2, 0): "white"}),
        (270, False, {(0, 2): "red", (0, 1): "blue", (0, 0): "lime", (1, 2): "white"}),
        (0, True, {(2, 0): "red", (1, 0): "blue", (0, 0): "lime", (2, 1): "white"}),
    ],
)
def test_stamp_rotate_and_mirror(rotate: int, mirror: bool, expected: dict) -> None:
    c = Canvas(10, 10, 10)
    c.stamp(_l_shape(), 4, 2, 5, rotate=rotate, mirror=mirror)
    got = {(x - 4, z - 5): c.get(x, 2, z).removesuffix("_wool") for x, z in np.ndindex(10, 10)}
    assert {k: v for k, v in got.items() if v != "air"} == expected
    assert c.count() == 4 and c.clipped == 0


def test_stamp_skip_air_and_clipping() -> None:
    c = Canvas(3, 3, 3)
    c.box(0, 0, 0, 2, 0, 2, "stone")
    c.stamp(_l_shape(), 0, 0, 0)
    assert c.get(2, 0, 1) == "stone"  # air skipped
    c.stamp(_l_shape(), 0, 0, 0, skip_air=False)
    assert c.get(2, 0, 1) == "air" and c.get(1, 0, 1) == "stone"  # untouched never copied
    c.stamp(_l_shape(), 2, 0, 0)
    assert c.clipped == 2


def test_replace_variants_exact_and_region() -> None:
    c = Canvas(6, 6, 6)
    c.set(0, 0, 0, "oak_stairs[facing=north]")
    c.set(1, 0, 0, "oak_stairs[facing=south]")
    c.set(5, 0, 0, "oak_stairs[facing=south]")
    c.replace("oak_stairs[facing=south]", "stone", (0, 0, 0, 2, 2, 2))
    assert [c.get(x, 0, 0) for x in (0, 1, 5)] == [
        "oak_stairs[facing=north]",
        "stone",
        "oak_stairs[facing=south]",
    ]
    c.replace("oak_stairs", "spruce_planks")
    assert [c.get(x, 0, 0) for x in (0, 1, 5)] == ["spruce_planks", "stone", "spruce_planks"]
    c.replace("air", "stone")
    assert c.count() == 3  # untouched never matches


def test_clear_carves_with_explicit_air() -> None:
    c = Canvas(6, 6, 6)
    c.box(0, 0, 0, 5, 5, 5, "stone")
    c.clear((1, -3, 1, 2, 2, 2))
    assert c.count() == 216 - 12 and c.get(1, 1, 1) == "air"
    assert c.blocks[c.voxels[1, 13, 1]] == "air" and c.clipped == 0


def test_count_ignores_untouched_and_air() -> None:
    c = Canvas(4, 4, 4)
    c.set(0, 0, 0, "stone")
    c.set(1, 0, 0, "water")
    c.set(2, 0, 0, "air")
    assert c.count() == 2


def test_height_at() -> None:
    c = Canvas(4, 4, 8)
    assert c.height_at(0, 0) == 0  # untouched basemap ground
    c.set(0, 4, 0, "water")
    assert c.height_at(0, 0) == 5
    c.box(1, -16, 1, 1, -1, 1, "air")
    assert c.height_at(1, 1) == -16
    c.set(1, -8, 1, "stone")
    assert c.height_at(1, 1) == -7
    c.set(2, 7, 2, "stone")
    assert c.height_at(2, 2) == 8
    assert c.height_at(-1, 0) == 0


def test_npz_round_trip(tmp_path: Path) -> None:
    c = Canvas(5, 3, 4)
    c.set(1, -2, 1, "oak_log[axis=x]")
    c.set(2, 0, 2, "air")
    c.set(9, 9, 9, "stone")
    c.animal("cat", 1, 0, 1, name="Mittens")
    path = tmp_path / "canvas.npz"
    c.save(path)
    with np.load(path) as data:
        assert sorted(data.files) == ["animals", "blocks", "clipped", "voxels"]
    back = Canvas.load(path)
    assert back.animals == [["cat", 1, 0, 1, "Mittens"]]
    assert (back.width, back.depth, back.height) == (5, 3, 4)
    assert back.blocks == c.blocks and back.clipped == 1
    assert np.array_equal(back.voxels, c.voxels) and back.voxels.dtype == np.uint16
    back.set(0, 0, 0, "oak_log[axis=x]")
    assert back.blocks == c.blocks  # interning continues from the loaded palette


def test_shape_methods_apply_masks_with_clipping(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def fake_sphere(*args: object) -> shapes.Mask:
        calls.append(args)
        return (-1, 0, 0), np.ones((2, 1, 1), dtype=bool)

    monkeypatch.setattr(shapes, "sphere", fake_sphere)
    c = Canvas(4, 4, 4)
    c.sphere(0, 0, 0, 1, "glass", hollow=True)
    assert calls == [(0, 0, 0, 1, True)]
    assert c.get(0, 0, 0) == "glass" and c.clipped == 1 and c.count() == 1


def test_pixels_applies_masks_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    one = np.ones((1, 1, 1), dtype=bool)
    masks = [("red_wool", ((0, 1, 0), one)), ("blue_wool", ((0, 1, 0), one))]
    monkeypatch.setattr(pixels, "pixel_masks", lambda *args: masks)
    c = Canvas(4, 4, 4)
    c.pixels(["RB"], 0, 1, 0, legend={"R": "red_wool", "B": "blue_wool"})
    assert c.get(0, 1, 0) == "blue_wool"  # applied in order


def test_heightmap_fills_columns(monkeypatch: pytest.MonkeyPatch) -> None:
    h = np.array([[2, -3]])
    monkeypatch.setattr(terrain, "heights", lambda *args: h)
    c = Canvas(1, 2, 4)
    c.heightmap(lambda x, z: 0)
    col = [c.get(0, y, 0) for y in range(-16, 4)]
    assert col[18] == "grass_block" and col[15:18] == ["dirt"] * 3 and col[19] == "air"
    assert col[:15] == ["stone"] * 15
    assert c.voxels[0, 19, 0] == 0  # above a positive height stays untouched
    low = [c.get(0, y, 1) for y in range(-16, 0)]
    assert low[13] == "grass_block" and low[10:13] == ["dirt"] * 3 and low[:10] == ["stone"] * 10
    assert low[14:] == ["air", "air"] and c.voxels[0, 15, 1] != 0


def test_save_keeps_the_exact_path(tmp_path: Path) -> None:
    c = Canvas(2, 2, 2)
    c.set(0, 0, 0, "stone")
    c.save(tmp_path / "canvas.tmp")
    assert Canvas.load(tmp_path / "canvas.tmp").get(0, 0, 0) == "stone"
