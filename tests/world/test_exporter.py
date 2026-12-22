"""Exporter wrapper checks: level specs and real Go new-world/write/verify round trips."""

import json
import struct
import subprocess
from pathlib import Path

import pytest

from mayacraft.models import WorldSettings
from mayacraft.sdk.canvas import Canvas
from mayacraft.world.basemaps import BASEMAPS, NATURAL, Basemap, get_basemap
from mayacraft.world.bundle import write_bundle
from mayacraft.world.exporter import Exporter, ExporterError, level_spec


@pytest.mark.parametrize("basemap,spawn", [("grass", None), ("water", None), ("snow", (3, 8, -9))])
def test_level_spec(monkeypatch, tmp_path, basemap, spawn):
    captured = {}

    def run(command, **options):
        captured.update(command=command, options=options)
        captured["spec"] = json.loads(Path(command[3]).read_text())
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(subprocess, "run", run)
    output = tmp_path / "world with spaces"
    assert (
        Exporter("chosen-exporter", timeout_s=7).new_world(
            str(output), basemap=basemap, level_name="Castle ✨", spawn=spawn
        )
        == output
    )
    assert captured["command"][:3] == ("chosen-exporter", "new-world", "--spec")
    assert captured["command"][4] == str(output)
    assert captured["options"] == {
        "capture_output": True,
        "text": True,
        "check": False,
        "timeout": 7,
    }
    assert captured["spec"] == {
        "format": 1,
        "level_name": "Castle ✨",
        "spawn": list(spawn) if spawn is not None else [0, get_basemap(basemap).first_air_y, 0],
        "game_type": 1,
        "difficulty": 0,
        "cheats": True,
        "bonus_chest": False,
        "starting_map": False,
        "game_rules": {"dofiretick": False, "spawnradius": 0},
        "generator": 2,
        "seed": None,
        "ground": get_basemap(basemap).ground(),
    }


def test_natural_level_spec():
    settings = WorldSettings(
        seed=-(2**63),
        game_mode="survival",
        difficulty="hard",
        cheats=False,
        bonus_chest=True,
        starting_map=True,
        game_rules={"keepinventory": True, "randomtickspeed": 3},
    )
    assert level_spec(NATURAL, "Wild", None, settings) == {
        "format": 1,
        "level_name": "Wild",
        "spawn": None,
        "game_type": 0,
        "difficulty": 3,
        "cheats": False,
        "bonus_chest": True,
        "starting_map": True,
        "game_rules": {"keepinventory": True, "randomtickspeed": 3},
        "generator": 1,
        "seed": -(2**63),
        "ground": None,
    }
    assert level_spec(NATURAL, "Wild", (1, 70, 2), settings)["spawn"] == [1, 70, 2]
    flat = level_spec("sand", "Flat", None, settings)
    assert (flat["generator"], flat["seed"], flat["difficulty"]) == (2, None, 3)


@pytest.mark.parametrize("seed", [None, 2**63, -(2**63) - 1])
def test_natural_needs_a_64_bit_seed(tmp_path, seed):
    with pytest.raises(ValueError, match="64-bit seed"):
        Exporter("missing-executable").new_world(
            tmp_path / "world", basemap=NATURAL, settings=WorldSettings(seed=seed)
        )


def test_spec_ground_comes_only_from_table(monkeypatch, tmp_path):
    custom = Basemap((("stone", 30),), 2, "desert")
    monkeypatch.setitem(BASEMAPS, "grass", custom)

    def run(command, **options):
        spec = json.loads(Path(command[3]).read_text())
        assert spec["ground"] == custom.ground()
        assert spec["spawn"] == [0, -34, 0]
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(subprocess, "run", run)
    Exporter().new_world(tmp_path / "world")


@pytest.mark.parametrize("method", ["new_world", "write", "verify"])
def test_nonzero_keeps_stderr(monkeypatch, tmp_path, method):
    diagnostics = "offender\tground:0\tunknown_name\tminecraft:bad\t{}\t-\nfailed\n"

    def run(command, **options):
        return subprocess.CompletedProcess(command, 4, "", diagnostics)

    monkeypatch.setattr(subprocess, "run", run)
    arguments = (tmp_path,) if method == "new_world" else (tmp_path, tmp_path / "bundle")
    with pytest.raises(ExporterError) as error:
        getattr(Exporter(), method)(*arguments)
    assert error.value.returncode == 4
    assert error.value.stderr == diagnostics
    assert diagnostics.rstrip() in str(error.value)


def test_unknown_basemap_does_not_invoke_binary(tmp_path):
    with pytest.raises(ValueError, match="unknown basemap"):
        Exporter("missing-executable").new_world(tmp_path / "world", basemap="lava")
    assert not (tmp_path / "world").exists()


def _nbt_value(directory, key, tag, fmt):
    """Read one typed named little-endian NBT value from the level.dat payload."""
    payload = (directory / "level.dat").read_bytes()[8:]
    header = bytes([tag]) + struct.pack("<H", len(key)) + key.encode()
    offset = payload.index(header) + len(header)
    if fmt == "string":
        size = struct.unpack_from("<H", payload, offset)[0]
        return payload[offset + 2 : offset + 2 + size].decode()
    return struct.unpack_from(fmt, payload, offset)[0]


