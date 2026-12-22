"""Health endpoint: active-world readiness, server status and free disk space."""

import shutil

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from mayacraft.world.library import WorldLibrary

router = APIRouter()


@router.get("/health")
def health(request: Request) -> JSONResponse:
    """Report readiness, server status and disk space. Example: `GET /api/health`."""
    state = request.app.state
    data_dir = state.config.app.data_dir
    try:
        world = WorldLibrary(data_dir).active()
        active = world.id if world else None
    except (OSError, ValueError):
        active = None
    server = "unknown"
    if state.controller is not None:
        try:
            server = state.controller.status()
        except Exception:
            server = "error"
    return JSONResponse(
        {
            "status": "ok" if active is not None else "starting",
            "active_world": active,
            "server": server,
            "disk_free_bytes": shutil.disk_usage(data_dir).free,
        },
        status_code=200 if active is not None else 503,
    )
