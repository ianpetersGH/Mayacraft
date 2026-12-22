"""Worlds router: library listing and activation against a stateful fake server and real Store."""

import fcntl
import json
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI

from mayacraft import paths
from mayacraft.api import worlds
from mayacraft.api.app import create_app
from mayacraft.config import AppConfig, Config, LlmConfig
from mayacraft.jobs.events import EventBus
from mayacraft.jobs.store import Store
from mayacraft.pipeline import publish
from mayacraft.server.base import server_lock
from mayacraft.world.exporter import ExporterError
from mayacraft.world.library import WorldLibrary
from tests import asgi
from tests.api.test_builds import FakeQueue
from tests.pipeline.test_cheats import Server as CheatsServer
from tests.pipeline.test_cheats import flags

STARTER = paths.STARTER_WORLD_ID


def test_list_is_newest_first_with_record_fields(rig):
    status, body = call(rig.app, "GET", "/api/worlds")
    assert status == 200
    expected = [w.to_dict() for w in WorldLibrary(rig.data_dir).list()]
    assert body == {"worlds": json.loads(json.dumps(expected))}
    assert [w["id"] for w in body["worlds"]] == ["castle", "boat", STARTER]
    castle = body["worlds"][0]
    assert castle["path"] == "worlds/library/castle"
    assert castle["bbox"] == {"min": [0, -40, 0], "max": [1, -39, 1]}
    assert [w["id"] for w in body["worlds"] if w["is_active"]] == [STARTER]


def test_activate_success_moves_link_server_and_index(rig):
    status, body = call(rig.app, "POST", "/api/worlds/castle/activate")
    assert (status, body) == (200, {"active_world": "castle"})
    assert rig.controller.calls == ["stop", "start", "wait_ready"]
    assert rig.final() == (True, "castle", "castle", "castle")
    _, listing = call(rig.app, "GET", "/api/worlds")
    assert [w["id"] for w in listing["worlds"] if w["is_active"]] == ["castle"]


@pytest.mark.parametrize("world_id", ["nowhere", "bad id!", ".hidden"])
def test_unknown_or_invalid_world_is_404_with_no_calls(rig, world_id):
    before = WorldLibrary(rig.data_dir).list()
    status, body = call(rig.app, "POST", f"/api/worlds/{world_id}/activate")
    assert status == 404
    assert body == {"error": "World not found"}
    assert rig.controller.calls == []
    assert rig.final() == (True, STARTER, STARTER, STARTER)
    assert WorldLibrary(rig.data_dir).list() == before


def test_ready_failure_is_500_and_restores_the_previous_world(rig):
    rig.controller.failures["wait_ready"] = [TimeoutError("not ready")]
    status, body = call(rig.app, "POST", "/api/worlds/castle/activate")
    assert status == 500
    assert body == {"error": "TimeoutError: not ready"}
    assert rig.controller.calls == ["stop", "start", "wait_ready", "stop", "start"]
    assert rig.final() == (True, STARTER, STARTER, STARTER)


def test_busy_lock_is_503_and_touches_nothing(rig, monkeypatch):
    def busy(*args, **kwargs):
        raise TimeoutError("server lock busy: /tmp/x")

    monkeypatch.setattr(worlds, "server_lock", busy)
    status, body = call(rig.app, "POST", "/api/worlds/castle/activate")
    assert (status, body) == (503, {"error": "TimeoutError: server lock busy: /tmp/x"})
    assert rig.controller.calls == []
    assert rig.final() == (True, STARTER, STARTER, STARTER)


def test_contended_real_lock_is_503(rig, monkeypatch):
    monkeypatch.setattr(worlds, "server_lock", partial(server_lock, 0.05, rig.lock_path))
    with rig.lock_path.open("a") as holder:
        fcntl.flock(holder, fcntl.LOCK_EX)
        status, body = call(rig.app, "POST", "/api/worlds/castle/activate")
    assert (status, body) == (503, {"error": f"TimeoutError: server lock busy: {rig.lock_path}"})
    assert rig.controller.calls == []
    assert rig.final() == (True, STARTER, STARTER, STARTER)


def test_default_controller_is_built_from_config(rig, monkeypatch):
    built = []
    monkeypatch.setattr(
        publish, "DockerController", lambda config: built.append(config) or rig.controller
    )
    rig.app.state.controller = None
    status, _ = call(rig.app, "POST", "/api/worlds/castle/activate")
    assert status == 200
    assert built == [rig.app.state.config]
    assert rig.final() == (True, "castle", "castle", "castle")


