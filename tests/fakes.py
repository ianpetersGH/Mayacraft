"""Shared library and BDS doubles for API, CLI and publish tests."""

import fcntl

import pytest

from mayacraft import paths
from mayacraft.models import BBox, WorldMeta
from mayacraft.world.library import WorldLibrary


class FakeExporter:
    def new_world(self, directory, **kwargs):
        directory.mkdir(parents=True)
        (directory / paths.LEVEL_DAT).write_bytes(b"fake level")
        (directory / paths.LEVEL_NAME).write_text(kwargs["level_name"])


def add_world(data_dir, world_id, created_at):
    FakeExporter().new_world(paths.world_dir(data_dir, world_id), level_name=world_id)
    WorldLibrary(data_dir).create(
        world_id,
        WorldMeta(
            world_id,
            world_id.title(),
            (0, -40, 0),
            BBox((0, -40, 0), (1, -39, 1)),
            "grass",
            created_at,
            (0, -40, 0),
            (0, -40, 1),
        ),
    )


class Server:
    """Load the active link on start, record calls and inject queued failures."""

    def __init__(self, config, lock_path):
        self.config, self.lock_path = config, lock_path
        self.running, self.loaded = True, paths.STARTER_WORLD_ID
        self.calls, self.log, self.commands = [], ["line 1", "line 2"], []
        self.failures = {}

    def _step(self, name, *, locked=True):
        if locked:
            with self.lock_path.open("r+") as file, pytest.raises(BlockingIOError):
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.calls.append(name)
        failures = self.failures.get(name, [])
        error = failures.pop(0) if failures else None
        if error is not None:
            raise error

    def stop(self, timeout_s=60):
        assert timeout_s == self.config.limits.server_stop_timeout_s
        self._step("stop")
        self.running = False

    def start(self):
        self._step("start")
        if not self.running:
            self.loaded = paths.active_link(self.config.app.data_dir).readlink().name
            self.running = True

    def wait_ready(self, timeout_s=120):
        assert timeout_s == self.config.limits.server_start_timeout_s
        self._step("wait_ready")
        assert self.running

    def status(self):
        self._step("status", locked=False)
        return "running" if self.running else "stopped"

    def tail(self, n=50):
        self._step(f"tail({n})", locked=False)
        return self.log[-n:]

    def send_command(self, command):
        self.commands.append(command)

    def logs_since(self, since):
        return self.log
