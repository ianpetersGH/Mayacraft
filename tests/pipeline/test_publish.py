"""Publish: the forward steps, the best-effort restore  on real files."""

import json
from pathlib import Path

import pytest

from mayacraft import paths
from mayacraft.config import AppConfig, Config
from mayacraft.models import BBox, WorldMeta, WorldSettings
from mayacraft.pipeline import publish
from mayacraft.pipeline.context import JobContext
from mayacraft.world.basemaps import NATURAL
from mayacraft.world.library import WorldLibrary
from tests.fakes import FakeExporter

STARTER = paths.STARTER_WORLD_ID
ANIMALS = [["cat", 3, -40, 4, "Mittens"], ["cow", 5, -40, 4, ""]]


def link(ctx: JobContext) -> str:
    return paths.active_link(ctx.config.app.data_dir).readlink().name


def test_publish_switches_link_server(rig):
    ctx, events, server = rig.ctx, rig.events, rig.controller
    publish.run(ctx, controller=server)
    assert server.calls == ["stop", "start", "wait_ready"]
    assert (server.loaded, link(ctx), WorldLibrary(ctx.config.app.data_dir).active().id) == (
        "castle",
        "castle",
        "castle",
    )
    assert [(e.status, e.message, e.data) for e in events] == [
        ("started", "Opening your world", None),
        ("done", "Your world is ready on the server!", {"world_id": "castle"}),
    ]


def test_default_controller_is_built_from_config(rig, monkeypatch):
    ctx, server = rig.ctx, rig.controller
    configs = []
    _with_animals(ctx, server)
    monkeypatch.setattr(publish.animals, "summon", lambda send, read, wanted: len(wanted))
    monkeypatch.setattr(publish, "DockerController", lambda c: configs.append(c) or server)
    publish.run(ctx)
    assert configs == [ctx.config] and server.loaded == "castle"


def test_missing_world_touches_nothing(rig):
    ctx, events, server = rig.ctx, rig.events, rig.controller
    with pytest.raises(FileNotFoundError):
        publish.activate(ctx.config, "missing", controller=server, emit=ctx.emit)
    assert server.calls == [] and link(ctx) == STARTER
    assert [e.status for e in events] == ["started", "failed"]


@pytest.mark.parametrize("step", ["stop", "start", "wait_ready"])
def test_failure_restores_the_previous_world(rig, step):
    ctx, events, server = rig.ctx, rig.events, rig.controller
    error = RuntimeError(f"{step} failed")
    server.failures[step] = [error]
    with pytest.raises(RuntimeError) as caught:
        publish.run(ctx, controller=server)
    assert caught.value is error
    assert (server.running, server.loaded, link(ctx)) == (True, STARTER, STARTER)
    assert WorldLibrary(ctx.config.app.data_dir).active().id == STARTER
    assert events[-1].data == {"error": f"RuntimeError: {step} failed"}


def test_failed_restore_is_logged_and_the_original_raised(rig, monkeypatch, caplog):
    ctx, server = rig.ctx, rig.controller
    error = TimeoutError("not ready")
    server.failures["wait_ready"] = [error]

    def restore_active(self, previous):
        raise OSError("link stuck")

    monkeypatch.setattr(WorldLibrary, "restore_active", restore_active)
    with pytest.raises(TimeoutError) as caught:
        publish.run(ctx, controller=server)
    assert caught.value is error
    assert "publish recovery failed" in caplog.text
    assert server.calls == ["stop", "start", "wait_ready", "stop"]


def test_publish_never_imports_jobs():
    assert "mayacraft.jobs" not in Path(publish.__file__).read_text()


def _with_animals(ctx, server):
    meta_path = paths.world_dir(ctx.config.app.data_dir, "castle") / paths.WORLD_META
    meta = json.loads(meta_path.read_text())
    meta_path.write_text(json.dumps({**meta, "animals": ANIMALS}))
    server.send_command = lambda command: None
    server.logs_since = lambda since: []


def test_animals_are_summoned_once_after_the_world_opens(rig, monkeypatch):
    ctx, events, server = rig.ctx, rig.events, rig.controller
    _with_animals(ctx, server)
    seen = []

    def summon(send, read_since, animals):
        seen.append((animals, server.loaded))
        return 1

    monkeypatch.setattr(publish.animals, "summon", summon)
    publish.run(ctx, controller=server)
    assert seen == [(ANIMALS, "castle")]
    assert [(e.status, e.message) for e in events][-3:] == [
        ("done", "Your world is ready on the server!"),
        ("progress", "Bringing in the animals"),
        ("progress", "1 of 2 animals arrived"),
    ]


