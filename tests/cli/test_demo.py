"""Demo command: recorded replies, a filled gallery and a loopback-only web app."""

import json
from pathlib import Path

import pytest

from mayacraft import paths
from mayacraft.cli import demo
from mayacraft.cli.main import main
from mayacraft.config import Config
from mayacraft.jobs.events import EventBus
from mayacraft.jobs.store import Store
from mayacraft.models import JobRecord
from mayacraft.pipeline.script_check import check_script
from mayacraft.sdk.canvas import Canvas
from mayacraft.server.demo import DemoController
from mayacraft.world.library import WorldLibrary

_SIZES = {"small": (24, 32), "medium": (64, 64), "big": (160, 128)}


def test_record_replies_writes_the_two_fake_provider_files(tmp_path):
    brief = demo.record_replies(demo.CASTLE, tmp_path / "replies")
    plan = json.loads((tmp_path / "replies" / "1-plan.json").read_text())
    design = (tmp_path / "replies" / "2-design.md").read_text()
    assert plan["title"] == brief["title"] == "Pink Castle"
    assert brief["request"] == "Pink Castle on a Hill"
    assert design.startswith("```python\n") and design.endswith("```\n")
    assert "def build(c: Canvas, brief: dict)" in design


@pytest.mark.parametrize("size", _SIZES)
def test_castle_fits_every_canvas_it_may_be_given(size):
    source = (demo.CASTLE / "build.py").read_text()
    assert check_script(source) == []
    namespace: dict = {}
    exec(compile(source, "build.py", "exec"), namespace)
    side, height = _SIZES[size]
    canvas = Canvas(side, side, height)
    namespace["build"](canvas, {"seed": 0})
    assert canvas.clipped == 0
    assert canvas.count() > side * side  # the ground layer plus a castle


def test_fill_gallery_runs_each_example_once(tmp_path, monkeypatch):
    ran = []

    def run_record(record: JobRecord, *, config, bus, store, stop):
        replies = Path(config.llm.fake.responses_dir)
        ran.append((record.text, record.size_class, config.llm.fake.delay_s, stop))
        assert (replies / "1-plan.json").is_file() and (replies / "2-design.md").is_file()

    monkeypatch.setattr(demo.queue, "run_record", run_record)
    config = Config()
    store = Store(tmp_path / "jobs.db")
    try:
        titles = demo.fill_gallery(config, store, EventBus(tmp_path), tmp_path / "replies")
        assert "Village Lantern Green" in titles and len(titles) == len(ran) >= 2
        assert all(delay == 0 and stop == "export" for _, _, delay, stop in ran)
        assert len(store.list_jobs()) == len(ran)
        assert demo.fill_gallery(config, store, EventBus(tmp_path), tmp_path / "replies") == []
    finally:
        store.close()


@pytest.mark.exporter
def test_demo_fills_the_gallery_and_serves_on_loopback(tmp_path, monkeypatch, exporter_bin, capsys):
    config = tmp_path / "config.toml"
    config.write_text(
        f"[app]\ndata_dir = {json.dumps(str(tmp_path / 'data'))}\n"
        f"[world]\nexporter = {json.dumps(str(exporter_bin))}\n"
    )
    served = {}

    def run(application, **kwargs):
        state = application.state
        worlds = WorldLibrary(state.config.app.data_dir).list()
        served.update(kwargs, state=state, titles=sorted(world.title for world in worlds))

    monkeypatch.setattr(demo.uvicorn, "run", run)
    assert main(["--config", str(config), "demo", "--port", "8999"]) == 0
    assert (served["host"], served["port"]) == ("127.0.0.1", 8999)
    state = served["state"]
    assert state.config.app.data_dir == tmp_path / "data" / "demo"
    assert isinstance(state.controller, DemoController)
    assert state.config.llm.provider == "fake" and state.config.llm.fake.delay_s > 0
    assert "Tiny Flower Turtle" in served["titles"] and len(served["titles"]) >= 3
    assert paths.active_link(tmp_path / "data" / "demo").is_symlink()
    assert "http://127.0.0.1:8999" in capsys.readouterr().out
