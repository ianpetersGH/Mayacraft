"""Placement examples and independent checks of spawn safety and world mapping."""

from copy import deepcopy
from dataclasses import FrozenInstanceError, fields
from pathlib import Path

import numpy as np
import pytest

from mayacraft.models import BBox, Brief, Footprint, Spawn, WorldMeta
from mayacraft.sdk.canvas import Y_OFFSET, Canvas
from mayacraft.world.basemaps import get_basemap
from mayacraft.world.placement import Placement, place_add, place_new


def _brief(basemap="grass", spawn=(2, 2)):
    return Brief(
        "Build",
        "Placement test",
        "small",
        Footprint(5, 5, 10),
        basemap,
        "blocks",
        "north",
        [],
        [],
        Spawn(*spawn),
    )


def _previous(basemap="grass"):
    return WorldMeta(
        "old",
        "Previous",
        (100, 100, 100),
        BBox((-20, -45, 30), (45, -30, 70)),
        basemap,
        "2026-10-04",
        (0, 0, 0),
        (0, 0, 0),
    )


def test_add_to_a_flat_world_with_no_build_centres_like_new():
    previous = WorldMeta(None, "Flat", None, None, "sand", "2026-10-14", None, None)
    canvas = Canvas(5, 5, 10)
    assert place_add(canvas, _brief("grass"), previous) == place_new(canvas, _brief("sand"))


def test_untouched_column_spawns_at_zero():
    assert place_new(Canvas(5, 5, 10), _brief()).spawn == (0, -40, 0)


def test_five_high_platform_spawns_at_five():
    canvas = Canvas(5, 5, 10)
    canvas.box(2, 0, 2, 2, 4, 2, "stone")
    assert place_new(canvas, _brief()).spawn == (0, -35, 0)


def test_overhang_at_three_spawns_on_ground():
    canvas = Canvas(5, 5, 10)
    canvas.set(2, 3, 2, "stone")
    assert place_new(canvas, _brief()).spawn == (0, -40, 0)


def test_low_overhang_at_one_spawns_at_two():
    canvas = Canvas(5, 5, 10)
    canvas.set(2, 1, 2, "stone")
    assert place_new(canvas, _brief()).spawn == (0, -38, 0)


def test_dug_pit_spawns_at_minus_three():
    canvas = Canvas(5, 5, 10)
    canvas.box(2, -3, 2, 2, -1, 2, "air")
    assert place_new(canvas, _brief()).spawn == (0, -43, 0)


def test_cellar_under_floor_spawns_at_one():
    canvas = Canvas(5, 5, 10)
    canvas.box(2, -3, 2, 2, -1, 2, "air")
    canvas.set(2, 0, 2, "stone")
    assert place_new(canvas, _brief()).spawn == (0, -39, 0)


def test_lava_below_zero_spawns_at_height_ten():
    canvas = Canvas(5, 5, 10)
    canvas.set(2, -1, 2, "lava")
    canvas.set(2, 0, 2, "air")
    placement = place_new(canvas, _brief())
    assert placement.spawn[1] - placement.origin[1] == 10
    assert placement.spawn == (0, -30, 0)


def test_full_height_solid_column_spawns_at_height_ten():
    canvas = Canvas(5, 5, 10)
    canvas.box(2, 0, 2, 2, 9, 2, "stone")
    assert place_new(canvas, _brief()).spawn == (0, -30, 0)


def test_untouched_water_column_spawns_at_six():
    assert place_new(Canvas(5, 5, 10), _brief("water")).spawn == (0, -34, 0)


def test_one_high_water_canvas_spawns_at_world_minus_thirty_four():
    placement = place_new(Canvas(1, 1, 1), _brief("water", spawn=(0, 0)))
    assert placement.spawn == (0, -34, 0)


def test_add_one_high_water_canvas_spawns_above_previous_basemap():
    placement = place_add(Canvas(1, 1, 1), _brief(spawn=(0, 0)), _previous("water"))
    assert placement.origin == (61, -40, 30)
    assert placement.spawn == (61, -34, 30)


@pytest.mark.parametrize("height", range(1, 8))
def test_untouched_water_column_spawns_at_six_for_short_canvas_heights(height):
    placement = place_new(Canvas(1, 1, height), _brief("water", spawn=(0, 0)))
    assert placement.spawn[1] - placement.origin[1] == 6


