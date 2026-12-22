"""World library: lists world dirs, reads mayacraft.json, and repoints the active symlink."""

from __future__ import annotations

import json
import os
import re
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from mayacraft import paths
from mayacraft.models import BBox, WorldMeta, WorldRecord, WorldSettings
from mayacraft.world.exporter import Exporter

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}\Z")


def validate_id(world_id: str) -> None:
    """Refuse an id that is not a library world name. Example: `validate_id("castle")`."""
    if not _ID.fullmatch(world_id):
        raise ValueError(f"invalid world id: {world_id!r}")


class WorldLibrary:
    """Disk-backed world records. Example: `WorldLibrary(Path("data")).list()`."""

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir).resolve()

    def world_path(self, world_id: str) -> Path:
        """A world's directory, after checking its id. Example: `library.world_path("castle")`."""
        validate_id(world_id)
        return paths.world_dir(self.data_dir, world_id)

    def _active_target(self) -> Path | None:
        active = paths.active_link(self.data_dir)
        if not active.is_symlink():
            if active.exists():
                raise ValueError("active must be a relative library symlink")
            return None
        target = Path(os.readlink(active))
        if target.is_absolute() or len(target.parts) != 2 or target.parts[0] != paths.LIBRARY_DIR:
            raise ValueError("active must point directly into the world library")
        validate_id(target.parts[1])
        return target

    def metadata(self, world_id: str) -> WorldMeta:
        """Read a world's mayacraft.json. Example: `library.metadata("castle").spawn`."""
        path = self.world_path(world_id) / paths.WORLD_META
        return WorldMeta.from_dict(json.loads(path.read_text()))

    def _record(self, world_id: str, active: Path | None) -> WorldRecord:
        meta = self.metadata(world_id)
        world = paths.world_dir(self.data_dir, world_id)
        return WorldRecord(
            id=world_id,
            created_at=meta.created_at,
            title=meta.title,
            path=str(world.relative_to(self.data_dir)),
            parent_world_id=meta.parent_world_id,
            job_id=meta.job_id,
            is_active=active == paths.active_target(world_id),
            bbox=meta.bbox,
            basemap=meta.basemap,
            settings=meta.settings,
            bedrock_version=meta.bedrock_version,
            preview=(world / paths.PREVIEW).is_file(),
            cheats=meta.allow_cheats,
        )

    def create(self, world_id: str, metadata: WorldMeta) -> WorldRecord:
        """Create mayacraft.json exclusively; keep world files and any partial output on failure."""
        world = self.world_path(world_id)
        active = self._active_target()
        payload = json.dumps(metadata.to_dict(), indent=2) + "\n"
        world.mkdir(parents=True, exist_ok=True)
        with (world / paths.WORLD_META).open("x") as file:
            file.write(payload)
        return self._record(world_id, active)

    def make_world(
        self,
        world_id: str,
        title: str,
        basemap: str,
        settings: WorldSettings,
        *,
        exporter: Exporter,
    ) -> WorldRecord:
        """Create an inactive world from settings; basemap is NATURAL or a flat basemap id."""
        world = self.world_path(world_id)
        if world.exists():
            raise FileExistsError(f"world already exists: {world_id}")
        created = datetime.now(UTC).isoformat()
        meta = WorldMeta(None, title, None, None, basemap, created, None, None, settings=settings)
        exporter.new_world(world, basemap=basemap, level_name=title, settings=settings)
        return self.create(world_id, meta)

    def set_cheats(self, world_id: str, cheats: bool) -> WorldRecord:
        """Persist the toggle; caller holds the server lock and updates level.dat offline."""
        if type(cheats) is not bool:
            raise ValueError("cheats must be a boolean")
        meta = self.metadata(world_id)
        meta.cheats = cheats
        if meta.settings is not None:
            meta.settings = replace(meta.settings, cheats=cheats)
        path = self.world_path(world_id) / paths.WORLD_META
        temporary = path.with_name(f".{paths.WORLD_META}.{uuid4().hex}")
        try:
            temporary.write_text(json.dumps(meta.to_dict(), indent=2) + "\n")
            temporary.chmod(path.stat().st_mode & 0o7777)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
        return self._record(world_id, self._active_target())

    def set_bedrock_version(self, world_id: str, version: str) -> bool:
        """Record the first terrain-generation version only; return whether it was written."""
        meta = self.metadata(world_id)
        if meta.bedrock_version is not None:
            return False
        meta.bedrock_version = version
        path = self.world_path(world_id) / paths.WORLD_META
        path.write_text(json.dumps(meta.to_dict(), indent=2) + "\n")
        return True

    def get(self, world_id: str) -> WorldRecord:
        """Read one disk record. Example: `library.get("castle").title`."""
        try:
            return self._record(world_id, self._active_target())
        except FileNotFoundError:
            raise FileNotFoundError(f"world {world_id!r} not found in the library") from None

    def active(self) -> WorldRecord | None:
        """Read the active disk record, or None when no world is selected."""
        target = self._active_target()
        return self._record(target.name, target) if target is not None else None

    def list(self) -> list[WorldRecord]:
        """Rebuild records from disk, newest first. Example: `library.list()[0].is_active`."""
        active = self._active_target()
        library = paths.library_dir(self.data_dir)
        if not library.exists():
            return []
        records = [
            self._record(world.name, active)
            for world in library.iterdir()
            if world.is_dir() and (world / paths.WORLD_META).exists()
        ]
        return sorted(
            records,
            key=lambda record: (datetime.fromisoformat(record.created_at), record.id),
            reverse=True,
        )

    def _replace_active(self, target: Path) -> None:
        active = paths.active_link(self.data_dir)
        active.parent.mkdir(parents=True, exist_ok=True)
        temporary = active.with_name(f".active-{uuid4().hex}")
        temporary.symlink_to(target, target_is_directory=True)
        os.replace(temporary, active)

    def swap_active(self, world_id: str) -> Path | None:
        """Atomically activate and return the previous target. Example: `swap_active("castle")`."""
        previous = self._active_target()
        self._record(world_id, previous)
        self._replace_active(paths.active_target(world_id))
        return previous

    def restore_active(self, previous: Path | None) -> None:
        """Restore a swap's target or absence. Example: `library.restore_active(previous)`."""
        current = self._active_target()
        if previous is None:
            if current is not None:
                paths.active_link(self.data_dir).unlink()
            return
        target = Path(previous)
        if target.is_absolute() or len(target.parts) != 2 or target.parts[0] != paths.LIBRARY_DIR:
            raise ValueError("restore target must point directly into the world library")
        self._record(target.parts[1], current)
        self._replace_active(target)

    def ensure_starter(self, *, exporter: Exporter | None = None) -> WorldRecord:
        """Create a grass starter if absent; activate only when no world is selected."""
        active = self._active_target()
        starter = self.world_path(paths.STARTER_WORLD_ID)
        if not starter.exists():
            meta = WorldMeta(
                job_id=paths.STARTER_WORLD_ID,
                title="Starter world",
                origin=(0, -40, 0),
                bbox=BBox((0, -40, 0), (0, -40, 0)),
                basemap="grass",
                created_at=datetime.now(UTC).isoformat(),
                spawn=(0, -40, 0),
                face=(0, -40, 1),
            )
            starter.parent.mkdir(parents=True, exist_ok=True)
            (exporter or Exporter()).new_world(
                starter, basemap="grass", level_name=meta.title, spawn=meta.spawn
            )
            self.create(paths.STARTER_WORLD_ID, meta)
        if active is None:
            self.swap_active(paths.STARTER_WORLD_ID)
        return self._record(paths.STARTER_WORLD_ID, self._active_target())
