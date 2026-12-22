"""Server endpoints: Minecraft server status, restart, time of day and the join link."""

from __future__ import annotations

from contextlib import ExitStack
from typing import Any, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse

from mayacraft.config import Config
from mayacraft.errors import describe
from mayacraft.server.base import ServerController, server_lock
from mayacraft.world.library import WorldLibrary

router = APIRouter()
LOG_LINES = 50


@router.get("/server")
def server_status(request: Request) -> dict[str, Any]:
    """Return server status, active world and logs; unreadable status/logs become error/[]."""
    controller = _controller(request)
    try:
        status = controller.status()
    except Exception:
        status = "error"
    try:
        log = controller.tail(LOG_LINES)
    except Exception:
        log = []
    return {"status": status, "active_world": _active_world(request.app.state.config), "log": log}


@router.post("/server/restart")
def restart_server(request: Request) -> JSONResponse:
    """Restart the same world; return 503 on lock timeout or 500 on restart failure."""
    controller = _controller(request)
    limits = request.app.state.config.limits
    with ExitStack() as stack:
        try:
            stack.enter_context(server_lock())
        except TimeoutError as error:
            return JSONResponse({"error": describe(error)}, status_code=503)
        try:
            controller.stop(limits.server_stop_timeout_s)
            controller.start()
            controller.wait_ready(limits.server_start_timeout_s)
        except Exception as error:
            return JSONResponse({"error": describe(error)}, status_code=500)
        _resend_difficulty(controller, request.app.state.config)
    return JSONResponse({"status": "running"})


@router.post("/server/time/{time}")
def set_time(time: Literal["day", "night"], request: Request) -> JSONResponse:
    """Set day or night without freezing the daylight cycle; return 503 if the command fails."""
    try:
        _controller(request).send_command(f"time set {time}")
    except Exception as error:
        return JSONResponse({"error": describe(error)}, status_code=503)
    return JSONResponse({"time": time})


@router.get("/server/join")
def join(request: Request) -> RedirectResponse:
    """Redirect to Minecraft using the request hostname and configured Bedrock port."""
    port = request.app.state.config.server.port
    query = urlencode({"serverUrl": request.url.hostname, "serverPort": port})
    return RedirectResponse(f"minecraft://connect/?{query}", status_code=302)


def _resend_difficulty(controller: ServerController, config: Config) -> None:
    """Reapply world difficulty after server.properties overrides it at startup."""
    try:
        active = WorldLibrary(config.app.data_dir).active()
        if active is not None and active.settings is not None:
            controller.send_command(f"difficulty {active.settings.difficulty}")
    except Exception:  # the restart itself worked; a missed difficulty is not a failure
        return


def _controller(request: Request) -> ServerController:
    return request.app.state.controller


def _active_world(config: Config) -> str | None:
    try:
        world = WorldLibrary(config.app.data_dir).active()
    except Exception:
        return None
    return world.id if world else None
