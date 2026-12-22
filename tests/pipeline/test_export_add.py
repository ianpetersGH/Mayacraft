"""Export stage, add mode: real child worlds from a fake hot copy, refusals and lock probes."""

import json
import shutil
import threading
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from unittest.mock import Mock

import pytest

from mayacraft import paths
from mayacraft.models import BBox, Brief, BuildRequest, Event, WorldMeta
from mayacraft.pipeline import export, job
from mayacraft.pipeline import job as pipeline_job
from mayacraft.pipeline.context import JobContext
from mayacraft.providers.fake import FakeProvider
from mayacraft.sdk.canvas import Canvas
from mayacraft.server.base import server_lock
from mayacraft.world.exporter import Exporter
from mayacraft.world.library import WorldLibrary
from mayacraft.world.placement import place_add
from tests.pipeline.export_fixtures import (
    CHILD,
    PARENT,
    PNG,
    FakeController,
    _ids,
    _job,
    _meta,
    _snapshot,
)
from tests.world.test_exporter import _nbt_value

pytestmark = pytest.mark.exporter


def _assert_failed(events: list[Event], exc: BaseException) -> None:
    assert [(e.stage, e.status, e.message, e.data) for e in events] == [
        ("export", "started", "Adding to your world", None),
        (
            "export",
            "failed",
            "Could not add to your world",
            {"error": f"{type(exc).__name__}: {exc}"[:500]},
        ),
    ]


def test_add_mode_copies_parent_and_places_east(add_job) -> None:
    ctx, events, controller = add_job
    data_dir = ctx.config.app.data_dir
    parent = _meta(data_dir, PARENT)
    brief = Brief.from_dict(json.loads((ctx.job_dir / paths.BRIEF).read_text()))
    placement = place_add(Canvas.load(ctx.job_dir / paths.CANVAS), brief, parent)

    assert export.run(ctx, controller=controller) is None

    world_dir = paths.world_dir(data_dir, CHILD)
    assert controller.calls == [world_dir]
    assert paths.LEVEL_DAT in controller.copied and "db" in controller.copied
    assert paths.WORLD_META not in controller.copied
    assert paths.PREVIEW not in controller.copied
    exporter = Exporter(ctx.config.world.exporter)
    exporter.verify(world_dir, paths.export_dir(data_dir / "jobs" / PARENT))
    exporter.verify(world_dir, paths.export_dir(ctx.job_dir))
    assert placement.origin == (parent.bbox.max[0] + 16, -40, parent.bbox.min[2])
    assert placement.bbox.min[0] >= parent.bbox.max[0] + 16
    raw = json.loads((world_dir / paths.WORLD_META).read_text())
    meta = WorldMeta.from_dict(raw)
    union = BBox(
        tuple(min(a, b) for a, b in zip(parent.bbox.min, placement.bbox.min, strict=True)),
        tuple(max(a, b) for a, b in zip(parent.bbox.max, placement.bbox.max, strict=True)),
    )
    assert (union.min[0], union.max[0]) == (parent.bbox.min[0], placement.bbox.max[0])
    expected = WorldMeta(
        job_id=CHILD,
        title=brief.title,
        origin=placement.origin,
        bbox=union,
        basemap=parent.basemap,
        created_at=meta.created_at,
        spawn=placement.spawn,
        face=placement.face,
        parent_world_id=PARENT,
    )
    assert raw == json.loads(json.dumps(expected.to_dict()))
    assert datetime.fromisoformat(meta.created_at).utcoffset() == timedelta(0)
    manifest = json.loads((paths.export_dir(ctx.job_dir) / paths.MANIFEST).read_text())
    assert manifest["basemap"] == parent.basemap == "grass"
    assert (world_dir / paths.PREVIEW).read_bytes() == PNG
    assert (world_dir / paths.LEVEL_NAME).read_text().strip() == "First house"
    assert [(e.stage, e.status, e.message, e.data) for e in events] == [
        ("export", "started", "Adding to your world", None),
        ("export", "done", "World saved", {"world_id": CHILD, "parent_world_id": PARENT}),
    ]


