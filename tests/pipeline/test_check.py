"""Check stage artifact and event tests with synthetic canvases."""

import json
from pathlib import Path

import pytest
from PIL import Image

from mayacraft.config import Config, LimitsConfig
from mayacraft.models import BuildRequest
from mayacraft.palette import load_palette
from mayacraft.paths import BRIEF, CANVAS, PREVIEW, REPORT
from mayacraft.pipeline.check import CheckFailed, run
from mayacraft.pipeline.context import JobContext
from mayacraft.providers.fake import FakeProvider
from mayacraft.sdk.canvas import Canvas


def context(tmp_path, canvas, events):
    canvas.save(tmp_path / CANVAS)
    (tmp_path / BRIEF).write_text(
        json.dumps(
            {
                "title": "test",
                "summary": "test",
                "size_class": "small",
                "footprint": {"w": 20, "d": 10, "h": 4},
                "basemap": "grass",
                "scale": "test",
                "orientation": "north",
                "components": [],
                "palette": ["stone"],
                "spawn": {"x": 0, "z": 0, "facing": "north"},
            }
        )
    )
    return JobContext(
        tmp_path,
        Config(limits=LimitsConfig(preview_px=128)),
        FakeProvider([]),
        events.append,
        request=BuildRequest("test"),
    )


@pytest.mark.parametrize("status", ["pass", "warn", "fail", "palette_fail"])
def test_stage_artifacts_events_and_exception(tmp_path: Path, status):
    canvas = Canvas(20, 10, 4)
    if status != "fail":
        canvas.box(0, 0, 0, 19, 0, 9, "stone")
    if status == "warn":
        canvas.set(0, 2, 0, load_palette().by_tag("gravity")[0].id)
    if status == "palette_fail":
        canvas.set(0, 1, 0, "unknown_block")
    events = []
    ctx = context(tmp_path, canvas, events)
    if status in ("fail", "palette_fail"):
        with pytest.raises(CheckFailed) as exc:
            run(ctx)
        report = exc.value.report
    else:
        run(ctx)
        report = json.loads((tmp_path / REPORT).read_text())
    expected = "fail" if status == "palette_fail" else status
    assert report["status"] == expected
    assert json.loads((tmp_path / REPORT).read_text()) == report
    assert set(report) == {"status", "blocks", "canvas", "findings"}
    assert report["canvas"] == dict(width=20, depth=10, height=4, clipped=0)
    assert report["blocks"] == dict(
        non_air=0 if status == "fail" else 200 if status == "pass" else 201,
        distinct=0 if status == "fail" else 1 if status == "pass" else 2,
    )
    with Image.open(tmp_path / PREVIEW) as image:
        assert image.size == (128, 128)
        assert image.format == "PNG"
    assert [(event.stage, event.status) for event in events] == [
        ("check", "started"),
        ("check", "failed" if expected == "fail" else "done"),
    ]
    assert events[-1].data == report
    assert Canvas.load(tmp_path / CANVAS).blocks == canvas.blocks
    text = (tmp_path / REPORT).read_text()
    assert text == json.dumps(report, indent=2, sort_keys=True) + "\n"


def test_saved_malformed_id_retains_failure_artifacts(tmp_path):
    canvas = Canvas(20, 10, 4)
    canvas.box(0, 0, 0, 19, 0, 9, "stone")
    canvas.set(0, 1, 0, "unknown")
    canvas.blocks[-1] = "stone[bad"
    events = []
    ctx = context(tmp_path, canvas, events)
    original = (tmp_path / CANVAS).read_bytes()
    with pytest.raises(CheckFailed) as exc:
        run(ctx)
    report = json.loads((tmp_path / REPORT).read_text())
    assert report == exc.value.report
    assert report["status"] == "fail"
    assert report["findings"] == [
        {
            "rule": "palette",
            "level": "fail",
            "message": "Block ids do not resolve in palette",
            "count": 1,
            "examples": ["stone[bad"],
        }
    ]
    with Image.open(tmp_path / PREVIEW) as image:
        assert image.size == (128, 128)
        assert image.format == "PNG"
    assert [(e.stage, e.status) for e in events] == [("check", "started"), ("check", "failed")]
    assert events[-1].data == exc.value.report
    assert (tmp_path / CANVAS).read_bytes() == original