def call(app, method, path):
    status, _, body = asgi.request(app, method, path)
    return status, json.loads(body)


class NewWorldExporter:
    """Records new_world calls and writes the two files the real exporter writes."""

    calls: list[dict] = []
    failure: ExporterError | None = None

    def __init__(self, binary):
        assert binary == "mayacraft-export"

    def new_world(self, directory: Path, **options) -> Path:
        if NewWorldExporter.failure is not None:
            raise NewWorldExporter.failure
        NewWorldExporter.calls.append(options)
        directory.mkdir(parents=True)
        (directory / paths.LEVEL_DAT).write_bytes(b"level")
        (directory / paths.LEVEL_NAME).write_text(options["level_name"])
        return directory


@pytest.fixture
def new_world_api(tmp_path, monkeypatch):
    monkeypatch.setattr(worlds, "Exporter", NewWorldExporter)
    NewWorldExporter.calls, NewWorldExporter.failure = [], None
    config = Config(app=AppConfig(data_dir=tmp_path), llm=LlmConfig(provider="fake"))
    store, bus, queue = Store(paths.db_path(tmp_path)), EventBus(tmp_path), FakeQueue()
    app = create_app(config, store=store, bus=bus, queue=queue, web_dir=tmp_path / "absent")
    yield SimpleNamespace(app=app, queue=queue, data=tmp_path)
    store.close()


def post(new_world_api, path, payload):
    status, _, body = asgi.request(new_world_api.app, "POST", path, json=payload)
    return status, json.loads(body)


def test_natural_world_gets_a_random_seed_and_is_saved_not_played(new_world_api):
    status, body = post(new_world_api, "/api/worlds", {"title": "  Wild  ", "difficulty": "easy"})
    assert status == 201
    world = body["world"]
    assert (world["title"], world["basemap"], world["job_id"]) == ("Wild", "natural", None)
    assert world["is_active"] is False and world["bbox"] is None
    seed = int(world["settings"]["seed"])
    assert 0 <= seed < 2**31
    assert world["settings"] == {
        "seed": str(seed),
        "game_mode": "creative",
        "difficulty": "easy",
        "cheats": True,
        "bonus_chest": False,
        "starting_map": False,
        "game_rules": {"dofiretick": False, "spawnradius": 0},
    }
    [call] = NewWorldExporter.calls
    assert (call["basemap"], call["level_name"], call["settings"].seed) == ("natural", "Wild", seed)
    meta = json.loads(
        (paths.world_dir(new_world_api.data, world["id"]) / paths.WORLD_META).read_text()
    )
    assert meta["settings"]["seed"] == seed and meta["spawn"] is None
    status, _, listed = asgi.request(new_world_api.app, "GET", "/api/worlds")
    assert [w["basemap"] for w in json.loads(listed)["worlds"]] == ["natural"]


def test_explicit_seed_rules_and_flat_worlds(new_world_api):
    rules = {"keepinventory": True, "randomtickspeed": 3}
    payload = {"title": "Mine", "seed": str(-(2**63)), "game_mode": "survival", "game_rules": rules}
    status, body = post(new_world_api, "/api/worlds", payload)
    assert status == 201
    settings = body["world"]["settings"]
    assert (settings["seed"], settings["game_mode"], settings["game_rules"]) == (
        str(-(2**63)),
        "survival",
        rules,
    )
    status, body = post(new_world_api, "/api/worlds", {"seed": 2**62})
    assert body["world"]["settings"]["seed"] == str(2**62)
    status, body = post(new_world_api, "/api/worlds", {"terrain": "sand", "seed": 5})
    assert status == 201
    assert (body["world"]["basemap"], body["world"]["settings"]["seed"]) == ("sand", None)


@pytest.mark.parametrize(
    "payload",
    [
        {"title": "   "},
        {"title": "x" * 61},
        {"terrain": "lava"},
        {"seed": 2**63},
        {"seed": "12a"},
        {"seed": 1.5},
        {"difficulty": "extreme"},
        {"game_mode": "spectator"},
        {"cheats": "yes"},
        {"game_rules": {"pvp": "yes"}},
    ],
)
def test_invalid_settings_are_422_without_a_world(new_world_api, payload):
    status, _ = post(new_world_api, "/api/worlds", payload)
    assert status == 422
    assert not NewWorldExporter.calls


