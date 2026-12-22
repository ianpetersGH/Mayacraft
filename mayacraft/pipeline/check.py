"""Stage check: runs validators and the preview -> report.json, preview.png."""

from __future__ import annotations

import json

import numpy as np
from PIL import Image

from mayacraft.models import Brief
from mayacraft.palette import Palette, load_palette
from mayacraft.paths import BRIEF, CANVAS, PREVIEW, REPORT
from mayacraft.pipeline.context import JobContext
from mayacraft.pipeline.validators import _air, validate
from mayacraft.render.preview import render_preview
from mayacraft.sdk.canvas import Canvas


class CheckFailed(RuntimeError):
    """A rejected canvas and its saved report; e.g. ``CheckFailed(report)``."""

    def __init__(self, report: dict) -> None:
        super().__init__("Canvas validation failed; see report.json")
        self.report = report


def run(ctx: JobContext) -> None:
    """Save validation and preview, raising on failures; e.g. ``run(ctx)``."""
    ctx.emit("check", "started", "Checking canvas")
    canvas = Canvas.load(ctx.job_dir / CANVAS)
    brief = Brief.from_dict(json.loads((ctx.job_dir / BRIEF).read_text()))
    palette = load_palette()
    findings = validate(canvas, brief, palette, ctx.config.limits)
    status = "fail" if any(f.level == "fail" for f in findings) else "warn" if findings else "pass"
    counts = np.bincount(canvas.voxels.ravel(), minlength=len(canvas.blocks))
    used = [i for i, b in enumerate(canvas.blocks) if i and counts[i] and not _air(b, palette)]
    report = {
        "status": status,
        "blocks": {"non_air": sum(int(counts[i]) for i in used), "distinct": len(used)},
        "canvas": {
            "width": canvas.width,
            "depth": canvas.depth,
            "height": canvas.height,
            "clipped": canvas.clipped,
        },
        "findings": [finding.to_dict() for finding in findings],
    }
    (ctx.job_dir / REPORT).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    _preview(ctx, canvas, palette)
    ctx.emit("check", "failed" if status == "fail" else "done", f"Canvas check: {status}", report)
    if status == "fail":
        raise CheckFailed(report)


def _preview(ctx: JobContext, canvas: Canvas, palette: Palette) -> None:
    # Render rejected ids as stone in a copy; the original canvas remains intact.
    preview = Canvas(canvas.width, canvas.depth, canvas.height)
    preview.voxels = canvas.voxels.copy()
    preview.blocks = list(canvas.blocks)
    for value, block in enumerate(preview.blocks[1:], 1):
        try:
            palette.resolve(block)
        except ValueError:
            preview.blocks[value] = "stone"
    path = ctx.job_dir / PREVIEW
    render_preview(preview, path, palette)
    px = ctx.config.limits.preview_px
    with Image.open(path) as image:
        if image.size != (px, px):
            resized = image.resize((px, px), Image.Resampling.LANCZOS)
            resized.save(path, format="PNG")
