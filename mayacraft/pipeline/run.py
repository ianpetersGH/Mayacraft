"""Stage run: executes build.py in a subprocess with limits -> canvas.npz."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import threading
from pathlib import Path
from typing import BinaryIO

from mayacraft.paths import BUILD_SCRIPT, CANVAS, RUN_LOG, build_attempt
from mayacraft.pipeline.context import JobContext

HEAD = 983_040  # run.log keeps the first HEAD bytes of output ...
TAIL = 65_536  # ... and the last TAIL bytes, with a marker for what was dropped between.


def run(ctx: JobContext) -> None:
    """Save the attempt and run build.py with configured limits, writing canvas.npz and run.log."""
    job_dir = ctx.job_dir.absolute()
    _keep_attempt(job_dir)
    canvas = job_dir / CANVAS
    canvas.unlink(missing_ok=True)
    with (job_dir / RUN_LOG).open("wb", buffering=0) as log:
        try:
            proc = subprocess.Popen(
                [sys.executable, "-m", "mayacraft.sdk.runner", str(job_dir)],
                cwd=job_dir,
                env=_runner_env(ctx),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except BaseException as failure:
            log.write(f"Runner launch failed: {type(failure).__name__}: {failure}\n".encode())
            raise
        _wait(proc, log, ctx.config.app.script_timeout_s)
    if not canvas.is_file():
        raise RuntimeError("runner did not save a new canvas; see run.log")


def _wait(proc: subprocess.Popen, log: BinaryIO, timeout: float) -> None:
    """Drain output into log while waiting; kill the group on timeout, error or straggling."""
    reader = threading.Thread(target=_drain, args=(proc.stdout, log), daemon=True)
    reader.start()
    try:
        code = proc.wait(timeout=timeout)
    finally:
        _kill_group(proc)  # timeout, interrupt, or descendants still holding the pipe
        proc.wait()
        reader.join(timeout=5)
    if code:
        raise subprocess.CalledProcessError(code, proc.args)


def _kill_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass  # already gone


def _drain(pipe: BinaryIO, log: BinaryIO) -> None:
    """Copy pipe to log: the first HEAD bytes live, then only the last TAIL bytes at EOF."""
    kept, dropped, tail = 0, 0, bytearray()
    with pipe:
        for chunk in iter(lambda: pipe.read1(65_536), b""):
            room = HEAD - kept
            if room > 0:
                log.write(chunk[:room])
                kept += min(room, len(chunk))
                chunk = chunk[room:]
            tail += chunk
            if len(tail) > TAIL:
                dropped += len(tail) - TAIL
                del tail[:-TAIL]
    if dropped:
        log.write(f"\n[... {dropped} bytes of output dropped ...]\n".encode())
    log.write(bytes(tail))


def _keep_attempt(job_dir: Path) -> None:
    numbers = (p.stem.removeprefix("build.") for p in job_dir.glob("build.*.py"))
    attempt = max((int(n) for n in numbers if n.isdecimal()), default=0) + 1
    shutil.copyfile(job_dir / BUILD_SCRIPT, build_attempt(job_dir, attempt))


def _runner_env(ctx: JobContext) -> dict[str, str]:
    # Explicit allowlist: no parent tokens, app settings, Docker or Codex environment.
    return dict(
        PATH="/usr/bin:/bin",
        LANG="C.UTF-8",
        PYTHONPATH=str(Path(__file__).resolve().parents[2]),
        PYTHONSAFEPATH="1",
        PYTHONNOUSERSITE="1",
        PYTHONUNBUFFERED="1",
        MAYACRAFT_RUNNER_MEMORY_BYTES=str(ctx.config.limits.script_memory_bytes),
        # Avoid NumPy reserving many thread stacks before the memory limit is applied.
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
    )
