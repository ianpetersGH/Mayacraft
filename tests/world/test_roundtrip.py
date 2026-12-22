"""Production bundle round trips through real Go new-world, write and verify, without BDS."""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

import pytest

from mayacraft.palette import Palette, PaletteEntry, load_palette
from mayacraft.sdk.canvas import Canvas
from mayacraft.world.bundle import write_bundle

pytestmark = pytest.mark.exporter
LEVEL = Path(__file__).resolve().parents[2] / "exporter/testdata/level/level.json"
ORIGIN = (-17, -40, 17)


def _run(exporter: Path, *args: str) -> None:
    result = subprocess.run([str(exporter), *args], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, f"{args}: exit {result.returncode}\n{result.stderr}"


def _new_world(exporter: Path, directory: Path) -> dict:
    level = json.loads(LEVEL.read_text())
    level["spawn"] = list(ORIGIN)
    spec = directory.parent / "level.json"
    spec.write_text(json.dumps(level))
    _run(exporter, "new-world", "--spec", str(spec), str(directory))
    return level["ground"]


def _bundle(canvas: Canvas, directory: Path, ground: dict, palette: Palette | None = None) -> Path:
    return write_bundle(
        canvas, directory, origin=ORIGIN, basemap="grass", ground=ground, palette=palette
    )


def test_every_palette_variant_through_canvas_and_bundle(
    exporter_bin: Path, tmp_path: Path
) -> None:
    palette = load_palette()
    variants = [variant for entry in palette for variant in entry.variants()]
    side = math.ceil(math.sqrt(len(variants)))
    canvas = Canvas(side, side, 1)
    for index, variant in enumerate(variants):
        canvas.set(index % side, 0, index // side, variant)
    assert canvas.blocks[1:] == variants
    world = tmp_path / "world"
    ground = _new_world(exporter_bin, world)
    bundle = _bundle(canvas, tmp_path / "bundle", ground, palette)
    _run(exporter_bin, "write", str(world), str(bundle))
    _run(exporter_bin, "verify", str(world), str(bundle))


def test_carving_negative_y_and_preserving_untouched_blocks(
    exporter_bin: Path, tmp_path: Path
) -> None:
    world = tmp_path / "world"
    ground = _new_world(exporter_bin, world)
    initial = Canvas(33, 17, 8)
    initial.set(0, 0, 0, "oak_log[axis=x]")
    initial.set(32, 7, 16, "pink_concrete")
    initial.set(16, -2, 8, "stone")
    first = _bundle(initial, tmp_path / "initial", ground)
    _run(exporter_bin, "write", str(world), str(first))
    _run(exporter_bin, "verify", str(world), str(first))

    edits = Canvas(33, 17, 8)
    edits.clear((0, 0, 0, 0, 0, 0))
    edits.clear((16, -2, 8, 16, -2, 8))
    edits.set(17, 1, 9, "oak_stairs[facing=east,half=top]")
    second = _bundle(edits, tmp_path / "edits", ground)
    _run(exporter_bin, "write", str(world), str(second))
    _run(exporter_bin, "verify", str(world), str(second))

    # Verify the entire expected result without writing it, including the untouched far corner.
    expected = Canvas(33, 17, 8)
    expected.set(0, 0, 0, "air")
    expected.set(32, 7, 16, "pink_concrete")
    expected.set(16, -2, 8, "air")
    expected.set(17, 1, 9, "oak_stairs[facing=east,half=top]")
    probe = _bundle(expected, tmp_path / "expected", ground)
    _run(exporter_bin, "verify", str(world), str(probe))


def test_custom_palette_without_air_carves_existing_world(
    exporter_bin: Path, tmp_path: Path
) -> None:
    world = tmp_path / "world"
    ground = _new_world(exporter_bin, world)
    palette = Palette([PaletteEntry("custom", "minecraft:stone", {}, {}, ())])
    canvas = Canvas(1, 1, 1)
    canvas.set(0, 0, 0, "custom")
    initial = _bundle(canvas, tmp_path / "initial", ground, palette)
    _run(exporter_bin, "write", str(world), str(initial))
    _run(exporter_bin, "verify", str(world), str(initial))
    canvas.clear((0, 0, 0, 0, 0, 0))
    carved = _bundle(canvas, tmp_path / "carved", ground, palette)
    _run(exporter_bin, "write", str(world), str(carved))
    _run(exporter_bin, "verify", str(world), str(carved))


@pytest.mark.parametrize("origin", [(-(2**35), -40, -(2**35)), (2**35 - 2, -40, 2**35 - 3)])
def test_exporter_chunk_boundaries_round_trip(
    exporter_bin: Path, tmp_path: Path, origin: tuple[int, int, int]
) -> None:
    world = tmp_path / "world"
    ground = _new_world(exporter_bin, world)
    canvas = Canvas(2, 3, 1)
    canvas.set(0, 0, 0, "oak_log[axis=x]")
    canvas.set(1, 0, 2, "pink_concrete")
    bundle = write_bundle(
        canvas, tmp_path / "boundary", origin=origin, basemap="grass", ground=ground
    )
    _run(exporter_bin, "write", str(world), str(bundle))
    _run(exporter_bin, "verify", str(world), str(bundle))
