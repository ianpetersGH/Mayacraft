"""Build queue tests: FIFO worker, positions, queue events and the run_record bridge."""

import json
import re
import threading
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from mayacraft import paths
from mayacraft.config import AppConfig, Config, FakeConfig, LlmConfig
from mayacraft.jobs import queue
from mayacraft.jobs import queue as queue_module
from mayacraft.jobs.events import EventBus, is_terminal
from mayacraft.jobs.queue import BuildQueue, new_job_id, run_record
from mayacraft.jobs.store import Store
from mayacraft.models import BuildRequest, JobRecord
from mayacraft.pipeline import job as pipeline_job
from mayacraft.providers.fake import FakeProvider

WAIT_S = 5.0
NOW = ("Starting now", {"position": 0})


def wait_for(predicate, timeout_s=WAIT_S):
    deadline = time.monotonic() + timeout_s
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("condition not met in time")
        time.sleep(0.01)


@pytest.fixture
def config(tmp_path):
    return Config(app=AppConfig(data_dir=tmp_path / "data"), llm=LlmConfig(provider="fake"))


@pytest.fixture
def store(tmp_path):
    index = Store(tmp_path / "index.db")
    yield index
    index.close()


@pytest.fixture
def bus(config):
    return EventBus(config.app.data_dir)


def queue_events(bus, job_id):
    return [(event.message, event.data) for event in bus.history(job_id) if event.stage == "queue"]


class BlockingRunner:
    """Runs records one by one, each held until its gate opens."""

    def __init__(self, store, fail=None):
        self.store = store
        self.fail = fail or {}
        self.order, self.gates = [], {}
        self.active = self.max_active = 0
        self.lock = threading.Lock()

    def gate(self, record_id):
        with self.lock:
            return self.gates.setdefault(record_id, threading.Event())

    def __call__(self, record):
        with self.lock:
            self.order.append(record.id)
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        self.store.update_job(record.id, status="running")
        try:
            assert self.gate(record.id).wait(WAIT_S)
            if record.id in self.fail:
                self.store.update_job(record.id, status="failed")
                raise self.fail[record.id]
            self.store.update_job(record.id, status="done")
        finally:
            with self.lock:
                self.active -= 1

    def running(self, record_id):
        return lambda: record_id in self.order


@pytest.fixture
def make_queue(store, bus, config):
    queues = []

    def make(runner):
        built = BuildQueue(store, bus, config=config, runner=runner)
        queues.append((built, runner))
        return built

    yield make
    for built, runner in queues:
        for gate in getattr(runner, "gates", {}).values():
            gate.set()
        built.stop(timeout_s=WAIT_S)


def test_new_job_id_format():
    assert re.fullmatch(r"\d{14}-[0-9a-f]{8}", new_job_id())
    paths.job_dir(Path("data"), new_job_id())


def test_fifo_one_at_a_time_positions_and_events(store, bus, make_queue):
    runner = BlockingRunner(store)
    queue = make_queue(runner)
    queue.start()
    first, position = queue.submit(BuildRequest("a castle", "big"), provider="fake")
    assert position == 0
    assert store.get_job(first.id).created_at == first.created_at
    assert (first.text, first.size_class, first.provider) == ("a castle", "big", "fake")
    wait_for(runner.running(first.id))
    second, second_position = queue.submit(BuildRequest("a boat"), provider="fake")
    third, third_position = queue.submit(BuildRequest("a tree"), provider="fake")
    assert (second_position, third_position) == (1, 2)
    assert [queue.position(r.id) for r in (first, second, third)] == [0, 1, 2]
    assert queue.position("unknown") is None

    runner.gate(first.id).set()
    wait_for(runner.running(second.id))
    assert [queue.position(r.id) for r in (first, second, third)] == [None, 0, 1]
    runner.gate(second.id).set()
    wait_for(runner.running(third.id))
    runner.gate(third.id).set()
    wait_for(lambda: store.get_job(third.id).status == "done")

    assert runner.order == [first.id, second.id, third.id]
    assert runner.max_active == 1
    assert queue_events(bus, first.id) == [NOW, NOW]
    assert queue_events(bus, second.id) == [("1 in line", {"position": 1}), NOW]
    in_line = [("2 in line", {"position": 2}), ("1 in line", {"position": 1}), NOW]
    assert queue_events(bus, third.id) == in_line


