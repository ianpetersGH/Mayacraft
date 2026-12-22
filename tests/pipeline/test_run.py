"""Run stage tests: real offline subprocess success, failures and attempt retention."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from mayacraft.config import AppConfig, Config, LimitsConfig
from mayacraft.paths import BRIEF, BUILD_SCRIPT, CANVAS, RUN_LOG, build_attempt
from mayacraft.pipeline.context import JobContext
from mayacraft.pipeline.run import run
from mayacraft.sdk.canvas import Canvas

SCRIPTS = Path(__file__).parents[1] / "fixtures" / "scripts"
REAL_POPEN = subprocess.Popen


@pytest.fixture(autouse=True)
def run_inputs(ctx):
    tmp_path = ctx.job_dir
    brief = {"footprint": {"w": 3, "d": 4, "h": 5}, "seed": 7}
    (tmp_path / BRIEF).write_text(json.dumps(brief))
    shutil.copyfile(SCRIPTS / "success.py", tmp_path / BUILD_SCRIPT)
    config = Config(app=AppConfig(script_timeout_s=5))
    ctx.config = config


def test_success_and_repeated_runs_use_fresh_processes(ctx: JobContext):
    for attempt in (1, 2):
        run(ctx)
        canvas = Canvas.load(ctx.job_dir / CANVAS)
        assert (canvas.width, canvas.depth, canvas.height) == (3, 4, 5)
        assert canvas.get(1, 0, 2) == "stone"
        log = (ctx.job_dir / RUN_LOG).read_text()
        assert "build stdout: call 1, seed 7\n" in log
        assert "call 2" not in log
        assert (
            build_attempt(ctx.job_dir, attempt).read_bytes()
            == (SCRIPTS / "success.py").read_bytes()
        )


def test_exception_is_logged_and_old_canvas_removed_then_retry_succeeds(ctx: JobContext):
    run(ctx)
    shutil.copyfile(SCRIPTS / "error.py", ctx.job_dir / BUILD_SCRIPT)
    with pytest.raises(subprocess.CalledProcessError):
        run(ctx)
    assert not (ctx.job_dir / CANVAS).exists()
    log = (ctx.job_dir / RUN_LOG).read_text()
    assert "before build error" in log
    assert "Traceback" in log
    assert "ValueError: fixture build error" in log
    assert build_attempt(ctx.job_dir, 2).read_bytes() == (SCRIPTS / "error.py").read_bytes()
    shutil.copyfile(SCRIPTS / "success.py", ctx.job_dir / BUILD_SCRIPT)
    run(ctx)
    assert build_attempt(ctx.job_dir, 3).read_bytes() == (SCRIPTS / "success.py").read_bytes()
    assert Canvas.load(ctx.job_dir / CANVAS).get(1, 0, 2) == "stone"


def test_infinite_script_times_out_and_is_retained(ctx: JobContext):
    ctx.config = Config(app=AppConfig(script_timeout_s=1))
    shutil.copyfile(SCRIPTS / "infinite.py", ctx.job_dir / BUILD_SCRIPT)
    with pytest.raises(subprocess.TimeoutExpired):
        run(ctx)
    assert "before infinite loop" in (ctx.job_dir / RUN_LOG).read_text()
    assert build_attempt(ctx.job_dir, 1).read_bytes() == (SCRIPTS / "infinite.py").read_bytes()
    assert not (ctx.job_dir / CANVAS).exists()


@pytest.mark.skipif(sys.platform == "darwin", reason="Darwin does not reliably enforce RLIMIT_AS")
def test_memory_limit_rejects_large_allocation_after_normal_runtime(ctx: JobContext):
    # One thread avoids NumPy thread-stack reservations; 512 MiB fits the runtime,
    # while the fixture's single one-GiB allocation exceeds the cap deterministically.
    ctx.config = Config(
        app=AppConfig(script_timeout_s=5),
        limits=LimitsConfig(script_memory_bytes=512 * 1024**2),
    )
    run(ctx)
    shutil.copyfile(SCRIPTS / "overallocate.py", ctx.job_dir / BUILD_SCRIPT)
    with pytest.raises(subprocess.CalledProcessError):
        run(ctx)
    assert "MemoryError" in (ctx.job_dir / RUN_LOG).read_text()
    assert "before over-allocation" in (ctx.job_dir / RUN_LOG).read_text()
    assert build_attempt(ctx.job_dir, 2).read_bytes() == (SCRIPTS / "overallocate.py").read_bytes()
    assert not (ctx.job_dir / CANVAS).exists()


def test_zero_exit_cannot_reuse_old_canvas(ctx: JobContext):
    run(ctx)
    (ctx.job_dir / BUILD_SCRIPT).write_text("raise SystemExit(0)\n")
    with pytest.raises(RuntimeError, match="did not save a new canvas"):
        run(ctx)
    assert not (ctx.job_dir / CANVAS).exists()
    assert build_attempt(ctx.job_dir, 2).read_text() == "raise SystemExit(0)\n"


def test_runner_environment_uses_package_only_and_job_cwd(ctx: JobContext, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "/unrelated/package")

    def execute(command, **kwargs):
        assert command == [sys.executable, "-m", "mayacraft.sdk.runner", str(ctx.job_dir)]
        assert kwargs["cwd"] == ctx.job_dir
        assert kwargs["env"]["PYTHONPATH"] == str(Path(__file__).parents[2])
        assert kwargs["env"]["MAYACRAFT_RUNNER_MEMORY_BYTES"] == str(3 * 1024**3)
        assert kwargs["start_new_session"] is True
        assert kwargs["stderr"] == subprocess.STDOUT
        assert kwargs["stdout"] == subprocess.PIPE
        Canvas(3, 4, 5).save(ctx.job_dir / CANVAS)
        return REAL_POPEN([sys.executable, "-c", "pass"], stdout=subprocess.PIPE)

    monkeypatch.setattr(subprocess, "Popen", execute)
    run(ctx)
    assert (ctx.job_dir / RUN_LOG).read_bytes() == b""


def test_long_output_keeps_head_and_tail(ctx: JobContext):
    from mayacraft.pipeline.run import HEAD, TAIL

    (ctx.job_dir / BUILD_SCRIPT).write_text(
        "import sys\n"
        "def build(canvas, brief):\n"
        f"    sys.stdout.write('a' * {HEAD} + 'b' * {3 * TAIL} + 'c' * {TAIL})\n"
        "    raise ValueError('fixture end')\n"
    )
    with pytest.raises(subprocess.CalledProcessError):
        run(ctx)
    log = (ctx.job_dir / RUN_LOG).read_bytes()
    assert log[:HEAD].count(b"a") > HEAD - 200  # the runner may print one line first
    assert b"bytes of output dropped" in log
    assert b"ValueError: fixture end" in log[-TAIL:]
    assert len(log) < HEAD + TAIL + 100


def test_attempt_numbering_keeps_existing_scripts(ctx: JobContext):
    build_attempt(ctx.job_dir, 3).write_text("previous attempt")
    (ctx.job_dir / "build.bad.py").write_text("unrelated")
    run(ctx)
    assert build_attempt(ctx.job_dir, 3).read_text() == "previous attempt"
    assert build_attempt(ctx.job_dir, 4).read_bytes() == (SCRIPTS / "success.py").read_bytes()


REAL_POPEN = subprocess.Popen


def _wait_for(predicate):
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    pytest.fail("fixture synchronization timed out")


def _descendant_script(mode):
    child = (
        "import os,pathlib,time; "
        "pathlib.Path('descendant.pid').write_text(str(os.getpid())); time.sleep(30)"
    )
    finish = {
        "success": "canvas.set(0, 0, 0, 'stone')",
        "failure": "raise ValueError('fixture descendant failure')",
        "timeout": "time.sleep(30)",
        "interrupt": "time.sleep(30)",
    }[mode]
    return f"""
