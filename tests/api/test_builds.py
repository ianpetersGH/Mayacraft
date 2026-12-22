"""Build API validation, JSON, safe files and exactly-once event streams."""

import asyncio
import json
from threading import Condition, Thread
from threading import enumerate as threads
from types import SimpleNamespace

import anyio
import pytest
from starlette.requests import ClientDisconnect

from mayacraft import paths
from mayacraft.api import builds
from mayacraft.api.app import create_app
from mayacraft.config import AppConfig, Config, LlmConfig
from mayacraft.jobs.events import EventBus
from mayacraft.jobs.store import Store
from mayacraft.models import BuildRequest, Event, JobRecord
from mayacraft.world.basemaps import BASEMAPS
from tests import asgi


class FakeQueue:
    def __init__(self):
        self.submitted = []
        self.positions = {}

    def submit(self, request, *, provider):
        self.submitted.append((request, provider))
        return JobRecord(
            "submitted", "2026-10-05T00:00:00Z", provider=provider, **request.to_dict()
        ), 2

    def position(self, job_id):
        return self.positions.get(job_id)


@pytest.fixture
def api(tmp_path):
    config = Config(app=AppConfig(data_dir=tmp_path), llm=LlmConfig(provider="fake"))
    store, bus, queue = Store(paths.db_path(tmp_path)), EventBus(tmp_path), FakeQueue()
    app = create_app(config, store=store, bus=bus, queue=queue, web_dir=tmp_path / "absent")
    yield SimpleNamespace(app=app, store=store, bus=bus, queue=queue, data=tmp_path)
    store.close()


def _job(api, job_id="castle", *, created_at="2026-10-05T00:00:00Z", status="queued"):
    record = JobRecord(job_id, created_at, "castle", "medium", "grass", "new", "fake", status)
    api.store.add_job(record)
    directory = paths.job_dir(api.data, job_id)
    directory.mkdir(parents=True)
    return record, directory


def test_submit_defaults_and_stripped_boundaries(api):
    for text in ("  a castle \n", " x ", " " + "x" * 2000 + "\n"):
        status, _, body = asgi.request(api.app, "POST", "/api/builds", json={"text": text})
        assert (status, json.loads(body)) == (201, {"job_id": "submitted", "position": 2})
        assert api.queue.submitted[-1] == (BuildRequest(text.strip()), "fake")


@pytest.mark.parametrize("basemap", BASEMAPS)
@pytest.mark.parametrize("size_class", ["small", "medium", "big", "huge"])
@pytest.mark.parametrize("mode", ["new", "add"])  # change needs a world: see below
def test_submit_model_literals_and_basemaps(api, basemap, size_class, mode):
    payload = dict(text="castle", size_class=size_class, basemap=basemap, mode=mode)
    status, _, body = asgi.request(api.app, "POST", "/api/builds", json=payload)
    assert (status, json.loads(body)) == (201, {"job_id": "submitted", "position": 2})
    assert api.queue.submitted == [(BuildRequest(**payload), "fake")]


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({}, "text"),
        ({"text": " \n "}, "text"),
        ({"text": "x" * 2001}, "text"),
        ({"text": 1}, "text"),
        ({"text": None}, "text"),
        ({"text": "x", "size_class": "large"}, "size_class"),
        ({"text": "x", "mode": "replace"}, "mode"),
        ({"text": "x", "basemap": "lava"}, "basemap"),
    ],
)
def test_invalid_submission_is_clear_422_without_queue_submit(api, payload, field):
    status, _, body = asgi.request(api.app, "POST", "/api/builds", json=payload)
    assert status == 422
    detail = json.loads(body)["detail"]
    assert any(error["loc"][-1] == field and error["msg"] for error in detail)
    assert api.queue.submitted == []


def test_list_empty_and_newest_fifty_with_positions(api):
    assert json.loads(asgi.request(api.app, "GET", "/api/builds")[2]) == {"jobs": []}
    records = [_job(api, f"job-{i:02d}")[0] for i in range(55)]
    api.queue.positions = {"job-54": 0, "job-53": 2}
    status, _, body = asgi.request(api.app, "GET", "/api/builds")
    assert status == 200
    assert json.loads(body) == {
        "jobs": [
            record.to_dict() | {"position": api.queue.position(record.id)}
            for record in reversed(records[5:])
        ]
    }


