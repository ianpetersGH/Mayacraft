"""Job store: the SQLite index of JobRecord rows."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any

from mayacraft.models import JobRecord, JobStatus

_JOB_FIELDS = tuple(JobRecord.__dataclass_fields__)


class Store:
    """A thread-safe SQLite index. Example: `Store(Path("data/mayacraft.db"))`."""

    def __init__(self, db_path: Path):
        self._lock = threading.Lock()
        self._connection = sqlite3.connect(db_path, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        with self._connection:
            self._connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, text TEXT NOT NULL,
                    size_class TEXT NOT NULL, basemap TEXT NOT NULL, mode TEXT NOT NULL,
                    provider TEXT NOT NULL, status TEXT NOT NULL, stage TEXT,
                    world_id TEXT, error TEXT, title TEXT, parent_world_id TEXT
                );
                DROP TABLE IF EXISTS worlds;
                """
            )
            columns = {row[1] for row in self._connection.execute("PRAGMA table_info(jobs)")}
            if "parent_world_id" not in columns:  # databases from before add-to-a-chosen-world
                self._connection.execute("ALTER TABLE jobs ADD COLUMN parent_world_id TEXT")

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def add_job(self, job: JobRecord) -> None:
        """Insert a job, rejecting duplicate ids. Example: `store.add_job(job)`."""
        sql = f"INSERT INTO jobs VALUES ({','.join('?' for _ in _JOB_FIELDS)})"
        with self._lock, self._connection:
            try:
                self._connection.execute(sql, tuple(job.to_dict().values()))
            except sqlite3.IntegrityError as error:
                raise ValueError(f"duplicate job id: {job.id}") from error

    def get_job(self, job_id: str) -> JobRecord | None:
        """Read a job or return None. Example: `store.get_job("castle")`."""
        with self._lock:
            row = self._connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            return JobRecord.from_dict(dict(row)) if row is not None else None

    def update_job(self, job_id: str, **fields: Any) -> JobRecord:
        """Update known fields atomically. Example: `store.update_job("castle", status="done")`."""
        if fields.keys() - (set(_JOB_FIELDS) - {"id"}):
            raise ValueError("unknown or immutable job field")
        with self._lock, self._connection:
            row = self._connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                raise KeyError(job_id)
            if fields:
                assignments = ",".join(f"{name} = ?" for name in fields)
                self._connection.execute(
                    f"UPDATE jobs SET {assignments} WHERE id = ?", (*fields.values(), job_id)
                )
            return JobRecord.from_dict({**dict(row), **fields})

    def list_jobs(
        self, status: JobStatus | None = None, limit: int | None = None
    ) -> list[JobRecord]:
        """Read newest jobs first. Example: `store.list_jobs(status="done", limit=10)`."""
        sql = "SELECT * FROM jobs"
        values: list[Any] = []
        if status is not None:
            sql += " WHERE status = ?"
            values.append(status)
        sql += " ORDER BY created_at DESC, id DESC"
        if limit is not None:
            sql += " LIMIT ?"
            values.append(limit)
        with self._lock:
            return [JobRecord.from_dict(dict(row)) for row in self._connection.execute(sql, values)]

    def queued(self) -> list[JobRecord]:
        """Read the FIFO queue. Example: `store.queued()[0].id`."""
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM jobs WHERE status = 'queued' ORDER BY created_at, id"
            )
            return [JobRecord.from_dict(dict(row)) for row in rows]
