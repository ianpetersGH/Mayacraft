"""Offline job integration: real exports, publication and active-world recovery."""

import json
import shutil
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from threading import Event as Signal
from time import monotonic, sleep
from types import SimpleNamespace

import pytest

from mayacraft import paths
from mayacraft.api.app import create_app
from mayacraft.config import AppConfig, Config, FakeConfig, LimitsConfig, LlmConfig, WorldConfig
from mayacraft.jobs.events import EventBus
from mayacraft.jobs.queue import BuildQueue
from mayacraft.jobs.startup import INTERRUPTED, reconcile
from mayacraft.jobs.store import Store
from mayacraft.models import BuildRequest, Event, JobRecord
from mayacraft.pipeline import job, publish
from mayacraft.pipeline.context import JobContext
from mayacraft.providers.fake import FakeProvider
from mayacraft.server.base import server_lock
from mayacraft.world.exporter import Exporter
from mayacraft.world.library import WorldLibrary
from tests import asgi

pytestmark = pytest.mark.exporter

FIXTURE = Path(__file__).parents[1] / "fixtures/jobs/snowman"
STARTER = paths.STARTER_WORLD_ID
JOB_ID = "snowman-e2e"
WORLD_FAILURE = "I built it, but couldn't open the world. A grown-up can check the server."


class _Server:
    """Track the loaded world separately from the link, as an idempotent server does."""

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.running = True
        self.loaded_world = self._link()
        self.calls: list[str] = []
        self.started_worlds: list[str] = []
        self.readiness_errors: list[Exception | None] = []

    def _link(self) -> str:
        return paths.active_link(self.data_dir).readlink().name

    def stop(self, timeout_s=60) -> None:
        """Stop before a link swap; e.g. ``server.stop(17)``."""
        self.calls.append("stop")
        self.running = False

    def start(self) -> None:
        """Load the link only on a real start; e.g. ``server.start()``."""
        self.calls.append("start")
        if not self.running:
            self.loaded_world = self._link()
            self.started_worlds.append(self.loaded_world)
            self.running = True

    def wait_ready(self, timeout_s=120) -> None:
        """Check readiness after starting; e.g. ``server.wait_ready(23)``."""
        self.calls.append("wait_ready")
        assert self.running
        error = self.readiness_errors.pop(0) if self.readiness_errors else None
        if error is not None:
            raise error


@dataclass
class _Rig:
    ctx: JobContext
    events: list[Event]
    library: WorldLibrary
    server: _Server


def _context(data_dir: Path, exporter_bin: Path, events: list[Event]) -> JobContext:
    raw = json.loads((FIXTURE / paths.BRIEF).read_text())
    job_dir = paths.job_dir(data_dir, JOB_ID)
    job_dir.mkdir(parents=True, exist_ok=True)
    config = Config(
        app=AppConfig(data_dir=data_dir, max_attempts=0, script_timeout_s=5),
        limits=LimitsConfig(preview_px=64),
        world=WorldConfig(exporter=str(exporter_bin)),
    )
    return JobContext(
        job_dir,
        config,
        FakeProvider(FIXTURE / "llm"),
        events.append,
        request=BuildRequest(raw["summary"], size_class=raw["size_class"], basemap=raw["basemap"]),
    )


def _new_rig(data_dir: Path, exporter_bin: Path) -> _Rig:
    library = WorldLibrary(data_dir)
    library.ensure_starter(exporter=Exporter(str(exporter_bin)))
    events: list[Event] = []
    return _Rig(
        _context(data_dir, exporter_bin, events),
        events,
        library,
        _Server(data_dir),
    )


@pytest.fixture(scope="module")
def _exported_data(tmp_path_factory, exporter_bin: Path) -> Path:
    """Build immutable real outputs once; e.g. ``run_job(context, stop='export')``."""
    data_dir = tmp_path_factory.mktemp("job-e2e-export") / "data"
    WorldLibrary(data_dir).ensure_starter(exporter=Exporter(str(exporter_bin)))
    job.run_job(_context(data_dir, exporter_bin, []), stop="export")
    return data_dir


@pytest.fixture
def _fresh(tmp_path: Path, exporter_bin: Path, monkeypatch):
    """Supply an unbuilt job; e.g. ``run_job(rig.ctx, controller=rig.server)``."""
    rig = _new_rig(tmp_path / "data", exporter_bin)
    monkeypatch.setattr(publish, "server_lock", partial(server_lock, path=tmp_path / "server.lock"))
    return rig


