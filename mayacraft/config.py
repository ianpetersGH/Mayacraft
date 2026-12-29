"""Configuration: config.toml values, defaults and MAYACRAFT_* env overrides."""

from __future__ import annotations

import dataclasses
import os
import tomllib
import typing
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ENV_PREFIX = "MAYACRAFT_"
ENV_SEPARATOR = "__"
_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}
_STAGE_EFFORTS = {"", "minimal", "low", "medium", "high", "xhigh"}


@dataclass(frozen=True)
class AppConfig:
    """`[app]`: web port, extra host names, data directory, repair attempts and script timeout."""

    port: int = 8787
    allowed_hosts: str = ""  # comma-separated names besides IPs and home names
    data_dir: Path = Path("./data")
    max_attempts: int = 3  # repair attempts; total run attempts = 1 + max_attempts
    script_timeout_s: int = 120


@dataclass(frozen=True)
class CodexCliConfig:
    """`[llm.codex_cli]`: Codex options; empty strings use Codex defaults."""

    model: str = ""
    service_tier: str = "fast"
    reasoning_effort: str = ""
    plan_effort: str = ""
    design_effort: str = ""
    repair_effort: str = ""


@dataclass(frozen=True)
class FakeConfig:
    """`[llm.fake]`: replay recorded responses; `responses_dir` holds numbered files."""

    responses_dir: str = ""
    delay_s: int = 0  # seconds to pause before each reply, so a replay shows its progress screen


@dataclass(frozen=True)
class LlmConfig:
    """`[llm]`: the selected provider and one nested section per provider."""

    provider: str = "codex_cli"
    codex_cli: CodexCliConfig = field(default_factory=CodexCliConfig)
    fake: FakeConfig = field(default_factory=FakeConfig)


@dataclass(frozen=True)
class WorldConfig:
    """`[world]`: the exporter binary name."""

    exporter: str = "mayacraft-export"


@dataclass(frozen=True)
class ServerConfig:
    """`[server]`: how the Bedrock Dedicated Server is controlled and joined."""

    container: str = "mayacraft-bedrock"
    port: int = 19132  # Bedrock UDP port players join on; the Play link points here


@dataclass(frozen=True)
class SizeBudget:
    """Maximum blocks along an axis for each build size."""

    small: int
    medium: int
    big: int
    huge: int


@dataclass(frozen=True)
class LimitsConfig:
    """`[limits]`: build dimensions, block count, memory, timeouts and preview size."""

    max_side: SizeBudget = field(default_factory=lambda: SizeBudget(24, 64, 160, 384))
    max_height: SizeBudget = field(default_factory=lambda: SizeBudget(32, 64, 128, 192))
    max_blocks: int = 20_000_000  # non-air blocks
    script_memory_bytes: int = 3 * 1024**3  # RLIMIT_AS
    llm_timeout_s: int = 900
    server_stop_timeout_s: int = 60
    server_start_timeout_s: int = 120
    preview_px: int = 1024


@dataclass(frozen=True)
class Config:
    """The whole configuration: one attribute per `config.toml` section."""

    app: AppConfig = field(default_factory=AppConfig)
    llm: LlmConfig = field(default_factory=LlmConfig)
    world: WorldConfig = field(default_factory=WorldConfig)
    server: ServerConfig = field(default_factory=ServerConfig)
    limits: LimitsConfig = field(default_factory=LimitsConfig)


def load_config(path: Path | None = None, env: Mapping[str, str] | None = None) -> Config:
    """Load defaults, optional TOML, then MAYACRAFT_* overrides; unknown keys raise ValueError.

    `MAYACRAFT_LLM__CODEX_CLI__MODEL` sets llm.codex_cli.model; `env={}` ignores os.environ.
    """
    raw: dict[str, Any] = {}
    if path is not None and path.is_file():
        with path.open("rb") as fh:
            raw = tomllib.load(fh)
    for name, value in (os.environ if env is None else env).items():
        if name.startswith(ENV_PREFIX):
            _set_env_value(raw, name, value)
    config = _override(Config(), raw, "")
    for key in ("plan_effort", "design_effort", "repair_effort"):
        value = getattr(config.llm.codex_cli, key)
        if value not in _STAGE_EFFORTS:
            raise ValueError(
                f"config key 'llm.codex_cli.{key}' must be a supported reasoning effort, "
                f"got {value!r}"
            )
    return config


def _set_env_value(raw: dict[str, Any], name: str, value: str) -> None:
    keys = name[len(ENV_PREFIX) :].lower().split(ENV_SEPARATOR)
    node = raw
    for depth, key in enumerate(keys[:-1]):
        child = node.setdefault(key, {})
        if not isinstance(child, dict):
            dotted = ".".join(keys[: depth + 1])
            raise ValueError(f"env var {name}: config key {dotted!r} is not a section")
        node = child
    node[keys[-1]] = value


def _override[T](base: T, data: Any, prefix: str) -> T:
    if not isinstance(data, dict):
        raise ValueError(f"config key {prefix.rstrip('.')!r} must be a table, got {data!r}")
    hints = typing.get_type_hints(type(base))
    names = {f.name for f in dataclasses.fields(base)}  # type: ignore[arg-type]
    changes: dict[str, Any] = {}
    for key, value in data.items():
        dotted = f"{prefix}{key}"
        if key not in names:
            raise ValueError(f"unknown config key {dotted!r}")
        if dataclasses.is_dataclass(hints[key]):
            changes[key] = _override(getattr(base, key), value, f"{dotted}.")
        else:
            changes[key] = _coerce(value, hints[key], dotted)
    return dataclasses.replace(base, **changes)  # type: ignore[type-var]


def _coerce(value: Any, typ: Any, key: str) -> Any:
    if typ is bool:
        return _coerce_bool(value, key)
    if isinstance(value, typ) and not isinstance(value, bool):
        return value
    if typ is Path and isinstance(value, str):
        return Path(value)
    if typ is int and isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            pass
    raise ValueError(f"config key {key!r} must be {typ.__name__}, got {value!r}")


def _coerce_bool(value: Any, key: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.lower() in _TRUE | _FALSE:
        return value.lower() in _TRUE
    raise ValueError(f"config key {key!r} must be bool, got {value!r}")
