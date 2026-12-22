"""Serve: lifecycle cleanup and reconciliation of healthy, missing or broken worlds."""

import os
import sqlite3
from pathlib import Path
from unittest.mock import Mock

import pytest

from mayacraft import paths
from mayacraft.cli import serve
from mayacraft.cli.main import main
from mayacraft.config import AppConfig, Config, LlmConfig
from mayacraft.jobs import startup
from mayacraft.jobs.events import EventBus
from mayacraft.jobs.queue import BuildQueue
from mayacraft.jobs.store import Store
from mayacraft.models import BBox, WorldMeta
from mayacraft.server.welcome import Welcome
from mayacraft.world.library import WorldLibrary


class _Exporter:
    """Create only the starter files required by the real world library."""

    def __init__(self, binary):
        self.binary = binary

    def new_world(self, directory, **kwargs):
        directory.mkdir()
        (directory / paths.LEVEL_DAT).write_bytes(b"offline starter")
        (directory / paths.LEVEL_NAME).write_text("Starter world")


class _Controller:
    """Record startup readiness without a Docker process or server."""

    def __init__(self, config):
        self.config = config
        self.calls = []
        self.welcome = Welcome(self, config.app.data_dir)

    def status(self):
        return "stopped"

    def start(self):
        self.calls.append("start")

    def wait_ready(self, timeout_s):
        self.calls.append(("wait_ready", timeout_s))


def _world(library, world_id, created_at):
    library.create(
        world_id,
        WorldMeta(
            job_id=world_id,
            title=world_id,
            origin=(0, -40, 0),
            bbox=BBox((0, -40, 0), (1, -39, 1)),
            basemap="grass",
            created_at=created_at,
            spawn=(0, -40, -2),
            face=(0, -39, 0),
        ),
    )


