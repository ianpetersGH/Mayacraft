"""Seeded offline integration of placement, bundles, the Go exporter and world records."""

from __future__ import annotations

import json
import shutil
import struct
from pathlib import Path

import pytest

from mayacraft.models import BBox, Brief, Footprint, Spawn, Vec3, WorldMeta
from mayacraft.sdk.canvas import Canvas
from mayacraft.sdk.parts.flag import flag
from mayacraft.sdk.parts.tower import tower
from mayacraft.world.basemaps import get_basemap
from mayacraft.world.bundle import write_bundle
from mayacraft.world.exporter import Exporter
from mayacraft.world.library import WorldLibrary
from mayacraft.world.placement import Placement, place_add, place_new

pytestmark = pytest.mark.exporter
SEED = 113
SURFACES = {
    "grass": "grass_block",
    "sand": "sand",
    "snow": "snow_block",
    "stone": "stone",
    "water": "sand",
}


def _brief(canvas: Canvas, basemap: str) -> Brief:
    return Brief(
        title="Seeded tower and moat",
        summary="A tower, dug terrain, a moat and four flags",
        size_class="small",
        footprint=Footprint(canvas.width, canvas.depth, canvas.height),
        basemap=basemap,
        scale="blocks",
        orientation="north",
        components=[],
        palette=[],
        spawn=Spawn(canvas.width - 1, canvas.depth - 1),
        seed=SEED,
    )


def _scene(width: int, depth: int) -> Canvas:
    canvas = Canvas(width, depth, 8)
    dug = Canvas(2, 2, 4)
    dug.heightmap(lambda x, z: -3)
    canvas.stamp(dug, 1, 0, 1, skip_air=False)
    for x0, z0, x1, z1 in ((3, 2, 9, 2), (3, 8, 9, 8), (3, 3, 3, 7), (9, 3, 9, 7)):
        canvas.clear((x0, -3, z0, x1, -1, z1))
        canvas.box(x0, -3, z0, x1, -3, z1, "water")
    canvas.stamp(tower(2, 4, "stone_bricks", roof="purple_concrete"), 4, 0, 3, skip_air=False)
    for rotation, color, x, z in (
        (0, "red", 0, 9),
        (90, "blue", 11, 0),
        (180, "green", 10, 9),
        (270, "yellow", 0, 0),
    ):
        canvas.stamp(flag(3, color), x, 0, z, rotate=rotation)
    assert canvas.clipped == 0
    return canvas


def _bundle(canvas: Canvas, directory: Path, placement: Placement, basemap: str) -> Path:
    return write_bundle(
        canvas,
        directory,
        origin=placement.origin,
        basemap=basemap,
        ground=get_basemap(basemap).ground(),
    )


def _manifest(bundle: Path, dimensions: tuple[int, int, int], origin: Vec3, basemap: str) -> None:
    manifest = json.loads((bundle / "manifest.json").read_text())
    assert (manifest["width"], manifest["depth"], manifest["height"]) == dimensions
    assert manifest["origin"] == list(origin)
    assert manifest["format"] == 1 and manifest["y_offset"] == 16
    assert manifest["basemap"] == basemap
    assert manifest["ground"] == get_basemap(basemap).ground()
    assert (bundle / "voxels.bin").stat().st_size == (
        dimensions[0] * dimensions[1] * (dimensions[2] + 16) * 2
    )


def _inside_extent(canvas: Canvas, placement: Placement, origin: Vec3) -> None:
    for point in (placement.spawn, placement.face, placement.bbox.min, placement.bbox.max):
        assert origin[0] <= point[0] < origin[0] + canvas.width
        assert origin[2] <= point[2] < origin[2] + canvas.depth
    assert all(
        low <= high for low, high in zip(placement.bbox.min, placement.bbox.max, strict=True)
    )


def _level_spawn(world: Path) -> Vec3:
    # FORMAT.md specifies the signed int32 SpawnX/Y/Z fields in little-endian NBT.
    payload = (world / "level.dat").read_bytes()[8:]
    values = []
    for axis in "XYZ":
        key = f"Spawn{axis}".encode()
        header = b"\x03" + struct.pack("<H", len(key)) + key
        assert payload.count(header) == 1
        values.append(struct.unpack_from("<i", payload, payload.index(header) + len(header))[0])
    return tuple(values)


