"""Shared pytest fixtures: the Go exporter binary, built once per session."""

import shutil
import subprocess
from pathlib import Path

import pytest

EXPORTER_DIR = Path(__file__).resolve().parent.parent / "exporter"


@pytest.fixture(scope="session")
def exporter_bin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Reuse the local exporter or build once into a session temporary directory."""
    installed = EXPORTER_DIR.parent / ".venv/bin/mayacraft-export"
    if installed.is_file():
        return installed
    go = shutil.which("go")
    if go is None:
        pytest.skip("go is not on PATH: cannot build the mayacraft-export binary")
    binary = tmp_path_factory.mktemp("exporter") / "mayacraft-export"
    result = subprocess.run(
        [go, "build", "-o", str(binary), "."],
        cwd=EXPORTER_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"go build failed:\n{result.stderr}"
    return binary


@pytest.fixture
def rig(tmp_path, monkeypatch):
    """A starter/castle/boat library, real app/store/queue and a locked fake server."""
    from functools import partial
    from types import SimpleNamespace

    from mayacraft import paths
    from mayacraft.api import server, worlds
    from mayacraft.api.app import create_app
    from mayacraft.config import AppConfig, Config, LimitsConfig
    from mayacraft.jobs.events import EventBus
    from mayacraft.jobs.queue import BuildQueue
    from mayacraft.jobs.store import Store
    from mayacraft.models import BuildRequest
    from mayacraft.pipeline import publish
    from mayacraft.pipeline.context import JobContext
    from mayacraft.providers.fake import FakeProvider
    from mayacraft.server.base import server_lock
    from mayacraft.world.library import WorldLibrary
    from tests.fakes import FakeExporter, Server, add_world

    config = Config(
        app=AppConfig(data_dir=tmp_path),
        limits=LimitsConfig(server_stop_timeout_s=17, server_start_timeout_s=23),
    )
    library = WorldLibrary(tmp_path)
    library.ensure_starter(exporter=FakeExporter())
    add_world(tmp_path, "castle", "2099-01-02T00:00:00+00:00")
    add_world(tmp_path, "boat", "2099-01-01T00:00:00+00:00")
    lock_path = tmp_path / "server.lock"
    locked = partial(server_lock, path=lock_path)
    for module in (publish, worlds, server):
        monkeypatch.setattr(module, "server_lock", locked)
    controller = Server(config, lock_path)
    store, bus = Store(paths.db_path(tmp_path)), EventBus(tmp_path)
    queue = BuildQueue(store, bus, config=config, controller=controller)
    app = create_app(config, store=store, bus=bus, queue=queue, controller=controller)
    events = []
    ctx = JobContext(
        tmp_path / "jobs/castle",
        config,
        FakeProvider([]),
        events.append,
        request=BuildRequest("test"),
    )

    def link():
        return paths.active_link(tmp_path).readlink().name

    state = SimpleNamespace(
        config=config,
        data_dir=tmp_path,
        data=tmp_path,
        library=library,
        lock_path=lock_path,
        controller=controller,
        store=store,
        bus=bus,
        queue=queue,
        app=app,
        ctx=ctx,
        events=events,
        link=link,
        final=lambda: (controller.running, controller.loaded, link(), library.active().id),
    )
    try:
        yield state
    finally:
        assert queue.stop(10)
        store.close()


@pytest.fixture
def cheats_world(tmp_path, monkeypatch, exporter_bin):
    from functools import partial
    from types import SimpleNamespace

    from mayacraft import paths
    from mayacraft.config import AppConfig, Config, WorldConfig
    from mayacraft.models import WorldMeta
    from mayacraft.pipeline import cheats
    from mayacraft.server.base import server_lock
    from mayacraft.world.exporter import Exporter
    from mayacraft.world.library import WorldLibrary

    config = Config(app=AppConfig(data_dir=tmp_path), world=WorldConfig(exporter=str(exporter_bin)))
    result = SimpleNamespace(config=config, library=WorldLibrary(tmp_path), lock=tmp_path / "lock")
    result.world = paths.world_dir(tmp_path, "w")
    Exporter(exporter_bin).new_world(result.world)
    result.library.create(
        "w", WorldMeta(None, "World", None, None, "grass", "2026-11-01T00:00:00Z", None, None)
    )
    result.library.swap_active("w")
    monkeypatch.setattr(cheats, "server_lock", partial(server_lock, path=result.lock))
    return result
