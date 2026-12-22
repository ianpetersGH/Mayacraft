"""Export bundle: writes the canvas voxels and resolved-palette manifest for the exporter."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from mayacraft.models import Vec3
from mayacraft.palette import Palette, load_palette
from mayacraft.paths import MANIFEST, VOXELS
from mayacraft.sdk.canvas import Y_OFFSET, Canvas


def write_bundle(
    canvas: Canvas,
    directory: Path | str,
    *,
    origin: Vec3,
    basemap: str,
    ground: dict[str, Any] | None = None,
    palette: Palette | None = None,
) -> Path:
    """Write a format-1 bundle and return its directory; origin locates canvas (0, 0, 0).

    Ground uses exporter/FORMAT.md; None requires existing chunks. Reject placed cells outside
    world y [-64, 320). Preserve palette indices, including zero for untouched cells.
    """
    _check_world_y(canvas, origin)
    palette = palette if palette is not None else load_palette()
    manifest = {
        "format": 1,
        "width": canvas.width,
        "height": canvas.height,
        "depth": canvas.depth,
        "y_offset": Y_OFFSET,
        "origin": list(origin),
        "basemap": basemap,
        "ground": ground,
        "palette": [None, *(_entry(block, palette) for block in canvas.blocks[1:])],
    }
    output = Path(directory)
    output.mkdir(parents=True, exist_ok=True)
    (output / VOXELS).write_bytes(canvas.voxels.astype("<u2", copy=False).tobytes(order="C"))
    (output / MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return output


def _check_world_y(canvas: Canvas, origin: Vec3) -> None:
    rows = np.flatnonzero(np.any(canvas.voxels != 0, axis=(0, 2)))
    if rows.size and (
        origin[1] + int(rows[0]) - Y_OFFSET < -64 or origin[1] + int(rows[-1]) - Y_OFFSET >= 320
    ):
        raise ValueError("nonzero canvas cells must be within world y [-64, 320)")


def _entry(block: str, palette: Palette) -> dict[str, Any]:
    if block == "air":
        return {"id": block, "name": "minecraft:air", "states": {}}
    name, states = palette.resolve(block)
    entry: dict[str, Any] = {"id": block, "name": name, "states": states}
    nbt = palette.nbt(block)
    if nbt:
        entry["nbt"] = nbt
    return entry