def test_three_high_water_platform_spawns_at_six():
    canvas = Canvas(1, 1, 3)
    canvas.box(0, 0, 0, 0, 2, 0, "stone")
    placement = place_new(canvas, _brief("water", spawn=(0, 0)))
    assert placement.spawn[1] - placement.origin[1] == 6


def test_water_platform_through_seven_spawns_at_eight():
    canvas = Canvas(5, 5, 10)
    canvas.box(2, 0, 2, 2, 7, 2, "stone")
    assert place_new(canvas, _brief("water")).spawn == (0, -32, 0)


@pytest.mark.parametrize("width,depth,origin", [(6, 8, (-3, -40, -4)), (5, 7, (-2, -40, -3))])
def test_even_and_odd_origins_use_canvas_dimensions(width, depth, origin):
    placement = place_new(Canvas(width, depth, 10), _brief())
    assert placement.origin == origin
    assert placement.face == (0, -40, 0)


@pytest.mark.parametrize("spawn,world", [((-5, 20), (-2, -39, 2)), ((30, -4), (2, -39, -2))])
def test_spawn_is_clamped_before_column_search(spawn, world):
    canvas = Canvas(5, 5, 10)
    x, z = (min(max(value, 0), 4) for value in spawn)
    canvas.set(x, 0, z, "stone")
    assert place_new(canvas, _brief(spawn=spawn)).spawn == world


def test_full_depth_open_pit_spawns_at_minus_sixteen():
    canvas = Canvas(5, 5, 10)
    canvas.box(2, -16, 2, 2, -1, 2, "air")
    assert place_new(canvas, _brief()).spawn == (0, -56, 0)


@pytest.mark.parametrize("basemap,y", [("grass", -40), ("water", -34)])
def test_water_depth_comes_from_basemap(basemap, y):
    assert place_new(Canvas(5, 5, 10), _brief(basemap)).spawn[1] == y


@pytest.mark.parametrize(
    "basemap,brief_basemap,y", [("grass", "water", -40), ("water", "unused", -34)]
)
def test_add_uses_previous_bbox_and_basemap(basemap, brief_basemap, y):
    placement = place_add(Canvas(5, 5, 10), _brief(brief_basemap), _previous(basemap))
    assert placement.origin == (61, -40, 30)
    assert placement.spawn == (63, y, 32)
    assert placement.face == (63, y, 32)
    assert placement.bbox == BBox((61, -40, 30), (65, -40, 34))


def test_moat_bbox_includes_negative_water_and_face_uses_spawn_height():
    canvas = Canvas(7, 9, 10)
    canvas.box(0, -3, 0, 6, -1, 8, "water")
    canvas.box(1, -3, 1, 5, -1, 7, "air")
    canvas.set(3, 4, 4, "stone")
    canvas.set(6, 9, 8, "air")
    placement = place_new(canvas, _brief(spawn=(1, 1)))
    assert placement.bbox == BBox((-3, -43, -4), (3, -36, 4))
    assert placement.spawn == (-2, -43, -3)
    assert placement.face == (0, -43, 0)


def test_bbox_tracks_only_touched_nonair_cells():
    canvas = Canvas(5, 5, 10)
    canvas.set(1, -2, 3, "water[liquid_depth=0]")
    canvas.set(3, 6, 4, "stone")
    canvas.set(0, -16, 0, "air[probe=true]")
    canvas.set(4, 9, 4, "air")
    assert place_new(canvas, _brief()).bbox == BBox((-1, -42, 1), (1, -34, 2))


@pytest.mark.parametrize("all_air", [False, True])
def test_empty_and_all_air_bbox_is_footprint_at_zero(all_air):
    canvas = Canvas(5, 5, 10)
    if all_air:
        canvas.box(0, -16, 0, 4, 9, 4, "air[probe=true]")
    assert place_new(canvas, _brief()).bbox == BBox((-2, -40, -2), (2, -40, 2))


@pytest.mark.parametrize(
    "block,y",
    [
        ("air[probe=true]", -40),
        ("water[liquid_depth=0]", -39),
        ("lava[liquid_depth=0]", -30),
        ("stone[probe=true]", -39),
    ],
)
def test_block_classification_ignores_state_suffix(block, y):
    canvas = Canvas(5, 5, 10)
    canvas.set(2, 0, 2, block)
    assert place_new(canvas, _brief()).spawn == (0, y, 0)


