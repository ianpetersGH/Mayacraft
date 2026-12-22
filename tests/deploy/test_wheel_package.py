"""Build and exercise the console from an installed offline wheel outside the checkout."""

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _run(command, *, cwd, env):
    result = subprocess.run(
        command, cwd=cwd, env=env, capture_output=True, text=True, timeout=60, check=False
    )
    receipts = cwd / "commands.jsonl"
    with receipts.open("a") as output:
        output.write(
            json.dumps(
                dict(
                    command=command,
                    code=result.returncode,
                    stdout=result.stdout,
                    stderr=result.stderr,
                )
            )
            + "\n"
        )
    assert result.returncode == 0, result.stdout + result.stderr
    return result


@pytest.fixture(scope="module")
def installed(tmp_path_factory):
    outside = tmp_path_factory.mktemp("process-package")
    env = dict(os.environ)
    for name in ("PYTHONPATH", "PYTHONHOME", "UV_PROJECT_ENVIRONMENT"):
        env.pop(name, None)
    env.update(UV_OFFLINE="1", UV_PYTHON_DOWNLOADS="never", UV_LINK_MODE="copy")
    wheels = outside / "wheels"
    _run(
        [
            "uv",
            "build",
            "--offline",
            "--wheel",
            "--python",
            sys.executable,
            "--out-dir",
            str(wheels),
            str(ROOT),
        ],
        cwd=outside,
        env=env,
    )
    (wheel,) = wheels.glob("*.whl")
    venv = outside / "venv"
    _run(["uv", "venv", "--offline", "--python", sys.executable, str(venv)], cwd=outside, env=env)
    python = venv / "bin/python"
    # Install the unchanged locked runtime from the private cache; unpinned registry
    # resolution is unnecessary and can lack offline metadata even with cached artifacts.
    locked_env = {**env, "UV_PROJECT_ENVIRONMENT": str(venv)}
    _run(
        [
            "uv",
            "sync",
            "--project",
            str(ROOT),
            "--frozen",
            "--offline",
            "--no-progress",
            "--no-dev",
            "--python",
            sys.executable,
        ],
        cwd=outside,
        env=locked_env,
    )
    _run(
        [
            "uv",
            "pip",
            "install",
            "--offline",
            "--no-deps",
            "--reinstall",
            "--python",
            str(python),
            str(wheel),
        ],
        cwd=outside,
        env=env,
    )
    return outside, env, wheel, python, venv / "bin/mayacraft"


def test_installed_console_help_outside_checkout_without_pythonpath(installed):
    outside, env, _, python, console = installed
    result = _run([str(console), "--help"], cwd=outside, env=env)
    assert "--config PATH" in result.stdout
    assert "serve" in result.stdout and "eval" in result.stdout
    result = _run(
        [
            str(python),
            "-c",
            textwrap.dedent("""
        import importlib.metadata, pathlib, sys
        import mayacraft.cli.main as main
        assert pathlib.Path(main.__file__).is_relative_to(pathlib.Path(sys.prefix))
        entry, = [e for e in importlib.metadata.distribution('mayacraft').entry_points
                  if e.name == 'mayacraft']
        assert entry.load() is main.main
        print(main.__file__)
    """),
        ],
        cwd=outside,
        env=env,
    )
    assert str(ROOT) not in result.stdout
