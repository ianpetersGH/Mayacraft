"""Repair loop: asks the LLM to fix build.py after a failed run or check."""

from __future__ import annotations

from collections import deque
from pathlib import Path

from mayacraft.paths import BRIEF, BUILD_SCRIPT, RUN_LOG
from mayacraft.pipeline import check, llm, run
from mayacraft.pipeline.context import JobContext
from mayacraft.pipeline.script_check import check_script
from mayacraft.sdk.reference import render_reference


class RepairExhausted(RuntimeError):
    """All build attempts failed; e.g. ``RepairExhausted(4, "empty canvas")``."""

    attempts: int
    last_failure: str

    def __init__(self, attempts: int, last_failure: str) -> None:
        self.attempts = attempts
        self.last_failure = last_failure
        super().__init__(f"Build failed after {attempts} attempts: {last_failure}")


def repair(ctx: JobContext, attempt: int, total: int, failure: str) -> None:
    """Replace build.py with one complete corrected module; e.g. ``repair(ctx, 2, 4, "bad")``."""
    script = ctx.job_dir / BUILD_SCRIPT
    prompt = llm.render_prompt(
        "repair",
        {
            "brief": (ctx.job_dir / BRIEF).read_text(encoding="utf-8"),
            "script": script.read_text(encoding="utf-8"),
            "failure": failure,
            "attempt": attempt,
            "total": total,
            "sdk_reference": render_reference(),
            "rules": llm.build_rules(),
        },
    )
    response = llm.complete(ctx, "repair", [{"role": "user", "content": prompt}])
    script.write_text(llm.extract_python(response), encoding="utf-8")


def build_with_repair(ctx: JobContext) -> None:
    """Run and validate, retaining scripts and allowing max_attempts LLM corrections."""
    total = 1 + ctx.config.app.max_attempts
    for attempt in range(1, total + 1):
        failure = _failure(ctx)
        if failure is None:
            return
        if attempt == total:
            raise RepairExhausted(attempt, failure)
        ctx.emit(
            "run",
            "progress",
            f"attempt {attempt + 1}/{total}",
            {"attempt": attempt + 1, "total": total},
        )
        repair(ctx, attempt + 1, total, failure)


def _failure(ctx: JobContext) -> str | None:
    issues = check_script((ctx.job_dir / BUILD_SCRIPT).read_text(encoding="utf-8"))
    if issues:
        # Executed attempts are retained by run.run; static rejections never reach it.
        run._keep_attempt(ctx.job_dir)
        return "\n".join(issue.message for issue in issues)
    try:
        run.run(ctx)
    except Exception as error:
        tail = log_tail(ctx.job_dir)
        return f"{error}\n{tail}" if tail else str(error)
    try:
        check.run(ctx)
    except check.CheckFailed as error:
        return "\n".join(
            finding["message"] for finding in error.report["findings"] if finding["level"] == "fail"
        )
    return None


def log_tail(job_dir: Path) -> str:
    """The last 60 lines of run.log, or "". Example: ``log_tail(Path("job"))``."""
    try:
        with (job_dir / RUN_LOG).open(encoding="utf-8", errors="replace") as log:
            return "".join(deque(log, maxlen=60))
    except OSError:
        return ""
