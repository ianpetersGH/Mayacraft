"""Server controller protocol: stop, start, wait-ready, send command, read logs."""

from __future__ import annotations

import fcntl
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal, Protocol

ServerStatus = Literal["running", "stopped", "starting"]
SERVER_LOCK = Path("/tmp/mayacraft-server.lock")
_guards: dict[Path, threading.RLock] = {}
_files: dict[Path, int] = {}  # the file lock of each outermost hold
_registry_lock = threading.Lock()


class ServerController(Protocol):
    """BDS control contract; example: `controller.stop(); controller.start()`."""

    def status(self) -> ServerStatus:
        """Read lifecycle state. Example: `controller.status()` -> `"running"`."""
        ...

    def stop(self, timeout_s: float = 60) -> None:
        """Stop gracefully. Example: `controller.stop(timeout_s=60)`."""
        ...

    def start(self) -> None:
        """Start BDS. Example: `controller.start()`."""
        ...

    def wait_ready(self, timeout_s: float = 120) -> None:
        """Wait for this startup's ready log. Example: `controller.wait_ready()`."""
        ...

    def send_command(self, cmd: str) -> None:
        """Send one console command. Example: `controller.send_command("save hold")`."""
        ...

    def tail(self, n: int = 50) -> list[str]:
        """Read recent logs. Example: `controller.tail(n=10)`."""
        ...

    def logs_since(self, since: str) -> list[str]:
        """Read logs since an ISO timestamp. Example: `controller.logs_since(started)`."""
        ...

    def hot_copy(self, dest: Path) -> None:
        """Copy the active world while running. Example: `controller.hot_copy(Path("copy"))`."""
        ...


@contextmanager
def server_lock(timeout_s: float = 180, path: Path = SERVER_LOCK) -> Iterator[None]:
    """Serialize threads/processes with a deadline; nested calls in the same thread are allowed."""
    path = path.absolute()
    with _registry_lock:
        guard = _guards.setdefault(path, threading.RLock())
    deadline = time.monotonic() + timeout_s
    if not guard.acquire(timeout=timeout_s):
        raise TimeoutError(f"server lock busy: {path}")
    try:
        if guard._recursion_count() == 1:
            fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
            try:
                _acquire_file(fd, deadline, path)
            except BaseException:
                os.close(fd)
                raise
            _files[path] = fd
        try:
            yield
        finally:
            if guard._recursion_count() == 1:
                os.close(_files.pop(path))
    finally:
        guard.release()


def _acquire_file(fd: int, deadline: float, path: Path) -> None:
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"server lock busy: {path}") from None
            time.sleep(min(0.05, remaining))
