"""World preview: draws a natural world's top-down map the first time the server loads it."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from mayacraft import paths
from mayacraft.config import Config
from mayacraft.pipeline.natural import generate_and_copy
from mayacraft.render.worldmap import render_map
from mayacraft.server.base import ServerController
from mayacraft.world.basemaps import NATURAL
from mayacraft.world.exporter import Exporter
from mayacraft.world.leveldat import level_spawn
from mayacraft.world.library import WorldLibrary

RADIUS = 64  # blocks drawn on each side of the spawn


def draw_map(config: Config, world_id: str, server: ServerController) -> bool:
    """Generate a missing preview for the active natural world; return whether one was drawn."""
    world = paths.world_dir(config.app.data_dir, world_id)
    meta = WorldLibrary(config.app.data_dir).metadata(world_id)
    if meta.basemap != NATURAL or (world / paths.PREVIEW).exists():
        return False
    spawn = level_spawn(world)
    x, z = (spawn[0], spawn[2]) if spawn is not None else (0, 0)
    area = (x - RADIUS, z - RADIUS, x + RADIUS - 1, z + RADIUS - 1)
    exporter = Exporter(config.world.exporter)
    with TemporaryDirectory(prefix="mayacraft-map-") as temporary:
        report = generate_and_copy(server, Path(temporary) / "world", area, exporter)
    render_map(report, area, world / paths.PREVIEW)
    return True
