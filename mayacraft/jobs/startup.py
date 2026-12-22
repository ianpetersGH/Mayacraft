"""Startup: `mayacraft init` (starter world, active symlink) and job recovery."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path

from mayacraft import paths
from mayacraft.config import Config
from mayacraft.errors import FAILED_MESSAGE, describe
from mayacraft.jobs.events import EventBus
from mayacraft.jobs.store import Store
from mayacraft.models import Event, WorldRecord
from mayacraft.server.base import ServerController
from mayacraft.world.exporter import Exporter
from mayacraft.world.library import WorldLibrary

INTERRUPTED = "interrupted: the app restarted"


def init_data(config: Config, *, exporter: Exporter | None = None) -> WorldRecord:
    """Ensure job directories and return the starter world, preserving any active world."""
    data_dir = config.app.data_dir
    paths.jobs_dir(data_dir).mkdir(parents=True, exist_ok=True)
    return WorldLibrary(data_dir).ensure_starter(
        exporter=exporter or Exporter(config.world.exporter)
    )


def _in_library(link: Path) -> bool:
    target = Path(os.readlink(link))
    return not target.is_absolute() and target.parent == Path(paths.LIBRARY_DIR)


def _repair_active(config: Config) -> str | None:
    """Replace a missing or invalid active link with the newest library world, else the starter."""
    link = paths.active_link(config.app.data_dir)
    if link.is_symlink() and _in_library(link) and (link / paths.WORLD_META).is_file():
        return None
    if not link.is_symlink() and link.exists():
        return None  # not ours to replace; the library rejects it with a clear error
    state = "broken" if link.is_symlink() else "missing"
    if link.is_symlink():
        link.unlink()
    init_data(config)
    library = WorldLibrary(config.app.data_dir)
    builds = [world.id for world in library.list() if world.id != paths.STARTER_WORLD_ID]
    world_id = builds[0] if builds else paths.STARTER_WORLD_ID
    library.swap_active(world_id)
    return f"active world was {state}: activated {world_id}"


def _fail_running(store: Store, bus: EventBus) -> str | None:
    failed = []
    for job in reversed(store.list_jobs(status="running")):
        store.update_job(job.id, status="failed", error=INTERRUPTED)
        now = datetime.now(UTC).isoformat()
        bus.publish(job.id, Event(now, "job", "failed", FAILED_MESSAGE, {"error": INTERRUPTED}))
        failed.append(job.id)
    return f"marked interrupted jobs failed: {', '.join(failed)}" if failed else None


def _ensure_server(config: Config, controller: ServerController) -> str | None:
    """Start a stopped server; return an action/failure description, or None if running."""
    try:
        if controller.status() == "running":
            return None
        controller.start()
        controller.wait_ready(config.limits.server_start_timeout_s)
    except Exception as error:
        return f"server start failed: {describe(error)}"[:500]
    return "started the Minecraft server"


def reconcile(
    config: Config,
    store: Store,
    bus: EventBus,
    *,
    controller: ServerController | None = None,
) -> list[str]:
    """Reconcile the active world, interrupted/queued jobs and BDS startup; return actions."""
    actions = [_repair_active(config)]
    actions.append(_fail_running(store, bus))
    queued = store.queued()
    if queued:
        actions.append(f"kept {len(queued)} queued jobs for the queue")
    if controller is not None:
        actions.append(_ensure_server(config, controller))
    return [action for action in actions if action is not None]
