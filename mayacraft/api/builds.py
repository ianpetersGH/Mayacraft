"""Builds endpoints: submit, list, get, SSE events, preview and job files."""

import json
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, field_validator, model_validator

from mayacraft import paths
from mayacraft.jobs.events import EventBus, is_terminal
from mayacraft.models import BuildRequest, JobRecord, Mode, SizeClass
from mayacraft.world.basemaps import BASEMAPS
from mayacraft.world.library import WorldLibrary

router = APIRouter()
SSE_IDLE_S = 15.0
_FILES = {paths.BRIEF, paths.BUILD_SCRIPT, paths.RUN_LOG, paths.REPORT}


class _Submission(BaseModel):
    text: str
    size_class: SizeClass = "medium"
    basemap: str = "grass"
    mode: Mode = "new"
    parent_world_id: str | None = None

    @field_validator("text")
    @classmethod
    def _text(cls, value: str) -> str:
        value = value.strip()
        if not 1 <= len(value) <= 2000:
            raise ValueError("text must be 1-2000 characters after stripping whitespace")
        return value

    @field_validator("basemap")
    @classmethod
    def _basemap(cls, value: str) -> str:
        if value not in BASEMAPS:
            raise ValueError(f"basemap must be one of: {', '.join(BASEMAPS)}")
        return value

    @model_validator(mode="after")
    def _parent_for_add_and_change(self) -> "_Submission":
        if self.parent_world_id is not None and self.mode == "new":
            raise ValueError("parent_world_id is only for mode 'add' or 'change'")
        if self.parent_world_id is None and self.mode == "change":
            raise ValueError("mode 'change' needs parent_world_id")
        return self


def _lookup(request: Request, job_id: str) -> tuple[JobRecord, Path]:
    try:
        directory = paths.job_dir(request.app.state.config.app.data_dir, job_id)
    except ValueError:
        raise HTTPException(404, "Build not found") from None
    record = request.app.state.store.get_job(job_id)
    if record is None:
        raise HTTPException(404, "Build not found")
    return record, directory


def _read_file(directory: Path, name: str) -> bytes:
    try:
        return (directory / name).read_bytes()
    except OSError:
        raise HTTPException(404, "File not found") from None


def _optional_json(directory: Path, name: str) -> dict | None:
    try:
        value = json.loads(_read_file(directory, name))
    except (HTTPException, ValueError, UnicodeDecodeError):
        return None
    return value if isinstance(value, dict) else None


@router.post("/builds", status_code=201)
def submit_build(payload: _Submission, request: Request) -> dict:
    """Submit a validated build. Example: `POST /api/builds {"text": "a castle"}`."""
    state = request.app.state
    parent = payload.parent_world_id
    data_dir = state.config.app.data_dir
    if parent is not None:
        known = {world.id: world for world in WorldLibrary(data_dir).list()}
        if parent not in known:
            raise HTTPException(422, f"unknown world: {parent}")
        job_id = known[parent].job_id
        build = paths.job_dir(data_dir, job_id) if job_id else None
        if payload.mode == "change" and not (
            build and (build / paths.BRIEF).is_file() and (build / paths.BUILD_SCRIPT).is_file()
        ):
            raise HTTPException(422, f"world {parent} has no build to change")
    record, position = state.queue.submit(
        BuildRequest(**payload.model_dump()), provider=state.config.llm.provider
    )
    return {"job_id": record.id, "position": position}


@router.get("/builds")
def list_builds(request: Request) -> dict:
    """List the newest fifty builds. Example: `GET /api/builds`."""
    state = request.app.state
    return {
        "jobs": [
            record.to_dict() | {"position": state.queue.position(record.id)}
            for record in state.store.list_jobs(limit=50)
        ]
    }


@router.get("/builds/{job_id}")
def get_build(job_id: str, request: Request) -> dict:
    """Read a build and stage results. Example: `GET /api/builds/castle`."""
    record, directory = _lookup(request, job_id)
    return {
        "job": record.to_dict(),
        "position": request.app.state.queue.position(job_id),
        "brief": _optional_json(directory, paths.BRIEF),
        "report": _optional_json(directory, paths.REPORT),
    }


async def _events(bus: EventBus, job_id: str) -> AsyncIterator[str]:
    sent = 0
    while True:
        following = bus.follow_async(job_id, timeout_s=SSE_IDLE_S)
        try:
            # Every follow replays a snapshot under the bus lock. Skip only the
            # append-only prefix already delivered by this connection.
            replay_prefix = sent
            async for event in following:
                if replay_prefix:
                    replay_prefix -= 1
                    continue
                sent += 1
                yield "data: " + json.dumps(event.to_dict()) + "\n\n"
                if is_terminal(event):
                    return
        finally:
            await following.aclose()
        yield ": keepalive\n\n"


class _EventResponse(StreamingResponse):
    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            # A disconnect can interrupt send while the generator is suspended
            # at yield. Explicitly close it instead of relying on collection.
            await self.body_iterator.aclose()


@router.get("/builds/{job_id}/events")
def build_events(job_id: str, request: Request) -> StreamingResponse:
    """Replay and follow build events. Example: `GET /api/builds/castle/events`."""
    _lookup(request, job_id)
    return _EventResponse(_events(request.app.state.bus, job_id), media_type="text/event-stream")


@router.get("/builds/{job_id}/preview.png")
def build_preview(job_id: str, request: Request) -> Response:
    """Read the preview image. Example: `GET /api/builds/castle/preview.png`."""
    _, directory = _lookup(request, job_id)
    return Response(_read_file(directory, paths.PREVIEW), media_type="image/png")


@router.get("/builds/{job_id}/files/{name}")
def build_file(job_id: str, name: str, request: Request) -> Response:
    """Read an allowlisted stage file. Example: `GET /api/builds/castle/files/build.py`."""
    if name not in _FILES:
        raise HTTPException(404, "File not found")
    _, directory = _lookup(request, job_id)
    media_type = "application/json" if name.endswith(".json") else "text/plain"
    return Response(_read_file(directory, name), media_type=media_type)
