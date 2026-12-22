"""Runner tests: brief handoff, memory limit ordering and the CLI entry point."""

import json
import resource
import shutil
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from mayacraft.paths import BRIEF, BUILD_SCRIPT, CANVAS
from mayacraft.sdk import runner
from mayacraft.sdk.canvas import Canvas

SCRIPTS = Path(__file__).parents[1] / "fixtures" / "scripts"


@pytest.fixture
def job(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    brief = {"footprint": {"w": 3, "d": 4, "h": 5}, "seed": 7, "notes": "keep me"}
    (tmp_path / BRIEF).write_text(json.dumps(brief))
    shutil.copyfile(SCRIPTS / "success.py", tmp_path / BUILD_SCRIPT)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(resource, "setrlimit", Mock())
    monkeypatch.setattr(resource, "getrlimit", lambda _: (resource.RLIM_INFINITY,) * 2)
    return tmp_path


def test_constructs_canvas_passes_full_brief_and_limits_before_module(job: Path, monkeypatch):
    def load_module(script):
        resource.setrlimit.assert_called_once_with(resource.RLIMIT_AS, (512, 512))
        assert script == str(job / BUILD_SCRIPT)

        def build(canvas, brief):
            assert (canvas.width, canvas.depth, canvas.height) == (3, 4, 5)
            assert brief == json.loads((job / BRIEF).read_text())
            canvas.set(1, 0, 2, "stone")

        return {"build": build}

    monkeypatch.setattr(runner.runpy, "run_path", load_module)
    runner.run(job, memory_bytes=512)
    assert Canvas.load(job / CANVAS).get(1, 0, 2) == "stone"


def test_respects_existing_hard_limit(job: Path, monkeypatch):
    monkeypatch.setattr(resource, "getrlimit", lambda _: (128, 256))
    runner.run(job, memory_bytes=512)
    resource.setrlimit.assert_called_once_with(resource.RLIMIT_AS, (256, 256))


def test_main_reads_memory_env_and_resolves_job_path(job: Path, monkeypatch):
    execute = Mock()
    monkeypatch.setattr(runner, "run", execute)
    monkeypatch.setattr(sys, "argv", ["runner", str(job)])
    monkeypatch.setenv("MAYACRAFT_RUNNER_MEMORY_BYTES", "512")
    runner.main()
    execute.assert_called_once_with(job.resolve(), 512)


def test_main_requires_one_job_argument(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["runner"])
    with pytest.raises(SystemExit, match="usage:"):
        runner.main()


def test_darwin_logs_unsupported_memory_limit(job: Path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "platform", "darwin")
    runner.run(job, 512)
    resource.setrlimit.assert_not_called()
    assert "Darwin does not reliably support RLIMIT_AS" in capsys.readouterr().err
