"""Export stage: real new worlds, metadata, collisions and failure events."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from unittest.mock import Mock

import pytest

from mayacraft import paths
from mayacraft.config import AppConfig, Config, WorldConfig
from mayacraft.models import (
    BBox,
    Brief,
    BuildRequest,
    Event,
    WorldMeta,
    WorldSettings,
)
from mayacraft.pipeline import export
from mayacraft.pipeline.context import JobContext
from mayacraft.providers.fake import FakeProvider
from mayacraft.sdk.canvas import Canvas
from mayacraft.server.base import server_lock
from mayacraft.world.basemaps import NATURAL, get_basemap
from mayacraft.world.bundle import write_bundle
from mayacraft.world.exporter import Exporter
from mayacraft.world.library import WorldLibrary
from mayacraft.world.placement import place_new
from mayacraft.world.site import NOT_GROUND, Terrain
from tests.pipeline.export_fixtures import (
    CHILD,
    PNG,
    FakeController,
    _job,
    _meta,
    _snapshot,
)

pytestmark = pytest.mark.exporter


def _assert_failed(events: list[Event], exc: Exception) -> None:
    """Assert the complete started/failed protocol, including bounded diagnostic text."""
    assert [(e.stage, e.status, e.message, e.data) for e in events] == [
        ("export", "started", "Building your world", None),
        (
            "export",
            "failed",
            "Could not save your world",
            {"error": f"{type(exc).__name__}: {exc}"[:500]},
        ),
    ]


def test_new_world_verifies_and_saves_complete_metadata(export_job) -> None:
    ctx, events = export_job
    brief = Brief.from_dict(json.loads((ctx.job_dir / paths.BRIEF).read_text()))
    placement = place_new(Canvas.load(ctx.job_dir / paths.CANVAS), brief)
    before = datetime.now(UTC)

    assert export.run(ctx) is None

    world_dir = paths.world_dir(ctx.config.app.data_dir, ctx.job_dir.name)
    Exporter(ctx.config.world.exporter).verify(world_dir, paths.export_dir(ctx.job_dir))
    raw = json.loads((world_dir / paths.WORLD_META).read_text())
    metadata = WorldMeta.from_dict(raw)
    expected = WorldMeta(
        job_id=ctx.job_dir.name,
        title=brief.title,
        origin=placement.origin,
        bbox=placement.bbox,
        basemap=brief.basemap,
        created_at=metadata.created_at,
        spawn=placement.spawn,
        face=placement.face,
    )
    assert raw == json.loads(json.dumps(expected.to_dict()))
    created_at = datetime.fromisoformat(metadata.created_at)
    assert created_at.utcoffset() == timedelta(0)
    assert before <= created_at <= datetime.now(UTC)
    assert (world_dir / paths.PREVIEW).read_bytes() == PNG
    assert (world_dir / paths.LEVEL_NAME).read_text().strip() == brief.title
    assert [(e.stage, e.status, e.message, e.data) for e in events] == [
        ("export", "started", "Building your world", None),
        ("export", "done", "World saved", {"world_id": ctx.job_dir.name}),
    ]


def test_missing_preview_is_optional(export_job) -> None:
    ctx, events = export_job
    preview = ctx.job_dir / paths.PREVIEW
    saved_preview = preview.rename(ctx.job_dir / "saved-preview.png")

    export.run(ctx)

    world_dir = paths.world_dir(ctx.config.app.data_dir, ctx.job_dir.name)
    assert (world_dir / paths.WORLD_META).is_file()
    assert not (world_dir / paths.PREVIEW).exists()
    assert saved_preview.read_bytes() == PNG
    assert [event.status for event in events] == ["started", "done"]


@pytest.mark.parametrize("entry", ["directory", "file"])
def test_existing_world_is_untouched(export_job, entry: str) -> None:
    ctx, events = export_job
    world_dir = paths.world_dir(ctx.config.app.data_dir, ctx.job_dir.name)
    if entry == "directory":
        world_dir.mkdir()
        (world_dir / "keep.txt").write_text("unchanged", encoding="utf-8")
    else:
        world_dir.write_bytes(b"unchanged")
    before = _snapshot(ctx.config.app.data_dir)

    with pytest.raises(FileExistsError) as error:
        export.run(ctx)

    assert _snapshot(ctx.config.app.data_dir) == before
    _assert_failed(events, error.value)


def test_competing_world_is_untouched(export_job, monkeypatch) -> None:
    ctx, events = export_job
    world_dir = paths.world_dir(ctx.config.app.data_dir, ctx.job_dir.name)
    write_bundle = export.write_bundle

    def competing_write(*args, **kwargs):
        bundle = write_bundle(*args, **kwargs)
        world_dir.mkdir()
        (world_dir / "keep.txt").write_bytes(b"competing world")
        return bundle

    exporter = Mock(side_effect=AssertionError("exporter must not run"))
    monkeypatch.setattr(export, "write_bundle", competing_write)
    monkeypatch.setattr(export, "Exporter", exporter)

    with pytest.raises(FileExistsError) as error:
        export.run(ctx)

    exporter.assert_not_called()
    assert _snapshot(world_dir) == {"keep.txt": ("file", b"competing world")}
    _assert_failed(events, error.value)


def test_invalid_world_id_fails_before_exporter(export_job, monkeypatch) -> None:
    ctx, events = export_job
    job_dir = ctx.job_dir.rename(ctx.job_dir.with_name("invalid.id"))
    ctx = replace(ctx, job_dir=job_dir)
    exporter = Mock(side_effect=AssertionError("exporter must not run"))
    monkeypatch.setattr(export, "Exporter", exporter)
    before = _snapshot(ctx.config.app.data_dir)

    with pytest.raises(ValueError, match="world id") as error:
        export.run(ctx)

    exporter.assert_not_called()
    assert _snapshot(ctx.config.app.data_dir) == before
    _assert_failed(events, error.value)


def test_verification_failure_keeps_partial_outputs(export_job, monkeypatch) -> None:
    ctx, events = export_job
    error = RuntimeError("diagnostic " + "x" * 600)
    verify = Mock(side_effect=error)
    monkeypatch.setattr(Exporter, "verify", verify)

    with pytest.raises(RuntimeError) as caught:
        export.run(ctx)

    assert caught.value is error
    verify.assert_called_once()
    world_dir = paths.world_dir(ctx.config.app.data_dir, ctx.job_dir.name)
    assert (world_dir / paths.LEVEL_DAT).is_file()
    assert (world_dir / "db").is_dir()
    assert (paths.export_dir(ctx.job_dir) / paths.MANIFEST).is_file()
    assert (paths.export_dir(ctx.job_dir) / paths.VOXELS).is_file()
    assert not (world_dir / paths.WORLD_META).exists()
    assert not (world_dir / paths.PREVIEW).exists()
    _assert_failed(events, error)
    assert len(events[-1].data["error"]) == 500


def test_animals_are_saved_in_world_coordinates(export_job) -> None:
    ctx, _ = export_job
    canvas = Canvas.load(ctx.job_dir / paths.CANVAS)
    canvas.animal("cat", 1, 1, 2, name="Mittens")
    canvas.save(ctx.job_dir / paths.CANVAS)
    export.run(ctx)
    meta = WorldMeta.from_dict(
        json.loads(
            (
                paths.world_dir(ctx.config.app.data_dir, ctx.job_dir.name) / paths.WORLD_META
            ).read_text()
        )
    )
    ox, oy, oz = meta.origin
    assert meta.animals == [["cat", ox + 1, oy + 1, oz + 2, "Mittens"]]


WILD = "wild"


class LiveController(FakeController):
    """A hot-copying fake that also answers the console: a player at (30, -39, -20) and
    every fill as done."""

    def __init__(self, data_dir: Path):
        super().__init__(data_dir)
        self.commands: list[str] = []
        self.pending: list[str] = []

    def send_command(self, command: str) -> None:
        self.commands.append(command)
        if command == "querytarget @a":
            self.pending.append('[INFO] [{"position":{"x":30.5,"y":-39,"z":-19.5}}]')
        elif command.startswith("fill"):
            self.pending.append("[INFO] 25600 blocks filled")

    def logs_since(self, since: str) -> list[str]:
        lines, self.pending = self.pending, []
        return lines


@pytest.fixture
def wild_job(tmp_path: Path, exporter_bin: Path, monkeypatch, no_generation_waits):
    """A natural world whose generated land is a 192-block square of hills around 0, 0."""
    monkeypatch.setattr(export, "server_lock", partial(server_lock, path=tmp_path / "srv.lock"))
    data_dir = tmp_path / "data"
    config = Config(app=AppConfig(data_dir=data_dir), world=WorldConfig(exporter=str(exporter_bin)))
    exporter = Exporter(str(exporter_bin))
    library = WorldLibrary(data_dir)
    library.ensure_starter(exporter=exporter)
    settings = WorldSettings(seed=11, difficulty="easy")
    library.make_world(WILD, "Wild", NATURAL, settings, exporter=exporter)
    land = Canvas(192, 192, 12)  # stands in for the chunks BDS generated
    land.heightmap(lambda x, z: max(0, 8 - abs(x - 136) // 3), top="grass_block")
    land.box(26, 1, 26, 46, 1, 46, "oak_leaves")  # a canopy over the north-west
    bundle = write_bundle(land, tmp_path / "land", origin=(-96, -40, -96), basemap="grass",
                          ground=get_basemap().ground())  # fmt: skip
    exporter.write(paths.world_dir(data_dir, WILD), bundle)
    child = Canvas(6, 6, 5)
    child.box(0, 0, 0, 5, 0, 5, "stone")
    child.box(2, 1, 2, 3, 3, 3, "cobblestone")
    request = BuildRequest("Add a tower", mode="add", parent_world_id=WILD)
    ctx = JobContext(_job(data_dir, CHILD, "Tiny tower", child), config, FakeProvider([]), None,
                     request=request, export_mode="add")  # fmt: skip
    return ctx, exporter


def _footprint_tops(exporter, world, meta):
    (x0, _, z0), (x1, _, z1) = meta.bbox.min, meta.bbox.max
    area = (x0, z0, x1, z1)
    return Terrain.read(exporter.heights(world, area, NOT_GROUND), area)


def test_add_into_a_stopped_natural_world_levels_a_pad_near_its_spawn(wild_job):
    ctx, exporter = wild_job
    data_dir = ctx.config.app.data_dir
    WorldLibrary(data_dir).set_bedrock_version(WILD, "1.26.52.3")
    export.run(ctx, controller=None)
    meta = _meta(data_dir, CHILD)
    assert meta.bedrock_version == "1.26.52.3"  # inherited: the parent generated the land
    assert (meta.basemap, meta.parent_world_id, meta.settings.difficulty) == (NATURAL, WILD, "easy")
    level = meta.origin[1]
    assert level == -39  # the land's grass sits at -40: local y 0 is one above
    assert abs(meta.origin[0] + 3) <= 60 and abs(meta.origin[2] + 3) <= 60  # near 0, 0
    world = paths.world_dir(data_dir, CHILD)
    exporter.verify(world, paths.pad_dir(ctx.job_dir))
    exporter.verify(world, paths.export_dir(ctx.job_dir))
    stone = _footprint_tops(exporter, world, meta)
    assert stone.ground.min() == level  # the build's stone floor rests on the pad at level - 1
    manifest = json.loads((paths.pad_dir(ctx.job_dir) / "manifest.json").read_text())
    assert manifest["basemap"] == NATURAL


def test_add_into_the_playing_natural_world_generates_land_near_the_player(wild_job):
    ctx, exporter = wild_job
    data_dir = ctx.config.app.data_dir
    WorldLibrary(data_dir).swap_active(WILD)
    controller = LiveController(data_dir)
    export.run(ctx, controller=controller)
    assert controller.commands[0] == "querytarget @a"
    adds = [c for c in controller.commands if c.startswith("tickingarea add")]
    assert adds and all(c.endswith(" true") for c in adds)
    assert controller.calls == [paths.world_dir(data_dir, CHILD)]  # then the hot copy
    meta = _meta(data_dir, CHILD)
    centre = (meta.origin[0] + 3, meta.origin[2] + 3)
    assert abs(centre[0] - 30) <= 20 and abs(centre[1] + 20) <= 20


def test_second_build_keeps_clear_of_the_first(wild_job):
    ctx, exporter = wild_job
    export.run(ctx, controller=None)
    data_dir = ctx.config.app.data_dir
    first = _meta(data_dir, CHILD)
    second_dir = _job(data_dir, "second", "Second tower", Canvas.load(ctx.job_dir / paths.CANVAS))
    request = BuildRequest("Another tower", mode="add", parent_world_id=CHILD)
    export.run(
        JobContext(
            second_dir, ctx.config, FakeProvider([]), None, request=request, export_mode="add"
        )
    )
    second = _meta(data_dir, "second")
    a, b = first.bbox, BBox(second.origin, (second.origin[0] + 5, 0, second.origin[2] + 5))
    apart = (
        a.max[0] + 4 < b.min[0]
        or b.max[0] + 4 < a.min[0]
        or a.max[2] + 4 < b.min[2]
        or (b.max[2] + 4 < a.min[2])
    )
    assert apart
    assert second.bbox.min[0] == min(first.bbox.min[0], second.origin[0])
