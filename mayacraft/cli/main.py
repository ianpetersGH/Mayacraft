"""CLI entry point: parses arguments and dispatches subcommands."""

import argparse
import importlib
import pkgutil
from pathlib import Path

from mayacraft import cli, config


def main(argv: list[str] | None = None) -> int:
    """Dispatch a CLI command using --config (default: ./config.toml); return its exit code."""
    parser = argparse.ArgumentParser(prog="mayacraft")
    parser.add_argument("--config", type=Path, metavar="PATH", help="configuration TOML path")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for module_info in sorted(pkgutil.iter_modules(cli.__path__), key=lambda item: item.name):
        if module_info.name == "main":
            continue
        module = importlib.import_module(f"{cli.__name__}.{module_info.name}")
        register = getattr(module, "register", None)
        if callable(register):
            register(subparsers)
    try:
        args = parser.parse_args(argv)
        if not callable(getattr(args, "func", None)):
            parser.error("the selected command has no handler")
        try:
            loaded_config = config.load_config(args.config or Path("config.toml"))
        except (OSError, ValueError) as error:
            parser.error(str(error))
    except SystemExit as error:
        return error.code
    return args.func(args, loaded_config)