def test_get_job_optional_stage_objects_and_position(api):
    record, directory = _job(api)
    for position in (0, 3, None):
        api.queue.positions[record.id] = position
        status, _, body = asgi.request(api.app, "GET", "/api/builds/castle")
        assert (status, json.loads(body)) == (
            200,
            {"job": record.to_dict(), "position": position, "brief": None, "report": None},
        )
    (directory / paths.BRIEF).write_text('{"title":"Castle"}')
    (directory / paths.REPORT).write_text('{"ok":true}')
    result = json.loads(asgi.request(api.app, "GET", "/api/builds/castle")[2])
    assert result == {
        "job": record.to_dict(),
        "position": None,
        "brief": {"title": "Castle"},
        "report": {"ok": True},
    }
    (directory / paths.BRIEF).write_text("{")
    (directory / paths.REPORT).write_text("[]")
    result = json.loads(asgi.request(api.app, "GET", "/api/builds/castle")[2])
    assert result["brief"] is result["report"] is None


@pytest.mark.parametrize("job_id", ["unknown", ".", "..", "bad!", "a" * 129, "../castle"])
@pytest.mark.parametrize("suffix", ["", "/events", "/preview.png", "/files/build.py"])
def test_unknown_invalid_and_traversal_jobs_are_404(api, job_id, suffix):
    _job(api)
    assert asgi.request(api.app, "GET", f"/api/builds/{job_id}{suffix}")[0] == 404
    assert not api.bus._subscribers


@pytest.mark.parametrize(
    "name", [paths.PREVIEW, paths.BRIEF, paths.BUILD_SCRIPT, paths.RUN_LOG, paths.REPORT]
)
def test_regular_files_and_content_type(api, name):
    _, directory = _job(api)
    content = b"\x89PNG\r\n" if name == paths.PREVIEW else b'{"hello":"castle"}\n'
    (directory / name).write_bytes(content)
    suffix = name if name == paths.PREVIEW else "files/" + name
    status, headers, body = asgi.request(api.app, "GET", "/api/builds/castle/" + suffix)
    expected_type = (
        "image/png"
        if name == paths.PREVIEW
        else ("application/json" if name.endswith(".json") else "text/plain; charset=utf-8")
    )
    assert (status, body, headers["content-type"]) == (200, content, expected_type)


@pytest.mark.parametrize("kind", ["directory", "missing"])
@pytest.mark.parametrize("name", [paths.PREVIEW, paths.BUILD_SCRIPT])
def test_unreadable_files_are_404(api, name, kind):
    _, directory = _job(api)
    target = directory / name
    if kind == "directory":
        target.mkdir()
    suffix = name if name == paths.PREVIEW else "files/" + name
    assert asgi.request(api.app, "GET", "/api/builds/castle/" + suffix)[0] == 404


@pytest.mark.parametrize("name", ["log.jsonl", "canvas.npz", "preview.png", "secret", "../secret"])
def test_nonallowlisted_file_is_404(api, name):
    _job(api)
    assert asgi.request(api.app, "GET", "/api/builds/castle/files/" + name)[0] == 404


def _frames(chunks):
    return [frame for frame in b"".join(chunks).split(b"\n\n") if frame]


def _parsed(chunks):
    return [
        json.loads(frame.removeprefix(b"data: "))
        for frame in _frames(chunks)
        if frame.startswith(b"data: ")
    ]


@pytest.mark.parametrize("terminal_status", ["done", "failed"])
def test_sse_replays_history_and_finishes_on_job_terminal(api, terminal_status):
    _job(api)
    events = [Event("1", "run", "done"), Event("2", "job", terminal_status)]
    for event in events:
        api.bus.publish("castle", event)
    status, headers, body = asgi.request(api.app, "GET", "/api/builds/castle/events")
    assert status == 200
    assert headers["content-type"] == "text/event-stream; charset=utf-8"
    assert _parsed([body]) == [event.to_dict() for event in events]
    assert len(_frames([body])) == 2
    assert not api.bus._subscribers