import os, pathlib, subprocess, sys, time
def build(canvas, brief):
    subprocess.Popen([sys.executable, '-c', {child!r}])
    deadline = time.monotonic() + 2
    while not pathlib.Path('descendant.pid').exists():
        if time.monotonic() > deadline:
            raise RuntimeError('fixture child not ready')
        time.sleep(0.01)
    print('descendant ready', flush=True)
    {finish}
"""


def _interrupt_on_ready(ctx, monkeypatch):
    wait = subprocess.Popen.wait

    def interrupted(proc, timeout=None):
        if timeout is not None:
            _wait_for(lambda: "descendant ready" in (ctx.job_dir / RUN_LOG).read_text())
            raise KeyboardInterrupt("fixture interruption")
        return wait(proc)

    monkeypatch.setattr(subprocess.Popen, "wait", interrupted)


def _gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


@pytest.mark.parametrize("mode", ["success", "failure", "timeout", "interrupt"])
def test_descendants_stop_on_every_exit(ctx, monkeypatch, mode):
    pid_file = ctx.job_dir / "descendant.pid"
    (ctx.job_dir / BUILD_SCRIPT).write_text(_descendant_script(mode))
    if mode == "timeout":
        ctx.config = Config(app=AppConfig(script_timeout_s=0.6))
    if mode == "interrupt":
        _interrupt_on_ready(ctx, monkeypatch)
    expected = {
        "failure": subprocess.CalledProcessError,
        "timeout": subprocess.TimeoutExpired,
        "interrupt": KeyboardInterrupt,
    }
    started = time.monotonic()
    if mode == "success":
        run(ctx)
        assert (ctx.job_dir / CANVAS).is_file()
    else:
        with pytest.raises(expected[mode]):
            run(ctx)
    assert time.monotonic() - started < 5  # the descendant's open pipe did not hold run()
    _wait_for(lambda: _gone(int(pid_file.read_text())))
    assert "descendant ready" in (ctx.job_dir / RUN_LOG).read_text()
    if mode == "failure":
        assert "ValueError: fixture descendant failure" in (ctx.job_dir / RUN_LOG).read_text()


def test_child_environment_excludes_parent_secrets(ctx, monkeypatch):
    secrets = {
        "OPENAI_API_KEY": "fixture-auth",
        "ANTHROPIC_API_KEY": "fixture-auth",
        "AWS_SECRET_ACCESS_KEY": "fixture-auth",
        "CODEX_HOME": "/fixture/credentials",
        "DOCKER_HOST": "fixture-docker",
        "DOCKER_CONFIG": "/fixture/docker",
        "MAYACRAFT_APP__DATA_DIR": "/fixture/app-data",
        "PARENT_SENTINEL": "fixture-parent",
        "PYTHONPATH": "/fixture/parent-package",
    }
    for name, value in secrets.items():
        monkeypatch.setenv(name, value)
    (ctx.job_dir / BUILD_SCRIPT).write_text("""
import json, os, pathlib
def build(canvas, brief):
    pathlib.Path('child-env.json').write_text(json.dumps(dict(os.environ)))
    canvas.set(0, 0, 0, 'stone')
""")
    run(ctx)
    env = json.loads((ctx.job_dir / "child-env.json").read_text())
    assert all(name not in env for name in secrets if name != "PYTHONPATH")
    assert env["PYTHONPATH"] == str(Path(__file__).resolve().parents[2])
    assert env["PATH"] == "/usr/bin:/bin"
    assert env["MAYACRAFT_RUNNER_MEMORY_BYTES"] == str(3 * 1024**3)
    assert all(
        env[name] == "1"
        for name in (
            "PYTHONSAFEPATH",
            "PYTHONNOUSERSITE",
            "PYTHONUNBUFFERED",
            "OPENBLAS_NUM_THREADS",
            "OMP_NUM_THREADS",
            "MKL_NUM_THREADS",
        )
    )