def test_submissions_before_start_run_in_order(store, bus, make_queue):
    runner = BlockingRunner(store)
    queue = make_queue(runner)
    records = [queue.submit(BuildRequest(f"build {n}"), provider="fake") for n in range(3)]
    assert [position for _, position in records] == [0, 1, 2]
    assert [record.created_at for record, _ in records] == sorted(r.created_at for r, _ in records)
    for record, _ in records:
        runner.gate(record.id).set()
    queue.start()
    wait_for(lambda: len(runner.order) == 3)
    assert runner.order == [record.id for record, _ in records]
    assert queue_events(bus, records[1][0].id) == [("1 in line", {"position": 1})] * 2 + [NOW]


def test_position_is_frozen_while_submit_reports_idle_zero(store, bus, make_queue):
    runner = BlockingRunner(store)
    queue = make_queue(runner)
    first, first_position = queue.submit(BuildRequest("first"), provider="fake")
    second, second_position = queue.submit(BuildRequest("second"), provider="fake")
    assert (first_position, second_position) == (0, 1)
    assert store.get_job(first.id).status == "queued"
    assert [queue.position(first.id), queue.position(second.id)] == [1, 2]
    queue.start()
    wait_for(runner.running(first.id))
    assert [queue.position(first.id), queue.position(second.id)] == [0, 1]
    assert queue_events(bus, second.id) == [("1 in line", {"position": 1})] * 2


def test_worker_survives_runner_exception(store, make_queue, caplog):
    runner = BlockingRunner(store)
    queue = make_queue(runner)
    failing, _ = queue.submit(BuildRequest("broken"), provider="fake")
    after, _ = queue.submit(BuildRequest("fine"), provider="fake")
    runner.fail[failing.id] = RuntimeError("runner exploded")
    runner.gate(failing.id).set()
    runner.gate(after.id).set()
    queue.start()
    wait_for(lambda: store.get_job(after.id).status == "done")
    assert runner.order == [failing.id, after.id]
    assert "runner exploded" in caplog.text
    assert queue.stop(timeout_s=WAIT_S) is True


def test_stop_does_not_preempt_running_job(store, make_queue):
    runner = BlockingRunner(store)
    queue = make_queue(runner)
    running, _ = queue.submit(BuildRequest("slow"), provider="fake")
    waiting, _ = queue.submit(BuildRequest("later"), provider="fake")
    queue.start()
    wait_for(runner.running(running.id))
    started = time.monotonic()
    assert queue.stop(timeout_s=0.1) is False
    assert time.monotonic() - started < 1.0
    runner.gate(running.id).set()
    assert queue.stop(timeout_s=WAIT_S) is True
    assert store.get_job(running.id).status == "done"
    assert store.get_job(waiting.id).status == "queued"
    assert runner.order == [running.id]


def test_idle_stop_and_idempotent_restartable_start(store, make_queue):
    runner = BlockingRunner(store)
    queue = make_queue(runner)
    assert queue.stop(timeout_s=0.1) is True
    queue.start()
    worker = queue._thread
    queue.start()
    assert queue._thread is worker
    assert sum(t.name == "build-queue" and t.is_alive() for t in threading.enumerate()) == 1
    assert queue.stop(timeout_s=WAIT_S) is True
    queue.start()
    record, _ = queue.submit(BuildRequest("again"), provider="fake")
    runner.gate(record.id).set()
    wait_for(lambda: store.get_job(record.id).status == "done")


# run_record


@pytest.fixture
def record(store):
    job = JobRecord(
        "20261005200000-a1b2c3d4", "2026-10-05T20:00:00+00:00", "a pink castle", "big",
        "snow", "new", "fake",
    )  # fmt: skip
    store.add_job(job)
    return job


