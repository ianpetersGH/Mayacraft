"""Event bus: persists job events to log.jsonl and fans them out to subscribers."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from queue import Empty, Queue
from threading import RLock

from mayacraft.models import Event
from mayacraft.paths import EVENT_LOG, job_dir


def is_terminal(event: Event) -> bool:
    """Identify job completion; e.g. ``is_terminal(Event(ts, "job", "done"))``."""
    return event.stage == "job" and event.status in {"done", "failed"}


class _AsyncSubscriber:
    """Schedule publisher-thread fanout on the subscriber's owning event loop."""

    def __init__(self):
        self.queue: asyncio.Queue[Event] = asyncio.Queue()
        self.loop = asyncio.get_running_loop()

    def put_nowait(self, event: Event) -> None:
        self.loop.call_soon_threadsafe(self.queue.put_nowait, event)


def _read_log(path: Path) -> list[Event]:
    """Every event in the log; a torn last line (a crash mid-write) is skipped."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    events = []
    for index, line in enumerate(lines):
        try:
            events.append(Event.from_dict(json.loads(line)))
        except json.JSONDecodeError:
            if index != len(lines) - 1:
                raise
    return events


class EventBus:
    """Persist and stream events; e.g. ``bus = EventBus(Path("data"))``."""

    def __init__(self, data_dir: Path):
        self._data_dir = data_dir
        self._lock = RLock()
        self._subscribers: dict[str, set[Queue[Event] | _AsyncSubscriber]] = {}

    def publish(self, job_id: str, event: Event) -> None:
        """Append an event to log.jsonl, then fan it out; e.g. ``bus.publish("abc", event)``."""
        with self._lock:
            path = job_dir(self._data_dir, job_id) / EVENT_LOG
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as log:
                log.write(json.dumps(event.to_dict(), sort_keys=True) + "\n")
            for subscriber in self._subscribers.get(job_id, ()):
                subscriber.put_nowait(event)

    def history(self, job_id: str) -> list[Event]:
        """Read persisted events; e.g. ``events = bus.history("abc")``."""
        with self._lock:
            return _read_log(job_dir(self._data_dir, job_id) / EVENT_LOG)

    def follow(self, job_id: str, timeout_s: float | None = None) -> Iterator[Event]:
        """Replay/stream until completion or idle timeout; close abandoned iterators."""
        job_dir(self._data_dir, job_id)
        subscriber: Queue[Event] = Queue()
        with self._lock:
            self._subscribers.setdefault(job_id, set()).add(subscriber)
            try:
                replay = self.history(job_id)
            except BaseException:
                self._unsubscribe(job_id, subscriber)
                raise
        try:
            for event in replay:
                yield event
                if is_terminal(event):
                    return
            while True:
                try:
                    event = subscriber.get(timeout=timeout_s)
                except Empty:
                    return
                yield event
                if is_terminal(event):
                    return
        finally:
            self._unsubscribe(job_id, subscriber)

    async def follow_async(
        self, job_id: str, timeout_s: float | None = None
    ) -> AsyncIterator[Event]:
        """Async replay/stream until completion or idle; aclose abandoned iterators."""
        job_dir(self._data_dir, job_id)
        subscriber = _AsyncSubscriber()
        with self._lock:
            self._subscribers.setdefault(job_id, set()).add(subscriber)
            try:
                replay = self.history(job_id)
            except BaseException:
                self._unsubscribe(job_id, subscriber)
                raise
        try:
            for event in replay:
                yield event
                if is_terminal(event):
                    return
            while True:
                try:
                    async with asyncio.timeout(timeout_s):
                        event = await subscriber.queue.get()
                except TimeoutError:
                    return
                yield event
                if is_terminal(event):
                    return
        finally:
            self._unsubscribe(job_id, subscriber)

    def _unsubscribe(self, job_id: str, subscriber: Queue[Event] | _AsyncSubscriber) -> None:
        with self._lock:
            subscribers = self._subscribers[job_id]
            subscribers.discard(subscriber)
            if not subscribers:
                del self._subscribers[job_id]

    def sink(self, job_id: str) -> Callable[[Event], None]:
        """Bind a context sink; e.g. ``JobContext(..., event_sink=bus.sink("abc"))``."""
        return lambda event: self.publish(job_id, event)
