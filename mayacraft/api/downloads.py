"""World downloads endpoint: a library world as a .mcworld file to import into Minecraft."""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from mayacraft import paths
from mayacraft.pipeline import download
from mayacraft.world.library import WorldLibrary
from mayacraft.world.mcworld import download_name

router = APIRouter()
_CHUNK = 1 << 20


@router.get(f"/worlds/{{world_id}}/{paths.MCWORLD}")
def download_world(world_id: str, request: Request) -> StreamingResponse:
    """Download a title-named .mcworld; return 404 for unknown worlds or 503 on lock timeout."""
    state = request.app.state
    try:
        WorldLibrary(state.config.app.data_dir).world_path(world_id)
    except ValueError:
        raise HTTPException(404, "World not found") from None
    scratch = Path(tempfile.mkdtemp(prefix="mayacraft-download-"))
    try:
        archive = scratch / paths.MCWORLD
        record = download.write_world(state.config, world_id, archive, controller=state.controller)
        file = archive.open("rb")
    except FileNotFoundError:
        raise HTTPException(404, "World not found") from None
    except TimeoutError:
        raise HTTPException(503, "The server is busy. Try again in a moment.") from None
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    headers = {
        "Content-Length": str(os.fstat(file.fileno()).st_size),
        "Content-Disposition": _attachment(download_name(record.title)),
    }
    return StreamingResponse(_chunks(file), media_type="application/octet-stream", headers=headers)


def _attachment(name: str) -> str:
    """An ASCII file name for old clients, then the exact UTF-8 one (RFC 6266)."""
    fallback = name.encode("ascii", "replace").decode().replace("?", "_")
    return f"attachment; filename=\"{fallback}\"; filename*=utf-8''{quote(name)}"


def _chunks(file: BinaryIO) -> Iterator[bytes]:
    with file:
        while chunk := file.read(_CHUNK):
            yield chunk
