"""Eval gallery tests: inspect static pages from offline run fixtures."""

import json
import os
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

import pytest
import yaml

from mayacraft.evals.gallery import write_gallery


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.images = []
        self.cards = []
        self.tags = []
        self.feed(path.read_text())

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        attrs = dict(attrs)
        if tag == "img":
            self.images.append(attrs["src"])
        if tag == "article":
            self.cards.append(attrs["data-prompt-id"])


def run_fixture(tmp_path, name, entries, **metadata):
    run_dir = tmp_path / name
    run_dir.mkdir(parents=True)
    run = dict(
        status="complete",
        provider="fake",
        started_at="2026-10-04T12:00:00+00:00",
        ended_at="2026-10-04T12:00:10+00:00",
        subsets=["smoke"],
        jobs=2,
        max_seconds=60,
        abort=None,
    )
    (run_dir / "run.json").write_text(json.dumps(run | metadata))
    for directory, prompt_id, status, preview in entries:
        job = run_dir / directory
        job.mkdir()
        result = dict(
            id=prompt_id,
            tier=1,
            status=status,
            stage="check",
            attempts=2,
            llm_seconds=1.25,
            wall_seconds=2.5,
            report_status="warn",
            error=None,
        )
        if status == "failed":
            result["error"] = 'bad <script>alert("x")</script> & failure'
        (job / "result.json").write_text(json.dumps(result))
        if preview:
            (job / "preview.png").write_bytes(b"offline preview fixture")
            (job / "report.json").write_text(
                json.dumps(
                    {
                        "status": 'warn <unsafe> & "quoted"',
                        "findings": [{"level": "warn"}, {"level": "warn"}, {"level": "fail"}],
                    }
                )
            )
    return run_dir


def assert_images_resolve(page_path, page, count):
    assert len(page.images) == count
    for src in page.images:
        assert not Path(src).is_absolute()
        assert ":" not in src and "#" not in src and "?" not in src
        assert (page_path.parent / unquote(src)).is_file()
    assert "script" not in page.tags
    assert "link" not in page.tags


def test_gallery_escapes_metadata_and_includes_every_status(tmp_path):
    ids = ['ok<&"', "failed", "aborted", "not-run"]
    entries = [
        (prompt_id, prompt_id, status, index == 0)
        for index, (prompt_id, status) in enumerate(zip(ids, ["ok", *ids[1:]], strict=True))
    ]
    run = run_fixture(tmp_path, 'run <&"', entries, provider='fake <&"')
    prompts = tmp_path / "prompts.yaml"
    prompts.write_text(
        yaml.safe_dump(
            {
                "prompts": [
                    {
                        "id": prompt_id,
                        "tier": 1,
                        "text": '<b>build "this" & that</b>',
                        "look_for": ['<roof> & "door"'],
                    }
                    for prompt_id in ids
                ]
            }
        )
    )
    out = write_gallery(run, prompts)
    assert out == run / "index.html"
    content, page = out.read_text(), Page(out)
    assert sorted(page.cards) == sorted(ids)
    for value in [
        ids[0],
        run.name,
        'fake <&"',
        '<b>build "this" & that</b>',
        '<roof> & "door"',
        'bad <script>alert("x")</script> & failure',
        'warn <unsafe> & "quoted"',
    ]:
        assert escape(value, quote=True) in content
        assert value not in content
    assert content.count("Preview unavailable") == 3
    assert "fail: 1, warn: 2" in content
    assert "ok: 1 · failed: 1 · aborted: 1 · not-run: 1" in content
    assert "Total elapsed: 10.00s" in content and "Total LLM: 5.00s" in content
    assert "Total job wall: 10.00s" in content and "<dd>2</dd>" in content
    assert_images_resolve(out, page, 1)


def test_running_empty_gallery_and_default_catalog_outside_repo(tmp_path, monkeypatch):
    run = run_fixture(tmp_path, "running", [], status="running", ended_at=None)
    monkeypatch.chdir(tmp_path)
    content = write_gallery(run).read_text()
    assert "No job results yet" in content and "Total elapsed: In progress" in content
    assert "ok: 0 · failed: 0 · aborted: 0 · not-run: 0" in content


@pytest.mark.parametrize("dangling", [False, True])
def test_output_symlink_is_replaced_without_touching_target(tmp_path, dangling):
    run = run_fixture(tmp_path, "run", [("job", "creeper", "ok", True)])
    outside = tmp_path / "outside.html"
    sentinel = b"outside sentinel"
    if not dangling:
        outside.write_bytes(sentinel)
    out = run / "index.html"
    out.parent.mkdir(exist_ok=True)
    out.symlink_to(outside)

    assert write_gallery(run) == out

    assert out.is_file() and not out.is_symlink()
    assert "<!doctype html>" in out.read_text()
    assert not outside.exists() if dangling else outside.read_bytes() == sentinel
    assert not list(out.parent.glob(".*.tmp"))


