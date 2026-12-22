"""World toggle: both values for legacy/build/flat/natural worlds, locking and rollback."""

import fcntl
import json
from dataclasses import replace

import pytest

from mayacraft import paths
from mayacraft.config import WorldConfig
from mayacraft.models import WorldSettings
from mayacraft.pipeline import cheats
from mayacraft.world.exporter import Exporter
from mayacraft.world.library import WorldLibrary
from tests.world.test_exporter import _nbt_value

pytestmark = pytest.mark.exporter


class Server:
    def __init__(self, cheats_world, state="running"):
        self.cheats_world, self.state, self.calls = cheats_world, state, []
        self.failures = {}
        self.started_with = []
        self.commands = []

    def _step(self, name):
        with self.cheats_world.lock.open("r+") as handle, pytest.raises(BlockingIOError):
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.calls.append(name)
        failures = self.failures.get(name, [])
        if failures:
            error = failures.pop(0)
            if error is not None:
                raise error

    def status(self):
        self._step("status")
        return self.state

    def stop(self, timeout_s):
        self._step("stop")
        self.state = "stopped"

    def start(self):
        self._step("start")
        self.started_with.append(self.cheats_world.library.metadata("w").allow_cheats)
        self.state = "running"

    def send_command(self, command):
        self.commands.append(command)

    def wait_ready(self, timeout_s):
        self._step("ready")


def flags(world):
    return tuple(_nbt_value(world, name, 1, "<B") for name in ("commandsEnabled", "cheatsEnabled"))


@pytest.mark.parametrize("terrain", ["legacy", "grass", "natural"])
@pytest.mark.parametrize("active", [False, True])
def test_both_values_are_persisted_for_every_kind_of_world(cheats_world, terrain, active):
    if terrain != "legacy":
        raw = cheats_world.library.metadata("w").to_dict()
        raw["basemap"] = terrain
        settings = WorldSettings(seed=42 if terrain == "natural" else None)
        raw["settings"] = settings.to_dict()
        (cheats_world.world / paths.WORLD_META).write_text(json.dumps(raw))
        (cheats_world.world / paths.LEVEL_DAT).unlink()
        Exporter(cheats_world.config.world.exporter).new_world(
            cheats_world.world, basemap=terrain, settings=settings
        )
    if not active:
        paths.active_link(cheats_world.config.app.data_dir).unlink()
    server = Server(cheats_world)
    for value in (False, True, False):
        record = cheats.set_cheats(cheats_world.config, "w", value, controller=server)
        assert record.cheats is value
        assert flags(cheats_world.world) == (int(value), int(value))
        meta = cheats_world.library.metadata("w")
        assert meta.allow_cheats is value
        if meta.settings is not None:
            assert meta.settings.cheats is value
    assert server.calls == (["status", "stop", "start", "ready"] * 3 if active else [])
    if active and terrain != "legacy":
        assert server.commands == ["difficulty peaceful"] * 3
    assert not (cheats_world.world / "server.properties").exists()


def test_stopped_active_world_stays_stopped(cheats_world):
    server = Server(cheats_world, state="stopped")
    cheats.set_cheats(cheats_world.config, "w", False, controller=server)
    assert server.calls == ["status"]
    assert flags(cheats_world.world) == (0, 0)


@pytest.mark.parametrize("step", ["start", "ready"])
def test_lifecycle_failure_restores_files_and_previous_setting(cheats_world, step):
    server = Server(cheats_world)
    server.failures[step] = [RuntimeError("broken")]
    before = {
        p: p.read_bytes()
        for p in (cheats_world.world / paths.LEVEL_DAT, cheats_world.world / paths.WORLD_META)
    }
    with pytest.raises(RuntimeError, match="broken"):
        cheats.set_cheats(cheats_world.config, "w", False, controller=server)
    assert {p: p.read_bytes() for p in before} == before
    assert cheats_world.library.metadata("w").allow_cheats is True
    assert server.started_with[-1] is True
    assert server.state == "running"


def test_failed_recovery_stop_never_rewrites_open_level_dat(cheats_world, caplog):
    server = Server(cheats_world)
    server.failures["ready"] = [TimeoutError("not ready")]
    server.failures["stop"] = [None, OSError("cannot stop")]
    with pytest.raises(TimeoutError):
        cheats.set_cheats(cheats_world.config, "w", False, controller=server)
    assert "cheats recovery failed" in caplog.text
    assert flags(cheats_world.world) == (0, 0)
    assert cheats_world.library.metadata("w").allow_cheats is False


def test_exporter_failure_recovers_without_metadata_change(cheats_world):
    cheats_world.config = replace(
        cheats_world.config, world=WorldConfig(exporter="/does/not/exist")
    )
    server = Server(cheats_world)
    with pytest.raises(FileNotFoundError):
        cheats.set_cheats(cheats_world.config, "w", False, controller=server)
    assert flags(cheats_world.world) == (1, 1)
    assert cheats_world.library.metadata("w").cheats is None
    assert server.state == "running"


def test_preflight_never_contacts_server(cheats_world):
    server = Server(cheats_world)
    for world_id in ("missing", "../escape"):
        with pytest.raises((ValueError, FileNotFoundError)):
            cheats.set_cheats(cheats_world.config, world_id, False, controller=server)
    assert server.calls == []


def test_metadata_write_failure_restores_level_and_restarts_old_setting(cheats_world, monkeypatch):
    server = Server(cheats_world)

    def fail(*args):
        raise OSError("metadata write failed")

    monkeypatch.setattr(WorldLibrary, "set_cheats", fail)
    before = (cheats_world.world / paths.LEVEL_DAT).read_bytes()
    with pytest.raises(OSError, match="metadata write failed"):
        cheats.set_cheats(cheats_world.config, "w", False, controller=server)
    assert (cheats_world.world / paths.LEVEL_DAT).read_bytes() == before
    assert cheats_world.library.metadata("w").allow_cheats is True
    assert server.started_with == [True]


@pytest.mark.parametrize("failure", [False, True])
def test_toggle_preserves_private_file_modes_on_success_and_recovery(cheats_world, failure):
    import stat

    level = cheats_world.world / paths.LEVEL_DAT
    metadata = cheats_world.world / paths.WORLD_META
    level.chmod(0o600)
    metadata.chmod(0o660)
    server = Server(cheats_world)
    if failure:
        server.failures["ready"] = [TimeoutError("not ready")]
        with pytest.raises(TimeoutError):
            cheats.set_cheats(cheats_world.config, "w", False, controller=server)
    else:
        cheats.set_cheats(cheats_world.config, "w", False, controller=server)
    assert stat.S_IMODE(level.stat().st_mode) == 0o600
    assert stat.S_IMODE(metadata.stat().st_mode) == 0o660