@pytest.fixture
def _rig(tmp_path: Path, _exported_data: Path, exporter_bin: Path, monkeypatch):
    """Copy real stage outputs into isolated state; e.g. ``run_job(rig.ctx, 'publish')``."""
    data_dir = tmp_path / "data"
    shutil.copytree(_exported_data, data_dir, symlinks=True)
    rig = _new_rig(data_dir, exporter_bin)
    monkeypatch.setattr(publish, "server_lock", partial(server_lock, path=tmp_path / "server.lock"))
    return rig


def _terminal(events: list[Event], status: str) -> Event:
    terminal = [
        event for event in events if event.stage == "job" and event.status in ("done", "failed")
    ]
    assert len(terminal) == 1
    assert terminal[0].status == status
    return terminal[0]


def _assert_failed(events: list[Event], error: Exception) -> None:
    terminal = _terminal(events, "failed")
    assert terminal.message == WORLD_FAILURE
    assert terminal.data == {"stage": "publish", "error": f"{type(error).__name__}: {error}"}


def _assert_restored(rig: _Rig) -> None:
    assert paths.active_link(rig.ctx.config.app.data_dir).readlink() == paths.active_target(STARTER)
    assert rig.server.loaded_world == STARTER
    assert rig.server.running
    assert rig.server.started_worlds == [JOB_ID, STARTER]
    assert rig.server.calls == ["stop", "start", "wait_ready", "stop", "start"]


def test_plan_through_publish_verifies_world_and_active_link(_fresh: _Rig) -> None:
    """Complete every real stage offline; e.g. ``pytest -k plan_through_publish``."""
    rig = _fresh

    job.run_job(rig.ctx, controller=rig.server)

    for name in (paths.BRIEF, paths.BUILD_SCRIPT, paths.CANVAS, paths.REPORT, paths.PREVIEW):
        assert (rig.ctx.job_dir / name).is_file()
    assert json.loads((rig.ctx.job_dir / paths.REPORT).read_text())["status"] == "pass"
    data_dir = rig.ctx.config.app.data_dir
    Exporter(rig.ctx.config.world.exporter).verify(
        paths.world_dir(data_dir, JOB_ID), paths.export_dir(rig.ctx.job_dir)
    )
    world = next(world for world in rig.library.list() if world.id == JOB_ID)
    assert world.is_active
    assert paths.active_link(data_dir).readlink() == paths.active_target(JOB_ID)
    assert rig.server.loaded_world == JOB_ID
    assert rig.server.running
    assert rig.server.started_worlds == [JOB_ID]
    assert rig.library.active().id == JOB_ID
    assert [world.id for world in rig.library.list() if world.is_active] == [JOB_ID]
    assert len(rig.ctx.provider.calls) == 2
    terminal = _terminal(rig.events, "done")
    publish_done = [
        event for event in rig.events if (event.stage, event.status) == ("publish", "done")
    ]
    assert len(publish_done) == 1
    assert rig.events.index(publish_done[0]) < rig.events.index(terminal)
    assert terminal.data == {"stages": list(job.STAGES)}


def test_wait_ready_failure_restores_starter_and_preserves_error(_rig: _Rig) -> None:
    """Restore a world already loaded by start; e.g. ``pytest -k wait_ready_failure``."""
    rig = _rig
    before_rows = rig.library.list()
    original = RuntimeError("new world readiness check failed")
    rig.server.readiness_errors = [original]

    with pytest.raises(RuntimeError) as caught:
        job.run_job(rig.ctx, start="publish", controller=rig.server)

    assert caught.value is original
    _assert_restored(rig)
    assert rig.library.active().id == STARTER
    assert rig.library.list() == before_rows
    _assert_failed(rig.events, original)


@pytest.fixture
def queued(_fresh):
    rig = _fresh
    config = replace(
        rig.ctx.config, llm=LlmConfig(provider="fake", fake=FakeConfig(str(FIXTURE / "llm")))
    )
    state = SimpleNamespace(config=config, server=rig.server, library=rig.library)

    def connect():
        state.store = Store(paths.db_path(config.app.data_dir))
        state.bus = EventBus(config.app.data_dir)
        state.queue = BuildQueue(state.store, state.bus, config=config, controller=rig.server)
        state.app = create_app(
            config, store=state.store, bus=state.bus, queue=state.queue, controller=rig.server
        )

    state.connect = connect
    connect()
    try:
        yield state
    finally:
        assert state.queue.stop(10)
        state.store.close()