def test_sse_exactly_once_across_idle_replays_and_live_events(api, monkeypatch):
    monkeypatch.setattr(builds, "SSE_IDLE_S", 0.05)
    _job(api)
    for event in (Event("1", "plan", "started"), Event("2", "plan", "done")):
        api.bus.publish("castle", event)
    observed, errors, condition = [], [], Condition()

    async def observed_app(scope, receive, send):
        async def observe(message):
            if message["type"] == "http.response.body" and message.get("body"):
                with condition:
                    observed.append(message["body"])
                    condition.notify_all()
            await send(message)

        await api.app(scope, receive, observe)

    def publish_after_idle():
        try:
            for idle_count, event in (
                (3, Event("3", "run", "started")),
                (4, Event("4", "run", "done")),
            ):
                with condition:
                    assert condition.wait_for(
                        lambda count=idle_count: observed.count(b": keepalive\n\n") >= count,
                        timeout=2,
                    ), "stream did not survive idle intervals"
                api.bus.publish("castle", event)
            api.bus.publish("castle", Event("5", "job", "done"))
        except BaseException as error:
            errors.append(error)

    publisher = Thread(target=publish_after_idle)
    publisher.start()
    try:
        chunks = asgi.stream(observed_app, "/api/builds/castle/events", max_events=20, timeout_s=3)
    finally:
        publisher.join(timeout=3)
    assert not publisher.is_alive() and not errors
    history = [event.to_dict() for event in api.bus.history("castle")]
    assert len(history) == 5
    assert _parsed(chunks) == history
    frames = _frames(chunks)
    assert frames.count(b": keepalive") >= 4
    assert frames[0].startswith(b"data: ") and frames[-1].startswith(b"data: ")
    assert all(frame == b": keepalive" or frame.startswith(b"data: ") for frame in frames)
    assert not api.bus._subscribers


@pytest.mark.parametrize("max_events,timeout_s", [(1, 1), (20, 0.12)])
def test_disconnect_closes_active_follow(api, monkeypatch, max_events, timeout_s):
    monkeypatch.setattr(builds, "SSE_IDLE_S", 0.05)
    _job(api)
    api.bus.publish("castle", Event("1", "plan", "started"))
    chunks = asgi.stream(
        api.app, "/api/builds/castle/events", max_events=max_events, timeout_s=timeout_s
    )
    assert _parsed(chunks) == [event.to_dict() for event in api.bus.history("castle")]
    assert "castle" not in api.bus._subscribers


@pytest.mark.parametrize(
    ("cancellation", "spec_version"), [("task", "2.3"), ("task", "2.4"), ("disconnect", "2.3")]
)
@pytest.mark.parametrize("phase", ["before", "wait", "send"])
def test_sse_cancellation_interrupts_default_idle(
    api, monkeypatch, cancellation, phase, spec_version
):
    assert builds.SSE_IDLE_S == 15.0
    if phase == "send":
        api.bus.publish("castle", Event("1", "plan", "started"))

    async def scenario():
        ready, release, disconnected = asyncio.Event(), asyncio.Event(), asyncio.Event()
        queues = []
        original_get = asyncio.Queue.get
        original_threads = set(threads())

        async def witnessed_get(queue):
            queues.append(queue)
            ready.set()
            return await original_get(queue)

        monkeypatch.setattr(asyncio.Queue, "get", witnessed_get)

        async def receive():
            await disconnected.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            paused = (phase == "before" and message["type"] == "http.response.start") or (
                phase == "send" and message.get("body")
            )
            if paused:
                ready.set()
                await release.wait()

        iterator = builds._events(api.bus, "castle")
        response = builds._EventResponse(iterator, media_type="text/event-stream")
        scope = asgi._scope("GET", "/events", b"")
        scope["asgi"]["spec_version"] = spec_version
        task = asyncio.create_task(response(scope, receive, send))
        try:
            await asyncio.wait_for(ready.wait(), 2)
            if phase == "wait":
                assert len(queues) == 1 and len(queues[0]._getters) == 1
            assert bool(api.bus._subscribers) == (phase != "before")
            assert not task.done()
            if cancellation == "task":
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await asyncio.wait_for(task, 1)
            else:
                disconnected.set()
                await asyncio.wait_for(task, 1)
        finally:
            release.set()
            disconnected.set()
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await iterator.aclose()
            await iterator.aclose()
        assert task.done() and not api.bus._subscribers
        assert all(not queue._getters for queue in queues)
        assert set(threads()) == original_threads

    anyio.run(scenario)