@pytest.mark.parametrize(
    ("state", "expected"),
    [("missing", "castle"), ("broken", "castle"), ("fresh", "starter"), ("healthy", "older")],
)
def test_real_serve_reconciles_before_starting_worker(tmp_path, monkeypatch, state, expected):
    data = tmp_path / "data"
    config = Config(app=AppConfig(data_dir=data), llm=LlmConfig(provider="fake"))
    for name in os.environ:
        if name.startswith("MAYACRAFT_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("MAYACRAFT_APP__DATA_DIR", str(data))
    monkeypatch.setenv("MAYACRAFT_LLM__PROVIDER", "fake")
    monkeypatch.setattr(startup, "Exporter", _Exporter)
    monkeypatch.setattr(serve, "DockerController", _Controller)
    if state != "fresh":
        startup.init_data(config)
        library = WorldLibrary(data)
        _world(library, "older", "2026-10-03T00:00:00+00:00")
        _world(library, "castle", "2026-10-04T00:00:00+00:00")
        if state == "healthy":
            library.swap_active("older")
        else:
            paths.active_link(data).unlink()
            if state == "broken":
                paths.active_link(data).symlink_to(Path("library/deleted"))
    else:
        assert not data.exists()

    order, observed = [], {}
    real_reconcile, real_start = startup.reconcile, BuildQueue.start

    def reconcile(*args, **kwargs):
        order.append("reconcile")
        actions = real_reconcile(*args, **kwargs)
        observed["actions"] = actions
        order.append("reconciled")
        return actions

    def start(worker):
        assert order == ["reconcile", "reconciled"]
        assert paths.world_dir(data, paths.STARTER_WORLD_ID).is_dir()
        assert os.readlink(paths.active_link(data)) == str(paths.active_target(expected))
        order.append("start")
        real_start(worker)

    def run(application, **kwargs):
        assert order == ["reconcile", "reconciled", "start"]
        order.append("run")
        observed.update(active=os.readlink(paths.active_link(data)), state=application.state)

    monkeypatch.setattr(startup, "reconcile", reconcile)
    monkeypatch.setattr(BuildQueue, "start", start)
    monkeypatch.setattr(serve.uvicorn, "run", run)
    assert main(["serve"]) == 0
    assert order == ["reconcile", "reconciled", "start", "run"]
    assert observed["active"] == str(paths.active_target(expected))
    assert paths.world_dir(data, paths.STARTER_WORLD_ID).is_dir()
    app_state = observed["state"]
    assert app_state.config.app.data_dir == data
    assert isinstance(app_state.store, Store) and isinstance(app_state.bus, EventBus)
    assert isinstance(app_state.queue, BuildQueue)
    raw_controller = app_state.controller
    assert isinstance(raw_controller, _Controller)
    assert raw_controller.calls == [
        "start",
        ("wait_ready", app_state.config.limits.server_start_timeout_s),
    ]
    assert not raw_controller.welcome._thread.is_alive()
    assert app_state.queue.stop()
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        app_state.store.get_job("unused")
    repairs = [action for action in observed["actions"] if action.startswith("active world was")]
    assert len(repairs) == (0 if state == "healthy" else 1)


@pytest.mark.parametrize("port", [None, 9012])
@pytest.mark.parametrize("failure", [None, "run", "create_app", "start", "reconcile", "init"])
def test_serve_lifecycle(tmp_path, monkeypatch, port, failure):
    config = Config(app=AppConfig(data_dir=tmp_path, port=9123))
    monkeypatch.setattr("mayacraft.config.load_config", lambda path: config)
    order = []
    store = Mock()
    worker = Mock()
    controller, application = Mock(), object()
    error = RuntimeError("serve failed")
    wiring = {}

    def call(name):
        order.append(name)
        if failure == name:
            raise error

    def init_data(actual, *, exporter=None):
        assert actual is config
        call("init")

    def make_queue(actual_store, bus, *, config, controller, runner=None):
        assert actual_store is store and isinstance(bus, EventBus) and runner is None
        wiring.update(config=config, store=store, bus=bus, queue=worker, controller=controller)
        call("queue")
        return worker

    def reconcile(actual_config, actual_store, bus, *, controller=None):
        assert (actual_config, actual_store, bus, controller) == (
            config,
            store,
            wiring["bus"],
            wiring["controller"],
        )
        call("reconcile")
        return []

    def create_app(actual_config, **kwargs):
        assert {"config": actual_config, **kwargs} == wiring
        call("create_app")
        return application

    def run(actual_app, *, host, port):
        assert actual_app is application and host == "0.0.0.0"
        assert port == (9012 if args_port else 9123)
        call("run")

    args_port = port
    monkeypatch.setattr(serve.startup, "init_data", init_data)
    monkeypatch.setattr(serve, "Store", lambda db_path: store)
    monkeypatch.setattr(serve, "DockerController", lambda actual: controller)
    monkeypatch.setattr(serve.queue, "BuildQueue", make_queue)
    monkeypatch.setattr(serve.startup, "reconcile", reconcile)
    monkeypatch.setattr(serve.app, "create_app", create_app)
    monkeypatch.setattr(serve.uvicorn, "run", run)
    controller.welcome.watch.side_effect = lambda: call("watch")
    controller.welcome.close.side_effect = lambda: call("welcome_close")
    worker.start.side_effect = lambda: call("start")
    worker.stop.side_effect = lambda: call("stop")
    store.close.side_effect = lambda: call("close")
    argv = ["serve"] + (["--port", str(port)] if port else [])
    if failure:
        with pytest.raises(RuntimeError) as caught:
            main(argv)
        assert caught.value is error
    else:
        assert main(argv) == 0
    expected = ["queue", "reconcile", "init", "watch", "start", "create_app", "run"]
    if failure:
        expected = expected[: expected.index(failure) + 1]
    assert order == expected + ["stop", "welcome_close", "close"]
    worker.stop.assert_called_once_with()


def test_invalid_port_is_usage_error(monkeypatch):
    monkeypatch.setattr(serve.startup, "init_data", lambda config: pytest.fail("startup called"))
    assert main(["serve", "--port", "invalid"]) == 2
