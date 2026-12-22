"""Saved job, hot-copy and metadata fixtures shared by export-stage tests."""

import base64
import json
import shutil
from pathlib import Path

from mayacraft import paths
from mayacraft.models import Brief, Footprint, Spawn, WorldMeta
from mayacraft.sdk.canvas import Canvas
from mayacraft.world.library import WorldLibrary

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a/YkAAAAASUVORK5CYII="
)
PARENT, CHILD = "first-build", "add-build"


class FakeController:
    """Mirror `ServerController.hot_copy`: the active world's files, as at call time.

    Real hot copies hold only the BDS save-query files, so Mayacraft's own metadata and
    preview are left out.
    """

    def __init__(self, data_dir: Path, error: Exception | None = None, during=None):
        self.data_dir, self.error, self.during = data_dir, error, during
        self.calls: list[Path] = []
        self.copied: list[str] = []

    def hot_copy(self, dest: Path) -> None:
        self.calls.append(dest)
        if self.during is not None:
            self.during()
        if self.error is not None:
            raise self.error
        source = paths.active_link(self.data_dir).resolve(strict=True)
        if dest.is_symlink() or (dest.exists() and (not dest.is_dir() or any(dest.iterdir()))):
            raise ValueError("hot-copy destination must be an empty directory")
        dest.mkdir(parents=True, exist_ok=True)

        shutil.copytree(
            source,
            dest,
            ignore=shutil.ignore_patterns(paths.WORLD_META, paths.PREVIEW),
            dirs_exist_ok=True,
        )
        self.copied = sorted(str(p.relative_to(dest)) for p in dest.rglob("*"))


def _job(data_dir: Path, job_id: str, title: str, canvas: Canvas) -> Path:
    job_dir = data_dir / "jobs" / job_id
    job_dir.mkdir(parents=True)
    brief = Brief(
        title=title,
        summary="A small build",
        size_class="small",
        footprint=Footprint(canvas.width, canvas.height, canvas.depth),
        basemap="grass",
        scale="tiny",
        orientation="front faces south",
        components=[],
        palette=["stone"],
        spawn=Spawn(1, 1, "north"),
        seed=7,
    )
    (job_dir / paths.BRIEF).write_text(json.dumps(brief.to_dict()), encoding="utf-8")
    canvas.save(job_dir / paths.CANVAS)
    (job_dir / paths.PREVIEW).write_bytes(PNG)
    return job_dir


def _meta(data_dir: Path, world_id: str) -> WorldMeta:
    raw = json.loads((paths.world_dir(data_dir, world_id) / paths.WORLD_META).read_text())
    return WorldMeta.from_dict(raw)


def _snapshot(root: Path) -> dict[str, tuple[str, bytes | str | None]]:
    result = {}
    for path in root.rglob("*"):
        if path.is_symlink():
            value = ("link", str(path.readlink()))
        elif path.is_file():
            value = ("file", path.read_bytes())
        else:
            value = ("dir", None)
        result[str(path.relative_to(root))] = value
    return result


def _ids(data_dir: Path) -> list[str]:
    return [record.id for record in WorldLibrary(data_dir).list()]