@pytest.fixture
def stage_updates(store, monkeypatch):
    updates = []
    original = store.update_job

    def update_job(job_id, **fields):
        if "stage" in fields:
            updates.append(fields["stage"])
        return original(job_id, **fields)

    monkeypatch.setattr(store, "update_job", update_job)
    return updates


def fake_run_job(calls, events=(), title=None, error=None):
    def run_job(ctx, start, stop, *, controller):
        calls.append((ctx, start, stop, controller))
        if title is not None:
            (ctx.job_dir / paths.BRIEF).write_text(json.dumps({"title": title}))
        for stage, status in events:
            ctx.emit(stage, status, f"{stage} {status}")
        if error is not None:
            raise error

    return run_job


STARTED = [("plan", "started"), ("plan", "progress"), ("job", "started"), ("queue", "started")]
STARTED += [("design", "started"), ("design", "done"), ("job", "done")]


def test_run_record_done(config, bus, store, record, stage_updates, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline_job, "run_job", fake_run_job(calls, STARTED, "Pink Castle"))
    controller = object()
    run_record(record, config=config, bus=bus, store=store, controller=controller)
    directory = paths.job_dir(config.app.data_dir, record.id)
    assert directory.is_dir()
    ctx, start, stop, passed_controller = calls[0]
    assert (ctx.job_dir, start, stop) == (directory, "plan", None)
    assert passed_controller is controller
    assert ctx.request == BuildRequest("a pink castle", "big", "snow", "new")
    assert isinstance(ctx.provider, FakeProvider)
    assert stage_updates == ["plan", "design"]
    assert store.get_job(record.id) == replace(
        record, status="done", stage="design", world_id=record.id, title="Pink Castle"
    )
    assert [(e.stage, e.status) for e in bus.history(record.id)] == STARTED


@pytest.mark.parametrize("brief", ["{not json", '{"summary": "no title"}', "[1]"])
def test_unreadable_brief_title_is_none(config, bus, store, record, monkeypatch, brief):
    def run_job(ctx, start, stop, *, controller):
        (ctx.job_dir / paths.BRIEF).write_text(brief)

    monkeypatch.setattr(pipeline_job, "run_job", run_job)
    run_record(record, config=config, bus=bus, store=store)
    result = store.get_job(record.id)
    assert (result.status, result.title, result.world_id) == ("done", None, record.id)


@pytest.mark.parametrize(
    ("start", "stop", "exported"),
    [("plan", "check", False), ("export", "export", True), ("publish", None, False)],
)
def test_run_record_world_only_when_export_in_range(
    config, bus, store, record, monkeypatch, start, stop, exported
):
    monkeypatch.setattr(pipeline_job, "run_job", fake_run_job([]))
    run_record(record, config=config, bus=bus, store=store, start=start, stop=stop)
    result = store.get_job(record.id)
    assert (result.status, result.title) == ("done", None)
    assert result.world_id == (record.id if exported else None)


def test_run_record_failure_reraises_original(config, bus, store, record, monkeypatch):
    error = RuntimeError("x" * 3000)
    monkeypatch.setattr(
        pipeline_job, "run_job", fake_run_job([], [("plan", "started")], None, error)
    )
    with pytest.raises(RuntimeError) as raised:
        run_record(record, config=config, bus=bus, store=store)
    assert raised.value is error
    result = store.get_job(record.id)
    assert (result.status, result.stage, result.world_id) == ("failed", "plan", None)
    assert result.error == f"RuntimeError: {'x' * 3000}"[:2000]
    assert len(result.error) == 2000