@pytest.mark.parametrize("dangling", [False, True])
def test_symlinked_output_directory_is_refused(tmp_path, dangling):
    run = run_fixture(tmp_path, "run", [("job", "creeper", "ok", True)])
    target = tmp_path / "missing" if dangling else run
    linked = tmp_path / "linked"
    linked.symlink_to(target, target_is_directory=True)

    with pytest.raises(ValueError, match="Output directory must not be a symlink"):
        write_gallery(linked)

    assert linked.is_symlink()
    assert not (target / "index.html").exists()
    if dangling:
        assert not target.exists()


def test_rerun_atomically_overwrites_regular_output(tmp_path, monkeypatch):
    run = run_fixture(tmp_path, "run", [("job", "creeper", "ok", True)])
    out = run / "index.html"
    write_gallery(run)
    previous = out.read_bytes()
    metadata = json.loads((run / "run.json").read_text())
    (run / "run.json").write_text(json.dumps(metadata | {"provider": "rerun provider"}))
    replace = os.replace
    replacements = []

    def inspect_replace(source, destination):
        temporary = Path(source)
        assert temporary.parent == out.parent.resolve()
        assert temporary != out and temporary.is_file() and not temporary.is_symlink()
        assert "rerun provider" in temporary.read_text()
        assert out.read_bytes() == previous
        replacements.append(destination)
        replace(source, destination)

    monkeypatch.setattr("mayacraft.evals.gallery.os.replace", inspect_replace)

    assert write_gallery(run) == out

    assert replacements == [out]
    assert out.is_file() and not out.is_symlink()
    assert "rerun provider" in out.read_text()
    assert not list(out.parent.glob(".*.tmp"))


@pytest.mark.parametrize("location", ["inside", "outside", "missing"])
def test_preview_symlinks_use_placeholder(tmp_path, location):
    run = run_fixture(tmp_path, "run", [("job", "creeper", "ok", False)])
    target = (tmp_path if location == "outside" else run) / "target.png"
    if location != "missing":
        target.write_bytes(b"preview target sentinel")
    preview = run / "job" / "preview.png"
    preview.symlink_to(target)
    out = run / "index.html"

    write_gallery(run)

    assert Page(out).images == []
    assert out.read_text().count("Preview unavailable") == 1
    assert "../" not in out.read_text()
    assert preview.is_symlink()
    if location != "missing":
        assert target.read_bytes() == b"preview target sentinel"


@pytest.mark.parametrize("kind", ["directory", "fifo"])
def test_nonregular_previews_use_placeholder(tmp_path, kind):
    run = run_fixture(tmp_path, "run", [("job", "creeper", "ok", False)])
    preview = run / "job" / "preview.png"
    if kind == "directory":
        preview.mkdir()
    else:
        os.mkfifo(preview)
    out = run / "index.html"

    write_gallery(run)

    assert Page(out).images == []
    assert out.read_text().count("Preview unavailable") == 1


def test_symlinked_job_outside_source_run_uses_placeholder(tmp_path):
    run = run_fixture(tmp_path, "run", [])
    outside = run_fixture(tmp_path, "outside", [("job", "creeper", "ok", True)])
    (run / "linked-job").symlink_to(outside / "job", target_is_directory=True)

    out = write_gallery(run)

    assert Page(out).cards == ["creeper"]
    assert Page(out).images == []
    assert "Preview unavailable" in out.read_text()
    assert "../" not in out.read_text()


def test_symlinked_job_inside_source_run_links_to_regular_preview(tmp_path):
    run = run_fixture(tmp_path, "run", [("a-job", "creeper", "ok", True)])
    (run / "z-linked-job").symlink_to(run / "a-job", target_is_directory=True)

    out = write_gallery(run)

    assert Page(out).images == ["a-job/preview.png"]
    assert_images_resolve(out, Page(out), 1)


@pytest.mark.parametrize("prompt_id", ["../outside", "/outside/preview.png", "https://x/#?"])
def test_result_id_does_not_determine_preview_path(tmp_path, prompt_id):
    run = run_fixture(tmp_path, "run", [("job", prompt_id, "ok", True)])

    out = write_gallery(run)

    assert Page(out).cards == [prompt_id]
    assert Page(out).images == ["job/preview.png"]
    assert (out.parent / unquote(Page(out).images[0])).resolve().is_relative_to(run.resolve())
