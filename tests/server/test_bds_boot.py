"""Live BDS smoke: boot the starter through active on dev UDP 19133, then stop.

Run on the Linux home server, one run at a time, after accepting the Minecraft EULA::

    COMPOSE_PROJECT_NAME=mayacraft-dev-smoke-run2 \
    MAYACRAFT_DEV_CONTAINER=mayacraft-dev-bedrock-run2 \
    MAYACRAFT_BDS_EULA=TRUE uv run pytest -m bds -v \
        --basetemp="$HOME/mayacraft-bds-runs/run2"

Use an unused run name and basetemp; pytest clears an existing basetemp directory.
The dev container and its world are retained; this test never runs compose down.
"""

import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [
    pytest.mark.bds,
    pytest.mark.skipif(sys.platform != "linux", reason="BDS smoke runs on the Linux home server"),
    pytest.mark.skipif(
        os.environ.get("MAYACRAFT_BDS_EULA", "").upper() != "TRUE",
        reason="accepting the Minecraft EULA and setting MAYACRAFT_BDS_EULA=TRUE is required",
    ),
]
COMPOSE = Path(__file__).resolve().parents[2] / "deploy" / "compose.yml"
# First boot downloads and extracts the official archive before starting the server.
BDS_READY_TIMEOUT_S = 300


def _compose(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE), *args],
        env=env,
        text=True,
        capture_output=True,
        check=True,
        timeout=180,
    )


def test_bds_boots_starter_through_active(tmp_path: Path, exporter_bin: Path) -> None:
    from mayacraft.config import AppConfig, Config, ServerConfig
    from mayacraft.server.base import server_lock
    from mayacraft.server.docker import DockerController
    from mayacraft.world.exporter import Exporter
    from mayacraft.world.library import WorldLibrary

    data = tmp_path / "dev-data"
    library = WorldLibrary(data)
    library.ensure_starter(exporter=Exporter(exporter_bin))
    active = data / "worlds" / "active"
    assert active.is_symlink()
    assert active.readlink() == Path("library/starter")
    assert (active / "level.dat").is_file()
    env = {**os.environ, "MAYACRAFT_DEV_DATA_DIR": str(data)}
    container = env.get("MAYACRAFT_DEV_CONTAINER") or "mayacraft-dev-bedrock"
    controller = DockerController(
        Config(app=AppConfig(data_dir=data), server=ServerConfig(container=container))
    )
    with server_lock():
        assert not _compose(env, "ps", "--all", "--quiet").stdout.strip(), (
            "An existing dev container must be preserved; resolve its ownership before this smoke"
        )
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.bind(("", 19133))
        try:
            _compose(env, "up", "--detach", "--no-build", "--pull", "never", "bedrock")
            controller.wait_ready(timeout_s=BDS_READY_TIMEOUT_S)
            assert controller.status() == "running"
            assert any("Server started." in line for line in controller.tail(n=200))
        finally:
            _compose(env, "stop", "--timeout", "60", "bedrock")
        assert controller.status() == "stopped"
