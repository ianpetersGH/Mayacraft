"""Stage export: bundle, target world, placement and write into the library."""

import json
import shutil
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mayacraft import paths
from mayacraft.errors import describe
from mayacraft.models import BBox, Brief, WorldMeta, WorldRecord
from mayacraft.pipeline import natural
from mayacraft.pipeline.context import JobContext
from mayacraft.sdk.canvas import Canvas
from mayacraft.server.base import ServerController, server_lock
from mayacraft.world.basemaps import NATURAL, get_basemap
from mayacraft.world.bundle import write_bundle
from mayacraft.world.exporter import Exporter
from mayacraft.world.library import WorldLibrary
from mayacraft.world.placement import Placement, place_add, place_new


def run(ctx: JobContext, *, controller: ServerController | None = None) -> None:
    """Export a new library world using ctx.export_mode; existing worlds are never overwritten.

    Add mode copies its parent (hot-copy requires a controller for the active world). Failed
    exports retain partial files; retry after world creation with a new job ID.
    """
    add = ctx.export_mode == "add"
    ctx.emit("export", "started", "Adding to your world" if add else "Building your world")
    try:
        raw_brief = json.loads((ctx.job_dir / paths.BRIEF).read_text(encoding="utf-8"))
        data = _export_add(ctx, raw_brief, controller) if add else _export_new(ctx, raw_brief)
        ctx.emit("export", "done", "World saved", data)
    except Exception as exc:
        ctx.emit(
            "export",
            "failed",
            "Could not add to your world" if add else "Could not save your world",
            {"error": describe(exc)},
        )
        raise


def _export_new(ctx: JobContext, raw_brief: dict[str, Any]) -> dict[str, Any]:
    brief = Brief.from_dict(raw_brief)
    canvas = Canvas.load(ctx.job_dir / paths.CANVAS)
    library = WorldLibrary(ctx.config.app.data_dir)
    world_id, world_dir = _target(ctx, library)
    placement = place_new(canvas, brief)
    bundle = _bundle(ctx, canvas, placement, brief.basemap)
    # Reserve the destination exclusively so a competing export cannot be overwritten.
    world_dir.mkdir(parents=True, exist_ok=False)
    exporter = Exporter(ctx.config.world.exporter)
    exporter.new_world(
        world_dir, basemap=brief.basemap, level_name=brief.title, spawn=placement.spawn
    )
    _write(exporter, world_dir, bundle)
    meta = _meta(world_id, brief, placement, placement.bbox, brief.basemap, canvas=canvas)
    _record(ctx, library, world_dir, meta)
    return {"world_id": world_id}


def _export_add(
    ctx: JobContext, raw_brief: dict[str, Any], controller: ServerController | None
) -> dict[str, Any]:
    library = WorldLibrary(ctx.config.app.data_dir)
    chosen = ctx.request.parent_world_id
    if ctx.source is not None:
        chosen = ctx.source.world.parent_world_id  # redo it in its original parent
    if _parent(library, chosen).is_active and controller is None:  # early; repeated below
        raise RuntimeError("add mode needs the server controller for a hot copy")
    world_id, world_dir = _target(ctx, library)
    brief = Brief.from_dict(raw_brief)
    canvas = Canvas.load(ctx.job_dir / paths.CANVAS)
    # Publish and world activation repoint the active link only under the server lock, so
    # the parent read here is the world copied, and an inactive one cannot start mid-copy.
    exporter = Exporter(ctx.config.world.exporter)
    with server_lock():
        previous = _parent(library, chosen)
        parent = library.metadata(previous.id)
        _target(ctx, library)
        live = controller if previous.is_active else None
        source = library.world_path(previous.id)
        near = natural.near_point(live, source, parent) if parent.basemap == NATURAL else None
        if previous.is_active:
            if controller is None:
                raise RuntimeError("add mode needs the server controller for a hot copy")
            if near is not None:
                ctx.emit("export", "progress", "Exploring the land")
                area = natural.search_area(near, canvas.width, canvas.depth)
                natural.generate_and_copy(controller, world_dir, area, exporter)
            else:
                controller.hot_copy(world_dir)
        else:  # the server is not using its files: a plain copy is consistent
            _copy_world(source, world_dir)
    if near is not None:
        ctx.emit("export", "progress", "Levelling the ground")
        pad = paths.pad_dir(ctx.job_dir)
        placement = natural.place(
            world_dir, exporter, canvas, brief, near=near, builds=parent.bbox, pad_dir=pad
        )
    else:
        placement = place_add(canvas, brief, parent)
    bundle = _bundle(ctx, canvas, placement, parent.basemap)
    _write(exporter, world_dir, bundle)
    bbox = placement.bbox
    if parent.bbox is not None:  # None: a world made on the New world screen, no build yet
        bbox = BBox(
            tuple(map(min, parent.bbox.min, placement.bbox.min)),  # type: ignore[arg-type]
            tuple(map(max, parent.bbox.max, placement.bbox.max)),  # type: ignore[arg-type]
        )
    meta = _meta(world_id, brief, placement, bbox, parent.basemap, previous.id, canvas=canvas)
    meta.cheats = parent.cheats  # explicit toggles survive add/change copies
    meta.settings = parent.settings  # a world made from settings keeps them
    meta.bedrock_version = parent.bedrock_version  # and the version that generated it
    _record(ctx, library, world_dir, meta)
    return {"world_id": world_id, "parent_world_id": previous.id}


