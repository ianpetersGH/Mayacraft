"""Startup tests: data init, active-link repair, job recovery and server start."""

import os
from pathlib import Path

import pytest

from mayacraft import paths
from mayacraft.config import AppConfig, Config, LimitsConfig, WorldConfig
from mayacraft.jobs import startup
from mayacraft.jobs.events import EventBus, is_terminal
from mayacraft.jobs.startup import init_data, reconcile
from mayacraft.jobs.store import Store
from mayacraft.models import BBox, JobRecord, WorldMeta
from mayacraft.world.library import WorldLibrary

INTERRUPTED = "interrupted: the app restarted"


class FakeExporter:
    calls = []

    def __init__(self, binary="mayacraft-export"):
        self.binary = binary

    def new_world(self, directory, *, basemap="grass", level_name="Mayacraft", spawn=None):
        FakeExporter.calls.append((self.binary, Path(directory), basemap))
        directory.mkdir()
        (directory / paths.LEVEL_DAT).write_bytes(b"fake level")
        (directory / paths.LEVEL_NAME).write_text(level_name)
        return directory


class FakeController:
    def __init__(self, status="stopped", fail=None):
        self.state = status
        self.fail = fail or {}
        self.calls = []

    def status(self):
        self.calls.append(("status",))
        if "status" in self.fail:
            raise self.fail["status"]
        return self.state

    def start(self):
        self.calls.append(("start",))
        if "start" in self.fail:
            raise self.fail["start"]
        self.state = "starting"

    def wait_ready(self, timeout_s=120):
        self.calls.append(("wait_ready", timeout_s))
        if "wait_ready" in self.fail:
            raise self.fail["wait_ready"]
        self.state = "running"


@pytest.fixture(autouse=True)
def fake_exporter(monkeypatch):
    FakeExporter.calls = []
    monkeypatch.setattr(startup, "Exporter", FakeExporter)


@pytest.fixture
def config(tmp_path):
    return Config(
        app=AppConfig(data_dir=tmp_path / "data"),
        world=WorldConfig(exporter="/opt/fake-export"),
        limits=LimitsConfig(server_start_timeout_s=7),
    )


@pytest.fixture
def store(tmp_path):
    index = Store(tmp_path / "index.db")
    yield index
    index.close()


@pytest.fixture
def bus(config):
    return EventBus(config.app.data_dir)


def add_world(data_dir, world_id, created_at):
    meta = WorldMeta(
        job_id=world_id,
        title=f"World {world_id}",
        origin=(0, -40, 0),
        bbox=BBox((0, -40, 0), (1, -39, 1)),
        basemap="grass",
        created_at=created_at,
        spawn=(0, -40, -2),
        face=(0, -39, 0),
    )
    world = paths.world_dir(data_dir, world_id)
    world.mkdir(parents=True)
    (world / paths.LEVEL_DAT).write_bytes(b"level")
    (world / paths.LEVEL_NAME).write_text(meta.title)
    WorldLibrary(data_dir).create(world_id, meta)


@pytest.fixture
def library(config):
    data_dir = config.app.data_dir
    add_world(data_dir, paths.STARTER_WORLD_ID, "2026-10-01T00:00:00+00:00")
    add_world(data_dir, "castle", "2026-10-04T00:00:00+00:00")
    add_world(data_dir, "boat", "2026-10-03T00:00:00+00:00")
    return data_dir


def active_target(data_dir):
    return os.readlink(paths.active_link(data_dir))


def job(job_id, status, created_at="2026-10-05T00:00:00+00:00"):
    return JobRecord(job_id, created_at, "a castle", "medium", "grass", "new", "fake", status)


def test_init_data_creates_dirs_and_starter_once(config):
    record = init_data(config)
    data_dir = config.app.data_dir
    assert paths.jobs_dir(data_dir).is_dir()
    assert (record.id, record.is_active) == (paths.STARTER_WORLD_ID, True)
    assert FakeExporter.calls == [
        ("/opt/fake-export", paths.world_dir(data_dir.resolve(), "starter"), "grass")
    ]
    assert active_target(data_dir) == "library/starter"
    explicit = FakeExporter("explicit")
    assert init_data(config, exporter=explicit).id == paths.STARTER_WORLD_ID
    assert len(FakeExporter.calls) == 1


def test_missing_active_points_at_newest_world(config, store, bus, library):
    actions = reconcile(config, store, bus)
    assert active_target(library) == "library/castle"
    assert actions == [
        "active world was missing: activated castle",
    ]
    assert FakeExporter.calls == []
    assert WorldLibrary(config.app.data_dir).active().id == "castle"
    assert [world.id for world in WorldLibrary(library).list()] == ["castle", "boat", "starter"]


