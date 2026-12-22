"""Synthetic canvas tests for deterministic check rules."""

from dataclasses import FrozenInstanceError

import numpy as np
import pytest

from mayacraft.config import LimitsConfig
from mayacraft.palette import load_palette
from mayacraft.pipeline.validators import Finding, validate
from mayacraft.sdk.canvas import Canvas


def findings(canvas, *, max_blocks=20_000_000):
    return {
        f.rule: f
        for f in validate(
            canvas,
            None,
            load_palette(),
            LimitsConfig(max_blocks=max_blocks),
        )
    }


def solid(width=20, depth=10):
    canvas = Canvas(width, depth, 4)
    canvas.box(0, 0, 0, width - 1, 0, depth - 1, "stone")
    return canvas


def test_finding_record():
    finding = Finding("palette", "fail", "Unknown", 1, ("unknown",))
    assert finding.to_dict() == dict(
        rule="palette", level="fail", message="Unknown", count=1, examples=["unknown"]
    )
    with pytest.raises(FrozenInstanceError):
        finding.count = 2


def test_non_empty_boundaries_and_air():
    canvas = solid()
    assert findings(canvas) == {}
    canvas.set(0, 0, 0, "air")
    assert findings(canvas)["non_empty"].count == 199
    assert findings(Canvas(20, 10, 4))["non_empty"].count == 0
    large = Canvas(200, 100, 2)
    large.box(0, 0, 0, 198, 0, 1, "stone")
    assert "non_empty" in findings(large)
    large.set(199, 0, 0, "stone")
    large.set(199, 0, 1, "stone")
    assert "non_empty" not in findings(large)


@pytest.mark.parametrize("block", ["unknown", "stone[bad=value]", "oak_log[axis=bad]"])
def test_palette_rejects_unresolved_ids(block):
    canvas = solid()
    canvas.set(0, 1, 0, block)
    finding = findings(canvas)["palette"]
    assert finding.level == "fail"
    assert finding.examples == (block,)
    canvas.set(0, 1, 0, "air")
    assert "palette" not in findings(canvas)


def test_palette_examples_bounded():
    canvas = solid()
    for x in range(20):
        canvas.set(x, 1, 0, f"unknown_{x}")
    finding = findings(canvas)["palette"]
    assert finding.count == 20
    assert len(finding.examples) == 10


def test_clipped_uses_touched_cells_including_air():
    canvas = Canvas(20, 10, 4)
    canvas.box(0, 0, 0, 18, 0, 0, "air")
    canvas.clipped = 1
    assert "clipped" not in findings(canvas)  # exactly 5%
    canvas.clipped = 2
    assert findings(canvas)["clipped"].level == "warn"
    canvas = Canvas(1, 1, 1)
    assert "clipped" not in findings(canvas)
    canvas.clipped = 1
    assert findings(canvas)["clipped"].count == 1


def test_max_blocks_boundary():
    assert "max_blocks" not in findings(solid(), max_blocks=200)
    assert findings(solid(), max_blocks=199)["max_blocks"].level == "fail"


@pytest.mark.parametrize(
    "block",
    [
        variant
        for tag in ("gravity", "needs_support")
        for entry in load_palette().by_tag(tag)
        for variant in dict.fromkeys([entry.id, *entry.variants()])
    ],
)
def test_support_air_ground_and_bottom(block):
    canvas = Canvas(20, 10, 4)
    canvas.set(0, 0, 0, block)  # untouched ground supports
    canvas.set(1, -16, 0, block)  # bottom row supports
    assert "unsupported" not in findings(canvas)
    canvas.set(0, -1, 0, "air")
    assert findings(canvas)["unsupported"].count == 1
    canvas.set(0, -1, 0, "stone")
    assert "unsupported" not in findings(canvas)
    canvas.set(2, 1, 0, block)  # untouched y=0 never supports
    assert findings(canvas)["unsupported"].examples == ("2,1,0",)


def test_support_local_ground_boundary_and_bounded_examples():
    block = load_palette().by_tag("gravity")[0].id
    canvas = Canvas(20, 10, 4)
    canvas.box(0, 3, 0, 19, 3, 0, block)
    canvas.set(0, 0, 1, block)
    before = canvas.voxels.copy()
    finding = findings(canvas)["unsupported"]
    assert finding.count == 20
    assert len(finding.examples) == 10
    assert np.array_equal(before, canvas.voxels)


@pytest.mark.parametrize("block", ["sand", load_palette().by_tag("needs_support")[0].id])
def test_support_untouched_ground_and_explicit_air(block):
    canvas = Canvas(20, 10, 4)
    canvas.set(0, 0, 0, block)  # untouched local y=-1 is ground
    assert "unsupported" not in findings(canvas)
    canvas.set(1, 3, 0, block)  # untouched local y=2 is above ground
    finding = findings(canvas)["unsupported"]
    assert finding.level == "warn"
    assert finding.count == 1
    assert finding.examples == ("1,3,0",)
    canvas.set(0, -1, 0, "air")  # an explicit excavation removes ground support
    finding = findings(canvas)["unsupported"]
    assert finding.count == 2
    assert finding.examples == ("0,0,0", "1,3,0")


def test_saved_malformed_id_is_palette_failure(tmp_path):
    canvas = solid()
    canvas.set(0, 1, 0, "unknown")
    canvas.blocks[-1] = "stone[bad"
    path = tmp_path / "canvas.npz"
    canvas.save(path)
    loaded = Canvas.load(path)
    before = loaded.voxels.copy()
    finding = findings(loaded)["palette"]
    assert finding.level == "fail"
    assert finding.examples == ("stone[bad",)
    assert loaded.blocks[-1] == "stone[bad"
    assert np.array_equal(before, loaded.voxels)