@pytest.mark.parametrize("terminal", ["done", "failed"])
@pytest.mark.parametrize("spec_version", ["2.3", "2.4"])
def test_sse_send_failure_closes_suspended_terminal(api, terminal, spec_version):
    api.bus.publish("castle", Event("1", "job", terminal))

    async def scenario():
        scope = asgi._scope("GET", "/events", b"")
        scope["asgi"]["spec_version"] = spec_version
        blocked = asyncio.Event()
        iterator = builds._events(api.bus, "castle")
        response = builds._EventResponse(iterator)

        async def receive():
            await blocked.wait()

        async def send(message):
            if message.get("body"):
                assert api.bus._subscribers
                raise OSError("client went away")

        error = ClientDisconnect if spec_version == "2.4" else OSError
        try:
            with pytest.raises(error):
                await response(scope, receive, send)
        finally:
            await iterator.aclose()
        assert not api.bus._subscribers

    anyio.run(scenario)


def test_add_mode_into_a_chosen_world(api):
    from mayacraft.models import BBox, WorldMeta
    from mayacraft.world.library import WorldLibrary

    meta = WorldMeta(
        job_id="castle",
        title="Castle",
        origin=(0, -40, 0),
        bbox=BBox((0, -40, 0), (9, -30, 9)),
        basemap="grass",
        created_at="2026-10-05T00:00:00Z",
        spawn=(0, -39, 12),
        face=(0, -39, 0),
    )
    WorldLibrary(api.data).create("castle", meta)
    payload = {"text": "a tower", "mode": "add", "parent_world_id": "castle"}
    status, _, _ = asgi.request(api.app, "POST", "/api/builds", json=payload)
    assert status == 201
    assert api.queue.submitted[-1][0].parent_world_id == "castle"

    unknown = {**payload, "parent_world_id": "nowhere"}
    status, _, body = asgi.request(api.app, "POST", "/api/builds", json=unknown)
    assert (status, json.loads(body)["detail"]) == (422, "unknown world: nowhere")

    new_mode = {**payload, "mode": "new"}
    status, _, body = asgi.request(api.app, "POST", "/api/builds", json=new_mode)
    assert status == 422 and b"only for mode 'add' or 'change'" in body
    assert len(api.queue.submitted) == 1


def test_change_mode_needs_a_world_with_a_build(api):
    from mayacraft.models import BBox, WorldMeta
    from mayacraft.world.library import WorldLibrary

    for world_id in ("cat", "bare"):
        WorldLibrary(api.data).create(
            world_id,
            WorldMeta(
                world_id,
                world_id,
                (0, -40, 0),
                BBox((0, -40, 0), (1, -39, 1)),
                "grass",
                "2026-10-05T00:00:00Z",
                (0, -39, 3),
                (0, -39, 0),
            ),
        )
    job = paths.job_dir(api.data, "cat")
    job.mkdir(parents=True)
    (job / paths.BRIEF).write_text("{}")
    (job / paths.BUILD_SCRIPT).write_text("")
    change = {"text": "make it bigger", "mode": "change"}
    status, _, body = asgi.request(api.app, "POST", "/api/builds", json=change)
    assert status == 422 and b"needs parent_world_id" in body
    bare = {**change, "parent_world_id": "bare"}
    status, _, body = asgi.request(api.app, "POST", "/api/builds", json=bare)
    assert (status, json.loads(body)["detail"]) == (422, "world bare has no build to change")
    status, _, _ = asgi.request(
        api.app, "POST", "/api/builds", json={**change, "parent_world_id": "cat"}
    )
    assert status == 201 and api.queue.submitted[-1][0].mode == "change"