def test_missing_active_and_empty_library_creates_starter(config, store, bus):
    actions = reconcile(config, store, bus)
    assert active_target(config.app.data_dir) == "library/starter"
    assert len(FakeExporter.calls) == 1
    assert actions == [
        "active world was missing: activated starter",
    ]
    assert WorldLibrary(config.app.data_dir).active().id == "starter"


def test_broken_active_is_replaced(config, store, bus, library):
    link = paths.active_link(library)
    link.symlink_to(Path("library/deleted"), target_is_directory=True)
    actions = reconcile(config, store, bus)
    assert active_target(library) == "library/castle"
    assert actions[0] == "active world was broken: activated castle"


@pytest.mark.parametrize("state", ["missing", "broken"])
def test_new_starter_does_not_outrank_existing_worlds(config, store, bus, state):
    data_dir = config.app.data_dir
    add_world(data_dir, "old", "2026-10-03T10:00:00+00:00")
    add_world(data_dir, "newest", "2026-10-04T10:00:00+00:00")
    if state == "broken":
        paths.active_link(data_dir).symlink_to(Path("library/gone"), target_is_directory=True)
    actions = reconcile(config, store, bus)
    assert len(FakeExporter.calls) == 1
    assert active_target(data_dir) == "library/newest"
    assert WorldLibrary(config.app.data_dir).active().id == "newest"
    assert actions[0] == f"active world was {state}: activated newest"


def test_active_outside_library_is_broken(config, store, bus, library):
    world = paths.world_dir(library, "boat").resolve()
    paths.active_link(library).symlink_to(world, target_is_directory=True)
    actions = reconcile(config, store, bus)
    assert active_target(library) == "library/castle"
    assert actions[0] == "active world was broken: activated castle"


def test_valid_active_is_kept(config, store, bus, library):
    WorldLibrary(library).swap_active("boat")
    actions = reconcile(config, store, bus)
    assert active_target(library) == "library/boat"
    assert actions == []
    assert WorldLibrary(config.app.data_dir).active().id == "boat"


def test_running_jobs_fail_and_queued_jobs_stay(config, store, bus, library):
    WorldLibrary(library).swap_active("castle")
    jobs = [job("run-1", "running"), job("run-2", "running"), job("wait-1", "queued")]
    jobs += [job("done-1", "done"), job("wait-2", "queued", "2026-10-05T00:00:01+00:00")]
    for record in jobs:
        store.add_job(record)
    actions = reconcile(config, store, bus)
    assert actions == [
        "marked interrupted jobs failed: run-1, run-2",
        "kept 2 queued jobs for the queue",
    ]
    for job_id in ("run-1", "run-2"):
        record = store.get_job(job_id)
        assert (record.status, record.error) == ("failed", INTERRUPTED)
        [event] = bus.history(job_id)
        assert is_terminal(event)
        assert (event.status, event.data) == ("failed", {"error": INTERRUPTED})
        assert event.message == "Something went wrong. A grown-up can look at the details."
    assert [record.id for record in store.queued()] == ["wait-1", "wait-2"]
    assert store.get_job("done-1").status == "done"
    assert bus.history("wait-1") == [] and bus.history("done-1") == []


def test_stopped_server_is_started_and_awaited(config, store, bus, library):
    WorldLibrary(library).swap_active("castle")
    controller = FakeController("stopped")
    actions = reconcile(config, store, bus, controller=controller)
    assert controller.calls == [("status",), ("start",), ("wait_ready", 7)]
    assert actions[-1] == "started the Minecraft server"


def test_running_server_is_left_alone(config, store, bus, library):
    WorldLibrary(library).swap_active("castle")
    controller = FakeController("running")
    actions = reconcile(config, store, bus, controller=controller)
    assert controller.calls == [("status",)]
    assert actions == []


@pytest.mark.parametrize("step", ["status", "start", "wait_ready"])
def test_server_failure_is_recorded_not_raised(config, store, bus, library, step):
    WorldLibrary(library).swap_active("castle")
    controller = FakeController("stopped", fail={step: RuntimeError("docker is down")})
    actions = reconcile(config, store, bus, controller=controller)
    assert actions[-1] == "server start failed: RuntimeError: docker is down"
    assert controller.calls[-1][0] == step


def test_full_action_list_in_order(config, store, bus, library):
    store.add_job(job("run-1", "running"))
    store.add_job(job("wait-1", "queued"))
    controller = FakeController("stopped")
    assert reconcile(config, store, bus, controller=controller) == [
        "active world was missing: activated castle",
        "marked interrupted jobs failed: run-1",
        "kept 1 queued jobs for the queue",
        "started the Minecraft server",
    ]
