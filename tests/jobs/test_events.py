"""Tests for persisted event replay and live fanout."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event as Signal
from threading import enumerate as threads

import pytest

from mayacraft.config import Config
from mayacraft.jobs.events import EventBus, is_terminal
from mayacraft.models import BuildRequest, Event
from mayacraft.paths import EVENT_LOG, job_dir
from mayacraft.pipeline.context import JobContext
from mayacraft.providers.fake import FakeProvider


def event(message="hello", stage="run", status="progress"):
    return Event("2026-10-04T00:00:00+00:00", stage, status, message, {"z": 1, "a": 2})


def test_append_format_and_order(tmp_path):
    bus = EventBus(tmp_path)
    events = [event("first"), event("second")]
    for item in events:
        bus.publish("a", item)
    assert (job_dir(tmp_path, "a") / EVENT_LOG).read_text() == "".join(
        json.dumps(item.to_dict(), sort_keys=True) + "\n" for item in events
    )
    assert bus.history("a") == events


def test_missing_and_torn_history(tmp_path):
    bus = EventBus(tmp_path)
    assert bus.history("missing") == []
    bus.publish("a", event())
    with (job_dir(tmp_path, "a") / EVENT_LOG).open("a") as log:
        log.write('{"ts":')
    assert bus.history("a") == [event()]


@pytest.mark.parametrize("stage", ["job", "plan", "run", "publish", "queue"])
@pytest.mark.parametrize("status", ["started", "progress", "done", "failed"])
def test_terminal_job_only(stage, status):
    assert is_terminal(event(stage=stage, status=status)) == (
        stage == "job" and status in {"done", "failed"}
    )


@pytest.mark.parametrize("status", ["done", "failed"])
def test_already_terminal(tmp_path, status):
    bus = EventBus(tmp_path)
    items = [event(status="done"), event(stage="job", status=status)]
    for item in items:
        bus.publish("a", item)
    bus.publish("a", event("after"))
    assert list(bus.follow("a", 0)) == items
    assert bus._subscribers == {}


def test_publish_while_replaying_and_close(tmp_path):
    bus = EventBus(tmp_path)
    items = [event("one"), event("two")]
    for item in items:
        bus.publish("a", item)
    stream = bus.follow("a", 0)
    try:
        assert next(stream) == items[0]
        with ThreadPoolExecutor(max_workers=1) as worker:
            worker.submit(bus.publish, "a", event("three")).result(timeout=2)
        assert next(stream) == items[1]
        assert next(stream) == event("three")
        assert bus._subscribers
    finally:
        stream.close()
    assert bus._subscribers == {}


def test_live_fanout_and_isolation(tmp_path, monkeypatch):
    bus = EventBus(tmp_path)
    ready = [Signal() for _ in range(4)]
    original = bus.history

    streams = [bus.follow("a0", 2) for _ in range(3)] + [bus.follow("b3", 2)]
    calls = 0

    def tracked_history(job_id):
        nonlocal calls
        result = original(job_id)
        ready[calls].set()
        calls += 1
        return result

    monkeypatch.setattr(bus, "history", tracked_history)
    with ThreadPoolExecutor(max_workers=4) as workers:
        futures = [workers.submit(next, stream) for stream in streams]
        try:
            assert all(signal.wait(1) for signal in ready)
            bus.publish("a0", event("shared"))
            bus.publish("b3", event("isolated"))
            assert [future.result(timeout=2) for future in futures] == [
                event("shared"),
                event("shared"),
                event("shared"),
                event("isolated"),
            ]
        finally:
            for future in futures:
                try:
                    future.result(timeout=3)
                except StopIteration:
                    pass
            for stream in streams:
                stream.close()
    assert bus._subscribers == {}


def test_inactivity_and_exception_cleanup(tmp_path):
    bus = EventBus(tmp_path)
    stream = bus.follow("a", 0.01)
    assert list(stream) == []
    assert bus._subscribers == {}
    bus.publish("a", event())
    stream = bus.follow("a")
    assert next(stream) == event()
    with pytest.raises(RuntimeError, match="disconnect"):
        stream.throw(RuntimeError("disconnect"))
    assert bus._subscribers == {}


def test_sink_context(tmp_path):
    bus = EventBus(tmp_path)
    ctx = JobContext(
        Path("job"), Config(), FakeProvider([]), bus.sink("a"), request=BuildRequest("test")
    )
    ctx.emit("plan", "started", "Planning")
    saved = bus.history("a")
    assert len(saved) == 1
    assert (saved[0].stage, saved[0].status, saved[0].message) == ("plan", "started", "Planning")


def test_concurrent_publishers_preserve_stream_order(tmp_path):
    bus = EventBus(tmp_path)
    bus.publish("a", event("seed"))
    streams = [bus.follow("a", 0) for _ in range(3)]
    try:
        for stream in streams:
            assert next(stream) == event("seed")
        with ThreadPoolExecutor(max_workers=4) as workers:
            futures = [workers.submit(bus.publish, "a", event(str(i))) for i in range(20)]
            for future in futures:
                future.result(timeout=2)
        terminal = event(stage="job", status="done")
        bus.publish("a", terminal)
        expected = bus.history("a")[1:]
        assert len(expected) == 21
        assert {item.message for item in expected[:-1]} == {str(i) for i in range(20)}
        for stream in streams:
            assert list(stream) == expected
    finally:
        for stream in streams:
            stream.close()
    assert bus._subscribers == {}


def test_interior_corruption_is_not_skipped(tmp_path):
    bus = EventBus(tmp_path)
    bus.publish("a", event())
    path = job_dir(tmp_path, "a") / EVENT_LOG
    path.write_text("not json\n" + path.read_text())
    with pytest.raises(json.JSONDecodeError):
        next(bus.follow("a", 0))
    assert bus._subscribers == {}


def _access(bus, operation, job_id="a"):
    if operation == "publish":
        return bus.publish(job_id, event())
    if operation == "history":
        return bus.history(job_id)
    return list(bus.follow(job_id, 0))


@pytest.mark.parametrize("operation", ["publish", "history", "follow"])
@pytest.mark.parametrize(
    "job_id", ["/absolute", "..", "/", "a/b", "", "a" * 129, "a\0b", " a", "a\n"]
)
def test_invalid_ids_refused_before_filesystem_access(tmp_path, operation, job_id):
    bus = EventBus(tmp_path / "data")
    sentinel = tmp_path / "sentinel"
    contents = b"outside sentinel\x00\n"
    sentinel.write_bytes(contents)

    with pytest.raises(ValueError, match="invalid job id"):
        _access(bus, operation, job_id)
    assert list(tmp_path.iterdir()) == [sentinel]
    assert sentinel.read_bytes() == contents
    assert bus._subscribers == {}


@pytest.mark.parametrize("job_id", ["0", "Z", "a_-09AZ", "a" * 128, "9" + "_-" * 63 + "Z"])
def test_boundary_valid_ids_preserve_publish_history_and_follow(tmp_path, job_id):
    bus = EventBus(tmp_path)
    item = event(stage="job", status="done")
    bus.publish(job_id, item)
    assert bus.history(job_id) == [item]
    assert list(bus.follow(job_id, 0)) == [item]
    assert (job_dir(tmp_path, job_id) / EVENT_LOG).read_text() == (
        json.dumps(item.to_dict(), sort_keys=True) + "\n"
    )
    assert bus._subscribers == {}


@pytest.mark.parametrize("status", ["done", "failed"])
def test_async_replay_threaded_fanout_and_subscriber_isolation(tmp_path, status):
    bus = EventBus(tmp_path)
    # Equal records are distinct persisted events and must both be delivered.
    bus.publish("a", event("seed"))
    bus.publish("a", event("seed"))
    bus.publish("b", event("isolated"))

    async def scenario():
        streams = [bus.follow_async("a", 15) for _ in range(3)] + [bus.follow_async("b", 15)]
        try:
            for stream in streams[:3]:
                assert await anext(stream) == event("seed")
            assert await anext(streams[3]) == event("isolated")
            await streams[0].aclose()
            assert len(bus._subscribers["a"]) == 2
            with ThreadPoolExecutor(max_workers=4) as workers:
                futures = [workers.submit(bus.publish, "a", event(str(i))) for i in range(20)]
                for future in futures:
                    future.result(timeout=2)
                workers.submit(bus.publish, "a", event(stage="job", status=status)).result(2)
                workers.submit(bus.publish, "b", event(stage="job", status=status)).result(2)
            expected = bus.history("a")[1:]
            assert len(expected) == 22 and expected[0] == event("seed")
            for stream in streams[1:3]:
                assert [item async for item in stream] == expected
            assert [item async for item in streams[3]] == bus.history("b")[1:]
        finally:
            for stream in streams:
                await stream.aclose()
                await stream.aclose()
        assert bus._subscribers == {}

    asyncio.run(scenario())


@pytest.mark.parametrize("timeout_s", [None, 15.0])
@pytest.mark.parametrize("phase", ["unstarted", "waiting", "yield"])
def test_async_cancel_and_repeated_close_release_subscription(
    tmp_path, monkeypatch, timeout_s, phase
):
    bus = EventBus(tmp_path)

    async def scenario():
        ready = asyncio.Event()
        original_get = asyncio.Queue.get
        queues = []
        original_threads = set(threads())

        async def witnessed_get(queue):
            queues.append(queue)
            ready.set()
            return await original_get(queue)

        monkeypatch.setattr(asyncio.Queue, "get", witnessed_get)
        stream = bus.follow_async("a", timeout_s)
        task = None
        try:
            if phase == "waiting":
                task = asyncio.create_task(anext(stream))
                await asyncio.wait_for(ready.wait(), 2)
                assert len(queues[0]._getters) == 1 and bus._subscribers
                task.cancel()
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await asyncio.wait_for(task, 1)
            elif phase == "yield":
                bus.publish("a", event())
                assert await anext(stream) == event()
                assert bus._subscribers
                # Leave a scheduled fanout callback pending as the subscription closes.
                bus.publish("a", event("queued-late"))
        finally:
            if task is not None:
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            await stream.aclose()
            await stream.aclose()
        assert bus._subscribers == {} and all(not queue._getters for queue in queues)
        assert set(threads()) == original_threads
        with pytest.raises(StopAsyncIteration):
            await anext(stream)
        bus.publish("a", event("after"))

    asyncio.run(scenario())
    assert bus.history("a")[-1] == event("after")
    bus.publish("a", event("after-loop"))

    async def replay_on_new_loop():
        assert [item async for item in bus.follow_async("a", 0)] == bus.history("a")

    asyncio.run(replay_on_new_loop())
    assert bus._subscribers == {}


@pytest.mark.parametrize("failure", ["invalid-id", "corruption"])
def test_async_subscription_error_and_idle_cleanup(tmp_path, failure):
    bus = EventBus(tmp_path)
    job_id = "../a" if failure == "invalid-id" else "a"
    if failure == "corruption":
        bus.publish("a", event())
        log = job_dir(tmp_path, "a") / EVENT_LOG
        log.write_text("invalid\n" + log.read_text())

    async def scenario():
        stream = bus.follow_async(job_id, 15)
        try:
            with pytest.raises((ValueError, json.JSONDecodeError)):
                await anext(stream)
        finally:
            await stream.aclose()
        assert bus._subscribers == {}
        assert [item async for item in bus.follow_async("missing", 0)] == []
        assert bus._subscribers == {}

    asyncio.run(scenario())
