"""Natural add: where to look for a site, how far, and keeping clear of earlier builds."""

import numpy as np
import pytest

from mayacraft.models import BBox, WorldMeta
from mayacraft.pipeline import natural
from tests.world.test_site import terrain


def meta(bbox=None):
    return WorldMeta(None, "Wild", None, bbox, "natural", "2026-10-14T00:00:00+00:00", None, None)


class Console:
    def __init__(self, answer):
        self.answer = answer

    def send_command(self, command):
        pass

    def logs_since(self, since):
        return [self.answer]


def test_near_point_prefers_the_player_then_builds_then_spawn(
    tmp_path, monkeypatch, no_generation_waits
):
    player = Console('[{"position":{"x":5.2,"y":70,"z":-8.9}}]')
    builds = BBox((10, 60, 20), (30, 70, 40))
    assert natural.near_point(player, tmp_path, meta(builds)) == (5, -9)
    monkeypatch.setattr("mayacraft.server.position.time.monotonic", iter([0, 0, 99]).__next__)
    assert natural.near_point(Console("No targets matched"), tmp_path, meta(builds)) == (20, 30)
    assert natural.near_point(None, tmp_path, meta()) == (0, 0)  # no level.dat spawn
    monkeypatch.setattr(natural, "level_spawn", lambda world: (-40, 70, 12))
    assert natural.near_point(None, tmp_path, meta()) == (-40, 12)  # no console: spawn


def test_search_area_reaches_beyond_the_footprint_and_stays_readable():
    assert natural.search_area((100, -50), 20, 10) == (36, -109, 164, 9)
    x0, z0, x1, z1 = natural.search_area((0, 0), 384, 384)  # a huge build
    assert x1 - x0 + 1 == z1 - z0 + 1 == 493  # within heights' 1024 a side
    x0, _, x1, _ = natural.search_area((0, 0), 2000, 10)
    assert x1 - x0 + 1 == 1023


def test_earlier_builds_are_kept_clear():
    t = terrain(np.full((40, 40), 64), x0=-20, z0=-20)
    clear = natural._without(t, BBox((0, 60, 0), (5, 70, 5)))
    assert not clear.known[
        20 - natural.GAP : 26 + natural.GAP, 20 - natural.GAP : 26 + natural.GAP
    ].any()
    assert clear.known.sum() == 40 * 40 - (6 + 2 * natural.GAP) ** 2
    assert natural._without(t, None) is t


def test_generate_and_copy_retries_until_the_land_is_in_the_copy(tmp_path, no_generation_waits):
    reports = iter([{"missing_chunks": [[0, 0]]}, {"missing_chunks": [], "columns": [1]}])

    class Server:
        copies = 0

        def send_command(self, command):
            self.pending = ["[INFO] 256 blocks filled"] if command.startswith("fill") else []

        def logs_since(self, since):
            return self.pending

        def hot_copy(self, dest):
            assert not dest.exists()  # each try starts from an empty destination
            dest.mkdir()
            self.copies += 1

    exporter = type("E", (), {"heights": lambda self, world, area: next(reports)})()
    server, waits = Server(), []
    report = natural.generate_and_copy(server, tmp_path / "copy", (0, 0, 15, 15), exporter,
                                       sleep=waits.append)  # fmt: skip
    assert (report["columns"], server.copies, waits) == ([1], 2, [5.0, 5.0])
    reports = iter([{"missing_chunks": [[0, 0]]}] * 2)
    exporter = type("E", (), {"heights": lambda self, world, area: next(reports)})()
    with pytest.raises(RuntimeError, match="did not reach"):
        natural.generate_and_copy(server, tmp_path / "again", (0, 0, 15, 15), exporter, tries=2,
                                  sleep=waits.append)  # fmt: skip