def _register(
    library: WorldLibrary,
    world_id: str,
    placement: Placement,
    basemap: str,
    *,
    parent: str | None = None,
) -> WorldMeta:
    meta = WorldMeta(
        job_id=f"job-{world_id}",
        title=f"World {world_id}",
        origin=placement.origin,
        bbox=placement.bbox,
        basemap=basemap,
        created_at=f"2026-10-04T00:00:0{int(parent is not None)}+00:00",
        spawn=placement.spawn,
        face=placement.face,
        parent_world_id=parent,
    )
    world = library.data_dir / "worlds/library" / world_id
    level = (world / "level.dat").read_bytes()
    record = library.create(world_id, meta)
    assert record.to_dict() == {
        "id": world_id,
        "created_at": meta.created_at,
        "title": meta.title,
        "path": f"worlds/library/{world_id}",
        "parent_world_id": parent,
        "job_id": meta.job_id,
        "is_active": False,
        "bbox": {"min": placement.bbox.min, "max": placement.bbox.max},
        "basemap": meta.basemap,
        "settings": None,
        "bedrock_version": None,
        "preview": False,
        "cheats": True,
    }
    assert record in library.list()
    assert (world / "level.dat").read_bytes() == level
    saved = WorldMeta.from_dict(json.loads((world / "mayacraft.json").read_text()))
    assert saved == meta
    return saved


def _probe(exporter: Exporter, world: Path, directory: Path, basemap: str, points: dict) -> None:
    """Verify independently planned WORLD cells; never reuse placement or the scene array."""
    corner = tuple(min(point[axis] for point in points) for axis in range(3))
    size = tuple(max(point[axis] for point in points) - corner[axis] + 1 for axis in range(3))
    probe = Canvas(size[0], size[2], size[1])
    for (x, y, z), block in points.items():
        probe.set(x - corner[0], y - corner[1], z - corner[2], block)
    bundle = write_bundle(
        probe, directory, origin=corner, basemap=basemap, ground=get_basemap(basemap).ground()
    )
    exporter.verify(world, bundle)


def _scene_points(origin: Vec3, width: int, depth: int, basemap: str) -> dict:
    # Canvas.heightmap and part docstrings, not a scan of the exported canvas, define these.
    local = {
        (1, -16, 1): "stone",
        (1, -4, 1): "dirt",
        (1, -3, 1): "grass_block",
        (1, -2, 1): "air",
        (3, -3, 2): "water",
        (3, -2, 2): "air",
        (3, -1, 2): "air",
        (4, 1, 5): "stone_bricks",
        (6, 0, 3): "air",
        (6, 1, 3): "air",
        (6, 6, 5): "purple_concrete",
        (0, 0, 9): "oak_fence",
        (2, 2, 9): "red_wool",
        (11, 0, 0): "oak_fence",
        (11, 2, 2): "blue_wool",
        (12, 0, 9): "oak_fence",
        (10, 2, 9): "green_wool",
        (0, 0, 2): "oak_fence",
        (0, 2, 0): "yellow_wool",
        (width - 1, -1, depth - 1): SURFACES[basemap],
        (width - 1, 0, depth - 1): "water" if basemap == "water" else "air",
    }
    return {
        (origin[0] + x, origin[1] + y, origin[2] + z): block for (x, y, z), block in local.items()
    }


def _add_to_copy(
    exporter: Exporter,
    library: WorldLibrary,
    first: Path,
    previous: WorldMeta,
    bundle: Path,
    first_corner: Vec3,
    *,
    height: int = 8,
) -> None:
    canvas = Canvas(4, 3, height)
    if height == 4:
        assert previous.origin == (-6, -40, -5)
        assert previous.bbox == BBox((-6, -56, -5), (6, -34, 4))
        assert canvas.count() == 0
        # Preserve the minimal untouched add repro before stamping the original flag.
        untouched = place_add(canvas, _brief(canvas, "sand"), previous)
        assert untouched.spawn == (25, -34, -3)
        _inside_extent(canvas, untouched, (22, -40, -5))
    canvas.stamp(flag(3, "red"), 1, 0, 0, rotate=90)
    # The conflicting brief basemap is ignored in add mode (BuildRequest and SPEC §6.5).
    placement = place_add(canvas, _brief(canvas, "sand"), previous)
    # The scene ends at local x=12: independently planned corner + 12 + 16 blocks east.
    origin = (first_corner[0] + 28, -40, first_corner[2])
    x, _, z = origin
    assert placement.origin == origin
    assert placement.bbox == BBox((x + 1, -40, z), (x + 1, -38, z + 2))
    assert placement.spawn == (x + 3, -34, z + 2)
    assert placement.bbox.min[0] > previous.bbox.max[0]
    assert placement.origin[0] - previous.bbox.max[0] == 16
    _inside_extent(canvas, placement, origin)
    world_id = "added" if height == 8 else "added-short"
    added = _bundle(
        canvas, first.parent.parent.parent / f"{world_id}-bundle", placement, previous.basemap
    )
    _manifest(added, (4, 3, height), origin, "water")
    world = first.with_name(world_id)
    # Copy all exported files while leaving the child's new metadata for create().
    shutil.copytree(first, world, ignore=shutil.ignore_patterns("mayacraft.json"))
    exporter.write(world, added)
    exporter.verify(world, bundle)
    exporter.verify(world, added)
    exporter.verify(first, bundle)
    _probe(
        exporter,
        world,
        world.parent.parent.parent / f"{world_id}-probe",
        "water",
        {
            (x + 1, -40, z): "oak_fence",
            (x + 1, -38, z + 2): "red_wool",
            (x + 3, -40, z + 2): "water",
        },
    )
    child = _register(library, world_id, placement, "water", parent=first.name)
    expected_ids = ["added", first.name] if height == 8 else ["added-short", "added", first.name]
    assert [record.id for record in library.list()] == expected_ids
    assert child.parent_world_id == first.name
    assert WorldMeta.from_dict(json.loads((first / "mayacraft.json").read_text())) == previous


