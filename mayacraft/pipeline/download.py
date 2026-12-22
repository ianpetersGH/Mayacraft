"""World download: a library world as a .mcworld, hot-copied first while it is playing."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from mayacraft.config import Config
from mayacraft.models import WorldRecord
from mayacraft.server.base import ServerController, server_lock
from mayacraft.server.docker import DockerController
from mayacraft.world.exporter import Exporter
from mayacraft.world.library import WorldLibrary
from mayacraft.world.mcworld import write_mcworld


def write_world(
    config: Config, world_id: str, dest: Path, *, controller: ServerController | None = None
) -> WorldRecord:
    """Write a library world to dest as .mcworld and return its record; hot-copy if playing."""
    library = WorldLibrary(config.app.data_dir)
    source = library.world_path(world_id)
    with tempfile.TemporaryDirectory(prefix="mayacraft-mcworld-") as scratch:
        with server_lock():
            record = library.get(world_id)
            server = None
            if record.is_active:
                server = controller if controller is not None else DockerController(config)
            meta = library.metadata(world_id)
            normalize = meta.cheats is not None or meta.settings is not None
            live = server is not None and server.status() != "stopped"
            if not live and not normalize:
                write_mcworld(source, dest)
                return record
            snapshot = Path(scratch) / world_id
            if live:
                assert server is not None
                server.hot_copy(snapshot)
            else:
                shutil.copytree(source, snapshot, symlinks=True)
            source = snapshot
        if normalize:
            # Only the snapshot is edited: never patch level.dat while BDS has it open.
            Exporter(config.world.exporter).set_cheats(source, record.cheats)
        write_mcworld(source, dest)
    return record
