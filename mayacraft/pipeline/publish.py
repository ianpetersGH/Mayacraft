"""Stage publish: switches the active world and restarts the server."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mayacraft.config import Config
from mayacraft.errors import describe
from mayacraft.models import EventStatus, WorldRecord
from mayacraft.pipeline import world_preview
from mayacraft.pipeline.context import JobContext
from mayacraft.server import animals, area
from mayacraft.server.base import ServerController, server_lock
from mayacraft.server.docker import DockerController
from mayacraft.server.version import bedrock_version
from mayacraft.world.basemaps import NATURAL
from mayacraft.world.library import WorldLibrary

_log = logging.getLogger(__name__)
Emit = Callable[[str, EventStatus, str, dict[str, Any] | None], None]


def run(ctx: JobContext, *, controller: ServerController | None = None) -> None:
    """Publish the library world named by the job dir; e.g. ``run(ctx)``."""
    server = controller if controller is not None else DockerController(ctx.config)
    activate(ctx.config, ctx.job_dir.name, controller=server, emit=ctx.emit)
    _bring_animals(ctx, server)


def _bring_animals(ctx: JobContext, server: ServerController) -> None:
    """Summon the build's animals once, after its world opened; failures only emit events."""
    wanted = WorldLibrary(ctx.config.app.data_dir).metadata(ctx.job_dir.name).animals
    if not wanted:
        return
    ctx.emit("publish", "progress", "Bringing in the animals", {"animals": len(wanted)})
    try:
        with server_lock():
            arrived = animals.summon(server.send_command, server.logs_since, wanted)
    except Exception as error:
        data = {"error": describe(error)}
        ctx.emit("publish", "progress", "The animals could not come", data)
        return
    ctx.emit("publish", "progress", f"{arrived} of {len(wanted)} animals arrived", None)


def activate(
    config: Config,
    world_id: str,
    *,
    controller: ServerController | None = None,
    emit: Emit | None = None,
) -> None:
    """Activate a library world under the server lock, attempting rollback on an Exception."""
    send = emit if emit is not None else _no_event
    try:
        send("publish", "started", "Opening your world", None)
        with server_lock():
            library = WorldLibrary(config.app.data_dir)
            record = library.get(world_id)
            server = controller if controller is not None else DockerController(config)
            previous, swapped = None, False
            try:
                server.stop(config.limits.server_stop_timeout_s)
                previous, swapped = library.swap_active(world_id), True
                _open(config, record, server, library, send)
            except Exception:
                _restore(config, server, library, previous, swapped)
                raise
    except Exception as error:
        send("publish", "failed", "Couldn't open your world", {"error": describe(error)})
        raise


def _restore(config: Config, server, library, previous: Path | None, swapped: bool) -> None:
    """Best effort: stop the new world, point the link back and start the previous one."""
    try:
        server.stop(config.limits.server_stop_timeout_s)
        if swapped:
            library.restore_active(previous)
        server.start()
    except Exception:
        _log.exception("publish recovery failed; the next start reconciles the active world")


def _open(config: Config, record: WorldRecord, server, library, send: Emit) -> None:
    world_id = record.id
    started = datetime.now(UTC).isoformat()
    server.start()
    server.wait_ready(config.limits.server_start_timeout_s)
    metadata = library.metadata(world_id)
    if metadata.basemap == NATURAL:
        _optional(send, "Could not clear old ticking areas", area.clear_areas, server.send_command)
    if metadata.settings is not None:
        # server.properties may override level.dat's difficulty on every start
        difficulty = f"difficulty {metadata.settings.difficulty}"
        _optional(send, "Could not set the difficulty", server.send_command, difficulty)
        if metadata.bedrock_version is None:
            version = (library, world_id, server, started)
            _optional(send, "Could not note the Bedrock version", _record_version, *version)
        draw = (config, world_id, server, send)
        _optional(send, "Could not draw a map of your world", _draw_map, *draw)
    send("publish", "done", "Your world is ready on the server!", {"world_id": world_id})


def _optional(send: Emit, message: str, step: Callable[..., Any], *args: Any) -> None:
    """Run a best-effort step; a failure is a progress event, never a failed publish."""
    try:
        step(*args)
    except Exception as error:
        send("publish", "progress", message, {"error": describe(error)})


def _record_version(library: WorldLibrary, world_id: str, server, started: str) -> None:
    version = bedrock_version(server.logs_since(started))
    if version is not None:
        library.set_bedrock_version(world_id, version)


def _draw_map(config: Config, world_id: str, server, send: Emit) -> None:
    if world_preview.draw_map(config, world_id, server):
        send("publish", "progress", "Drew a map of your world", None)


def _no_event(stage: str, status: EventStatus, message: str, data: dict[str, Any] | None) -> None:
    return None
