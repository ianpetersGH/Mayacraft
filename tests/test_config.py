"""Tests for mayacraft.config: defaults, TOML values, env overrides and key validation."""

from __future__ import annotations

import dataclasses
import json
import os
from pathlib import Path

import pytest

from mayacraft.config import Config, SizeBudget, _coerce, load_config

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _no_mayacraft_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in [n for n in os.environ if n.startswith("MAYACRAFT_")]:
        monkeypatch.delenv(name)


def test_env_defaults_to_os_environ(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAYACRAFT_LLM__PROVIDER", "fake")
    assert load_config().llm.provider == "fake"
    assert load_config(None, {}).llm.provider == "codex_cli"


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(text)
    return path


def test_defaults_without_a_file() -> None:
    cfg = load_config()
    assert cfg == Config()
    assert cfg.app.port == 8787
    assert cfg.app.data_dir == Path("./data")
    assert cfg.app.max_attempts == 3
    assert cfg.llm.provider == "codex_cli"
    assert cfg.llm.codex_cli.model == ""
    assert cfg.llm.codex_cli.service_tier == "fast"
    assert cfg.llm.codex_cli.plan_effort == ""
    assert cfg.llm.codex_cli.design_effort == ""
    assert cfg.llm.codex_cli.repair_effort == ""
    assert cfg.server.container == "mayacraft-bedrock"
    assert cfg.server.port == 19132
    assert cfg.limits.max_side == SizeBudget(24, 64, 160, 384)
    assert cfg.limits.max_height.huge == 192


def test_missing_file_gives_defaults(tmp_path: Path) -> None:
    assert load_config(tmp_path / "absent.toml") == Config()


def test_file_values_override_defaults(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        '[app]\nport = 9000\ndata_dir = "/srv/data"\n'
        '[llm.codex_cli]\nreasoning_effort = "high"\n'
        "[limits.max_side]\nbig = 100\n",
    )
    cfg = load_config(path)
    assert cfg.app.port == 9000
    assert cfg.app.data_dir == Path("/srv/data")
    assert cfg.app.script_timeout_s == 120  # untouched keys keep defaults
    assert cfg.llm.codex_cli.reasoning_effort == "high"
    assert cfg.limits.max_side == SizeBudget(24, 64, 100, 384)


def test_env_overrides_provider_and_file(tmp_path: Path) -> None:
    path = write(tmp_path, '[llm]\nprovider = "from_file"\n')
    env = {"MAYACRAFT_LLM__PROVIDER": "fake", "HOME": "/ignored"}
    assert load_config(path, env).llm.provider == "fake"


def test_stage_effort_env_overrides_file(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        '[llm.codex_cli]\nplan_effort = "low"\ndesign_effort = "medium"\nrepair_effort = "xhigh"\n',
    )
    cfg = load_config(path, {"MAYACRAFT_LLM__CODEX_CLI__DESIGN_EFFORT": "high"})
    assert cfg.llm.codex_cli.plan_effort == "low"
    assert cfg.llm.codex_cli.design_effort == "high"
    assert cfg.llm.codex_cli.repair_effort == "xhigh"


@pytest.mark.parametrize(
    "key,value,source,valid",
    [
        ("plan_effort", "low", "file", True),
        ("design_effort", "high", "env", True),
        ("repair_effort", "bogus", "env", False),
        ("plan_effort", 1, "file", False),
    ],
)
def test_stage_effort_validation(tmp_path, key, value, source, valid):
    path = write(tmp_path, f"[llm.codex_cli]\n{key} = {json.dumps(value)}\n")
    env = {f"MAYACRAFT_LLM__CODEX_CLI__{key.upper()}": value}

    def load():
        return load_config(path, {}) if source == "file" else load_config(None, env)

    if valid:
        assert getattr(load().llm.codex_cli, key) == value
    else:
        with pytest.raises(ValueError, match=f"llm.codex_cli.{key}"):
            load()


def test_env_int_coercion_and_nesting() -> None:
    env = {
        "MAYACRAFT_APP__PORT": "8788",
        "MAYACRAFT_LLM__CODEX_CLI__MODEL": "gpt-5",
        "MAYACRAFT_LIMITS__MAX_HEIGHT__SMALL": "16",
    }
    cfg = load_config(None, env)
    assert cfg.app.port == 8788
    assert isinstance(cfg.app.port, int)
    assert cfg.llm.codex_cli.model == "gpt-5"
    assert cfg.limits.max_height.small == 16


def test_env_bad_int_raises() -> None:
    with pytest.raises(ValueError, match="app.port"):
        load_config(None, {"MAYACRAFT_APP__PORT": "lots"})


def test_unknown_file_key_raises(tmp_path: Path) -> None:
    path = write(tmp_path, "[app]\nprot = 1\n")
    with pytest.raises(ValueError, match="app.prot"):
        load_config(path)


def test_unknown_section_and_nested_key_raise(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="'bogus'"):
        load_config(write(tmp_path, "[bogus]\nx = 1\n"))
    with pytest.raises(ValueError, match="llm.codex_cli.temperature"):
        load_config(write(tmp_path, "[llm.codex_cli]\ntemperature = 1\n"))


def test_unknown_env_key_raises() -> None:
    with pytest.raises(ValueError, match="app.nope"):
        load_config(None, {"MAYACRAFT_APP__NOPE": "1"})


def test_wrong_types_raise(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="app.port"):
        load_config(write(tmp_path, '[app]\nport = "x"\n'))
    with pytest.raises(ValueError, match="app.port"):
        load_config(write(tmp_path, "[app]\nport = true\n"))
    with pytest.raises(ValueError, match="'app'"):
        load_config(write(tmp_path, "app = 3\n"))
    with pytest.raises(ValueError, match="not a section"):
        load_config(write(tmp_path, "[app]\nport = 1\n"), {"MAYACRAFT_APP__PORT__X": "1"})


def test_config_is_frozen() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        Config().app.port = 1  # type: ignore[misc]


def test_example_config_loads_and_matches_defaults() -> None:
    assert load_config(REPO / "config.example.toml") == Config()


@pytest.mark.parametrize(("value", "expected"), [(True, True), ("false", False), ("YES", True)])
def test_bool_coercion(value: object, expected: bool) -> None:
    assert _coerce(value, bool, "k") is expected


def test_bool_coercion_rejects_garbage() -> None:
    with pytest.raises(ValueError, match="'k' must be bool"):
        _coerce("maybe", bool, "k")
