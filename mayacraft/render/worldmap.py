"""World map: a top-down PNG of terrain from a `heights` report, coloured by block, hill-shaded."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from mayacraft.palette import Palette, load_palette

SIZE = 512
MISSING = (242, 246, 250)  # columns the world does not have yet, as the preview background
# Name fragments for blocks the palette lacks, first match wins; otherwise grey.
_FALLBACK = (
    ("water", (63, 118, 228)), ("ice", (160, 190, 250)), ("snow", (240, 246, 250)),
    ("leaves", (60, 120, 40)), ("grass", (95, 159, 53)), ("fern", (80, 140, 50)),
    ("log", (102, 81, 50)), ("sand", (219, 207, 163)), ("dirt", (134, 96, 67)),
    ("mud", (60, 57, 61)), ("podzol", (91, 63, 24)), ("terracotta", (152, 94, 67)),
    ("clay", (160, 166, 179)), ("lava", (207, 92, 20)), ("flower", (180, 160, 60)),
)  # fmt: skip


def render_map(
    report: dict[str, Any], area: tuple[int, int, int, int], path: Path | str,
    palette: Palette | None = None,
) -> Path:  # fmt: skip
    """Write a north-up, hill-shaded map of area from a heights report; return its path."""
    x0, z0, x1, z1 = area
    width, depth = x1 - x0 + 1, z1 - z0 + 1
    colours = np.tile(np.array(MISSING, np.float64), (width, depth, 1))
    heights = np.full((width, depth), np.nan)
    table = _colours(palette if palette is not None else load_palette())
    for x, z, top_y, top_name, *_ in report["columns"]:
        colours[x - x0, z - z0] = table.get(top_name) or _fallback(top_name)
        heights[x - x0, z - z0] = top_y
    step = heights - np.pad(heights, ((1, 0), (1, 0)), mode="edge")[:-1, :-1]
    shade = 1 + np.clip(np.nan_to_num(step) * 0.06, -0.3, 0.3)
    rgb = np.clip(colours * shade[..., None], 0, 255).astype(np.uint8)
    image = Image.fromarray(rgb.transpose(1, 0, 2), "RGB")  # rows are z: north up
    output = Path(path)
    image.resize((SIZE, SIZE), Image.Resampling.NEAREST).save(output, "PNG")
    return output


def _colours(palette: Palette) -> dict[str, tuple[int, int, int]]:
    table: dict[str, tuple[int, int, int]] = {}
    for entry in palette:
        if entry.color is not None:
            table.setdefault(entry.bedrock, entry.color)
    return table


def _fallback(name: str) -> tuple[int, int, int]:
    return next((colour for part, colour in _FALLBACK if part in name), (128, 128, 128))
