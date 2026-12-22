"""CLI builds against queue doubles and the real store and event bus."""

import os
from dataclasses import asdict
from datetime import datetime, timedelta
from hashlib import sha256
from threading import Event as Signal
from types import SimpleNamespace

import pytest

from mayacraft import paths
from mayacraft.cli import build
from mayacraft.cli.main import main
from mayacraft.jobs.events import EventBus
from mayacraft.jobs.store import Store
from mayacraft.models import Event, JobRecord


def read_job(data, job_id="cli-castle"):
    store = Store(paths.db_path(data))
    try:
        return store.get_job(job_id)
    finally:
        store.close()


def test_build_streams_live_after_idle_exactly_once(cli_config, monkeypatch, capsys):
    prefix, data = cli_config
    consumed = Signal()
    buses = []

    class ObservedBus(EventBus):
        def follow(self, job_id, timeout_s=None):
            assert timeout_s == build.FOLLOW_IDLE_S
            following = super().follow(job_id, timeout_s)
            try:
                for event in following:
                    yield event
                    consumed.set()
            finally:
                following.close()

    monkeypatch.setattr(build, "EventBus", ObservedBus)
    monkeypatch.setattr(build, "DockerController", lambda config: pytest.fail("Docker used"))

    def run_record(record, *, config, bus, store, controller=None, start="plan", stop=None):
        assert read_job(data).status == "queued"
        assert record.text == "a castle" and record.provider == config.llm.provider == "fake"
        assert (record.size_class, record.basemap, record.mode) == ("big", "snow", "new")
        assert datetime.fromisoformat(record.created_at).utcoffset() == timedelta(0)
        assert (controller, start, stop) == (None, "plan", "export")
        buses.append(bus)
        store.update_job(record.id, status="running")
        first = Event(record.created_at, "plan", "started", "Planning")
        bus.publish(record.id, first)
        assert consumed.wait(1), "subscriber did not consume progress during run_record"
        # Give follow two idle intervals, forcing replay of the already printed prefix.
        assert not Signal().wait(build.FOLLOW_IDLE_S * 2.5)
        bus.publish(record.id, first)  # Identical records are separate events, not duplicates.
        bus.publish(record.id, Event(record.created_at, "export", "done", "Exported"))
        store.update_job(record.id, status="done", world_id=record.id)
        bus.publish(record.id, Event(record.created_at, "job", "done", "Ready"))

    monkeypatch.setattr(build.queue, "run_record", run_record)
    assert (
        main(prefix + ["build", "a castle", "--size", "big", "--ground", "snow", "--no-publish"])
        == 0
    )
    output = capsys.readouterr()
    assert output.err == ""
    assert output.out.splitlines() == ["cli-castle"] + [
        f"{event.stage} {event.status} {event.message}" for event in buses[0].history("cli-castle")
    ]
    assert read_job(data).status == "done"
    assert buses[0]._subscribers == {}


def test_failed_job_prints_stored_error_and_closes_stream(cli_config, monkeypatch, capsys):
    prefix, data = cli_config
    buses = []

    def run_record(record, *, config, bus, store, **kwargs):
        buses.append(bus)
        store.update_job(record.id, status="failed", error="ProviderError: fake sequence exhausted")
        bus.publish(record.id, Event(record.created_at, "job", "failed", "Failed"))
        raise RuntimeError("original exception")

    monkeypatch.setattr(build.queue, "run_record", run_record)
    assert main(prefix + ["build", "a castle", "--no-publish"]) == 1
    output = capsys.readouterr()
    assert output.err == "ProviderError: fake sequence exhausted\n"
    assert output.out.splitlines() == ["cli-castle", "job failed Failed"]
    assert read_job(data).status == "failed"
    assert buses[0]._subscribers == {}


