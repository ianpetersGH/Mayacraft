"""Worlds endpoints: library listing, world previews, making a world from settings, activation."""

from __future__ import annotations

import re
import secrets
from contextlib import ExitStack
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, StrictBool, StrictInt, field_validator

from mayacraft import paths
from mayacraft.errors import describe
from mayacraft.jobs.queue import new_job_id
from mayacraft.models import Difficulty, GameMode, WorldRecord, WorldSettings
from mayacraft.pipeline import cheats, publish
from mayacraft.server.base import server_lock
from mayacraft.world.basemaps import BASEMAPS, NATURAL
from mayacraft.world.exporter import Exporter, ExporterError
from mayacraft.world.library import WorldLibrary

router = APIRouter()


class _NewWorld(BaseModel):
    """Minecraft's Create New World screen; `terrain` is "natural" or a flat basemap id."""

    title: str = "My world"
    terrain: str = NATURAL
    seed: StrictInt | str | None = None  # a decimal string keeps 64-bit seeds exact in JS
    game_mode: GameMode = "creative"
    difficulty: Difficulty = "peaceful"
    cheats: StrictBool = True
    bonus_chest: StrictBool = False
    starting_map: StrictBool = False
    game_rules: dict[str, StrictBool | StrictInt] = {"dofiretick": False, "spawnradius": 0}

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        value = value.strip()
        if not 1 <= len(value) <= 60:
            raise ValueError("title must be 1-60 characters after stripping whitespace")
        return value

    @field_validator("terrain")
    @classmethod
    def _terrain(cls, value: str) -> str:
        if value != NATURAL and value not in BASEMAPS:
            raise ValueError(f"terrain must be one of: {', '.join([NATURAL, *BASEMAPS])}")
        return value

    @field_validator("seed")
    @classmethod
    def _seed(cls, value: int | str | None) -> int | None:
        if isinstance(value, str):
            if not re.fullmatch(r"-?\d{1,20}", value.strip()):
                raise ValueError("seed must be a whole number")
            value = int(value)
        if value is not None and not -(2**63) <= value < 2**63:
            raise ValueError("seed must be a signed 64-bit integer")
        return value


@router.get("/worlds")
def list_worlds(request: Request) -> dict[str, Any]:
    """List the library, newest first; e.g. ``GET /api/worlds`` -> ``{"worlds": [...]}``."""
    library = WorldLibrary(request.app.state.config.app.data_dir)
    return {"worlds": [_public(world) for world in library.list()]}


@router.get("/worlds/{world_id}/preview.png")
def world_preview(world_id: str, request: Request) -> Response:
    """Serve the world preview, or 404 if the world id or regular preview file is unavailable."""
    try:
        world = WorldLibrary(request.app.state.config.app.data_dir).world_path(world_id)
    except ValueError:
        raise HTTPException(404, "World not found") from None
    preview = world / paths.PREVIEW
    if preview.is_symlink() or not preview.is_file():
        raise HTTPException(404, "Preview not found")
    return Response(preview.read_bytes(), media_type="image/png")


@router.post("/worlds", status_code=201)
def make_world(payload: _NewWorld, request: Request) -> dict[str, Any]:
    """Create an inactive world; accept integer/string seeds and return seeds as decimal strings."""
    config = request.app.state.config
    settings = payload.model_dump(exclude={"title", "terrain"})
    if payload.terrain != NATURAL:
        settings["seed"] = None
    elif settings["seed"] is None:
        settings["seed"] = secrets.randbelow(2**31)
    try:
        record = WorldLibrary(config.app.data_dir).make_world(
            new_job_id(),
            payload.title,
            payload.terrain,
            WorldSettings(**settings),
            exporter=Exporter(config.world.exporter),
        )
    except ExporterError as error:
        if error.returncode != 3:
            raise
        raise HTTPException(422, error.stderr.strip().splitlines()[-1]) from None
    return {"world": _public(record)}


def _public(world: WorldRecord) -> dict[str, Any]:
    """A world record as JSON, its seed as a decimal string (past JavaScript's safe ints)."""
    record = world.to_dict()
    if record["settings"] is not None and record["settings"]["seed"] is not None:
        record["settings"]["seed"] = str(record["settings"]["seed"])
    return record


@router.post("/worlds/{world_id}/activate")
def activate_world(world_id: str, request: Request) -> JSONResponse:
    """Activate a world; return 404 if unknown, 503 on lock timeout, or 500 on publish failure."""
    state = request.app.state
    with ExitStack() as stack:
        try:
            stack.enter_context(server_lock())
        except TimeoutError as error:
            return JSONResponse({"error": describe(error)}, status_code=503)
        try:
            try:
                WorldLibrary(state.config.app.data_dir).get(world_id)
            except (FileNotFoundError, ValueError):
                return JSONResponse({"error": "World not found"}, status_code=404)
            publish.activate(state.config, world_id, controller=state.controller)
        except Exception as error:
            return _failed(error)
    return JSONResponse({"active_world": world_id})


class _Cheats(BaseModel):
    cheats: StrictBool


@router.patch("/worlds/{world_id}/cheats")
def update_cheats(world_id: str, payload: _Cheats, request: Request) -> JSONResponse:
    """Persist either toggle value for any world; restart the playing world under the lock."""
    state = request.app.state
    with ExitStack() as stack:
        try:
            stack.enter_context(server_lock())
        except TimeoutError as error:
            return JSONResponse({"error": describe(error)}, status_code=503)
        try:
            library = WorldLibrary(state.config.app.data_dir)
            try:
                library.world_path(world_id)
            except ValueError:
                return JSONResponse({"error": "World not found"}, status_code=404)
            try:
                library.metadata(world_id)
            except FileNotFoundError:
                return JSONResponse({"error": "World not found"}, status_code=404)
            record = cheats.set_cheats(
                state.config, world_id, payload.cheats, controller=state.controller
            )
        except Exception as error:
            return _failed(error)
    return JSONResponse({"world": _public(record)})


def _failed(error: Exception) -> JSONResponse:
    return JSONResponse({"error": describe(error)}, status_code=500)