@pytest.mark.parametrize(
    "basemap,width,depth,origin,restore_short",
    [
        ("grass", 14, 12, (-7, -40, -6), False),
        ("water", 13, 11, (-6, -40, -5), True),
    ],
)
def test_seeded_world_chain(
    exporter_bin: Path,
    tmp_path: Path,
    basemap: str,
    width: int,
    depth: int,
    origin: Vec3,
    restore_short: bool,
) -> None:
    canvas = _scene(width, depth)
    placement = place_new(canvas, _brief(canvas, basemap))
    assert placement.origin == origin
    assert placement.bbox == BBox((origin[0], -56, origin[2]), (origin[0] + 12, -34, origin[2] + 9))
    assert placement.spawn == (
        origin[0] + width - 1,
        -34 if basemap == "water" else -40,
        origin[2] + depth - 1,
    )
    _inside_extent(canvas, placement, origin)
    bundle = _bundle(canvas, tmp_path / "bundle", placement, basemap)
    _manifest(bundle, (width, depth, 8), origin, basemap)
    library = WorldLibrary(tmp_path / "data")
    world = library.data_dir / "worlds/library" / f"new-{basemap}"
    exporter = Exporter(exporter_bin)
    exporter.new_world(world, basemap=basemap, level_name="Seeded world", spawn=placement.spawn)
    assert _level_spawn(world) == placement.spawn
    assert (world / "levelname.txt").read_text() == "Seeded world"
    exporter.write(world, bundle)
    exporter.verify(world, bundle)
    _probe(
        exporter, world, tmp_path / "probe", basemap, _scene_points(origin, width, depth, basemap)
    )
    previous = _register(library, world.name, placement, basemap)
    assert [record.id for record in library.list()] == [world.name]
    if basemap == "water":
        _add_to_copy(exporter, library, world, previous, bundle, origin)
    if restore_short:
        assert (basemap, width, depth, origin) == ("water", 13, 11, (-6, -40, -5))
        _add_to_copy(exporter, library, world, previous, bundle, origin, height=4)


@pytest.mark.parametrize(
    "basemap,width,depth,height,origin,air_only,expected_spawn",
    [
        ("grass", 3, 5, 8, (-1, -40, -2), False, (1, -40, 2)),
        ("water", 4, 2, 8, (-2, -40, -1), True, (1, -43, 0)),
        ("water", 1, 1, 1, (0, -40, 0), False, (0, -34, 0)),
    ],
    ids=["untouched-empty", "explicit-air-only", "original-tiny-water-new"],
)
def test_empty_canvases_form_valid_worlds(
    exporter_bin: Path,
    tmp_path: Path,
    basemap: str,
    width: int,
    depth: int,
    height: int,
    origin: Vec3,
    air_only: bool,
    expected_spawn: Vec3,
) -> None:
    canvas = Canvas(width, depth, height)
    if air_only:
        canvas.clear((0, -3, 0, width - 1, 7, depth - 1))
    assert canvas.count() == 0
    brief = _brief(canvas, basemap)
    if height == 1:
        brief.title = "Water"
        brief.summary = "Untouched tiny canvas"
    placement = place_new(canvas, brief)
    assert placement.origin == origin
    assert placement.spawn == expected_spawn
    _inside_extent(canvas, placement, origin)
    bundle = _bundle(canvas, tmp_path / "bundle", placement, basemap)
    _manifest(bundle, (width, depth, height), origin, basemap)
    library = WorldLibrary(tmp_path / "data")
    world = library.data_dir / "worlds/library/empty"
    exporter = Exporter(exporter_bin)
    exporter.new_world(world, basemap=basemap, spawn=placement.spawn)
    assert _level_spawn(world) == placement.spawn
    exporter.write(world, bundle)
    exporter.verify(world, bundle)
    _register(library, "empty", placement, basemap)
    assert [record.id for record in library.list()] == ["empty"]
    if air_only:
        _probe(
            exporter,
            world,
            tmp_path / "probe",
            basemap,
            {(-2, -44, -1): "stone", (-2, -43, -1): "air", (1, -35, 0): "air"},
        )
