"""Welcome polling: active metadata survives serve restarts; overlapping logs send once."""

from dataclasses import replace
from threading import Event

import pytest

from mayacraft.models import WorldMeta
from mayacraft.server.welcome import Welcome
from mayacraft.world.library import WorldLibrary

SPAWN = "[2026-11-04 10:00:01:123 INFO] Player Spawned: Alex Smith xuid: 123"
START = "[2026-11-04 10:00:00:123 INFO] Server started."


class Controller:
    def __init__(self):
        self.lines, self.commands, self.reads = [], [], []
        self.sent = Event()

    def logs_since(self, since):
        self.reads.append(since)
        return self.lines

    def send_command(self, command):
        self.commands.append(command)
        self.sent.set()


@pytest.fixture
def welcome_world(tmp_path):
    library = WorldLibrary(tmp_path)
    meta = WorldMeta("castle", "Castle", None, None, "grass", "2026-11-04T00:00:00Z",
                     (1, 2, 3), (4, 5, 6))  # fmt: skip
    library.create("castle", meta)
    library.swap_active("castle")
    controller = Controller()
    welcome = Welcome(controller, tmp_path)
    yield welcome, controller, library, meta
    welcome.close()


def test_overlapping_start_and_spawn_logs_teleport_once(welcome_world):
    welcome, controller, _, _ = welcome_world
    controller.lines = [START, SPAWN, SPAWN]
    welcome._poll()
    welcome._poll()
    assert controller.commands == ['tp "Alex Smith" 1 2 3 facing 4 5 6']
    controller.lines = [START.replace("10:00:00", "11:00:00"), SPAWN]
    welcome._poll()
    assert len(controller.commands) == 2
    welcome.reset()
    welcome._poll()
    assert len(controller.commands) == 3


def test_serve_restart_reads_active_world_without_an_arm_or_server_restart(welcome_world):
    welcome, controller, library, meta = welcome_world
    welcome.close()
    library.create("new", replace(meta, spawn=(8, 9, 10), face=(11, 12, 13)))
    library.swap_active("new")
    restarted = Welcome(controller, library.data_dir)
    controller.lines = [SPAWN]
    restarted._poll()
    assert controller.commands == ['tp "Alex Smith" 8 9 10 facing 11 12 13']
    restarted.close()


def test_world_without_build_keeps_bedrock_spawn(welcome_world):
    welcome, controller, library, meta = welcome_world
    library.create("wild", replace(meta, spawn=None, face=None))
    library.swap_active("wild")
    controller.lines = [SPAWN]
    welcome._poll()
    assert controller.commands == []


def test_cursor_precedes_the_log_read_and_failure_preserves_it(welcome_world, monkeypatch):
    welcome, controller, _, _ = welcome_world
    before = welcome._last

    def read(since):
        assert since == before
        raise OSError("console unavailable")

    monkeypatch.setattr(controller, "logs_since", read)
    with pytest.raises(OSError):
        welcome._poll()
    assert welcome._last == before
    observed = []

    def read_ok(since):
        from datetime import UTC, datetime

        observed.append(datetime.now(UTC).isoformat())
        return [SPAWN]

    monkeypatch.setattr(controller, "logs_since", read_ok)
    welcome._poll()
    assert before <= welcome._last <= observed[0]
    welcome._poll()
    assert len(controller.commands) == 1


def test_daemon_polls_and_closes(welcome_world):
    welcome, controller, _, _ = welcome_world
    controller.lines = [SPAWN]
    welcome.watch()
    try:
        assert welcome._thread.daemon
        assert controller.sent.wait(3)
    finally:
        welcome.close()
    assert not welcome._thread.is_alive()


def test_names_are_quoted_and_non_spawn_lines_ignored(welcome_world):
    welcome, controller, _, _ = welcome_world
    controller.lines = ["chat: Player Spawned: Alex xuid: 123", SPAWN.replace("Alex Smith", 'A"B')]
    welcome._poll()
    assert controller.commands == ['tp "A\\"B" 1 2 3 facing 4 5 6']