@pytest.mark.parametrize("no_publish,stop", [(False, None), (True, "export")])
def test_default_request_and_controller(cli_config, monkeypatch, no_publish, stop):
    prefix, data = cli_config
    controller = object()
    monkeypatch.setattr(build, "DockerController", lambda config: controller)

    def run_record(record, *, config, bus, store, **kwargs):
        assert (record.size_class, record.basemap, record.mode) == ("medium", "grass", "add")
        assert kwargs == {
            "start": "plan",
            "stop": stop,
            "controller": None if no_publish else controller,
        }
        store.update_job(record.id, status="done")
        # The CLI must also terminate promptly if a runner fails to emit a terminal event.

    monkeypatch.setattr(build.queue, "run_record", run_record)
    assert (
        main(
            prefix
            + ["build", "a castle", "--mode", "add"]
            + (["--no-publish"] if no_publish else [])
        )
        == 0
    )
    assert read_job(data).status == "done"


@pytest.mark.parametrize(
    "args", [[], ["--size", "tiny"], ["--ground", "bogus"], ["--mode", "other"]]
)
def test_build_usage(cli_config, args):
    prefix, data = cli_config
    command = ["build"] if not args else ["build", "a castle", *args]
    assert main(prefix + command) == 2
    assert not data.exists()


def snapshot(root):
    """Capture contents, mtimes and listing without following child symlinks."""
    result = {}
    for path in [root, *sorted(root.rglob("*"))]:
        metadata = path.lstat()
        content = None
        if path.is_symlink():
            content = ("link", str(path.readlink()))
        elif path.is_file():
            content = ("file", sha256(path.read_bytes()).hexdigest())
        result[str(path.relative_to(root))] = (metadata.st_mtime_ns, content)
    return result


@pytest.fixture
def source_job(cli_config, monkeypatch):
    prefix, data = cli_config
    source_id, new_id = "source-castle", "fresh-attempt"
    directory = paths.job_dir(data, source_id)
    directory.mkdir(parents=True)
    inputs = {
        paths.BRIEF: b'{"title": "Source castle"}',
        paths.BUILD_SCRIPT: b"# saved build script\n",
        paths.CANVAS: b"saved canvas" * 12000,
        paths.PREVIEW: b"saved preview",
        paths.REPORT: b"old report",
        paths.RUN_LOG: b"old run log",
        "build.1.py": b"old repaired script",
    }
    for name, content in inputs.items():
        (directory / name).write_bytes(content)
    for name in (paths.LLM_DIR, paths.EXPORT_DIR):
        (directory / name).mkdir()
        (directory / name / "old.json").write_bytes(b"do not copy")
    source = JobRecord(
        source_id,
        "20261001T000000+00:00",
        "a castle",
        "small",
        "sand",
        "new",
        "old-provider",
        status="done",
        stage="publish",
        world_id=source_id,
        title="Source castle",
    )
    store = Store(paths.db_path(data))
    store.add_job(source)
    store.close()
    EventBus(data).publish(source_id, Event(source.created_at, "job", "done", "SOURCE ONLY"))
    world = paths.world_dir(data, source_id)
    world.mkdir(parents=True)
    (world / paths.LEVEL_DAT).write_bytes(b"source world")
    (world / paths.WORLD_META).write_bytes(b"source metadata")
    monkeypatch.setattr(build.queue, "new_job_id", lambda: new_id)
    added = []
    original_add = Store.add_job

    def add_job(store, record):
        added.append(record)
        original_add(store, record)

    monkeypatch.setattr(Store, "add_job", add_job)
    return SimpleNamespace(
        prefix=prefix,
        data=data,
        id=source_id,
        directory=directory,
        world=world,
        new_id=new_id,
        inputs=inputs,
        added=added,
    )


def source_snapshot(source):
    return (
        snapshot(source.directory),
        snapshot(source.world),
        asdict(read_job(source.data, source.id)),
    )


