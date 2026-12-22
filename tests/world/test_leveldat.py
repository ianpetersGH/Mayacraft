"""Level.dat reader: the spawn of flat worlds, and none for unset natural spawns."""

import struct

import pytest

from mayacraft.models import WorldSettings
from mayacraft.world.basemaps import NATURAL
from mayacraft.world.exporter import Exporter
from mayacraft.world.leveldat import level_spawn


def test_missing_level_dat_is_none(tmp_path):
    assert level_spawn(tmp_path) is None


@pytest.mark.parametrize(
    "spawn,expected",
    [((-(2**31),) * 3, None), ((103, 32767, -28), (103, 32767, -28))],
)
def test_native_spawn_selection_and_pending_height(tmp_path, spawn, expected):
    payload = b"\x0a\x00\x00"  # root compound, followed by the three integer tags
    for name, value in zip(("SpawnX", "SpawnY", "SpawnZ"), spawn, strict=True):
        payload += b"\x03" + struct.pack("<H", len(name)) + name.encode() + struct.pack("<i", value)
    payload += b"\x00"
    (tmp_path / "level.dat").write_bytes(struct.pack("<ii", 10, len(payload)) + payload)
    assert level_spawn(tmp_path) == expected


@pytest.mark.exporter
def test_spawn_of_real_worlds(exporter_bin, tmp_path):
    exporter = Exporter(exporter_bin)
    flat = exporter.new_world(tmp_path / "flat", spawn=(3, -39, -5))
    assert level_spawn(flat) == (3, -39, -5)
    wild = exporter.new_world(tmp_path / "wild", basemap=NATURAL, settings=WorldSettings(seed=1))
    assert level_spawn(wild) is None  # BDS chooses it on first load