def test_placement_is_frozen_and_all_coordinates_are_python_ints():
    canvas = Canvas(5, 5, 10)
    canvas.set(1, -2, 3, "stone")
    placement = place_new(canvas, _brief())
    assert [field.name for field in fields(Placement)] == ["origin", "spawn", "face", "bbox"]
    for point in (
        placement.origin,
        placement.spawn,
        placement.face,
        placement.bbox.min,
        placement.bbox.max,
    ):
        assert all(type(value) is int for value in point)
    with pytest.raises(FrozenInstanceError):
        placement.origin = (1, 2, 3)


def test_placement_is_pure_and_does_not_mutate_inputs(monkeypatch):
    canvas = Canvas(5, 5, 10)
    canvas.box(2, -3, 2, 2, -1, 2, "air")
    canvas.set(1, 4, 3, "stone")
    brief, previous = _brief(), _previous("water")
    voxels, blocks = canvas.voxels.copy(), list(canvas.blocks)
    brief_before, previous_before = deepcopy(brief), deepcopy(previous)
    canvas.voxels.setflags(write=False)

    def forbid_io(*args, **kwargs):
        raise AssertionError("placement performed I/O")

    monkeypatch.setattr("builtins.open", forbid_io)
    monkeypatch.setattr(Path, "open", forbid_io)
    monkeypatch.setattr("mayacraft.world.basemaps.load_palette", forbid_io)
    assert place_new(canvas, brief) == place_new(canvas, brief)
    assert place_add(canvas, brief, previous) == place_add(canvas, brief, previous)
    assert np.array_equal(canvas.voxels, voxels)
    assert canvas.blocks == blocks and canvas.clipped == 0
    assert brief == brief_before and previous == previous_before


def _column_oracle(canvas, x, z, water_depth):
    height = max(canvas.height, water_depth)
    classes = {
        y: "SOLID" if y < 0 else "WATER" if y < water_depth else "FREE"
        for y in range(-17, height + 2)
    }
    for y in range(-16, canvas.height):
        value = int(canvas.voxels[x, y + Y_OFFSET, z])
        if value:
            name = canvas.blocks[value].split("[")[0]
            classes[y] = {"air": "FREE", "water": "WATER", "lava": "BLOCKED"}.get(name, "SOLID")
    standable = [
        y
        for y in range(-16, height + 1)
        if classes[y] == classes[y + 1] == "FREE" and classes[y - 1] in ("SOLID", "WATER")
    ]
    reachable = [
        y for y in standable if y >= 0 or all(classes[level] == "FREE" for level in range(y, 2))
    ]
    return classes, min(reachable, default=height)


def test_seeded_random_canvases_have_free_feet_and_head_and_match_oracle():
    rng = np.random.default_rng(602)
    for case in range(150):
        width, depth, height = map(int, rng.integers(1, (7, 7, 13)))
        if case < 5:
            height = case + 1
        canvas = Canvas(width, depth, height)
        for block in (
            "air",
            "stone",
            "water[liquid_depth=0]",
            "lava[liquid_depth=0]",
            "air[probe=true]",
        ):
            canvas.set(0, 0, 0, block)
        canvas.voxels[:] = rng.integers(0, len(canvas.blocks), canvas.voxels.shape, dtype=np.uint16)
        spawn = tuple(map(int, rng.integers(-4, (width + 4, depth + 4))))
        brief = _brief("water" if case < 5 or rng.integers(2) else "grass", spawn)
        previous = _previous("water" if case < 5 or rng.integers(2) else "grass")
        for placement, basemap in (
            (place_new(canvas, brief), brief.basemap),
            (place_add(canvas, brief, previous), previous.basemap),
        ):
            x, y, z = (
                value - origin
                for value, origin in zip(placement.spawn, placement.origin, strict=True)
            )
            water_depth = get_basemap(basemap).water_depth
            classes, expected_y = _column_oracle(canvas, x, z, water_depth)
            assert y == expected_y and -16 <= y <= max(height, water_depth)
            assert classes[y] == classes[y + 1] == "FREE"
            assert 0 <= x < width and 0 <= z < depth
