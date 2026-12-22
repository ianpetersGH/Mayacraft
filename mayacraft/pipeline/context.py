"""Stage context: the job dir, config, provider and event sink a stage runs with."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from mayacraft.config import Config
from mayacraft.models import BuildRequest, Event, EventStatus, Mode
from mayacraft.providers.base import Provider

if TYPE_CHECKING:
    from mayacraft.pipeline.change import Source


@dataclass
class JobContext:
    """Stage inputs; the job runner resolves export_mode and source before calling run(ctx)."""

    job_dir: Path
    config: Config
    provider: Provider
    event_sink: Callable[[Event], None] | None = None
    request: BuildRequest = field(kw_only=True)
    export_mode: Mode = "new"
    source: Source | None = None

    def emit(
        self,
        stage: str,
        status: EventStatus,
        message: str,
        data: dict[str, Any] | None = None,
    ) -> None:
        """Send a UTC-stamped event; e.g. ``ctx.emit("plan", "started", "Planning")``."""
        event = Event(datetime.now(UTC).isoformat(), stage, status, message, data)
        if self.event_sink is not None:
            self.event_sink(event)
