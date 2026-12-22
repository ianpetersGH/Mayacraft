"""Canvas validators: the deterministic rules that pass, warn or fail a canvas."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal

import numpy as np

from mayacraft.config import LimitsConfig
from mayacraft.models import Brief
from mayacraft.palette import Palette, parse_id
from mayacraft.sdk.canvas import Y_OFFSET, Canvas


@dataclass(frozen=True)
class Finding:
    """One rule violation; e.g. ``Finding('non_empty', 'fail', 'Too small')``."""

    rule: str
    level: Literal["fail", "warn"]
    message: str
    count: int = 0
    examples: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        result = asdict(self)
        result["examples"] = list(self.examples)
        return result


def validate(canvas: Canvas, brief: Brief, palette: Palette, limits: LimitsConfig) -> list[Finding]:
    """Evaluate deterministic rules without I/O; e.g. ``validate(c, brief, palette, limits)``."""
    counts = np.bincount(canvas.voxels.ravel(), minlength=len(canvas.blocks))
    non_air = sum(int(counts[i]) for i, b in enumerate(canvas.blocks) if i and not _air(b, palette))
    findings = [
        _non_empty(canvas, non_air),
        _palette(canvas, palette, counts),
        _clipped(canvas, int(np.count_nonzero(canvas.voxels))),
        _max_blocks(non_air, limits),
        _unsupported(canvas, brief, palette),
    ]
    return [finding for finding in findings if finding is not None]


def _air(block: str, palette: Palette) -> bool:
    try:
        if parse_id(block).name == "air":
            return True
        return "air" in palette.get(block).tags
    except ValueError:
        return False


def _non_empty(canvas: Canvas, count: int) -> Finding | None:
    minimum = max(200, 0.02 * canvas.width * canvas.depth)
    if count < minimum:
        return Finding(
            "non_empty", "fail", f"{count} non-air blocks; need at least {minimum:g}", count
        )
    return None


def _palette(canvas: Canvas, palette: Palette, counts: np.ndarray) -> Finding | None:
    offenders = []
    for value, block in enumerate(canvas.blocks[1:], 1):
        if not counts[value]:
            continue
        try:
            palette.resolve(block)
        except ValueError:
            offenders.append(block)
    if offenders:
        return Finding(
            "palette",
            "fail",
            "Block ids do not resolve in palette",
            len(offenders),
            tuple(sorted(offenders)[:10]),
        )
    return None


def _clipped(canvas: Canvas, touched: int) -> Finding | None:
    total = canvas.clipped + touched
    if total and canvas.clipped / total > 0.05:
        return Finding(
            "clipped", "warn", "More than 5% of cell writes were clipped", canvas.clipped
        )
    return None


def _max_blocks(count: int, limits: LimitsConfig) -> Finding | None:
    if count > limits.max_blocks:
        return Finding(
            "max_blocks", "fail", f"{count} blocks exceed limit {limits.max_blocks}", count
        )
    return None


def _unsupported(canvas: Canvas, brief: Brief, palette: Palette) -> Finding | None:
    names = {entry.id for tag in ("gravity", "needs_support") for entry in palette.by_tag(tag)}
    sensitive = np.array([bool(b) and _sensitive(b, palette, names) for b in canvas.blocks])
    air = np.array([bool(b) and _air(b, palette) for b in canvas.blocks])
    below = canvas.voxels[:, :-1, :]
    below_y = np.arange(below.shape[1]) - Y_OFFSET
    missing = air[below] | ((below == 0) & (below_y[None, :, None] >= 0))
    unsupported = sensitive[canvas.voxels[:, 1:, :]] & missing
    count = int(np.count_nonzero(unsupported))
    if count:
        examples = tuple(
            f"{x},{row + 1 - Y_OFFSET},{z}" for x, row, z in np.argwhere(unsupported)[:10]
        )
        return Finding("unsupported", "warn", "Blocks have no support below", count, examples)
    return None


def _sensitive(block: str, palette: Palette, names: set[str]) -> bool:
    try:
        palette.resolve(block)
        return parse_id(block).name in names
    except ValueError:
        return False
