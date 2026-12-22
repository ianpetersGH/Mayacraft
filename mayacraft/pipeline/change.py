"""Change mode: the existing world, plan and script a change request starts from."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from mayacraft import paths
from mayacraft.models import WorldMeta
from mayacraft.pipeline.context import JobContext
from mayacraft.world.library import WorldLibrary


@dataclass(frozen=True)
class Source:
    world: WorldMeta
    brief: dict[str, Any]
    script: str


def source(ctx: JobContext) -> Source:
    """Read the chosen world and its brief/script; raise ValueError if it has no build."""
    world_id = ctx.request.parent_world_id
    if world_id is None:
        raise ValueError("change mode needs the world to change")
    data_dir = ctx.config.app.data_dir
    try:
        world = WorldLibrary(data_dir).metadata(world_id)
        job_dir = paths.job_dir(data_dir, world.job_id)
        brief = json.loads((job_dir / paths.BRIEF).read_text(encoding="utf-8"))
        script = (job_dir / paths.BUILD_SCRIPT).read_text(encoding="utf-8")
    except (OSError, ValueError, KeyError) as error:
        raise ValueError(f"world {world_id!r} has no build to change") from error
    return Source(world, brief, script)
