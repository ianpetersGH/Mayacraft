"""Natural add: generates terrain, chooses a build site and levels its pad."""

from __future__ import annotations

import dataclasses
import shutil
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from mayacraft.models import BBox, Brief, WorldMeta
from mayacraft.sdk.canvas import Canvas
from mayacraft.server.area import load_area
from mayacraft.server.base import ServerController
from mayacraft.server.position import player_position
from mayacraft.world.basemaps import NATURAL
from mayacraft.world.bundle import write_bundle
from mayacraft.world.exporter import Exporter
from mayacraft.world.leveldat import level_spawn
from mayacraft.world.pad import pad_canvas
from mayacraft.world.placement import Placement, place_at
from mayacraft.world.site import NOT_GROUND, Terrain, choose_site, pad_level

MARGIN = 6  # blocks of slope between the pad and the natural ground
SEARCH = 48  # blocks searched around the near point, beyond the footprint and margin
GAP = 4  # blocks kept clear around earlier builds
WORLD_TOP = 320  # first y above the overworld


def near_point(
    controller: ServerController | None, world: Path, parent: WorldMeta
) -> tuple[int, int]:
    """Search near the first player online, else the builds centre, world spawn, or (0, 0)."""
    if controller is not None:
        found = player_position(controller.send_command, controller.logs_since)
        if found is not None:
            return found[0], found[2]
    if parent.bbox is not None:
        return (parent.bbox.min[0] + parent.bbox.max[0]) // 2, (
            parent.bbox.min[2] + parent.bbox.max[2]
        ) // 2
    spawn = level_spawn(world)
    return (spawn[0], spawn[2]) if spawn is not None else (0, 0)


def search_area(near: tuple[int, int], width: int, depth: int) -> tuple[int, int, int, int]:
    """The block area searched for a width x depth site around `near`, at most 1024 a side."""
    half_x = min(width // 2 + MARGIN + SEARCH, 511)
    half_z = min(depth // 2 + MARGIN + SEARCH, 511)
    return near[0] - half_x, near[1] - half_z, near[0] + half_x, near[1] + half_z


def generate_and_copy(
    controller: ServerController,
    dest: Path,
    area: tuple[int, int, int, int],
    exporter: Exporter,
    *,
    tries: int = 6,
    wait_s: float = 5.0,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Generate area and hot-copy to dest; return heights or raise RuntimeError after tries."""
    load_area(controller.send_command, controller.logs_since, area)
    for _ in range(tries):
        sleep(wait_s)
        controller.hot_copy(dest)
        report = exporter.heights(dest, area)
        if not report["missing_chunks"]:
            return report
        shutil.rmtree(dest)
    raise RuntimeError(f"the generated land {area} did not reach the world files")


def place(
    world: Path,
    exporter: Exporter,
    canvas: Canvas,
    brief: Brief,
    *,
    near: tuple[int, int],
    builds: BBox | None,
    pad_dir: Path,
) -> Placement:
    """Place near the given point, avoiding builds; write a pad or raise ValueError if none fits."""
    area = search_area(near, canvas.width, canvas.depth)
    terrain = _without(Terrain.read(exporter.heights(world, area, NOT_GROUND), area), builds)
    x, z = choose_site(terrain, canvas.width, canvas.depth, margin=MARGIN, near=near)
    level = pad_level(terrain, x, z, canvas.width, canvas.depth)
    if level + canvas.height > WORLD_TOP:
        raise ValueError(f"no room for a {canvas.height}-high build above y {level}")
    pad, origin = pad_canvas(terrain, x, z, canvas.width, canvas.depth, level, MARGIN)
    # No ground: every chunk of the pad and build exists already.
    bundle = write_bundle(pad, pad_dir, origin=origin, basemap=NATURAL)
    exporter.write(world, bundle)
    exporter.verify(world, bundle)
    return place_at(canvas, brief, (x, level, z))


def _without(terrain: Terrain, builds: BBox | None) -> Terrain:
    """Terrain with the earlier builds' box (plus GAP) marked unknown, so no site overlaps it."""
    if builds is None:
        return terrain
    known = terrain.known.copy()
    x0, x1 = builds.min[0] - GAP - terrain.x0, builds.max[0] + GAP + 1 - terrain.x0
    z0, z1 = builds.min[2] - GAP - terrain.z0, builds.max[2] + GAP + 1 - terrain.z0
    known[max(x0, 0) : max(x1, 0), max(z0, 0) : max(z1, 0)] = False
    return dataclasses.replace(terrain, known=known)
