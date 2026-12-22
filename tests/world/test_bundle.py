"""Bundle serialization tests: canvas indices, layout, endian conversion and the world y check."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from mayacraft.palette import Palette, PaletteEntry
from mayacraft.paths import MANIFEST, VOXELS
from mayacraft.sdk.canvas import Y_OFFSET, Canvas
from mayacraft.world.bundle import write_bundle

LEVEL = Path(__file__).resolve().parents[2] / "exporter/testdata/level/level.json"


def _write(canvas: Canvas, directory: Path, **kwargs: object) -> Path:
    options = {
        "origin": (-17, -40, 19),
        "basemap": "grass",
        "ground": json.loads(LEVEL.read_text())["ground"],
    }
    options.update(kwargs)
    assert write_bundle(canvas, directory, **options) == directory
    return directory


def test_asymmetric_big_endian_noncontiguous_canvas(tmp_path: Path) -> None:
    canvas = Canvas(3, 5, 2)
    canvas.set(2, -16, 4, "oak_stairs[facing=east,half=top]")
    canvas.set(0, 1, 1, "air")
    canvas.set(1, 0, 3, "oak_log[axis=z]")
    canvas.set(0, 0, 0, "stone")
    canvas.clear((0, 0, 0, 0, 0, 0))  # leave an unused stone entry; indices must not compact
    canvas.voxels = np.asfortranarray(canvas.voxels.astype(">u2"))
    before, blocks = canvas.voxels.copy(), list(canvas.blocks)
    canvas.voxels.flags.writeable = False
    output = _write(canvas, tmp_path / "nested/export")
    manifest = json.loads((output / MANIFEST).read_text())
    assert {k: manifest[k] for k in ("format", "width", "height", "depth", "y_offset")} == {
        "format": 1,
        "width": 3,
        "height": 2,
        "depth": 5,
        "y_offset": 16,
    }
    assert manifest["origin"] == [-17, -40, 19] and manifest["basemap"] == "grass"
    assert manifest["palette"][0] is None
    assert [e["id"] for e in manifest["palette"][1:]] == blocks[1:]
    assert manifest["palette"][1]["states"]["upside_down_bit"] is True
    raw = (output / VOXELS).read_bytes()
    assert len(raw) == 3 * (2 + Y_OFFSET) * 5 * 2
    np.testing.assert_array_equal(np.frombuffer(raw, dtype="<u2").reshape(before.shape), before)
    np.testing.assert_array_equal(canvas.voxels, before)
    assert canvas.blocks == blocks and not canvas.voxels.flags.writeable


def test_empty_canvas_and_custom_palette_with_explicit_air(tmp_path: Path) -> None:
    canvas = Canvas(2, 3, 1)
    output = _write(canvas, tmp_path / "empty", palette=Palette([]))
    assert json.loads((output / MANIFEST).read_text())["palette"] == [None]
    assert not any((output / VOXELS).read_bytes())
    palette = Palette([PaletteEntry("custom", "minecraft:stone", {}, {}, ())])
    canvas.clear((0, -16, 0, 1, 0, 2))
    canvas.set(1, 0, 2, "custom")
    output = _write(canvas, tmp_path / "custom", palette=palette)
    entries = json.loads((output / MANIFEST).read_text())["palette"]
    assert entries[1] == {"id": "air", "name": "minecraft:air", "states": {}}
    assert entries[2] == {"id": "custom", "name": "minecraft:stone", "states": {}}


def test_block_entity_tags_are_written_only_when_set(tmp_path: Path) -> None:
    canvas = Canvas(1, 2, 1)
    canvas.set(0, 0, 0, "bed[color=pink,facing=north,part=head]")
    canvas.set(0, 0, 1, "stone")
    entries = json.loads((_write(canvas, tmp_path / "bed") / MANIFEST).read_text())["palette"]
    assert entries[1]["nbt"] == {"color": 6}
    assert entries[2] == {"id": "stone", "name": "minecraft:stone", "states": {}}


@pytest.mark.parametrize("block", ["unknown", "oak_stairs[facing=diagonal]", "oak_log[extra=x]"])
@pytest.mark.parametrize("existing", [False, True])
def test_invalid_palette_does_not_create_or_replace_output(
    tmp_path: Path, block: str, existing: bool
) -> None:
    canvas = Canvas(1, 1, 1)
    canvas.set(0, 0, 0, "stone")
    output = tmp_path / "bundle"
    if existing:
        _write(canvas, output)
    before = {p.name: p.read_bytes() for p in output.iterdir()} if existing else None
    canvas.set(0, 0, 0, block)
    with pytest.raises(ValueError):
        _write(canvas, output)
    if existing:
        assert {p.name: p.read_bytes() for p in output.iterdir()} == before
    else:
        assert not output.exists()


@pytest.mark.parametrize("y", [-65, 320])
def test_blocks_outside_world_y_have_no_output(tmp_path: Path, y: int) -> None:
    canvas = Canvas(1, 1, 1)
    canvas.set(0, 0, 0, "stone")
    with pytest.raises(ValueError, match="world y"):
        _write(canvas, tmp_path / "bundle", origin=(0, y, 0))
    assert not (tmp_path / "bundle").exists()


def test_ground_may_be_left_out(tmp_path: Path) -> None:
    output = _write(Canvas(1, 1, 1), tmp_path / "bundle", ground=None)
    assert json.loads((output / MANIFEST).read_text())["ground"] is None
