"""Request guard: home addresses pass; other websites and public host names get 403."""

import json

import pytest

from mayacraft.api.app import create_app
from mayacraft.config import AppConfig, Config
from tests import asgi

NIGHT = "/api/server/time/night"
HOME = "192.0.2.10:8787"


def _status(app, method="POST", path=NIGHT, **headers):
    return asgi.request(app, method, path, headers=headers)[0]


@pytest.mark.parametrize(
    "host",
    [HOME, "192.0.2.10", "[2001:db8::1]:8787", "localhost:8787", "mayabox:8787", "MayaBox.local"],
)
def test_the_apps_own_page_can_make_changes(rig, host):
    assert _status(rig.app, host=host, origin=f"http://{host}") == 200


def test_requests_without_an_origin_still_work(rig):
    assert _status(rig.app, host="127.0.0.1:8787") == 200


@pytest.mark.parametrize(
    "origin",
    ["https://evil.example", "null", "", "http://192.0.2.10", "http://192.0.2.10:9999", "http://["],
)
def test_changes_from_another_site_are_refused(rig, origin):
    status, _, body = asgi.request(rig.app, "POST", NIGHT, headers={"host": HOME, "origin": origin})
    assert status == 403
    assert json.loads(body) == {"error": "This request came from another website."}
    assert rig.controller.calls == []


def test_a_build_from_another_site_is_not_queued(rig):
    status, _, _ = asgi.request(
        rig.app,
        "POST",
        "/api/builds",
        json={"text": "a castle"},
        headers={"host": HOME, "origin": "https://evil.example"},
    )
    assert status == 403
    assert rig.store.list_jobs() == []


@pytest.mark.parametrize(
    "host", ["evil.example", "evil.example:8787", "192.0.2.10.evil.example", "", "["]
)
@pytest.mark.parametrize(
    ("method", "path"), [("GET", "/"), ("GET", "/api/builds"), ("POST", NIGHT)]
)
def test_public_host_names_are_refused_even_from_the_same_origin(rig, host, method, path):
    assert _status(rig.app, method, path, host=host, origin=f"http://{host}") == 403
    assert rig.controller.calls == []


def test_reads_with_a_foreign_origin_pass(rig):
    assert _status(rig.app, "GET", "/api/builds", host=HOME, origin="https://evil.example") == 200


def test_allowed_hosts_adds_names(rig, tmp_path):
    config = Config(
        app=AppConfig(data_dir=tmp_path, allowed_hosts="craft.example.com, Other.example")
    )
    app = create_app(
        config, store=rig.store, bus=rig.bus, queue=rig.queue, controller=rig.controller
    )
    for host in ("craft.example.com", "other.example:8787"):
        assert _status(app, host=host, origin=f"https://{host}") == 200
    assert _status(app, host="evil.example", origin="https://evil.example") == 403
