"""Worked example smoke tests: offline run, check and real Go export/verify."""

import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from mayacraft import paths
from mayacraft.config import AppConfig, Config, WorldConfig
from mayacraft.models import Brief, BuildRequest, WorldMeta
from mayacraft.pipeline import check, export, run
from mayacraft.pipeline.context import JobContext
from mayacraft.providers.fake import FakeProvider
from mayacraft.sdk.canvas import Canvas
from mayacraft.world.exporter import Exporter
from mayacraft.world.library import WorldLibrary
from mayacraft.world.placement import place_new

pytestmark = pytest.mark.exporter

_EXAMPLES = Path(__file__).resolve().parents[2] / "prompts" / "examples"
_EXAMPLE_DIRS = sorted(path for path in _EXAMPLES.iterdir() if path.is_dir())
assert _EXAMPLE_DIRS, "the export smoke test requires worked examples"


@pytest.mark.parametrize("example_dir", _EXAMPLE_DIRS, ids=lambda path: path.name)
def test_example_exports(example_dir: Path, tmp_path: Path, exporter_bin: Path) -> None:
    """Export every discovered example; e.g. ``pytest tests/prompts/test_examples_export.py``."""
    data_dir = tmp_path / "data"
    config = Config(app=AppConfig(data_dir=data_dir), world=WorldConfig(exporter=str(exporter_bin)))
    exporter = Exporter(exporter_bin)
    library = WorldLibrary(data_dir)
    library.ensure_starter(exporter=exporter)
    job_dir = paths.job_dir(data_dir, example_dir.name)
    job_dir.mkdir(parents=True)
    for name in (paths.BRIEF, paths.BUILD_SCRIPT):
        shutil.copyfile(example_dir / name, job_dir / name)
    brief = Brief.from_dict(json.loads((job_dir / paths.BRIEF).read_text(encoding="utf-8")))
    # Like the existing run/check harness, supply the app's runtime defaults (notably seed).
    (job_dir / paths.BRIEF).write_text(json.dumps(brief.to_dict()) + "\n", encoding="utf-8")
    provider = FakeProvider([])
    ctx = JobContext(
        job_dir,
        config,
        provider,
        request=BuildRequest(brief.title, brief.size_class, brief.basemap),
    )

    run.run(ctx)
    check.run(ctx)
    before_export = datetime.now(UTC)
    export.run(ctx)

    world_dir = paths.world_dir(data_dir, example_dir.name)
    assert world_dir.is_dir()
    assert (world_dir / paths.LEVEL_DAT).is_file()
    assert (world_dir / paths.LEVEL_NAME).read_text(encoding="utf-8").strip() == brief.title
    assert (world_dir / paths.WORLD_DB_DIR).is_dir()
    exporter.verify(world_dir, paths.export_dir(job_dir))
    raw = json.loads((world_dir / paths.WORLD_META).read_text(encoding="utf-8"))
    placement = place_new(Canvas.load(job_dir / paths.CANVAS), brief)
    expected = WorldMeta(
        job_id=example_dir.name,
        title=brief.title,
        origin=placement.origin,
        bbox=placement.bbox,
        basemap=brief.basemap,
        created_at=raw["created_at"],
        spawn=placement.spawn,
        face=placement.face,
    )
    assert raw == json.loads(json.dumps(expected.to_dict()))
    created_at = datetime.fromisoformat(raw["created_at"])
    assert created_at.utcoffset() == timedelta(0)
    assert before_export <= created_at <= datetime.now(UTC)
    records = {record.id: record for record in library.list()}
    assert set(records) == {paths.STARTER_WORLD_ID, example_dir.name}
    record = records[example_dir.name]
    assert (record.title, record.job_id, record.bbox) == (
        brief.title,
        example_dir.name,
        expected.bbox,
    )
    assert data_dir / record.path == world_dir
    assert record.parent_world_id is None
    assert not record.is_active
    assert records[paths.STARTER_WORLD_ID].is_active
    preview = (job_dir / paths.PREVIEW).read_bytes()
    assert preview
    assert (world_dir / paths.PREVIEW).read_bytes() == preview
    report = json.loads((job_dir / paths.REPORT).read_text(encoding="utf-8"))
    assert report["status"] in {"pass", "warn"}, report
    assert report["blocks"]["non_air"] > 0
    assert provider.calls == []