@pytest.mark.parametrize("case", ["no-active", "no-controller", "directory"])
def test_add_mode_refusals_change_nothing(add_job, case: str) -> None:
    ctx, events, controller = add_job
    data_dir = ctx.config.app.data_dir
    world_dir = paths.world_dir(data_dir, CHILD)
    if case == "no-active":
        paths.active_link(data_dir).unlink()
    elif case == "directory":
        world_dir.mkdir()
    before = _snapshot(data_dir)
    expected = {
        "no-active": (RuntimeError, "^add mode needs an active world$"),
        "no-controller": (RuntimeError, "^add mode needs the server controller for a hot copy$"),
    }.get(case, (FileExistsError, f"^world already exists: {CHILD}$"))

    with pytest.raises(expected[0], match=expected[1]) as error:
        export.run(ctx, controller=None if case == "no-controller" else controller)

    assert controller.calls == []
    assert _snapshot(data_dir) == before
    assert CHILD not in _ids(data_dir)
    _assert_failed(events, error.value)


def test_add_mode_child_created_before_lock_is_not_overwritten(add_job, monkeypatch) -> None:
    ctx, events, controller = add_job
    world_dir = paths.world_dir(ctx.config.app.data_dir, CHILD)
    metadata = export.WorldLibrary.metadata

    def compete(library, world_id):
        world_dir.mkdir()
        (world_dir / "keep.txt").write_bytes(b"competing world")
        return metadata(library, world_id)

    monkeypatch.setattr(export.WorldLibrary, "metadata", compete)

    with pytest.raises(FileExistsError) as error:
        export.run(ctx, controller=controller)

    assert controller.calls == []
    assert _snapshot(world_dir) == {"keep.txt": ("file", b"competing world")}
    _assert_failed(events, error.value)


def test_add_mode_uses_the_parent_active_under_the_lock(add_job, monkeypatch) -> None:
    ctx, events, controller = add_job
    data_dir = ctx.config.app.data_dir
    load = Canvas.load

    def switch_then_load(path):
        WorldLibrary(data_dir).swap_active(paths.STARTER_WORLD_ID)
        return load(path)

    monkeypatch.setattr(export.Canvas, "load", switch_then_load)

    export.run(ctx, controller=controller)

    meta = _meta(data_dir, CHILD)
    starter = _meta(data_dir, paths.STARTER_WORLD_ID)
    assert meta.parent_world_id == paths.STARTER_WORLD_ID
    assert meta.origin == (starter.bbox.max[0] + 16, -40, starter.bbox.min[2])
    assert events[-1].data == {"world_id": CHILD, "parent_world_id": paths.STARTER_WORLD_ID}


def test_active_change_during_locked_section_waits(add_job) -> None:
    ctx, events, _ = add_job
    data_dir = ctx.config.app.data_dir
    attempted, finished = threading.Event(), threading.Event()

    def activate_starter() -> None:
        attempted.set()
        with export.server_lock():
            WorldLibrary(data_dir).swap_active(paths.STARTER_WORLD_ID)
        finished.set()

    competitor = threading.Thread(target=activate_starter)

    def during_copy() -> None:
        competitor.start()
        assert attempted.wait(5)
        assert not finished.wait(0.3), "activation must wait for the locked section"
        assert WorldLibrary(data_dir)._active_target() == paths.active_target(PARENT)

    controller = FakeController(data_dir, during=during_copy)
    export.run(ctx, controller=controller)
    competitor.join(5)

    assert finished.is_set()
    assert WorldLibrary(data_dir)._active_target() == paths.active_target(paths.STARTER_WORLD_ID)
    assert _meta(data_dir, CHILD).parent_world_id == PARENT
    assert [e.status for e in events] == ["started", "done"]


def test_add_mode_lock_timeout_propagates(add_job, monkeypatch, tmp_path: Path) -> None:
    ctx, events, controller = add_job
    lock_path = tmp_path / "busy.lock"
    monkeypatch.setattr(export, "server_lock", partial(server_lock, 0.05, lock_path))
    held, release = threading.Event(), threading.Event()

    def hold() -> None:
        with server_lock(path=lock_path):
            held.set()
            release.wait(5)

    holder = threading.Thread(target=hold)
    holder.start()
    assert held.wait(5)
    try:
        with pytest.raises(TimeoutError, match="server lock busy") as error:
            export.run(ctx, controller=controller)
    finally:
        release.set()
        holder.join(5)

    assert controller.calls == []
    assert CHILD not in _ids(ctx.config.app.data_dir)
    _assert_failed(events, error.value)