def test_bus_failure_in_sink_propagates(config, bus, store, record, stage_updates, monkeypatch):
    failure = OSError("disk full")
    seen = []

    def publish(job_id, event):
        raise failure

    def run_job(ctx, start, stop, *, controller):
        try:
            ctx.emit("plan", "started", "Planning")
        except OSError as error:
            seen.append(error)
            raise

    monkeypatch.setattr(bus, "publish", publish)
    monkeypatch.setattr(pipeline_job, "run_job", run_job)
    with pytest.raises(OSError) as raised:
        run_record(record, config=config, bus=bus, store=store)
    assert seen == [failure] and raised.value is failure
    assert stage_updates == []
    assert store.get_job(record.id).status == "failed"


def test_invalid_record_id_rejected_before_any_change(config, bus, store, monkeypatch):
    bad = JobRecord("../escape", "2026-10-05T20:00:00+00:00", "x", "small", "grass", "new", "f")
    store.add_job(bad)
    calls = []
    monkeypatch.setattr(pipeline_job, "run_job", fake_run_job(calls))
    with pytest.raises(ValueError, match="invalid job id"):
        run_record(bad, config=config, bus=bus, store=store)
    assert not config.app.data_dir.exists()
    assert calls == []
    assert store.get_job(bad.id).status == "queued"


def test_default_runner_is_run_record(config, bus, store, record, make_queue, monkeypatch):
    seen = []

    def fake_run_record(record, **kwargs):
        seen.append((record.id, kwargs))
        store.update_job(record.id, status="done")

    monkeypatch.setattr(queue_module, "run_record", fake_run_record)
    make_queue(None).start()
    wait_for(lambda: seen)
    assert seen == [(record.id, {"config": config, "bus": bus, "store": store, "controller": None})]


MESSAGE = "Something went wrong. A grown-up can look at the details."
RESPONSES = Path(__file__).parents[1] / "fixtures/jobs/snowman/llm"


@pytest.fixture
def queued_job(tmp_path):
    config = Config(
        app=AppConfig(data_dir=tmp_path),
        llm=LlmConfig(provider="fake", fake=FakeConfig(str(tmp_path / "missing"))),
    )
    store, bus = Store(paths.db_path(tmp_path)), EventBus(tmp_path)
    record = JobRecord("setup", "2026-10-05T00:00:00Z", "a snowman", "small", "snow", "new", "fake")
    store.add_job(record)
    state = SimpleNamespace(config=config, store=store, bus=bus, record=record)
    try:
        yield state
    finally:
        store.close()


def _run(queued_job, **kwargs):
    return queue.run_record(
        queued_job.record,
        config=queued_job.config,
        store=queued_job.store,
        bus=queued_job.bus,
        **kwargs,
    )


def _assert_failed(queued_job, error):
    description = f"{type(error).__name__}: {error}"[:2000]
    record = queued_job.store.get_job(queued_job.record.id)
    assert record.status == "failed" and record.error == description
    assert len(record.error) <= 2000
    events = queued_job.bus.history(record.id)
    assert len(events) == 1 and is_terminal(events[0])
    assert (events[0].stage, events[0].status, events[0].message) == ("job", "failed", MESSAGE)
    assert events[0].data == {"stage": "job", "error": description}
    assert datetime.fromisoformat(events[0].ts).tzinfo == UTC


def _with_responses(queued_job):
    queued_job.config = replace(
        queued_job.config, llm=LlmConfig(provider="fake", fake=FakeConfig(str(RESPONSES)))
    )


def test_real_pipeline_failure_after_handoff_has_no_duplicate_terminal(queued_job):
    _with_responses(queued_job)
    with pytest.raises(ValueError, match="reversed") as caught:
        _run(queued_job, start="publish", stop="plan")
    _assert_failed(queued_job, caught.value)


def test_real_plan_design_success_has_one_done_terminal(queued_job):
    _with_responses(queued_job)
    _run(queued_job, start="plan", stop="design")
    record = queued_job.store.get_job(queued_job.record.id)
    assert record.status == "done" and record.world_id is None and record.title == "Snowman Friend"
    terminals = [event for event in queued_job.bus.history(record.id) if is_terminal(event)]
    assert len(terminals) == 1 and terminals[0].status == "done"
