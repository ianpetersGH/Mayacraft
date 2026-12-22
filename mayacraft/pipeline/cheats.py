"""World cheats: persist an on/off toggle offline, restarting the active server safely."""

from __future__ import annotations

import logging
import os
import stat
from pathlib import Path
from uuid import uuid4

from mayacraft import paths
from mayacraft.config import Config
from mayacraft.models import WorldRecord
from mayacraft.server.base import ServerController, server_lock
from mayacraft.server.docker import DockerController
from mayacraft.world.exporter import Exporter
from mayacraft.world.library import WorldLibrary

_log = logging.getLogger(__name__)


def set_cheats(
    config: Config, world_id: str, cheats: bool, *, controller: ServerController | None = None
) -> WorldRecord:
    """Persist cheats offline; restart only the playing world, attempting rollback on failure."""
    if type(cheats) is not bool:
        raise ValueError("cheats must be a boolean")
    with server_lock():
        library = WorldLibrary(config.app.data_dir)
        record = library.get(world_id)  # preflight: unknown/unsafe worlds must not stop BDS
        world = library.world_path(world_id)
        level = world / paths.LEVEL_DAT
        if level.is_symlink() or not level.is_file():
            raise ValueError("level.dat must be a regular file")
        server = None
        if record.is_active:
            candidate = controller if controller is not None else DockerController(config)
            if candidate.status() != "stopped":
                server = candidate
        return _update(config, library, world_id, cheats, server)


def _update(config, library, world_id, cheats, server) -> WorldRecord:
    world = library.world_path(world_id)
    if server is not None:
        server.stop(config.limits.server_stop_timeout_s)
    # Capture after graceful stop: retain the latest player edits and world state.
    saved = {
        path: (path.read_bytes(), stat.S_IMODE(path.stat().st_mode))
        for name in (paths.LEVEL_DAT, paths.WORLD_META)
        for path in (world / name,)
    }
    try:
        Exporter(config.world.exporter).set_cheats(world, cheats)
        record = library.set_cheats(world_id, cheats)
        if server is not None:
            _start(config, server, world_id)
        return record
    except Exception:
        _recover(config, server, world_id, saved)
        raise


def _recover(config, server, world_id, saved) -> None:
    """Best effort: stop, put the saved files back and restart the previous setting."""
    try:
        if server is not None:
            server.stop(config.limits.server_stop_timeout_s)
        for path, (content, mode) in saved.items():
            _replace(path, content, mode)
        if server is not None:
            _start(config, server, world_id)
    except Exception:
        _log.exception("cheats recovery failed for %s", world_id)


def _start(config, server, world_id) -> None:
    server.start()
    server.wait_ready(config.limits.server_start_timeout_s)
    meta = WorldLibrary(config.app.data_dir).metadata(world_id)
    if meta.settings is not None:
        try:  # same best-effort difficulty reapply as publish and the restart API
            server.send_command(f"difficulty {meta.settings.difficulty}")
        except Exception:
            pass


def _replace(path: Path, content: bytes, mode: int) -> None:
    temporary = path.with_name(f".{path.name}.{uuid4().hex}")
    try:
        temporary.write_bytes(content)
        temporary.chmod(mode)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
