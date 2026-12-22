"""App wiring: real API routers share state and take precedence over the static UI."""

import json
from pathlib import Path
from urllib.parse import urljoin

from starlette.routing import Mount

from mayacraft import paths
from mayacraft.api import builds, health, llm, server, worlds
from tests import asgi

STARTER = paths.STARTER_WORLD_ID


def _call(rig, method, path, *, payload=None):
    status, _, body = asgi.request(rig.app, method, path, json=payload)
    return status, json.loads(body)


def test_builds_and_health_still_respond_without_starting_the_queue(rig):
    assert _call(rig, "GET", "/api/builds") == (200, {"jobs": []})
    status, submitted = _call(rig, "POST", "/api/builds", payload={"text": "a castle"})
    assert status == 201
    assert submitted["position"] == 0
    record = rig.store.get_job(submitted["job_id"])
    assert (record.text, record.status) == ("a castle", "queued")
    assert rig.queue.position(record.id) == 1
    status, listed = _call(rig, "GET", "/api/builds")
    assert status == 200
    assert [(job["id"], job["position"]) for job in listed["jobs"]] == [(record.id, 1)]
    status, body = _call(rig, "GET", "/api/health")
    assert status == 200
    assert body["status"] == "ok"
    assert body["active_world"] == STARTER
    assert body["server"] == "running"
    assert isinstance(body["disk_free_bytes"], int) and body["disk_free_bytes"] > 0
    assert rig.controller.calls == ["status"]


def test_router_order_and_default_index_html(rig):
    routes = rig.app.routes
    mount_index = next(i for i, route in enumerate(routes) if isinstance(route, Mount))
    indices = []
    for module in (builds, health, worlds, server, llm):
        index = next(
            i
            for i, route in enumerate(routes)
            if getattr(route, "original_router", None) is module.router
        )
        assert routes[index].include_context.prefix == "/api"
        indices.append(index)
    assert indices[0] < indices[1] < indices[2] < indices[3] < mount_index
    assert indices[3] < indices[4] < mount_index
    status, headers, body = asgi.request(rig.app, "GET", "/")
    assert status == 200
    assert headers["content-type"].startswith("text/html")
    assert body == (Path(__file__).resolve().parents[2] / "web" / "index.html").read_bytes()


def test_admin_page_serves_identical_bytes_and_relative_assets(rig):
    web = Path(__file__).resolve().parents[2] / "web"
    status, headers, body = asgi.request(rig.app, "GET", "/admin.html")
    assert status == 200
    assert headers["content-type"].startswith("text/html")
    assert body == (web / "admin.html").read_bytes()
    for asset in ("style.css", "css/admin.css", "js/admin.js", "js/api.js"):
        url = urljoin("/admin.html", asset)
        assert asgi.request(rig.app, "GET", url)[::2] == (200, (web / asset).read_bytes())
    assert rig.controller.calls == []