def test_add_mode_hot_copy_failure_is_reraised(add_job) -> None:
    ctx, events, _ = add_job
    error = TimeoutError("BDS did not answer save query")
    controller = FakeController(ctx.config.app.data_dir, error)

    with pytest.raises(TimeoutError) as caught:
        export.run(ctx, controller=controller)

    assert caught.value is error
    world_dir = paths.world_dir(ctx.config.app.data_dir, CHILD)
    assert controller.calls == [world_dir]
    assert not (world_dir / paths.WORLD_META).exists()
    assert CHILD not in _ids(ctx.config.app.data_dir)
    _assert_failed(events, error)


def test_add_mode_verification_failure_keeps_partial_world(add_job, monkeypatch) -> None:
    ctx, events, controller = add_job
    error = RuntimeError("diagnostic " + "y" * 600)
    verify = Mock(side_effect=error)
    monkeypatch.setattr(Exporter, "verify", verify)

    with pytest.raises(RuntimeError) as caught:
        export.run(ctx, controller=controller)

    assert caught.value is error
    verify.assert_called_once()
    world_dir = paths.world_dir(ctx.config.app.data_dir, CHILD)
    assert (world_dir / paths.LEVEL_DAT).is_file()
    assert (world_dir / "db").is_dir()
    assert not (world_dir / paths.WORLD_META).exists()
    assert not (world_dir / paths.PREVIEW).exists()
    assert CHILD not in _ids(ctx.config.app.data_dir)
    _assert_failed(events, error)
    assert len(events[-1].data["error"]) == 500


def test_add_mode_into_a_chosen_inactive_world_copies_it_without_the_server(add_job) -> None:
    ctx, events, controller = add_job
    data_dir = ctx.config.app.data_dir
    ctx.request = BuildRequest("Add a tower", mode="add", parent_world_id="starter")
    starter = _meta(data_dir, "starter")
    starter_files = _snapshot(paths.world_dir(data_dir, "starter"))

    assert export.run(ctx, controller=None) is None

    world_dir = paths.world_dir(data_dir, CHILD)
    assert controller.calls == []
    assert _snapshot(paths.world_dir(data_dir, "starter")) == starter_files
    assert (world_dir / paths.LEVEL_NAME).read_text().strip() == "Starter world"
    meta = _meta(data_dir, CHILD)
    assert meta.parent_world_id == "starter"
    assert meta.origin[0] == starter.bbox.max[0] + 16
    assert (world_dir / paths.PREVIEW).read_bytes() == PNG
    Exporter(ctx.config.world.exporter).verify(world_dir, paths.export_dir(ctx.job_dir))
    assert events[-1].data == {"world_id": CHILD, "parent_world_id": "starter"}


def test_add_mode_into_the_chosen_active_world_hot_copies_it(add_job) -> None:
    ctx, events, controller = add_job
    ctx.request = BuildRequest("Add a tower", mode="add", parent_world_id=PARENT)
    export.run(ctx, controller=controller)
    assert controller.calls == [paths.world_dir(ctx.config.app.data_dir, CHILD)]
    assert _meta(ctx.config.app.data_dir, CHILD).parent_world_id == PARENT


def test_add_mode_into_an_unknown_world_is_refused(add_job) -> None:
    ctx, events, controller = add_job
    ctx.request = BuildRequest("Add a tower", mode="add", parent_world_id="no-such-world")
    with pytest.raises(ValueError, match="unknown world 'no-such-world'"):
        export.run(ctx, controller=controller)
    assert controller.calls == []
    assert CHILD not in _ids(ctx.config.app.data_dir)


def test_change_of_an_added_build_is_added_into_its_original_parent(add_job) -> None:
    ctx, events, controller = add_job
    data_dir = ctx.config.app.data_dir
    (ctx.job_dir / paths.BUILD_SCRIPT).write_text("def build(c, brief):\n    pass\n")
    export.run(ctx, controller=controller)  # CHILD: added into PARENT
    changed = data_dir / "jobs" / "changed-build"
    shutil.copytree(ctx.job_dir, changed, ignore=shutil.ignore_patterns("export"))
    (changed / paths.BUILD_SCRIPT).write_text("def build(c, brief):\n    pass\n")
    request = BuildRequest("make it taller", mode="change", parent_world_id=CHILD)
    change_ctx = JobContext(changed, ctx.config, FakeProvider([]), None, request=request)
    job.run_job(change_ctx, "export", "export", controller=controller)
    assert _meta(data_dir, "changed-build").parent_world_id == PARENT
    assert controller.calls[-1] == paths.world_dir(data_dir, "changed-build")


