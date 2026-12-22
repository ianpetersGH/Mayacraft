"""Health readiness reflects the disk library and injected server controller."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from mayacraft import paths
from mayacraft.api import health
from mayacraft.api.app import create_app
from mayacraft.config import AppConfig, Config
from mayacraft.jobs.events import EventBus
from mayacraft.jobs.store import Store
from mayacraft.models import BBox, WorldMeta
from mayacraft.world.library import WorldLibrary
from tests import asgi


class FakeController:
    def __init__(self, status):
        self.result = status
        self.calls = 0

    def status(self):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


@pytest.mark.parametrize("server", ["ok", "unknown", "error"])
def test_health_before_and_after_activation(tmp_path, monkeypatch, server):
    config = Config(app=AppConfig(data_dir=tmp_path))
    controller = (
        None
        if server == "unknown"
        else FakeController(
            RuntimeError("offline controller failure") if server == "error" else "ok"
        )
    )
    store = Store(paths.db_path(tmp_path))
    app = create_app(
        config,
        store=store,
        bus=EventBus(tmp_path),
        queue=SimpleNamespace(),
        controller=controller,
        web_dir=tmp_path / "absent",
    )
    disk_calls = []

    def disk_usage(directory):
        disk_calls.append(directory)
        return SimpleNamespace(free=123456)

    monkeypatch.setattr(health.shutil, "disk_usage", disk_usage)
    library = WorldLibrary(tmp_path)
    try:
        for active, expected_status in ((None, 503), ("castle", 200)):
            if active:
                library.create(
                    active,
                    WorldMeta(
                        job_id="castle-job",
                        title="Castle",
                        origin=(0, 0, 0),
                        bbox=BBox((0, 0, 0), (1, 1, 1)),
                        basemap="grass",
                        created_at="2026-10-05T00:00:00Z",
                        spawn=(0, 0, 0),
                        face=(0, 0, 1),
                    ),
                )
                # Library metadata alone cannot make this health check ready.
                status, _, _ = asgi.request(app, "GET", "/api/health")
                assert status == 503
                library.swap_active(active)
            status, headers, body = asgi.request(app, "GET", "/api/health")
            assert status == expected_status
            assert headers["content-type"] == "application/json"
            assert json.loads(body) == {
                "status": "ok" if active else "starting",
                "active_world": active,
                "server": server,
                "disk_free_bytes": 123456,
            }
        assert disk_calls == [tmp_path] * 3
        if controller:
            assert controller.calls == 3
        for target in (paths.active_target("missing"), tmp_path, Path("../outside"), None):
            paths.active_link(tmp_path).unlink()
            if target is None:
                paths.active_link(tmp_path).write_text("not a symlink")
            else:
                paths.active_link(tmp_path).symlink_to(target)
            status, _, body = asgi.request(app, "GET", "/api/health")
            assert (status, json.loads(body)) == (
                503,
                {
                    "status": "starting",
                    "active_world": None,
                    "server": server,
                    "disk_free_bytes": 123456,
                },
            )
    finally:
        store.close()
