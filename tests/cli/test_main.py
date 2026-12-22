"""CLI entry point: the default configuration path and the documented init/serve argv."""

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from mayacraft import cli, config
from mayacraft.cli import main as cli_main
from mayacraft.cli import serve, worlds


def test_config_defaults_to_cwd_config_toml(monkeypatch):
    seen = []

    def spy(path):
        seen.append(path)
        raise ValueError("stop here")

    monkeypatch.setattr(cli_main.config, "load_config", spy)
    assert cli_main.main(["worlds", "list"]) == 2
    assert seen == [Path("config.toml")]


def test_documented_cli_argv_are_accepted(monkeypatch, tmp_path):
    filename = tmp_path / "config.toml"
    filename.write_text('[app]\nport = 8787\ndata_dir = "/app/data"\n')
    monkeypatch.setattr(config.os, "environ", {})
    calls = []
    monkeypatch.setattr(worlds.startup, "init_data", lambda cfg: SimpleNamespace(id="starter"))
    monkeypatch.setattr(serve, "_serve", lambda args, cfg: calls.append((args, cfg)) or 0)
    assert cli_main.main(["--config", str(filename), "init"]) == 0
    assert cli_main.main(["--config", str(filename), "serve", "--port", "8999"]) == 0
    args, cfg = calls[0]
    assert args.port == 8999
    assert cfg.app.data_dir == Path("/app/data")


def test_cli_discovers_temporary_module(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith("MAYACRAFT_"):
            monkeypatch.delenv(name)
    (tmp_path / "discovery_probe.py").write_text(
        "def register(subparsers):\n"
        '    parser = subparsers.add_parser("probe")\n'
        "    parser.set_defaults(func=run)\n"
        "def run(args, config):\n"
        "    assert config.app.port == 9123\n"
        "    return 7\n"
    )
    monkeypatch.setattr(cli, "__path__", [str(tmp_path)])
    monkeypatch.delitem(sys.modules, "mayacraft.cli.discovery_probe", raising=False)
    config_path = tmp_path / "config.toml"
    config_path.write_text("[app]\nport = 9123\n")
    assert cli_main.main(["--config", str(config_path), "probe"]) == 7
    monkeypatch.delitem(sys.modules, "mayacraft.cli.discovery_probe", raising=False)


def test_cli_usage_and_installed_help():
    assert cli_main.main([]) == 2
    assert cli_main.main(["unknown-command"]) == 2
    result = subprocess.run(["uv", "run", "mayacraft", "--help"], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "--config PATH" in result.stdout
