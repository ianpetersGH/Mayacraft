"""SQLite store tests: persistence, queue order and thread sharing."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from mayacraft import paths
from mayacraft.jobs.store import Store
from mayacraft.models import JobRecord


@pytest.fixture
def store(tmp_path):
    index = Store(paths.db_path(tmp_path))
    yield index
    index.close()


def job(id="a", created_at="2026-10-04T00:00:00+00:00", **fields):
    return JobRecord(id, created_at, "a castle", "medium", "grass", "new", "fake", **fields)


def test_jobs_roundtrip_update_and_reopen(tmp_path):
    index = Store(paths.db_path(tmp_path))
    original = job()
    index.add_job(original)
    assert index.get_job("a") == original
    assert index.get_job("missing") is None
    with pytest.raises(ValueError):
        index.add_job(original)
    changed = index.update_job("a", status="done", stage="publish", world_id="w", title="Castle")
    assert changed == replace(
        original, status="done", stage="publish", world_id="w", title="Castle"
    )
    assert index.update_job("a", error="problem") == replace(changed, error="problem")
    assert index.update_job("a", error=None) == changed
    assert index.update_job("a") == changed
    with pytest.raises(KeyError):
        index.update_job("missing", status="running")
    for fields in ({"id": "b"}, {"bogus": "x"}, {"status = 'done' --": "x"}):
        with pytest.raises(ValueError):
            index.update_job("a", **fields)
    index.close()
    reopened = Store(paths.db_path(tmp_path))
    assert reopened.get_job("a") == changed
    reopened.close()


def test_queue_and_list_order(store):
    for record in (job("b"), job("a"), job("c", "2026-10-05T00:00:00+00:00")):
        store.add_job(record)
    assert [r.id for r in store.queued()] == ["a", "b", "c"]
    assert [r.id for r in store.list_jobs()] == ["c", "b", "a"]
    assert [r.id for r in store.list_jobs(limit=2)] == ["c", "b"]
    assert store.list_jobs(limit=0) == []
    for status in ("running", "done", "failed"):
        store.update_job("a", status=status)
        assert [r.id for r in store.queued()] == ["b", "c"]
        assert [r.id for r in store.list_jobs(status=status, limit=1)] == ["a"]
    store.update_job("a", status="queued")
    assert store.queued()[0].id == "a"


def test_two_threads_share_connection(store):

    def worker(prefix):
        for number in range(25):
            id = f"{prefix}-{number}"
            store.add_job(job(id))
            store.update_job(id, status="running")
            assert store.get_job(id).status == "running"
            store.queued()
            store.list_jobs(limit=3)

    with ThreadPoolExecutor(max_workers=2) as threads:
        list(threads.map(worker, ("a", "b")))
    assert len(store.list_jobs()) == 50
    assert len(store.list_jobs(status="running")) == 50


def test_old_jobs_table_gains_parent_world_id(tmp_path):
    db = tmp_path / "old.db"
    connection = sqlite3.connect(db)
    connection.execute(
        "CREATE TABLE jobs (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, text TEXT NOT NULL,"
        " size_class TEXT NOT NULL, basemap TEXT NOT NULL, mode TEXT NOT NULL,"
        " provider TEXT NOT NULL, status TEXT NOT NULL, stage TEXT, world_id TEXT,"
        " error TEXT, title TEXT)"
    )
    connection.execute(
        "INSERT INTO jobs VALUES ('old', '2026-10-01T00:00:00+00:00', 'a barn', 'small',"
        " 'grass', 'new', 'fake', 'done', NULL, NULL, NULL, NULL)"
    )
    connection.commit()
    connection.close()
    store = Store(db)
    try:
        assert store.get_job("old").parent_world_id is None
        store.add_job(job("new", parent_world_id="old-world"))
        assert store.get_job("new").parent_world_id == "old-world"
    finally:
        store.close()
    Store(db).close()  # reopening a migrated database is a no-op


def test_old_world_index_is_removed_without_changing_jobs(tmp_path):
    db = paths.db_path(tmp_path)
    index = Store(db)
    index.add_job(job())
    index.close()
    with sqlite3.connect(db) as connection:
        connection.execute("CREATE TABLE worlds (id TEXT)")
    index = Store(db)
    assert index.get_job("a") == job()
    index.close()
    with sqlite3.connect(db) as connection:
        tables = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        assert tables.fetchall() == [("jobs",)]