def _submit(state, mode="new"):
    status, _, body = asgi.request(
        state.app,
        "POST",
        "/api/builds",
        json={
            "text": "a smiling snowman",
            "size_class": "small",
            "basemap": "snow",
            "mode": mode,
        },
    )
    assert status == 201
    return json.loads(body)


def _done(state, job_id, status="done"):
    chunks = asgi.stream(state.app, f"/api/builds/{job_id}/events", max_events=1000, timeout_s=10)
    events = [
        json.loads(line.removeprefix(b"data: "))
        for line in b"".join(chunks).splitlines()
        if line.startswith(b"data: ")
    ]
    assert events == [event.to_dict() for event in state.bus.history(job_id)]
    assert [(e["stage"], e["status"]) for e in events if e["stage"] == "job"] == [("job", status)]
    deadline = monotonic() + 5
    while state.queue.position(job_id) is not None and monotonic() < deadline:
        sleep(0.005)
    assert state.store.get_job(job_id).status == status
    return events


def test_back_to_back_add_builds_are_fifo_and_resolve_parent_at_export(queued, monkeypatch):
    state = queued
    state.queue.start()
    parent = _submit(state)["job_id"]
    _done(state, parent)
    copying, release = Signal(), Signal()
    copies = []

    def hot_copy(dest):
        source = paths.active_link(state.config.app.data_dir).resolve()
        assert source.name == state.server.loaded_world
        copies.append((source.name, dest.name))
        if len(copies) == 1:
            copying.set()
            assert release.wait(10)
        shutil.copytree(
            source, dest, ignore=shutil.ignore_patterns(paths.WORLD_META, paths.PREVIEW)
        )

    monkeypatch.setattr(state.server, "hot_copy", hot_copy, raising=False)
    first = _submit(state, "add")
    try:
        assert copying.wait(10)
        second = _submit(state, "add")
        assert (first["position"], second["position"]) == (0, 1)
        assert state.queue.position(first["job_id"]) == 0
        assert state.queue.position(second["job_id"]) == 1
        assert state.server.loaded_world == parent
        assert all(e.stage == "queue" for e in state.bus.history(second["job_id"]))
    finally:
        release.set()
    _done(state, first["job_id"])
    events = _done(state, second["job_id"])
    assert [e["data"]["position"] for e in events if e["stage"] == "queue"] == [1, 0]
    assert copies == [(parent, first["job_id"]), (first["job_id"], second["job_id"])]
    assert state.library.metadata(first["job_id"]).parent_world_id == parent
    assert state.library.metadata(second["job_id"]).parent_world_id == first["job_id"]
    assert state.server.loaded_world == state.library.active().id == second["job_id"]
    exporter = Exporter(state.config.world.exporter)
    for world_id, ancestors in [
        (parent, [parent]),
        (first["job_id"], [parent, first["job_id"]]),
        (second["job_id"], [parent, first["job_id"], second["job_id"]]),
    ]:
        for ancestor in ancestors:
            exporter.verify(
                paths.world_dir(state.config.app.data_dir, world_id),
                paths.export_dir(paths.job_dir(state.config.app.data_dir, ancestor)),
            )


def test_restart_reconciliation_fails_running_and_processes_queued_job(queued):
    state = queued
    interrupted = JobRecord(
        "interrupted", "2026-01-01T00:00:00Z", "snowman", "small", "snow", "new", "fake", "running"
    )
    state.store.add_job(interrupted)
    pending = _submit(state)["job_id"]
    assert state.queue.stop(5)
    state.store.close()
    state.connect()
    reconcile(state.config, state.store, state.bus, controller=state.server)
    assert state.store.get_job(interrupted.id).error == INTERRUPTED
    assert state.store.get_job(pending).status == "queued"
    _done(state, interrupted.id, "failed")
    state.queue.start()
    _done(state, pending)
    assert state.server.loaded_world == state.library.active().id == pending
    Exporter(state.config.world.exporter).verify(
        paths.world_dir(state.config.app.data_dir, pending),
        paths.export_dir(paths.job_dir(state.config.app.data_dir, pending)),
    )