@pytest.mark.parametrize("start", ["plan", "design", "run", "check", "export"])
@pytest.mark.parametrize("no_publish", [False, True])
@pytest.mark.parametrize("source_status", ["done", "failed"])
def test_rerun_fresh_attempt(source_job, monkeypatch, capsys, start, no_publish, source_status):
    source = source_job
    store = Store(paths.db_path(source.data))
    store.update_job(
        source.id,
        status=source_status,
        error="old failure" if source_status == "failed" else None,
        parent_world_id="parent-world",
    )
    store.close()
    before = source_snapshot(source)
    controller, calls = object(), []
    monkeypatch.setattr(build, "DockerController", lambda config: controller)
    required = {
        "plan": set(),
        "design": {paths.BRIEF},
        "run": {paths.BRIEF, paths.BUILD_SCRIPT},
        "check": {paths.BRIEF, paths.CANVAS},
        "export": {paths.BRIEF, paths.CANVAS, paths.PREVIEW},
    }[start]
    expected_stop = "export" if no_publish else "publish"

    def run_record(record, *, config, bus, store, controller=None, start="plan", stop=None):
        calls.append((record, controller, start, stop))
        assert record.id == source.new_id != source.id
        assert (record.text, record.size_class, record.basemap, record.mode) == (
            "a castle",
            "small",
            "sand",
            "new",
        )
        assert record.provider == config.llm.provider == "fake"
        assert record.parent_world_id == "parent-world"
        assert datetime.fromisoformat(record.created_at).utcoffset() == timedelta(0)
        assert (record.status, record.stage, record.world_id, record.error, record.title) == (
            "queued",
            None,
            None,
            None,
            None,
        )
        assert store.get_job(record.id) == record
        directory = paths.job_dir(source.data, record.id)
        assert {p.name for p in directory.iterdir()} == required | {paths.EVENT_LOG}
        for name in required:
            assert (directory / name).read_bytes() == source.inputs[name]
        for status in ("started", "progress", "done"):
            bus.publish(record.id, Event(record.created_at, start, status, "NEW ATTEMPT"))
        store.update_job(record.id, status="done")
        bus.publish(record.id, Event(record.created_at, "job", "done", "Ready"))

    monkeypatch.setattr(build.queue, "run_record", run_record)
    args = ["rerun", source.id, "--from", start] + (["--no-publish"] if no_publish else [])
    assert main(source.prefix + args) == 0
    assert len(calls) == len(source.added) == 1
    assert calls[0][1:] == (None if no_publish else controller, start, expected_stop)
    output = capsys.readouterr()
    history = EventBus(source.data).history(source.new_id)
    assert history[0].data == {"source_job": source.id, "from": start, "to": expected_stop}
    assert output.err == ""
    assert output.out.splitlines() == [
        f"rerun of {source.id} as {source.new_id}",
        source.new_id,
    ] + [f"{event.stage} {event.status} {event.message}" for event in history]
    assert source_snapshot(source) == before


@pytest.mark.parametrize("stop", ["plan", "check", "export", "publish"])
def test_rerun_explicit_range_controller(source_job, monkeypatch, stop):
    source = source_job
    controller = object()
    monkeypatch.setattr(build, "DockerController", lambda config: controller)
    received = []

    def run_record(record, *, config, bus, store, controller=None, start="plan", stop=None):
        received.append((start, stop, controller))
        store.update_job(record.id, status="done")

    monkeypatch.setattr(build.queue, "run_record", run_record)
    assert main(source.prefix + ["rerun", source.id, "--from", "plan", "--to", stop]) == 0
    assert received == [("plan", stop, controller if stop == "publish" else None)]


def replace_artifact(artifact, kind, target):
    artifact.unlink()
    if kind == "symlink":
        artifact.symlink_to(target)
    elif kind == "fifo":
        os.mkfifo(artifact)
    elif kind == "directory":
        artifact.mkdir()


def invalid_source_args(source, case):
    args = {
        "unknown": ["rerun", "unknown", "--from", "check"],
        "invalid": ["rerun", "../invalid", "--from", "check"],
        "reversed": ["rerun", source.id, "--from", "check", "--to", "plan"],
        "publish": ["rerun", source.id, "--from", "publish"],
        "conflict": ["rerun", source.id, "--from", "check", "--to", "publish", "--no-publish"],
    }.get(case, ["rerun", source.id, "--from", "check"])
    if case in ("queued", "running"):
        store = Store(paths.db_path(source.data))
        store.update_job(source.id, status=case)
        store.close()
    if case in ("missing", "symlink", "fifo", "directory"):
        replace_artifact(source.directory / paths.BRIEF, case, paths.CANVAS)
        if case == "missing":
            (source.directory / paths.CANVAS).unlink()
    if case == "collision":
        target = paths.job_dir(source.data, source.new_id)
        target.mkdir()
        (target / "existing").write_bytes(b"preserve collision")
    return args