@pytest.mark.exporter
@pytest.mark.parametrize("basemap", ["grass", "sand", "snow", "stone", "water"])
def test_real_world_and_bundle(exporter_bin, tmp_path, basemap):
    exporter = Exporter(exporter_bin)
    terrain = get_basemap(basemap)
    world = exporter.new_world(tmp_path / "world", basemap=basemap, level_name="Test castle")
    assert {entry.name for entry in world.iterdir()} == {"level.dat", "levelname.txt"}
    assert (world / "levelname.txt").read_text() == "Test castle"
    assert _nbt_value(world, "LevelName", 8, "string") == "Test castle"
    for key, expected in {"Generator": 2, "GameType": 1, "spawnradius": 0}.items():
        assert _nbt_value(world, key, 3, "<i") == expected
    for key, expected in {"SpawnX": 0, "SpawnY": terrain.first_air_y, "SpawnZ": 0}.items():
        assert _nbt_value(world, key, 3, "<i") == expected
    for key, expected in {"cheatsEnabled": 1, "commandsEnabled": 1, "dofiretick": 0}.items():
        assert _nbt_value(world, key, 1, "<B") == expected
    flat = json.loads(_nbt_value(world, "FlatWorldLayers", 8, "string"))
    assert flat == {
        "biome_id": terrain.biome_id,
        "block_layers": [
            {"block_name": layer["name"], "count": layer["count"]}
            for layer in terrain.ground()["layers"]
        ],
        "encoding_version": 6,
        "structure_options": None,
        "world_version": "version.post_1_18",
    }
    canvas = Canvas(2, 2, 2)
    canvas.set(0, 0, 0, "stone")
    canvas.set(0, -1, 0, "air")
    canvas.set(0, 1, 0, "water")
    bundle = write_bundle(
        canvas, tmp_path / "bundle", origin=(0, -40, 0), basemap=basemap, ground=terrain.ground()
    )
    exporter.write(world, bundle)
    exporter.verify(world, bundle)
    # Probe untouched cells in the same newly created chunk, including each layer's edges.
    probe = Canvas(1, 1, 16)
    y = -64
    for block, count in terrain.layers:
        probe.set(0, y + 48, 0, block)
        probe.set(0, y + count - 1 + 48, 0, block)
        y += count
    probe.set(0, terrain.first_air_y + 48, 0, "air")
    ground_bundle = write_bundle(
        probe, tmp_path / "ground", origin=(1, -48, 0), basemap=basemap, ground=terrain.ground()
    )
    exporter.verify(world, ground_bundle)


@pytest.mark.exporter
def test_real_failure_diagnostics_and_existing_world(exporter_bin, tmp_path):
    exporter = Exporter(exporter_bin)
    world = exporter.new_world(tmp_path / "world", spawn=(3, 4, 5))
    original = (world / "level.dat").read_bytes()
    with pytest.raises(ExporterError) as error:
        exporter.new_world(world, level_name="Overwrite")
    assert error.value.returncode == 3
    assert "level.dat" in error.value.stderr
    assert (world / "level.dat").read_bytes() == original
    assert [_nbt_value(world, f"Spawn{axis}", 3, "<i") for axis in "XYZ"] == [3, 4, 5]
    canvas = Canvas(1, 1, 1)
    canvas.set(0, 0, 0, "dirt")
    bundle = write_bundle(
        canvas,
        tmp_path / "bundle",
        origin=(0, -40, 0),
        basemap="grass",
        ground=get_basemap().ground(),
    )
    exporter.write(world, bundle)
    canvas.set(0, 0, 0, "stone")
    write_bundle(canvas, bundle, origin=(0, -40, 0), basemap="grass", ground=get_basemap().ground())
    with pytest.raises(ExporterError) as error:
        exporter.verify(world, bundle)
    assert error.value.returncode == 5
    assert "mismatch\t0\t-40\t0\tminecraft:stone\t{}\tminecraft:dirt\t{}" in error.value.stderr


@pytest.mark.exporter
def test_real_natural_world(exporter_bin, tmp_path):
    settings = WorldSettings(seed=2**63 - 1, difficulty="easy", bonus_chest=True)
    world = Exporter(exporter_bin).new_world(
        tmp_path / "world", basemap=NATURAL, level_name="Wild", settings=settings
    )
    assert {entry.name for entry in world.iterdir()} == {"level.dat", "levelname.txt"}
    assert _nbt_value(world, "RandomSeed", 4, "<q") == 2**63 - 1
    expected_tags = {
        "Generator": 1,
        "Difficulty": 1,
        **dict.fromkeys(("SpawnX", "SpawnY", "SpawnZ"), -(2**31)),
    }
    for key, expected in expected_tags.items():
        assert _nbt_value(world, key, 3, "<i") == expected
    assert _nbt_value(world, "bonusChestEnabled", 1, "<B") == 1
    assert _nbt_value(world, "FlatWorldLayers", 8, "string") == ""


@pytest.mark.exporter
def test_real_heights(exporter_bin, tmp_path):
    exporter = Exporter(exporter_bin)
    world = exporter.new_world(tmp_path / "world")
    canvas = Canvas(1, 1, 3)
    canvas.set(0, 2, 0, "stone")
    bundle = write_bundle(
        canvas,
        tmp_path / "bundle",
        origin=(1, -40, 2),
        basemap="grass",
        ground=get_basemap().ground(),
    )
    exporter.write(world, bundle)
    report = exporter.heights(world, (0, 2, 1, 2), through="stone")
    assert report == {
        "columns": [
            [0, 2, -41, "minecraft:grass_block", -41, "minecraft:grass_block"],
            [1, 2, -38, "minecraft:stone", -41, "minecraft:grass_block"],
        ],
        "missing_chunks": [],
    }
    assert exporter.heights(world, (16, 0, 16, 0)) == {"columns": [], "missing_chunks": [[1, 0]]}
