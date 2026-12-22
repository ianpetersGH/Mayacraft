"""Server router: status, log tail and restart against a stateful fake server."""

import fcntl
import json
from functools import partial

import pytest

from mayacraft import paths
from mayacraft.api import server
from mayacraft.config import Config, ServerConfig
from mayacraft.server.base import server_lock
from tests import asgi


def test_status_running_with_active_world_and_log(rig):
    status, body = call(rig.app, "GET", "/api/server")
    assert (status, body) == (
        200,
        {"status": "running", "active_world": "castle", "log": ["line 1", "line 2"]},
    )
    assert rig.controller.calls == ["status", "tail(50)"]


def test_status_error_when_controller_status_raises(rig):
    rig.controller.failures["status"] = [RuntimeError("docker gone")]
    status, body = call(rig.app, "GET", "/api/server")
    assert status == 200
    assert body == {"status": "error", "active_world": "castle", "log": ["line 1", "line 2"]}


def test_status_empty_log_when_tail_raises(rig):
    rig.controller.failures["tail(50)"] = [OSError("logs unavailable")]
    rig.controller.running = False
    status, body = call(rig.app, "GET", "/api/server")
    assert (status, body) == (200, {"status": "stopped", "active_world": "castle", "log": []})


def test_status_active_world_null_without_link(rig):
    paths.active_link(rig.data_dir).unlink()
    _, body = call(rig.app, "GET", "/api/server")
    assert body["active_world"] is None


def test_restart_success_order_and_link_unchanged(rig):
    status, body = call(rig.app, "POST", "/api/server/restart")
    assert (status, body) == (200, {"status": "running"})
    assert rig.controller.calls == ["stop", "start", "wait_ready"]
    assert rig.final() == (True, "castle", "castle", "castle")


def test_restart_resends_the_difficulty_of_a_world_made_from_settings(rig):
    meta_path = paths.world_dir(rig.data_dir, "castle") / paths.WORLD_META
    meta = json.loads(meta_path.read_text())
    meta["settings"] = {"seed": 3, "difficulty": "hard"}
    meta_path.write_text(json.dumps(meta))
    sent = []
    rig.controller.send_command = sent.append
    status, _ = call(rig.app, "POST", "/api/server/restart")
    assert (status, sent) == (200, ["difficulty hard"])


def test_restart_failure_is_500_and_link_unchanged(rig):
    rig.controller.failures["wait_ready"] = [TimeoutError("not ready")]
    status, body = call(rig.app, "POST", "/api/server/restart")
    assert (status, body) == (500, {"error": "TimeoutError: not ready"})
    assert rig.controller.calls == ["stop", "start", "wait_ready"]
    assert rig.final() == (True, "castle", "castle", "castle")


def test_restart_busy_lock_is_503(rig, monkeypatch):
    def busy(*args, **kwargs):
        raise TimeoutError("server lock busy: /tmp/x")

    monkeypatch.setattr(server, "server_lock", busy)
    status, body = call(rig.app, "POST", "/api/server/restart")
    assert (status, body) == (503, {"error": "TimeoutError: server lock busy: /tmp/x"})
    assert rig.controller.calls == []


def test_restart_contended_real_lock_is_503(rig, monkeypatch):
    monkeypatch.setattr(server, "server_lock", partial(server_lock, 0.05, rig.lock_path))
    with rig.lock_path.open("a") as holder:
        fcntl.flock(holder, fcntl.LOCK_EX)
        status, body = call(rig.app, "POST", "/api/server/restart")
    assert (status, body) == (503, {"error": f"TimeoutError: server lock busy: {rig.lock_path}"})
    assert rig.controller.calls == []
    assert rig.final() == (True, "castle", "castle", "castle")


def test_time_of_day_is_sent_to_the_console(rig):
    sent = []
    rig.controller.send_command = sent.append
    assert call(rig.app, "POST", "/api/server/time/night") == (200, {"time": "night"})
    assert call(rig.app, "POST", "/api/server/time/day") == (200, {"time": "day"})
    assert sent == ["time set night", "time set day"]
    assert call(rig.app, "POST", "/api/server/time/noon")[0] == 422

    def broken(command):
        raise RuntimeError("no bedrock server process")

    rig.controller.send_command = broken
    status, body = call(rig.app, "POST", "/api/server/time/day")
    assert (status, body) == (503, {"error": "RuntimeError: no bedrock server process"})


def test_join_redirects_to_minecraft_on_the_page_host_and_server_port(rig):
    status, headers, _ = asgi.request(rig.app, "GET", "/api/server/join")
    assert status == 302
    assert headers["location"] == "minecraft://connect/?serverUrl=testserver&serverPort=19132"
    rig.app.state.config = Config(server=ServerConfig(port=19133))
    _, headers, _ = asgi.request(rig.app, "GET", "/api/server/join")
    assert headers["location"] == "minecraft://connect/?serverUrl=testserver&serverPort=19133"


def call(app, method, path):
    status, _, body = asgi.request(app, method, path)
    return status, json.loads(body)


@pytest.fixture(autouse=True)
def playing_castle(rig):
    rig.library.swap_active("castle")
    rig.controller.loaded = "castle"