@pytest.mark.parametrize(
    "case",
    [
        "unknown",
        "invalid",
        "queued",
        "running",
        "reversed",
        "publish",
        "conflict",
        "missing",
        "fifo",
        "directory",
        "collision",
    ],
)
def test_rerun_validation_preserves_source(source_job, monkeypatch, capsys, case):
    source = source_job
    args = invalid_source_args(source, case)
    before = source_snapshot(source)
    directories = set(paths.jobs_dir(source.data).iterdir())
    monkeypatch.setattr(build.queue, "run_record", lambda *a, **kw: pytest.fail("runner called"))
    assert main(source.prefix + args) == 2
    assert source_snapshot(source) == before
    assert set(paths.jobs_dir(source.data).iterdir()) == directories
    assert source.added == [] and read_job(source.data, source.new_id) is None
    error = capsys.readouterr().err
    assert error
    if case == "missing":
        assert paths.BRIEF in error and paths.CANVAS in error
    if case in ("queued", "running"):
        assert "source job is still in progress" in error
    if case == "publish":
        assert "use `mayacraft publish <world-id>`" in error
    if case == "collision":
        assert (
            paths.job_dir(source.data, source.new_id) / "existing"
        ).read_bytes() == b"preserve collision"


@pytest.mark.parametrize("preview", ["missing", "directory", "fifo"])
def test_rerun_optional_preview_not_copied_when_invalid(source_job, monkeypatch, preview):
    source = source_job
    replace_artifact(source.directory / paths.PREVIEW, preview, paths.BRIEF)
    before = source_snapshot(source)

    def run_record(record, *, config, bus, store, controller=None, start="plan", stop=None):
        directory = paths.job_dir(source.data, record.id)
        assert {p.name for p in directory.iterdir()} == {paths.BRIEF, paths.CANVAS, paths.EVENT_LOG}

    monkeypatch.setattr(build.queue, "run_record", run_record)
    assert main(source.prefix + ["rerun", source.id, "--from", "export", "--no-publish"]) == 0
    assert source_snapshot(source) == before


def test_rerun_copy_failure_removes_only_its_partial_files(source_job, monkeypatch, capsys):
    source = source_job
    before = source_snapshot(source)
    copy, copies = build.shutil.copy2, []

    def fail_second_copy(src, dst):
        copies.append(dst)
        if len(copies) == 2:
            raise OSError("injected copy failure")
        return copy(src, dst)

    monkeypatch.setattr(build.shutil, "copy2", fail_second_copy)
    monkeypatch.setattr(build.queue, "run_record", lambda *a, **kw: pytest.fail("runner called"))
    assert main(source.prefix + ["rerun", source.id, "--from", "check"]) == 2
    assert len(copies) == 2
    assert not paths.job_dir(source.data, source.new_id).exists()
    assert source.added == [] and read_job(source.data, source.new_id) is None
    assert source_snapshot(source) == before
    assert "injected copy failure" in capsys.readouterr().err


def test_rerun_failed_attempt_leaves_source_untouched(source_job, monkeypatch, capsys):
    source = source_job
    before = source_snapshot(source)

    def run_record(record, *, config, bus, store, controller=None, start="plan", stop=None):
        store.update_job(record.id, status="failed", error="RuntimeError: new attempt failed")
        bus.publish(record.id, Event(record.created_at, "job", "failed", "Attempt failed"))
        raise RuntimeError("original error")

    monkeypatch.setattr(build.queue, "run_record", run_record)
    assert main(source.prefix + ["rerun", source.id, "--from", "plan", "--no-publish"]) == 1
    assert read_job(source.data, source.new_id).status == "failed"
    assert source_snapshot(source) == before
    assert capsys.readouterr().err == "RuntimeError: new attempt failed\n"


@pytest.mark.parametrize("source_id", ["unknown", "../invalid"])
def test_rerun_validation_never_bootstraps_data(cli_config, source_id):
    prefix, data = cli_config
    assert main(prefix + ["rerun", source_id, "--from", "plan"]) == 2
    assert not data.exists()
