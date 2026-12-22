"""Prompt example smoke tests: briefs, eval isolation, scripts and offline run/check."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from mayacraft.config import Config
from mayacraft.models import Brief, BuildRequest
from mayacraft.paths import BRIEF, BUILD_SCRIPT, PREVIEW, REPORT, RUN_LOG
from mayacraft.pipeline import check, run
from mayacraft.pipeline.context import JobContext
from mayacraft.pipeline.script_check import check_script
from mayacraft.providers.fake import FakeProvider

_ROOT = Path(__file__).resolve().parents[2]
_EXAMPLES = _ROOT / "prompts" / "examples"
_EVALS = yaml.safe_load((_ROOT / "evals" / "prompts.yaml").read_text(encoding="utf-8"))["prompts"]
_EVAL_IDS = {entry["id"] for entry in _EVALS}
_EVAL_TEXTS = {entry["text"].casefold() for entry in _EVALS}
_VALID_SCRIPT = (
    "def build(c, brief):\n    assert brief['seed'] == 0\n    c.box(0, 0, 0, 19, 0, 9, 'stone')\n"
)


def _discover(examples_root: Path) -> list[str]:
    return sorted(path.name for path in examples_root.glob("*") if path.is_dir())


def _exercise_example(
    examples_root: Path, example_id: str, job_dir: Path, preview_dir: Path
) -> dict:
    """Validate and execute one example; temporary roots keep regressions isolated."""
    assert re.fullmatch(r"[a-z][a-z0-9-]*", example_id), f"invalid example id: {example_id}"
    example = examples_root / example_id
    raw = json.loads((example / BRIEF).read_text(encoding="utf-8"))
    brief = Brief.from_dict(raw)

    assert example_id not in _EVAL_IDS, f"eval id clash: {example_id}"
    assert brief.title.casefold() not in _EVAL_TEXTS, f"eval text clash: {brief.title}"
    issues = check_script((example / BUILD_SCRIPT).read_text(encoding="utf-8"))
    assert not issues, f"{example_id}: script issues: {[issue.message for issue in issues]}"

    job_dir.mkdir(parents=True)
    for name in (BRIEF, BUILD_SCRIPT):
        shutil.copyfile(example / name, job_dir / name)
    # The source follows the LLM schema; the job receives the app's runtime defaults.
    (job_dir / BRIEF).write_text(json.dumps(brief.to_dict()) + "\n", encoding="utf-8")
    ctx = JobContext(job_dir, Config(), FakeProvider([]), request=BuildRequest("test"))
    run.run(ctx)
    check.run(ctx)
    report = json.loads((job_dir / REPORT).read_text(encoding="utf-8"))
    assert report["status"] in {"pass", "warn"}, f"{example_id}: {report}"
    preview_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(job_dir / PREVIEW, preview_dir / f"{example_id}.png")
    return report


_EXAMPLE_IDS = _discover(_EXAMPLES)


@pytest.mark.parametrize(
    "example_id",
    _EXAMPLE_IDS
    or [pytest.param(None, marks=pytest.mark.skip(reason="prompts/examples has no example dirs"))],
    ids=_EXAMPLE_IDS or ["no-examples"],
)
def test_example(example_id: str, tmp_path: Path):
    """Run each discovered example offline; e.g. ``pytest tests/prompts -q``."""
    _exercise_example(_EXAMPLES, example_id, tmp_path / "job", tmp_path / "previews")


def _brief() -> dict:
    return {
        "title": "Tiny Stone Pad",
        "summary": "A small stone pad for the offline harness.",
        "size_class": "small",
        "footprint": {"w": 20, "d": 10, "h": 4},
        "basemap": "grass",
        "scale": "player",
        "orientation": "north",
        "components": [],
        "palette": ["stone"],
        "spawn": {"x": 0, "z": 0, "facing": "north"},
        "notes": None,
    }


def _create_example(
    examples_root: Path,
    example_id: str = "demo",
    *,
    brief: dict | None = None,
    script: str = _VALID_SCRIPT,
) -> Path:
    example = examples_root / example_id
    example.mkdir(parents=True)
    (example / BRIEF).write_text(json.dumps(_brief() if brief is None else brief), encoding="utf-8")
    (example / BUILD_SCRIPT).write_text(script, encoding="utf-8")
    return example


def test_temporary_example_preserves_sources_and_copies_preview(tmp_path: Path):
    """Exercise source isolation and runtime defaults; e.g. ``pytest tests/prompts -q``."""
    root = tmp_path / "examples"
    source = _create_example(root)
    before = {path.name: path.read_bytes() for path in source.iterdir()}
    job = tmp_path / "job"
    previews = tmp_path / "build" / "examples"
    report = _exercise_example(root, "demo", job, previews)
    assert report["status"] == "pass"
    assert {path.name: path.read_bytes() for path in source.iterdir()} == before
    assert (job / BUILD_SCRIPT).read_bytes() == before[BUILD_SCRIPT]
    runtime = json.loads((job / BRIEF).read_text(encoding="utf-8"))
    assert runtime == Brief.from_dict(_brief()).to_dict()
    assert (previews / "demo.png").read_bytes() == (job / PREVIEW).read_bytes()


def test_discovery_finds_every_directory_in_order(tmp_path: Path):
    """Discover new directories without a registry; e.g. ``pytest tests/prompts -q``."""
    root = tmp_path / "examples"
    assert _discover(root) == []
    _create_example(root, "z-example")
    _create_example(root, "a-example")
    (root / "README.md").write_text("not an example", encoding="utf-8")
    assert _discover(root) == ["a-example", "z-example"]


@pytest.mark.parametrize("example_id", ["Uppercase", "1-leading-digit", "under_score"])
def test_invalid_example_id_is_rejected(tmp_path: Path, example_id: str):
    """Reject invalid discovered slugs; e.g. ``pytest tests/prompts -q``."""
    root = tmp_path / "examples"
    _create_example(root, example_id)
    with pytest.raises(AssertionError, match="invalid example id"):
        _exercise_example(root, example_id, tmp_path / "job", tmp_path / "previews")
    assert not (tmp_path / "job").exists()


@pytest.mark.parametrize("clash", ["id", "title"])
def test_eval_clash_is_rejected(tmp_path: Path, clash: str):
    """Keep examples separate from eval ids and text; e.g. ``pytest tests/prompts -q``."""
    root = tmp_path / "examples"
    raw = _brief()
    example_id = "creeper" if clash == "id" else "demo"
    if clash == "title":
        raw["title"] = "A CREEPER"
    _create_example(root, example_id, brief=raw)
    with pytest.raises(AssertionError, match="eval id clash|eval text clash"):
        _exercise_example(root, example_id, tmp_path / "job", tmp_path / "previews")
    assert not (tmp_path / "job").exists()


def test_forbidden_import_is_rejected(tmp_path: Path):
    """Reject forbidden imports without executing them; e.g. ``pytest tests/prompts -q``."""
    root = tmp_path / "examples"
    _create_example(root, script="import os\n" + _VALID_SCRIPT)
    with pytest.raises(AssertionError, match="import of 'os' is not allowed"):
        _exercise_example(root, "demo", tmp_path / "job", tmp_path / "previews")
    assert not (tmp_path / "job").exists()


def test_runtime_error_is_rejected(tmp_path: Path):
    """Propagate a real subprocess build failure; e.g. ``pytest tests/prompts -q``."""
    root = tmp_path / "examples"
    _create_example(root, script="def build(c, brief):\n    raise ValueError('example error')\n")
    job = tmp_path / "job"
    with pytest.raises(subprocess.CalledProcessError):
        _exercise_example(root, "demo", job, tmp_path / "previews")
    assert "ValueError: example error" in (job / RUN_LOG).read_text(encoding="utf-8")
    assert not (job / REPORT).exists()
    assert not (tmp_path / "previews").exists()


def test_validator_failure_is_rejected(tmp_path: Path):
    """Propagate CheckFailed for an empty canvas; e.g. ``pytest tests/prompts -q``."""
    root = tmp_path / "examples"
    _create_example(root, script="def build(c, brief):\n    pass\n")
    job = tmp_path / "job"
    with pytest.raises(check.CheckFailed) as error:
        _exercise_example(root, "demo", job, tmp_path / "previews")
    assert error.value.report["status"] == "fail"
    assert json.loads((job / REPORT).read_text(encoding="utf-8")) == error.value.report
    assert (job / PREVIEW).is_file()
    assert not (tmp_path / "previews").exists()
