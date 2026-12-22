"""Shared pipeline contexts, saved exports and terrain clocks."""

import json
from functools import partial
from pathlib import Path

import pytest

from mayacraft import paths
from mayacraft.config import AppConfig, Config, WorldConfig
from mayacraft.models import Brief, BuildRequest, Event, Footprint, Spawn
from mayacraft.pipeline import export
from mayacraft.pipeline.context import JobContext
from mayacraft.providers.fake import FakeProvider
from mayacraft.sdk.canvas import Canvas
from mayacraft.server.base import server_lock
from mayacraft.world.exporter import Exporter
from mayacraft.world.library import WorldLibrary
from tests.pipeline.export_fixtures import (
    CHILD,
    PARENT,
    PNG,
    FakeController,
    _job,
)


@pytest.fixture
def add_job(tmp_path: Path, exporter_bin: Path, monkeypatch):
    """A starter library, an active real parent world and an add-mode child job."""
    monkeypatch.setattr(export, "server_lock", partial(server_lock, path=tmp_path / "srv.lock"))
    data_dir = tmp_path / "data"
    config = Config(app=AppConfig(data_dir=data_dir), world=WorldConfig(exporter=str(exporter_bin)))
    WorldLibrary(data_dir).ensure_starter(exporter=Exporter(str(exporter_bin)))
    parent = Canvas(9, 4, 7)
    parent.box(0, 0, 0, 8, 0, 6, "oak_planks")
    parent.box(1, 1, 1, 7, 2, 5, "bricks")
    parent_dir = _job(data_dir, PARENT, "First house", parent)
    export.run(JobContext(parent_dir, config, FakeProvider([]), None, request=BuildRequest("test")))
    WorldLibrary(data_dir).swap_active(PARENT)
    child = Canvas(6, 5, 6)
    child.box(0, 0, 0, 5, 0, 4, "stone")
    child.box(2, 1, 2, 3, 3, 3, "cobblestone")
    child_dir = _job(data_dir, CHILD, "Tiny tower", child)
    events: list[Event] = []
    request = BuildRequest("Add a tower", basemap="snow", mode="add")
    ctx = JobContext(
        child_dir, config, FakeProvider([]), events.append, request=request, export_mode="add"
    )
    return ctx, events, FakeController(data_dir)


@pytest.fixture
def export_job(tmp_path: Path, exporter_bin: Path) -> tuple[JobContext, list[Event]]:
    """Create a small saved job and a real starter library using the Go exporter."""
    data_dir = tmp_path / "data"
    config = Config(app=AppConfig(data_dir=data_dir), world=WorldConfig(exporter=str(exporter_bin)))
    WorldLibrary(data_dir).ensure_starter(exporter=Exporter(str(exporter_bin)))
    job_dir = data_dir / "jobs" / "export-fixture"
    job_dir.mkdir(parents=True)
    brief = Brief(
        title="Tiny castle",
        summary="A stone tower on a platform",
        size_class="small",
        footprint=Footprint(6, 5, 6),
        basemap="grass",
        scale="tiny",
        orientation="front faces south",
        components=[],
        palette=["stone"],
        spawn=Spawn(1, 1, "north"),
        seed=7,
    )
    (job_dir / paths.BRIEF).write_text(json.dumps(brief.to_dict()), encoding="utf-8")
    canvas = Canvas(6, 5, 6)
    canvas.box(0, 0, 0, 5, 0, 4, "stone")
    canvas.box(2, 1, 2, 3, 3, 3, "stone")
    canvas.save(job_dir / paths.CANVAS)
    (job_dir / paths.PREVIEW).write_bytes(PNG)
    events: list[Event] = []
    return JobContext(
        job_dir, config, FakeProvider([]), events.append, request=BuildRequest("test")
    ), events


@pytest.fixture
def events():
    return []


@pytest.fixture
def ctx(tmp_path, events):
    return JobContext(
        tmp_path, Config(), FakeProvider([]), events.append, request=BuildRequest("test")
    )


@pytest.fixture
def no_generation_waits(monkeypatch):
    from mayacraft.pipeline import natural, world_preview
    from mayacraft.server.area import load_area
    from mayacraft.server.position import player_position

    def no_sleep(seconds):
        pass

    monkeypatch.setattr(natural, "player_position", partial(player_position, sleep=no_sleep))
    monkeypatch.setattr(natural, "load_area", partial(load_area, sleep=no_sleep))
    generate = partial(natural.generate_and_copy, sleep=no_sleep)
    monkeypatch.setattr(natural, "generate_and_copy", generate)
    monkeypatch.setattr(world_preview, "generate_and_copy", generate)
