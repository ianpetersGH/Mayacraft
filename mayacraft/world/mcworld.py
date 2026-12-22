"""Mcworld archive: zips a world dir's Bedrock files into a .mcworld that Minecraft imports."""

from __future__ import annotations

import io
import os
import re
import zipfile
from pathlib import Path
from uuid import uuid4

from PIL import Image

from mayacraft import paths

_OWN = frozenset({paths.WORLD_META, paths.PREVIEW})  # Mayacraft's files; Minecraft ignores them
_ICON_SIZE = (640, 360)  # 16:9, the shape of Bedrock's world-list thumbnails
_UNSAFE = re.compile(r'[\x00-\x1f\x7f/\\:*?"<>|]')


def download_name(title: str) -> str:
    """Make a portable .mcworld filename from title, e.g. "Pink castle.mcworld"."""
    stem = " ".join(_UNSAFE.sub(" ", title).split())[:60].strip(". ")
    return (stem or "Mayacraft world") + Path(paths.MCWORLD).suffix


def write_mcworld(world: Path, dest: Path) -> None:
    """Atomically zip a .mcworld; require level.dat and omit app/hidden/symlink files."""
    world = Path(world)
    entries = _entries(world)
    names = [name for name, _ in entries]
    if paths.LEVEL_DAT not in names:
        raise ValueError(f"not a Bedrock world (no level.dat): {world}")
    icon = None if paths.MCWORLD_ICON in names else _icon(world / paths.PREVIEW)
    partial = dest.with_name(f".{dest.name}.{uuid4().hex}")
    try:
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, file in entries:
                archive.write(file, name)
            if icon is not None:
                archive.writestr(paths.MCWORLD_ICON, icon)
        os.replace(partial, dest)
    finally:
        partial.unlink(missing_ok=True)


def _entries(world: Path) -> list[tuple[str, Path]]:
    """Archive name and path of each regular file to zip, sorted; symlinks are not followed."""
    found = []
    for directory, subdirs, files in os.walk(world):
        base = Path(directory)
        subdirs[:] = [name for name in subdirs if not name.startswith(".")]
        for name in files:
            file = base / name
            skip = name.startswith(".") or (base == world and name in _OWN)
            if skip or file.is_symlink() or not file.is_file():
                continue
            found.append((file.relative_to(world).as_posix(), file))
    return sorted(found)


def _icon(preview: Path) -> bytes | None:
    """preview.png letterboxed into a 16:9 JPEG, or None without a readable regular one."""
    if preview.is_symlink() or not preview.is_file():
        return None
    try:
        with Image.open(preview) as image:
            picture = image.convert("RGB")
    except OSError:  # includes PIL's UnidentifiedImageError
        return None
    picture.thumbnail(_ICON_SIZE)
    icon = Image.new("RGB", _ICON_SIZE, picture.getpixel((0, 0)))
    icon.paste(picture, ((icon.width - picture.width) // 2, (icon.height - picture.height) // 2))
    buffer = io.BytesIO()
    icon.save(buffer, "JPEG", quality=85)
    return buffer.getvalue()