@pytest.mark.parametrize("value", [False, True])
def test_add_inherits_legacy_build_toggle(add_job, value):
    ctx, _, controller = add_job
    library = WorldLibrary(ctx.config.app.data_dir)
    parent = library.world_path(PARENT)
    library.set_cheats(PARENT, value)
    Exporter(ctx.config.world.exporter).set_cheats(parent, value)
    export.run(ctx, controller=controller)
    child = paths.world_dir(ctx.config.app.data_dir, CHILD)
    assert library.metadata(CHILD).allow_cheats is value
    assert library.metadata(CHILD).settings is None  # no invented create-screen settings
    for key in ("commandsEnabled", "cheatsEnabled"):
        assert _nbt_value(child, key, 1, "<B") == int(value)


@pytest.mark.parametrize("added_source", [False, True])
def test_change_keeps_source_toggle_instead_of_resetting_to_parent_or_default(
    add_job, added_source
):
    from mayacraft.pipeline.context import JobContext
    from mayacraft.sdk.canvas import Canvas

    ctx, _, controller = add_job
    library = WorldLibrary(ctx.config.app.data_dir)
    source_id = PARENT
    if added_source:
        export.run(ctx, controller=controller)
        source_id = CHILD
        job = _job(
            ctx.config.app.data_dir, "redo", "Changed", Canvas.load(ctx.job_dir / paths.CANVAS)
        )
        ctx = JobContext(job, ctx.config, ctx.provider, None, request=BuildRequest("test"))
    source = library.metadata(source_id)
    (paths.job_dir(ctx.config.app.data_dir, source.job_id) / paths.BUILD_SCRIPT).write_text(
        "def build(c, brief): pass\n"
    )
    library.set_cheats(source_id, False)
    Exporter(ctx.config.world.exporter).set_cheats(library.world_path(source_id), False)
    ctx.request = BuildRequest("change this", mode="change", parent_world_id=source_id)
    pipeline_job.run_job(ctx, "export", "export", controller=controller)
    changed = library.metadata(ctx.job_dir.name)
    assert changed.allow_cheats is False
    world = library.world_path(ctx.job_dir.name)
    for key in ("commandsEnabled", "cheatsEnabled"):
        assert _nbt_value(world, key, 1, "<B") == 0


@pytest.mark.parametrize("source_value", [False, True])
def test_change_keeps_implicit_source_value_when_original_parent_changes(add_job, source_value):
    import json

    from mayacraft.models import WorldSettings
    from mayacraft.pipeline.context import JobContext
    from mayacraft.sdk.canvas import Canvas

    ctx, _, controller = add_job
    library = WorldLibrary(ctx.config.app.data_dir)
    export.run(ctx, controller=controller)
    source_dir = library.world_path(CHILD)
    metadata = library.metadata(CHILD)
    assert metadata.cheats is None
    if not source_value:
        metadata.settings = WorldSettings(cheats=False)
        (source_dir / paths.WORLD_META).write_text(json.dumps(metadata.to_dict()))
    Exporter(ctx.config.world.exporter).set_cheats(source_dir, source_value)
    library.set_cheats(PARENT, not source_value)
    Exporter(ctx.config.world.exporter).set_cheats(library.world_path(PARENT), not source_value)
    (paths.job_dir(ctx.config.app.data_dir, CHILD) / paths.BUILD_SCRIPT).write_text(
        "def build(c, brief): pass\n"
    )
    job = _job(ctx.config.app.data_dir, "redo", "Changed", Canvas.load(ctx.job_dir / paths.CANVAS))
    redo = JobContext(job, ctx.config, ctx.provider, None, request=BuildRequest("test"))
    redo.request = BuildRequest("change this", mode="change", parent_world_id=CHILD)
    pipeline_job.run_job(redo, "export", "export", controller=controller)
    assert library.metadata("redo").allow_cheats is source_value
    for key in ("commandsEnabled", "cheatsEnabled"):
        assert _nbt_value(library.world_path("redo"), key, 1, "<B") == int(source_value)