def test_exporter_rejection_is_422(new_world_api):
    NewWorldExporter.failure = ExporterError(3, 'mayacraft-export: unknown game rule "cows"\n')
    status, body = post(new_world_api, "/api/worlds", {"game_rules": {"cows": True}})
    assert (status, body["detail"]) == (422, 'mayacraft-export: unknown game rule "cows"')


def test_builds_go_into_natural_and_flat_worlds_made_from_settings(new_world_api):
    status, body = post(new_world_api, "/api/worlds", {"title": "Wild"})
    wild = body["world"]["id"]
    payload = {"text": "a tower", "mode": "add", "parent_world_id": wild}
    assert post(new_world_api, "/api/builds", payload)[0] == 201
    status, body = post(new_world_api, "/api/worlds", {"terrain": "grass"})
    flat = body["world"]["id"]
    assert post(new_world_api, "/api/builds", {**payload, "parent_world_id": flat})[0] == 201
    assert [request.parent_world_id for request, _ in new_world_api.queue.submitted] == [wild, flat]


def test_world_preview_is_served_when_present(new_world_api):
    status, body = post(new_world_api, "/api/worlds", {"title": "Wild"})
    world_id = body["world"]["id"]
    url = f"/api/worlds/{world_id}/preview.png"
    assert asgi.request(new_world_api.app, "GET", url)[0] == 404
    (paths.world_dir(new_world_api.data, world_id) / paths.PREVIEW).write_bytes(b"\x89PNG map")
    status, headers, image = asgi.request(new_world_api.app, "GET", url)
    assert (status, headers["content-type"], image) == (200, "image/png", b"\x89PNG map")
    status, _, listed = asgi.request(new_world_api.app, "GET", "/api/worlds")
    assert json.loads(listed)["worlds"][0]["preview"] is True
    assert asgi.request(new_world_api.app, "GET", "/api/worlds/..%2Fx/preview.png")[0] == 404
    assert asgi.request(new_world_api.app, "GET", "/api/worlds/nowhere/preview.png")[0] == 404


@pytest.fixture
def cheats_api(cheats_world, monkeypatch):
    app = FastAPI()
    app.state.config = cheats_world.config
    app.state.controller = CheatsServer(cheats_world)
    app.include_router(worlds.router, prefix="/api")
    monkeypatch.setattr(worlds, "server_lock", partial(server_lock, path=cheats_world.lock))
    return app


def toggle(cheats_api, payload, world="w"):
    status, _, body = asgi.request(cheats_api, "PATCH", f"/api/worlds/{world}/cheats", json=payload)
    return status, json.loads(body)


@pytest.mark.exporter
def test_both_values_are_visible_in_listing_and_metadata(cheats_api, cheats_world):
    for value in (False, True):
        status, body = toggle(cheats_api, {"cheats": value})
        assert status == 200 and body["world"]["cheats"] is value
        assert flags(cheats_world.world) == (int(value), int(value))
        status, _, raw = asgi.request(cheats_api, "GET", "/api/worlds")
        assert status == 200 and json.loads(raw)["worlds"][0]["cheats"] is value


@pytest.mark.parametrize("payload", [{}, {"cheats": "false"}, {"cheats": 0}, {"cheats": None}])
@pytest.mark.exporter
def test_strict_payload_is_422_without_touching_server(cheats_api, payload):
    assert toggle(cheats_api, payload)[0] == 422
    assert cheats_api.state.controller.calls == []


@pytest.mark.exporter
def test_unknown_is_404(cheats_api):
    assert toggle(cheats_api, {"cheats": False}, "missing")[0] == 404
    assert cheats_api.state.controller.calls == []


@pytest.mark.exporter
def test_busy_is_503(cheats_api, monkeypatch):
    def busy():
        raise TimeoutError("server lock busy: test")

    monkeypatch.setattr(worlds, "server_lock", busy)
    assert toggle(cheats_api, {"cheats": False})[0] == 503
    assert cheats_api.state.controller.calls == []


@pytest.mark.exporter
def test_lifecycle_timeout_is_500_not_lock_busy(cheats_api, cheats_world):
    cheats_api.state.controller.failures["ready"] = [TimeoutError("not ready")]
    status, body = toggle(cheats_api, {"cheats": False})
    assert status == 500 and body["error"] == "TimeoutError: not ready"
    assert cheats_world.library.metadata("w").allow_cheats is True
