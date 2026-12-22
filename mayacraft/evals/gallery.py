"""Eval gallery: renders an HTML page of eval previews for human review."""

from __future__ import annotations

import json
import os
import tempfile
from collections import Counter
from datetime import datetime
from html import escape
from pathlib import Path
from urllib.parse import quote

import yaml

_DEFAULT_PROMPTS = Path("evals/prompts.yaml")
_CSS = """
:root { color-scheme: light; font: 16px/1.5 system-ui, sans-serif; color: #172b3a; }
body { margin: 0 auto; padding: 2rem; max-width: 1500px; background: #edf2f5; }
h1, h2, h3 { line-height: 1.2; overflow-wrap: anywhere; }
header, .card, .summary { background: white; padding: 1.25rem; border-radius: 12px; }
header { margin-bottom: 1.5rem; }
.grid, .pair { display: grid; gap: 1rem; align-items: start; }
.grid { grid-template-columns: repeat(auto-fit, minmax(min(100%, 350px), 1fr)); }
.pair { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.card { min-width: 0; overflow-wrap: anywhere; }
img { display: block; width: 100%; height: auto; border-radius: 8px; }
.placeholder { padding: 3rem 1rem; text-align: center; background: #e6edf2; }
dl { display: grid; grid-template-columns: auto 1fr; gap: .3rem 1rem; }
dt { font-weight: 600; } dd { margin: 0; }
.request, .error, li { white-space: pre-wrap; } .error { color: #96352d; }
.comparison { margin-bottom: 2rem; }
@media (max-width: 650px) { body { padding: 1rem; } .pair { grid-template-columns: 1fr; } }
"""


def _text(value: object) -> str:
    return escape("—" if value is None else str(value), quote=True)


def _catalog(path: Path) -> dict[str, dict]:
    if path == _DEFAULT_PROMPTS and not path.is_file():
        path = Path(__file__).resolve().parents[2] / path
    return {str(prompt["id"]): prompt for prompt in yaml.safe_load(path.read_text())["prompts"]}


def _read_run(run_dir: Path) -> tuple[dict, dict[str, tuple[Path, dict]]]:
    run = json.loads((run_dir / "run.json").read_text())
    results = {}
    for path in sorted(run_dir.glob("*/result.json")):
        result = json.loads(path.read_text())
        results[str(result["id"])] = (path.parent, result)
    return run, results


def _seconds(value: object) -> str:
    return f"{float(value or 0):.2f}s"


def _elapsed(run: dict) -> str:
    if not run.get("ended_at"):
        return "In progress" if run.get("status") == "running" else "Unavailable"
    start = datetime.fromisoformat(run["started_at"])
    end = datetime.fromisoformat(run["ended_at"])
    return _seconds((end - start).total_seconds())


def _summary(label: str, run: dict, results: dict) -> str:
    records = [result for _, result in results.values()]
    counts = Counter({status: 0 for status in ("ok", "failed", "aborted", "not-run")})
    counts.update(result["status"] for result in records)
    tally = " · ".join(f"{status}: {count}" for status, count in counts.items())
    wall = _seconds(sum(result.get("wall_seconds", 0) or 0 for result in records))
    llm = _seconds(sum(result.get("llm_seconds", 0) or 0 for result in records))
    return (
        f'<section class="summary"><h2>{_text(label)}</h2>'
        f"<p>Run status: {_text(run.get('status'))} · "
        f"Provider: {_text(run.get('provider'))}</p><p>{_text(tally)}</p>"
        f"<p>Total elapsed: {_text(_elapsed(run))} · "
        f"Total job wall: {_text(wall)} · Total LLM: {_text(llm)}</p></section>"
    )


def _preview(job_dir: Path, prompt_id: str, out_dir: Path, run_dir: Path) -> str:
    preview = job_dir / "preview.png"
    try:
        if preview.is_symlink() or not preview.is_file():
            return '<p class="placeholder">Preview unavailable</p>'
        resolved = preview.resolve(strict=True)
        resolved.relative_to(run_dir.resolve(strict=True))
    except (OSError, RuntimeError, ValueError):
        return '<p class="placeholder">Preview unavailable</p>'
    relative = os.path.relpath(resolved, out_dir.resolve())
    src = _text(quote(Path(relative).as_posix(), safe="/"))
    return f'<img src="{src}" alt="Preview for {_text(prompt_id)}" loading="lazy">'


def _card(
    prompt_id: str,
    entry: tuple[Path, dict] | None,
    prompt: dict,
    out_dir: Path,
    run_dir: Path,
) -> str:
    heading = (
        f'<article class="card" data-prompt-id="{_text(prompt_id)}"><h3>{_text(prompt_id)}</h3>'
    )
    if entry is None:
        return heading + '<p class="placeholder">Missing from this run</p></article>'
    job_dir, result = entry
    report_path = job_dir / "report.json"
    report = json.loads(report_path.read_text()) if report_path.is_file() else {}
    counts = Counter(finding["level"] for finding in report.get("findings", []))
    findings = ", ".join(f"{level}: {count}" for level, count in sorted(counts.items())) or "none"
    details = {
        "Tier": result.get("tier", prompt.get("tier")),
        "Status": result.get("status"),
        "Attempts": result.get("attempts"),
        "LLM time": _seconds(result.get("llm_seconds")),
        "Wall time": _seconds(result.get("wall_seconds")),
        "Report status": report.get("status", result.get("report_status")),
        "Finding counts": findings if report else "Report unavailable",
    }
    facts = "".join(
        f"<dt>{_text(key)}</dt><dd>{_text(value)}</dd>" for key, value in details.items()
    )
    checks = "".join(f"<li>{_text(item)}</li>" for item in prompt.get("look_for", []))
    look_for = f"<ul>{checks}</ul>" if checks else "<p>Review guidance unavailable</p>"
    error = f'<p class="error">Error: {_text(result["error"])}</p>' if result.get("error") else ""
    return (
        heading
        + f'<p class="request">{_text(prompt.get("text", "Request unavailable"))}</p>'
        + _preview(job_dir, prompt_id, out_dir, run_dir)
        + f"<dl>{facts}</dl><h4>Look for</h4>{look_for}{error}</article>"
    )


def _check_output_dir(out_dir: Path) -> None:
    if out_dir.is_symlink():
        raise ValueError(f"Output directory must not be a symlink: {out_dir}")


def _write(out: Path, title: str, header: str, body: str) -> Path:
    _check_output_dir(out.parent)
    out.parent.mkdir(parents=True, exist_ok=True)
    directory = out.parent.resolve(strict=True)
    content = (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{_text(title)}</title><style>{_CSS}</style></head><body>"
        f"<header><h1>{_text(title)}</h1>{header}</header><main>{body}</main></body></html>\n"
    )
    fd, temporary = tempfile.mkstemp(prefix=f".{out.name}.", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(content)
        os.replace(temporary, directory / out.name)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return out


def write_gallery(run_dir: Path, prompts_path: Path = Path("evals/prompts.yaml")) -> Path:
    """Write a run's index.html; e.g. ``write_gallery(Path('evals/out/baseline'))``."""
    _check_output_dir(run_dir)
    run, results = _read_run(run_dir)
    prompts = _catalog(prompts_path)
    cards = "".join(
        _card(prompt_id, entry, prompts.get(prompt_id, {}), run_dir, run_dir)
        for prompt_id, entry in sorted(results.items())
    )
    body = f'<div class="grid">{cards}</div>' if cards else "<p>No job results yet.</p>"
    return _write(
        run_dir / "index.html", "Eval gallery", _summary(run_dir.name, run, results), body
    )
