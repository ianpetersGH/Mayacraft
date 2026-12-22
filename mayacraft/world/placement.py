"""Placement: maps canvas-local coordinates to world origin and spawn (new, add, natural)."""

from dataclasses import dataclass

import numpy as np

from mayacraft.models import BBox, Brief, Vec3, WorldMeta
from mayacraft.sdk.canvas import Y_OFFSET, Canvas
from mayacraft.world.basemaps import get_basemap


@dataclass(frozen=True)
class Placement:
    """World coordinates for a build. Example: `place_new(canvas, brief).spawn`."""

    origin: Vec3
    spawn: Vec3
    face: Vec3
    bbox: BBox


def _centred(canvas: Canvas, surface_y: int) -> Vec3:
    return (-(canvas.width // 2), surface_y, -(canvas.depth // 2))


def place_new(canvas: Canvas, brief: Brief) -> Placement:
    """Centre a new build on its basemap. Example: `place_new(canvas, brief)`."""
    basemap = get_basemap(brief.basemap)
    origin = _centred(canvas, basemap.surface_y)
    return _place(canvas, brief, origin, basemap.water_depth)


def place_add(canvas: Canvas, brief: Brief, previous: WorldMeta) -> Placement:
    """Place east of the previous build, or centred on the basemap when there is no build yet."""
    basemap = get_basemap(previous.basemap)
    if previous.bbox is None:
        origin = _centred(canvas, basemap.surface_y)
    else:
        x, z = previous.bbox.max[0] + 16, previous.bbox.min[2]
        origin = (int(x), int(basemap.surface_y), int(z))
    return _place(canvas, brief, origin, basemap.water_depth)


def place_at(canvas: Canvas, brief: Brief, origin: Vec3, water_depth: int = 0) -> Placement:
    """Place canvas (0, 0, 0) at the given world origin, with spawn and facing from the brief."""
    return _place(canvas, brief, origin, water_depth)


def _place(canvas: Canvas, brief: Brief, origin: Vec3, water_depth: int) -> Placement:
    x = int(min(max(brief.spawn.x, 0), canvas.width - 1))
    z = int(min(max(brief.spawn.z, 0), canvas.depth - 1))
    y = _spawn_y(canvas, x, z, water_depth)
    spawn = _translate(origin, (x, y, z))
    face = _translate(origin, (canvas.width // 2, y, canvas.depth // 2))
    return Placement(origin, spawn, face, _bbox(canvas, origin))


def _cell(canvas: Canvas, x: int, y: int, z: int, water_depth: int) -> str:
    if y < -Y_OFFSET:
        return "SOLID"
    if y >= canvas.height:
        return "WATER" if y < water_depth else "FREE"
    value = int(canvas.voxels[x, y + Y_OFFSET, z])
    if not value:
        if y < 0:
            return "SOLID"
        return "WATER" if y < water_depth else "FREE"
    # The merged palette's fluid blocks are water and lava; states do not change their class.
    name = canvas.blocks[value].partition("[")[0]
    return {"air": "FREE", "water": "WATER", "lava": "BLOCKED"}.get(name, "SOLID")


def _spawn_y(canvas: Canvas, x: int, z: int, water_depth: int) -> int:
    def cell(y: int) -> str:
        return _cell(canvas, x, y, z, water_depth)

    def standable(y: int) -> bool:
        return cell(y) == cell(y + 1) == "FREE" and cell(y - 1) in ("SOLID", "WATER")

    if standable(0):
        return 0
    if cell(0) == cell(1) == cell(-1) == "FREE":
        bottom = 0
        while cell(bottom - 1) == "FREE":
            bottom -= 1
        if cell(bottom - 1) in ("SOLID", "WATER"):
            return bottom
    height = max(canvas.height, water_depth)
    for y in range(1, height + 1):
        if standable(y):
            return y
    return int(height)


def _translate(origin: Vec3, local: Vec3) -> Vec3:
    return (int(origin[0] + local[0]), int(origin[1] + local[1]), int(origin[2] + local[2]))


def _bbox(canvas: Canvas, origin: Vec3) -> BBox:
    non_air = np.array([bool(b) and b.partition("[")[0] != "air" for b in canvas.blocks])
    axes = np.nonzero(non_air[canvas.voxels])
    if not axes[0].size:
        return BBox(origin, _translate(origin, (canvas.width - 1, 0, canvas.depth - 1)))
    lo = (int(axes[0].min()), int(axes[1].min()) - Y_OFFSET, int(axes[2].min()))
    hi = (int(axes[0].max()), int(axes[1].max()) - Y_OFFSET, int(axes[2].max()))
    return BBox(_translate(origin, lo), _translate(origin, hi))
