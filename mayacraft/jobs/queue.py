"""Build queue: runs queued SQLite jobs in FIFO order with one worker thread."""

from __future__ import annotations

import functools
import json
import logging
import secrets
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from mayacraft import paths
from mayacraft.config import Config
from mayacraft.errors import describe
from mayacraft.jobs.events import EventBus
from mayacraft.jobs.store import Store
from mayacraft.models import BuildRequest, Event, JobRecord
from mayacraft.pipeline import job as pipeline_job
from mayacraft.pipeline.context import JobContext
from mayacraft.providers import make_provider
from mayacraft.server.base import ServerController

_log = logging.getLogger(__name__)


def new_job_id() -> str:
    """Return a timestamp plus random suffix, e.g. 20261005200000-a1b2c3d4."""
    return f"{datetime.now(UTC):%Y%m%d%H%M%S}-{secrets.token_hex(4)}"


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _record_sink(record_id: str, bus: EventBus, store: Store) -> Callable[[Event], None]:

    def sink(event: Event) -> None:
        bus.sink(record_id)(event)
        if event.stage in pipeline_job.STAGES and event.status == "started":
            store.update_job(record_id, stage=event.stage)

    return sink


def _exports(start: str, stop: str | None) -> bool:
    stages = pipeline_job.STAGES
    return stages.index(start) <= stages.index("export") <= stages.index(stop or "publish")


def _brief_title(directory: Path) -> str | None:
    try:
        title = json.loads((directory / paths.BRIEF).read_text())["title"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return title if isinstance(title, str) else None


def run_record(
    record: JobRecord,
    *,
    config: Config,
    bus: EventBus,
    store: Store,
    controller: ServerController | None = None,
    start: str = "plan",
    stop: str | None = None,
) -> None:
    """Run a stored job over the requested stage range, recording its status and exported world."""
    directory = paths.job_dir(config.app.data_dir, record.id)
    try:
        directory.mkdir(parents=True, exist_ok=True)
        store.update_job(record.id, status="running")
        ctx = JobContext(
            directory,
            config,
            make_provider(config.llm),
            event_sink=_record_sink(record.id, bus, store),
            request=_request(record),
        )
        pipeline_job.run_job(ctx, start, stop, controller=controller)
    except Exception as error:
        store.update_job(record.id, status="failed", error=describe(error, 2000))
        raise
    world_id = record.id if _exports(start, stop) else None
    store.update_job(record.id, status="done", world_id=world_id, title=_brief_title(directory))


def _position_event(position: int) -> Event:
    message = "Starting now" if position == 0 else f"{position} in line"
    return Event(_now(), "queue", "progress", message, {"position": position})


class BuildQueue:
    """FIFO build queue with one worker; queued store records are the queue."""

    def __init__(
        self,
        store: Store,
        bus: EventBus,
        *,
        config: Config,
        controller: ServerController | None = None,
        runner: Callable[[JobRecord], None] | None = None,
    ):
        """Use runner for each job, or run_record with the supplied dependencies."""
        self._store = store
        self._bus = bus
        self._runner = runner or functools.partial(
            run_record, config=config, bus=bus, store=store, controller=controller
        )
        self._condition = threading.Condition()
        self._thread: threading.Thread | None = None
        self._stopping = False
        self._running: str | None = None

    def _pending(self) -> list[JobRecord]:
        return [record for record in self._store.queued() if record.id != self._running]

    def submit(self, request: BuildRequest, *, provider: str) -> tuple[JobRecord, int]:
        """Store a queued job and return (record, position); 0 means next with the worker idle."""
        with self._condition:
            record = JobRecord(
                id=new_job_id(),
                created_at=datetime.now(UTC).isoformat(timespec="microseconds"),
                text=request.text,
                size_class=request.size_class,
                basemap=request.basemap,
                mode=request.mode,
                provider=provider,
                parent_world_id=request.parent_world_id,
            )
            self._store.add_job(record)
            position = len(self._pending()) - 1 + (self._running is not None)
            self._condition.notify_all()
        self._bus.publish(record.id, _position_event(position))
        return record, position

    def position(self, job_id: str) -> int | None:
        """Return 0 for running, 1.. for waiting, or None for neither."""
        with self._condition:
            if job_id == self._running:
                return 0
            ids = [record.id for record in self._pending()]
            return ids.index(job_id) + 1 if job_id in ids else None

    def start(self) -> None:
        """Start the worker thread unless one is running. Example: `queue.start()`."""
        with self._condition:
            self._stopping = False
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(target=self._work, name="build-queue", daemon=True)
            self._thread.start()

    def stop(self, timeout_s: float = 5.0) -> bool:
        """Stop taking jobs, wait up to timeout_s, and return whether the worker exited."""
        with self._condition:
            self._stopping = True
            self._condition.notify_all()
            thread = self._thread
        if thread is None:
            return True
        thread.join(timeout_s)
        return not thread.is_alive()

    def _work(self) -> None:
        while (record := self._take()) is not None:
            try:
                self._runner(record)
            except Exception:
                _log.exception("build %s failed", record.id)
            with self._condition:
                self._running = None

    def _take(self) -> JobRecord | None:
        with self._condition:
            while not self._stopping and not (pending := self._pending()):
                self._condition.wait()
            if self._stopping:
                if self._thread is threading.current_thread():
                    self._thread = None  # a start() from now on makes a new worker
                return None
            self._running = pending[0].id
        for position, queued in enumerate(pending):
            try:
                self._bus.publish(queued.id, _position_event(position))
            except Exception:
                _log.exception("queue event for %s not delivered", queued.id)
        return pending[0]


def _request(record: JobRecord) -> BuildRequest:
    return BuildRequest(
        record.text, record.size_class, record.basemap, record.mode, record.parent_world_id
    )
