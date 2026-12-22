"""Offline Compose checks: exact BDS pin, safe defaults and isolated rerun names."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

COMPOSE = Path(__file__).resolve().parents[2] / "deploy" / "compose.yml"


@pytest.fixture
def bedrock() -> dict:
    return yaml.safe_load(COMPOSE.read_text())["services"]["bedrock"]


def test_version_is_exact_build_at_least_exporter_version(bedrock: dict) -> None:
    version = bedrock["environment"]["VERSION"]
    assert re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+", version)
    assert tuple(map(int, version.split("."))) >= (1, 26, 60, 0)


def test_container_and_data_source_have_env_overrides_with_defaults(bedrock: dict) -> None:
    assert bedrock["container_name"] == "${MAYACRAFT_DEV_CONTAINER:-mayacraft-dev-bedrock}"
    assert bedrock["volumes"][0]["source"] == "${MAYACRAFT_DEV_DATA_DIR:-../data/dev}"
    assert bedrock["volumes"][0]["target"] == "/data"
    assert bedrock["volumes"][0]["bind"]["create_host_path"] is False


def test_dev_join_port_is_published_for_tcp_and_udp(bedrock: dict) -> None:
    assert bedrock["ports"] == ["19133:19133/tcp", "19133:19133/udp"]


def test_eula_requires_explicit_acceptance(bedrock: dict) -> None:
    assert bedrock["environment"]["EULA"] == "${MAYACRAFT_BDS_EULA:-FALSE}"


@pytest.mark.parametrize("overrides", [False, True], ids=["defaults", "fresh-project"])
def test_compose_config_renders_names(overrides: bool, tmp_path: Path) -> None:
    docker = shutil.which("docker")
    if docker is None:
        pytest.skip("docker CLI absent; cannot render Compose configuration")
    env = os.environ.copy()
    for name in (
        "COMPOSE_PROJECT_NAME",
        "MAYACRAFT_DEV_CONTAINER",
        "MAYACRAFT_DEV_DATA_DIR",
        "MAYACRAFT_BDS_EULA",
    ):
        env.pop(name, None)
    if overrides:
        env.update(
            COMPOSE_PROJECT_NAME="mayacraft-dev-smoke-offline",
            MAYACRAFT_DEV_CONTAINER="mayacraft-dev-bedrock-offline",
            MAYACRAFT_DEV_DATA_DIR=str(tmp_path / "dev-data"),
        )
    rendered = subprocess.run(
        [docker, "compose", "-f", str(COMPOSE), "config", "--format", "json"],
        env=env,
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert rendered.returncode == 0, rendered.stderr
    config = json.loads(rendered.stdout)
    service = config["services"]["bedrock"]
    assert config["name"] == ("mayacraft-dev-smoke-offline" if overrides else "mayacraft-dev")
    assert service["container_name"] == (
        "mayacraft-dev-bedrock-offline" if overrides else "mayacraft-dev-bedrock"
    )
    assert service["environment"]["EULA"] == "FALSE"
    expected_data = tmp_path / "dev-data" if overrides else COMPOSE.parent / "../data/dev"
    assert Path(service["volumes"][0]["source"]) == expected_data.resolve()
