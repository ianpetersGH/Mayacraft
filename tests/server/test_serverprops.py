"""Cheats properties: real shell round trip and shared Docker startup, no daemon required."""

import json
import subprocess
import time
from functools import partial

import pytest

from mayacraft.config import AppConfig, Config
from mayacraft.models import WorldMeta
from mayacraft.server import serverprops
from mayacraft.server.base import server_lock
from mayacraft.server.docker import DockerController
from mayacraft.world.library import WorldLibrary


def write_properties(path, value):
    subprocess.run(
        [
            "/bin/sh",
            "-c",
            serverprops.PROPERTIES_SCRIPT,
            "test-properties",
            str(value).lower(),
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def test_real_shell_preserves_other_properties_and_collapses_duplicates(tmp_path):
    props = tmp_path / "server.properties"
    for value in (False, True, False):
        props.write_text(
            "# keep\nserver-name=Home\n allow-cheats =true\nallow-cheats=false\nlast=no-newline"
        )
        write_properties(props, value)
        assert props.read_text() == (
            f"# keep\nserver-name=Home\nlast=no-newline\nallow-cheats={str(value).lower()}\n"
        )
    missing = tmp_path / "missing.properties"
    write_properties(missing, False)
    assert missing.read_text() == "allow-cheats=false\n"


def test_real_shell_refuses_symlink(tmp_path):
    outside = tmp_path / "outside"
    outside.write_text("keep")
    linked = tmp_path / "server.properties"
    linked.symlink_to(outside)
    with pytest.raises(subprocess.CalledProcessError):
        write_properties(linked, False)
    assert outside.read_text() == "keep"


@pytest.fixture
def setup(tmp_path, monkeypatch):
    library = WorldLibrary(tmp_path)
    library.create(
        "w", WorldMeta(None, "World", None, None, "grass", "2026-11-01T00:00:00Z", None, None)
    )
    library.swap_active("w")
    monkeypatch.setattr(
        "mayacraft.server.docker.server_lock", partial(server_lock, path=tmp_path / "lock")
    )
    controller = DockerController(Config(app=AppConfig(data_dir=tmp_path)), poll_interval_s=0.001)
    return library, controller


def test_shared_start_reapplies_both_values_after_entrypoint_and_readiness(setup, monkeypatch):
    library, controller = setup
    calls = []

    def run(*args, **kwargs):
        calls.append(args)
        if args[0] == "inspect":
            return json.dumps({"Status": "running", "StartedAt": "new"})
        if args[0] == "logs":
            return "Server started.\nallow-cheats has been changed\n"
        if "stat" in args:
            return "1000:1000\n"
        return ""

    monkeypatch.setattr(controller, "_run", run)
    for value in (False, True, False):
        library.set_cheats("w", value)
        controller.start()
        assert controller.status() == "starting"
        controller.wait_ready(1)
        commands = [args[-1] for args in calls if "changesetting allow-cheats" in str(args)]
        assert commands[-1] == f"changesetting allow-cheats {str(value).lower()}"
        prop_write = calls[-1]
        assert prop_write[:4] == ("exec", "--user", "1000:1000", controller.container)
        assert prop_write[-2:] == ("mayacraft-properties", str(value).lower())
        assert "/data/server.properties" in prop_write[-3]
        assert "/worlds/" not in prop_write[-3]
        assert controller.status() == "running"
        assert calls.index(("start", controller.container)) < len(calls) - 1


@pytest.mark.parametrize("failure", ["start", "stopped", "log timeout", "console", "unconfirmed"])
def test_failed_start_does_not_leave_status_stuck_at_starting(setup, monkeypatch, failure):
    _, controller = setup
    broken = True

    def run(*args, **kwargs):
        if broken and failure == "start" and args[0] == "start":
            raise RuntimeError("docker start failed")
        if args[0] == "inspect":
            stopped = broken and failure == "stopped"
            return json.dumps({"Status": "exited" if stopped else "running", "StartedAt": "new"})
        if args[0] == "logs":
            if broken and failure == "log timeout":
                raise subprocess.TimeoutExpired("docker", 1)
            return "Server started.\n"
        if broken and failure == "console" and args[0] == "exec":
            raise RuntimeError("console unavailable")
        return "1000:1000\n" if "stat" in args else ""

    monkeypatch.setattr(controller, "_run", run)
    with pytest.raises((RuntimeError, TimeoutError)):
        controller.start()
        controller.wait_ready(0.02)
    broken = False
    assert controller.status() == "running"


def test_command_must_be_acknowledged_not_just_delivered(setup, monkeypatch):
    _, controller = setup
    monkeypatch.setattr(controller, "_exec_console", lambda *a, **k: None)
    monkeypatch.setattr(controller, "_logs", lambda *a, **k: ["Syntax error"])
    with pytest.raises(TimeoutError, match="did not confirm"):
        serverprops.apply_cheats(controller, False, time.monotonic() + 0.01)


def test_no_active_world_and_unsafe_metadata(tmp_path, setup):
    assert serverprops.active_cheats(tmp_path / "absent") is None
    library, controller = setup
    metadata = library.world_path("w") / "mayacraft.json"
    raw = json.loads(metadata.read_text())
    raw["cheats"] = "false"
    metadata.write_text(json.dumps(raw))
    with pytest.raises(ValueError, match="boolean"):
        serverprops.active_cheats(controller.config.app.data_dir)
    metadata.unlink()
    metadata.symlink_to(tmp_path / "outside")
    with pytest.raises(ValueError, match="real file"):
        serverprops.active_cheats(controller.config.app.data_dir)
