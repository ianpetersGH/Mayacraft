"""Round-trip test: every palette variant is written by `mayacraft-export` and verified back."""

import json
import math
import subprocess
from pathlib import Path

import numpy as np
import pytest

from mayacraft.palette import Palette, load_palette

pytestmark = pytest.mark.exporter

Y_OFFSET = 16
ORIGIN = [30_000, -40, -30_000]  # far from 0,0 so chunks are created away from spawn
GROUND = {
    "layers": [
        {"name": "minecraft:bedrock", "states": {"infiniburn_bit": False}, "count": 1},
        {"name": "minecraft:stone", "states": {}, "count": 20},
        {"name": "minecraft:dirt", "states": {}, "count": 2},
        {"name": "minecraft:grass_block", "states": {}, "count": 1},
    ],
    "biome": {"id": 1, "name": "plains"},
}


def _write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data), encoding="utf-8")


def _write_bundle(palette: Palette, bundle: Path) -> int:
    """Write a bundle holding every palette variant once, on a square grid at local y = 0."""
    entries: list[dict | None] = [None]
    for entry in palette:
        for variant in entry.variants():
            name, states = palette.resolve(variant)
            entry = {"id": variant, "name": name, "states": states}
            if nbt := palette.nbt(variant):
                entry["nbt"] = nbt
            entries.append(entry)
    count = len(entries) - 1
    side = math.ceil(math.sqrt(count))
    voxels = np.zeros((side, 1 + Y_OFFSET, side), dtype="<u2")
    for index in range(1, count + 1):
        voxels[(index - 1) // side, Y_OFFSET, (index - 1) % side] = index
    bundle.mkdir()
    (bundle / "voxels.bin").write_bytes(voxels.tobytes(order="C"))
    manifest = {
        "format": 1,
        "width": side,
        "height": 1,
        "depth": side,
        "y_offset": Y_OFFSET,
        "origin": ORIGIN,
        "basemap": "grass",
        "ground": GROUND,
        "palette": entries,
    }
    _write_json(bundle / "manifest.json", manifest)
    return count


def _run(exporter: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(exporter), *args], capture_output=True, text=True, check=False, timeout=120
    )


def _assert_ok(step: str, result: subprocess.CompletedProcess[str]) -> None:
    """Fail with the exporter's offender/mismatch lines (or its whole stderr) on a non-zero exit."""
    if result.returncode == 0:
        return
    lines = result.stderr.splitlines()
    items = [line for line in lines if line.startswith(("offender\t", "mismatch\t"))]
    detail = "\n".join(items + lines[-1:]) if items else result.stderr
    raise AssertionError(f"mayacraft-export {step} exited {result.returncode}:\n{detail}")


def check_roundtrip(palette: Palette, exporter: Path, workdir: Path) -> int:
    """Write every variant of `palette` into a new world and verify it; return the variant count.

    Raises AssertionError listing the exporter's offender lines on any failure.
    """
    bundle, world, spec = workdir / "export", workdir / "world", workdir / "level.json"
    count = _write_bundle(palette, bundle)
    level = {
        "format": 1,
        "level_name": "Palette round trip",
        "spawn": ORIGIN,
        "game_type": 1,
        "difficulty": 0,
        "cheats": True,
        "bonus_chest": False,
        "starting_map": False,
        "game_rules": {"dofiretick": False, "spawnradius": 0},
        "generator": 2,
        "seed": None,
        "ground": GROUND,
    }
    _write_json(spec, level)
    _assert_ok("new-world", _run(exporter, "new-world", "--spec", str(spec), str(world)))
    _assert_ok("write", _run(exporter, "write", str(world), str(bundle)))
    _assert_ok("verify", _run(exporter, "verify", str(world), str(bundle)))
    return count


def test_every_palette_variant_round_trips(exporter_bin: Path, tmp_path: Path) -> None:
    palette = load_palette()
    expected = sum(len(list(entry.variants())) for entry in palette)
    assert check_roundtrip(palette, exporter_bin, tmp_path) == expected


def test_broken_entry_is_reported_as_offender(exporter_bin: Path, tmp_path: Path) -> None:
    data = tmp_path / "palette"
    data.mkdir()
    broken = [
        {"id": "stone", "bedrock": "minecraft:stone"},
        {
            "id": "oak_log",
            "bedrock": "minecraft:oak_log",
            "props": {"axis": {"state": "pillar_axis", "values": {"y": "y", "w": "w"}}},
        },
    ]
    (data / "broken.json").write_text(json.dumps(broken), encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()
    with pytest.raises(AssertionError) as info:
        check_roundtrip(load_palette(data), exporter_bin, work)
    message = str(info.value)
    assert "write exited 4" in message
    assert 'unknown_state\tminecraft:oak_log\t{"pillar_axis":"w"}\toak_log[axis=w]' in message
    assert "oak_log[axis=y]" not in message
    assert "stone" not in message
