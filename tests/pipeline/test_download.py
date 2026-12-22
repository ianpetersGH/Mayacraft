"""World download: inactive worlds zip in place; the playing one is hot-copied under the lock."""

import shutil
import tempfile
import zipfile
from contextlib import contextmanager
from functools import partial

import pytest

from mayacraft import paths
from mayacraft.config import AppConfig, Config
from mayacraft.models import WorldMeta
from mayacraft.pipeline import download
from mayacraft.server.base import server_lock
from mayacraft.world.exporter import Exporter
from mayacraft.world.library import WorldLibrary
from tests.pipeline.test_cheats import flags
from tests.world.test_mcworld import BEDROCK, make_world


def add_world(data_dir, world_id, title="Pink castle"):
    """A library world with Bedrock files, a preview and metadata; returns its dir."""
    world = make_world(paths.world_dir(data_dir, world_id))
    (world / paths.WORLD_META).unlink()
    meta = WorldMeta(
        job_id=None,
        title=title,
        origin=None,
        bbox=None,
        basemap="grass",
        created_at="2026-10-15T00:00:00+00:00",
        spawn=None,
        face=None,
    )
    WorldLibrary(data_dir).create(world_id, meta)
    return world


class Controller:
    """BDS double: hot_copy copies the active world with a fresher level.dat."""

    def __init__(self, data_dir, state="running"):
        self.data_dir = data_dir
        self.state = state
        self.calls = []

    def status(self):
        self.calls.append("status")
        return self.state

    def hot_copy(self, dest):
        self.calls.append("hot_copy")
        shutil.copytree(paths.active_link(self.data_dir).resolve(), dest, dirs_exist_ok=True)
        (dest / paths.LEVEL_DAT).write_bytes(b"saved by BDS")


@pytest.fixture
def setup(tmp_path, monkeypatch):
    """Config, two worlds (castle playing), an event log and a private temp dir."""
    data = tmp_path / "data"
    add_world(data, "castle")
    add_world(data, "boat", title="Boat")
    WorldLibrary(data).swap_active("castle")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    events = []

    @contextmanager
    def lock():
        events.append("lock")
        yield
        events.append("unlock")

    def write(source, dest):
        events.append(("zip", source.relative_to(tmp_path).parts[0]))
        return zipped(source, dest)

    zipped = download.write_mcworld
    monkeypatch.setattr(download, "server_lock", lock)
    monkeypatch.setattr(download, "write_mcworld", write)
    return Config(app=AppConfig(data_dir=data)), events, scratch


def level(archive):
    with zipfile.ZipFile(archive) as opened:
        return opened.read(paths.LEVEL_DAT)


def test_inactive_world_zips_in_place_under_the_lock(setup, tmp_path):
    config, events, scratch = setup
    controller = Controller(config.app.data_dir)
    record = download.write_world(config, "boat", tmp_path / "boat.mcworld", controller=controller)
    assert (record.id, record.title, record.is_active) == ("boat", "Boat", False)
    assert events == ["lock", ("zip", "data"), "unlock"]
    assert controller.calls == []
    assert level(tmp_path / "boat.mcworld") == BEDROCK[paths.LEVEL_DAT]
    assert list(scratch.iterdir()) == []


def test_playing_world_is_hot_copied_then_zipped_after_the_lock(setup, tmp_path):
    config, events, scratch = setup
    controller = Controller(config.app.data_dir)
    dest = tmp_path / "castle.mcworld"
    record = download.write_world(config, "castle", dest, controller=controller)
    assert (record.id, record.is_active) == ("castle", True)
    assert controller.calls == ["status", "hot_copy"]
    assert events == ["lock", "unlock", ("zip", "scratch")]
    assert level(dest) == b"saved by BDS"
    with zipfile.ZipFile(dest) as opened:
        assert paths.WORLD_META not in opened.namelist()
    assert list(scratch.iterdir()) == []


def test_playing_world_zips_in_place_while_the_server_is_stopped(setup, tmp_path):
    config, events, _ = setup
    controller = Controller(config.app.data_dir, state="stopped")
    download.write_world(config, "castle", tmp_path / "castle.mcworld", controller=controller)
    assert controller.calls == ["status"]
    assert events == ["lock", ("zip", "data"), "unlock"]
    assert level(tmp_path / "castle.mcworld") == BEDROCK[paths.LEVEL_DAT]


def test_playing_world_without_a_controller_uses_docker(setup, tmp_path, monkeypatch):
    config, _, _ = setup
    made = []

    def docker(passed):
        made.append(passed)
        return Controller(passed.app.data_dir)

    monkeypatch.setattr(download, "DockerController", docker)
    download.write_world(config, "castle", tmp_path / "castle.mcworld")
    assert made == [config]
    assert level(tmp_path / "castle.mcworld") == b"saved by BDS"


@pytest.mark.parametrize(
    ("world_id", "error"), [("ghost", FileNotFoundError), ("../castle", ValueError)]
)
def test_unknown_or_unsafe_world(setup, tmp_path, world_id, error):
    config, _, scratch = setup
    with pytest.raises(error):
        download.write_world(config, world_id, tmp_path / "out.mcworld")
    assert not (tmp_path / "out.mcworld").exists()
    assert list(scratch.iterdir()) == []


class Server:
    def __init__(self, world, live):
        self.world, self.live, self.copies = world, live, 0

    def status(self):
        return "running" if self.live else "stopped"

    def hot_copy(self, dest):
        self.copies += 1
        shutil.copytree(self.world, dest)


@pytest.mark.parametrize("live", [False, True])
@pytest.mark.parametrize("value", [False, True])
@pytest.mark.exporter
def test_normalizes_snapshot_without_writing_the_source(
    cheats_world, monkeypatch, tmp_path, live, value
):
    monkeypatch.setattr(download, "server_lock", partial(server_lock, path=cheats_world.lock))
    cheats_world.library.set_cheats("w", value)
    exporter = Exporter(cheats_world.config.world.exporter)
    exporter.set_cheats(
        cheats_world.world, not value
    )  # stale BDS flags must not leak into downloads
    original = (cheats_world.world / paths.LEVEL_DAT).read_bytes()
    server = Server(cheats_world.world, live)
    output = tmp_path / "w.mcworld"
    download.write_world(cheats_world.config, "w", output, controller=server)
    assert server.copies == int(live)
    extracted = tmp_path / "download"
    extracted.mkdir()
    with zipfile.ZipFile(output) as archive:
        (extracted / paths.LEVEL_DAT).write_bytes(archive.read(paths.LEVEL_DAT))
        assert paths.WORLD_META not in archive.namelist()
        assert "server.properties" not in archive.namelist()
    assert flags(extracted) == (int(value), int(value))
    assert (cheats_world.world / paths.LEVEL_DAT).read_bytes() == original
