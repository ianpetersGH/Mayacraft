"""Job runner: runs the stages in order for one job and emits events."""

from __future__ import annotations

from mayacraft.errors import FAILED_MESSAGE, describe
from mayacraft.pipeline import change, check, design, export, plan, publish, repair
from mayacraft.pipeline.context import JobContext
from mayacraft.providers.base import ProviderError

STAGES = ("plan", "design", "run", "check", "export", "publish")


def run_job(
    ctx: JobContext,
    start: str = "plan",
    stop: str | None = None,
    *,
    controller=None,
) -> None:
    """Run an inclusive stage range and emit a terminal event, e.g. run_job(ctx, "run", "check")."""
    stage = "job"
    try:
        stages = _stage_range(start, stop)
        ctx.source = change.source(ctx) if ctx.request.mode == "change" else None
        ctx.export_mode = ctx.request.mode
        if ctx.source is not None:
            ctx.export_mode = "add" if ctx.source.world.parent_world_id is not None else "new"
        for stage in stages:
            _run_stage(ctx, stage, controller)
    except Exception as error:
        ctx.emit(
            "job",
            "failed",
            _failure_message(stage, error),
            {"stage": stage, "error": describe(error, 2000)},
        )
        raise
    ctx.emit("job", "done", "Your build is ready!", {"stages": list(stages)})


def _stage_range(start: str, stop: str | None) -> tuple[str, ...]:
    end = "publish" if stop is None else stop
    if start not in STAGES or end not in STAGES:
        raise ValueError(f"unknown stage range: {start!r} to {end!r}")
    first, last = STAGES.index(start), STAGES.index(end)
    if first > last:
        raise ValueError(f"stage range is reversed: {start!r} to {end!r}")
    return STAGES[first : last + 1]


def _run_stage(ctx: JobContext, stage: str, controller) -> None:
    if stage == "design":
        ctx.emit("design", "started", "Drawing the plans")
        design.run(ctx)
        ctx.emit("design", "done", "Plans ready")
    elif stage == "run":
        ctx.emit("run", "started", "Building with blocks")
        repair.build_with_repair(ctx)
        ctx.emit("run", "done", "Build script ran")
    elif stage == "export":
        export.run(ctx, controller=controller)
    elif stage == "publish":
        publish.run(ctx, controller=controller)
    else:
        {"plan": plan, "check": check}[stage].run(ctx)


def _failure_message(stage: str, error: Exception) -> str:
    if isinstance(error, ProviderError):
        return "The builder's brain isn't answering right now. Please try again later."
    if isinstance(error, (repair.RepairExhausted, check.CheckFailed)):
        return "I couldn't build that one. Try describing it a little differently."
    if isinstance(error, TimeoutError):
        return "That took too long. Let's try something a bit smaller."
    if stage in ("export", "publish"):
        return "I built it, but couldn't open the world. A grown-up can check the server."
    return FAILED_MESSAGE
