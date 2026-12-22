"""World downloads endpoint: a title-named .mcworld, 404 for unknown or unsafe ids, 503 busy."""

import io
import json
import tempfile
import zipfile

import pytest

from mayacraft import paths
from mayacraft.api import downloads
from mayacraft.api.app import create_app
from mayacraft.config import AppConfig, Config
from mayacraft.world.library import WorldLibrary
from tests import asgi
from tests.pipeline.test_download import Controller, add_world
from tests.world.test_mcworld import BEDROCK


@pytest.fixture
def app(tmp_path, monkeypatch):
    """The real app on a library of two worlds (castle playing) and a private temp dir."""
    data = tmp_path / "data"
    add_world(data, "castle")
    add_world(data, "boat", title="Château ☃")
    WorldLibrary(data).swap_active("castle")
    (tmp_path / "scratch").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "scratch"))
    config = Config(app=AppConfig(data_dir=data))
    controller = Controller(data)
    app = create_app(
        config,
        store=object(),
        bus=object(),
        queue=object(),
        controller=controller,
        web_dir=tmp_path / "no-web",
    )
    return app


def test_download_streams_a_title_named_mcworld(app, tmp_path):
    status, headers, body = asgi.request(app, "GET", "/api/worlds/boat/world.mcworld")
    assert status == 200
    assert headers["content-type"] == "application/octet-stream"
    assert headers["content-length"] == str(len(body))
    assert headers["content-disposition"] == (
        'attachment; filename="Ch_teau _.mcworld"; '
        "filename*=utf-8''Ch%C3%A2teau%20%E2%98%83.mcworld"
    )
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        names = archive.namelist()
        assert archive.read(paths.LEVEL_DAT) == BEDROCK[paths.LEVEL_DAT]
    assert sorted(names) == sorted([*BEDROCK, paths.MCWORLD_ICON])
    assert app.state.controller.calls == []
    assert list((tmp_path / "scratch").iterdir()) == []


def test_download_of_the_playing_world_uses_the_app_controller(app, tmp_path):
    status, headers, body = asgi.request(app, "GET", "/api/worlds/castle/world.mcworld")
    assert status == 200
    assert headers["content-disposition"].startswith('attachment; filename="Pink castle.mcworld";')
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        assert archive.read(paths.LEVEL_DAT) == b"saved by BDS"
    assert app.state.controller.calls == ["status", "hot_copy"]
    assert list((tmp_path / "scratch").iterdir()) == []


@pytest.mark.parametrize("world_id", ["ghost", "-dash", "dot.id", "%2E%2E"])
def test_unknown_or_unsafe_world_is_404(app, tmp_path, world_id):
    status, _, body = asgi.request(app, "GET", f"/api/worlds/{world_id}/world.mcworld")
    assert (status, json.loads(body)) == (404, {"detail": "World not found"})
    assert list((tmp_path / "scratch").iterdir()) == []


@pytest.mark.parametrize("error", [TimeoutError("server lock busy"), RuntimeError("boom")])
def test_busy_lock_is_503_and_failures_leave_no_files(app, tmp_path, monkeypatch, error):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(downloads.download, "write_world", fail)
    if isinstance(error, TimeoutError):
        status, _, body = asgi.request(app, "GET", "/api/worlds/boat/world.mcworld")
        detail = {"detail": "The server is busy. Try again in a moment."}
        assert (status, json.loads(body)) == (503, detail)
    else:
        with pytest.raises(ExceptionGroup) as raised:  # the ASGI helper's task group wraps it
            asgi.request(app, "GET", "/api/worlds/boat/world.mcworld")
        assert raised.group_contains(RuntimeError, match="boom")
    assert list((tmp_path / "scratch").iterdir()) == []
