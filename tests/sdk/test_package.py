"""SDK package tests: fresh imports and generated scripts."""

import json
import subprocess
import sys
from pathlib import Path

from mayacraft.config import AppConfig, Config
from mayacraft.models import BuildRequest
from mayacraft.paths import BRIEF, BUILD_SCRIPT, CANVAS
from mayacraft.pipeline.context import JobContext
from mayacraft.pipeline.run import run
from mayacraft.pipeline.script_check import check_script
from mayacraft.providers.fake import FakeProvider
from mayacraft.sdk.canvas import Canvas

SPEC_SCRIPT = """\
from mayacraft.sdk import Canvas, parts
import math, random

def build(c: Canvas, brief: dict) -> None:
    random.seed(brief["seed"])
    W, D, H = c.width, c.depth, c.height
    c.heightmap(lambda x, z: 20 * math.exp(-(((x-W/2)**2 + (z-D/2)**2) / (2*45**2))))
    top = c.height_at(W//2, D//2)
    c.stamp(parts.wall(70, 12, "pink_concrete"), W//2-35, top, D//2-35)
    for dx, dz in [(-35,-35),(35,-35),(-35,35),(35,35)]:
        c.stamp(
            parts.tower(5, 24, "pink_concrete", roof="purple_concrete"),
            W//2+dx-5, top, D//2+dz-5,
        )
"""


def _python(source: str) -> bytes:
    return subprocess.run(
        [sys.executable, "-c", source],
        cwd=Path(__file__).parents[2],
        check=True,
        capture_output=True,
        timeout=10,
    ).stdout


def test_public_imports_in_fresh_interpreter():
    _python(
        """from mayacraft.sdk import Canvas, parts

from importlib import import_module
from mayacraft.sdk.canvas import Canvas as CanonicalCanvas
import mayacraft.sdk as sdk

assert Canvas is CanonicalCanvas
assert parts is import_module("mayacraft.sdk.parts")
assert sdk.__all__ == ["Canvas", "parts"]
wall = parts.wall(3, 2, "pink_concrete")
assert isinstance(wall, Canvas)
assert wall.get(1, 0, 0) == "pink_concrete"
"""
    )


def test_spec_script_passes_static_checks_and_runner(tmp_path: Path):
    assert check_script(SPEC_SCRIPT) == []
    brief = {"footprint": {"w": 96, "d": 96, "h": 64}, "seed": 7}
    (tmp_path / BRIEF).write_text(json.dumps(brief))
    (tmp_path / BUILD_SCRIPT).write_text(SPEC_SCRIPT)
    ctx = JobContext(
        tmp_path,
        Config(app=AppConfig(script_timeout_s=5)),
        FakeProvider([]),
        request=BuildRequest("test"),
    )

    run(ctx)

    canvas = Canvas.load(tmp_path / CANVAS)
    assert (canvas.width, canvas.depth, canvas.height) == (96, 96, 64)
    assert canvas.get(48, 0, 48) == "stone"
    assert canvas.get(48, 20, 48) == "grass_block"
    assert canvas.get(48, 21, 13) == "pink_concrete"
    assert canvas.get(48, 22, 13) == "pink_concrete"
    for x, z in [(13, 13), (83, 13), (13, 83), (83, 83)]:
        assert canvas.get(x, 45, z) == "purple_concrete"