def test_a_summon_failure_is_reported_but_not_fatal(rig, monkeypatch):
    ctx, events, server = rig.ctx, rig.events, rig.controller
    _with_animals(ctx, server)

    def summon(send, read_since, animals):
        raise TimeoutError("the animals' chunks did not load")

    monkeypatch.setattr(publish.animals, "summon", summon)
    publish.run(ctx, controller=server)
    assert events[-1].message == "The animals could not come"
    assert events[-1].data == {"error": "TimeoutError: the animals' chunks did not load"}


@pytest.fixture
def library_dir(tmp_path, monkeypatch):
    (tmp_path / "worlds/library").mkdir(parents=True, exist_ok=True)
    drawn = []
    monkeypatch.setattr(publish.world_preview, "draw_map", lambda c, w, s: drawn.append(w))
    return drawn


class SettingsServer:
    """A server double recording console commands."""

    def __init__(self, fail_send=False, log=("[INFO] Version: 1.26.52.3",)):
        self.commands, self.fail_send, self.log = [], fail_send, list(log)

    def logs_since(self, since):
        return self.log

    def stop(self, timeout_s=60):
        pass

    def start(self):
        pass

    def wait_ready(self, timeout_s=120):
        pass

    def send_command(self, command):
        if self.fail_send:
            raise RuntimeError("console down")
        self.commands.append(command)


def activate(tmp_path, world_id, server):
    events = []
    publish.activate(
        Config(app=AppConfig(data_dir=tmp_path)),
        world_id,
        controller=server,
        emit=lambda *event: events.append(event[:3]),
    )
    return events


def test_world_from_settings_gets_its_difficulty(tmp_path, library_dir):
    settings = WorldSettings(seed=7, difficulty="hard")
    WorldLibrary(tmp_path).make_world("wild", "Wild", NATURAL, settings, exporter=FakeExporter())
    server = SettingsServer()
    events = activate(tmp_path, "wild", server)
    assert server.commands == [f"tickingarea remove mayacraft_area_{i}" for i in range(8)] + [
        "difficulty hard"
    ]
    assert events[-1] == ("publish", "done", "Your world is ready on the server!")


def test_build_world_keeps_the_server_difficulty(tmp_path, library_dir):
    FakeExporter().new_world(tmp_path / "worlds/library/castle", level_name="Castle")
    meta = WorldMeta(
        "castle", "Castle", (0, -40, 0), BBox((0, -40, 0), (1, -39, 1)), "grass",
        "2026-10-05T00:00:00+00:00", (0, -40, 0), (0, -40, 1),
    )  # fmt: skip
    WorldLibrary(tmp_path).create("castle", meta)
    server = SettingsServer()
    activate(tmp_path, "castle", server)
    assert server.commands == []


def test_difficulty_failure_is_progress_not_failure(tmp_path, library_dir):
    settings = WorldSettings(seed=7, difficulty="easy")
    WorldLibrary(tmp_path).make_world("wild", "Wild", NATURAL, settings, exporter=FakeExporter())
    events = activate(tmp_path, "wild", SettingsServer(fail_send=True))
    assert ("publish", "progress", "Could not set the difficulty") in events
    assert events[-1][1] == "done"


def test_first_load_records_the_bedrock_version_once(tmp_path, library_dir):
    library = WorldLibrary(tmp_path)
    library.make_world("wild", "Wild", NATURAL, WorldSettings(seed=7), exporter=FakeExporter())
    activate(tmp_path, "wild", SettingsServer(log=["SettingsServer started."]))
    assert library.metadata("wild").bedrock_version is None  # no version line: try next time
    activate(tmp_path, "wild", SettingsServer())
    assert library.metadata("wild").bedrock_version == "1.26.52.3"
    activate(tmp_path, "wild", SettingsServer(log=["[INFO] Version: 1.30.0.1"]))
    assert library.metadata("wild").bedrock_version == "1.26.52.3"


def test_a_world_made_from_settings_gets_its_map_drawn(tmp_path, library_dir, monkeypatch):
    library = WorldLibrary(tmp_path)
    library.make_world("wild", "Wild", NATURAL, WorldSettings(seed=7), exporter=FakeExporter())
    activate(tmp_path, "wild", SettingsServer())
    assert library_dir == ["wild"]

    def broken(config, world_id, server):
        raise RuntimeError("no map")

    monkeypatch.setattr(publish.world_preview, "draw_map", broken)
    events = activate(tmp_path, "wild", SettingsServer())
    assert ("publish", "progress", "Could not draw a map of your world") in events
    assert events[-1][1] == "done"
