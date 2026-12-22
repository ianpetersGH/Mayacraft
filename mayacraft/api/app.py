"""FastAPI app factory: wires routers and serves the static web UI."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from mayacraft.api import builds, downloads, health, llm, server, worlds
from mayacraft.api.guard import RequestGuard
from mayacraft.config import Config
from mayacraft.jobs.events import EventBus
from mayacraft.jobs.queue import BuildQueue
from mayacraft.jobs.store import Store
from mayacraft.server.base import ServerController


def create_app(
    config: Config,
    *,
    store: Store,
    bus: EventBus,
    queue: BuildQueue,
    controller: ServerController | None = None,
    web_dir: Path | None = None,
) -> FastAPI:
    """Create /api routes and serve web_dir (default: repo web/), with dependencies on app.state."""
    app = FastAPI()
    app.add_middleware(RequestGuard, allowed_hosts=config.app.allowed_hosts)
    app.state.config = config
    app.state.store = store
    app.state.bus = bus
    app.state.queue = queue
    app.state.controller = controller
    app.include_router(builds.router, prefix="/api")
    app.include_router(health.router, prefix="/api")
    app.include_router(worlds.router, prefix="/api")
    app.include_router(downloads.router, prefix="/api")
    app.include_router(server.router, prefix="/api")
    app.include_router(llm.router, prefix="/api")
    directory = web_dir if web_dir is not None else Path(__file__).resolve().parents[2] / "web"

    if directory.exists():
        app.mount("/", StaticFiles(directory=directory, html=True))
    return app