def _copy_world(source: Path, dest: Path) -> None:
    """Copy an inactive world's files, like a hot copy: not its metadata or preview."""
    own = {paths.WORLD_META, paths.PREVIEW}
    shutil.copytree(
        source,
        dest,
        symlinks=True,
        ignore=lambda d, names: own & set(names) if d == str(source) else (),
    )


def _parent(library: WorldLibrary, world_id: str | None) -> WorldRecord:
    if world_id is not None:
        try:
            return library.get(world_id)
        except FileNotFoundError:
            raise ValueError(f"add mode: unknown world {world_id!r}") from None
    record = library.active()
    if record is not None:
        return record
    raise RuntimeError("add mode needs an active world")


def _target(ctx: JobContext, library: WorldLibrary) -> tuple[str, Path]:
    world_id = ctx.job_dir.name
    world_dir = library.world_path(world_id)
    if world_dir.exists():
        raise FileExistsError(f"world already exists: {world_id}")
    return world_id, world_dir


def _bundle(ctx: JobContext, canvas: Canvas, placement: Placement, basemap: str) -> Path:
    # Natural terrain has no ground layers; its builds go only into chunks BDS generated.
    ground = None if basemap == NATURAL else get_basemap(basemap).ground()
    return write_bundle(
        canvas,
        paths.export_dir(ctx.job_dir),
        origin=placement.origin,
        basemap=basemap,
        ground=ground,
    )


def _write(exporter: Exporter, world_dir: Path, bundle: Path) -> None:
    exporter.write(world_dir, bundle)
    exporter.verify(world_dir, bundle)


def _meta(
    world_id: str,
    brief: Brief,
    placement: Placement,
    bbox: BBox,
    basemap: str,
    parent_world_id: str | None = None,
    *,
    canvas: Canvas,
) -> WorldMeta:
    ox, oy, oz = placement.origin
    return WorldMeta(
        job_id=world_id,
        title=brief.title,
        origin=placement.origin,
        bbox=bbox,
        basemap=basemap,
        created_at=datetime.now(UTC).isoformat(),
        spawn=placement.spawn,
        face=placement.face,
        parent_world_id=parent_world_id,
        animals=[[k, ox + x, oy + y, oz + z, n] for k, x, y, z, n in canvas.animals],
    )


def _record(ctx: JobContext, library: WorldLibrary, world_dir: Path, meta: WorldMeta) -> None:
    if ctx.source is not None:
        source = ctx.source.world
        value = source.allow_cheats
        meta.cheats = value
        if meta.settings is not None:
            meta.settings = replace(meta.settings, cheats=value)
        Exporter(ctx.config.world.exporter).set_cheats(world_dir, value)
    library.create(meta.job_id, meta)
    preview = ctx.job_dir / paths.PREVIEW
    if preview.exists():
        shutil.copyfile(preview, world_dir / paths.PREVIEW)
