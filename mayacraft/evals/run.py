"""Eval runner: builds every prompt in evals/prompts.yaml and records results."""

from __future__ import annotations

import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import get_args
from uuid import uuid4

import yaml

from mayacraft.config import Config, FakeConfig, LlmConfig, load_config
from mayacraft.evals.budget import Budget, abort_summary
from mayacraft.models import BuildRequest, SizeClass
from mayacraft.pipeline import design, plan, repair
from mayacraft.pipeline.context import JobContext
from mayacraft.providers import make_provider
from mayacraft.world.basemaps import BASEMAPS

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class EvalPrompt:
    """One validated evaluation input; e.g. ``EvalPrompt('pig', 1, 'a pig')``."""

    id: str
    tier: int
    text: str
    size: str = "medium"
    ground: str = "grass"
    mode: str = "new"
    smoke: bool = False
    look_for: tuple[str, ...] = ()
    exercises: tuple[str, ...] = ()


def _validate(row):
    if not isinstance(row, dict):
        raise ValueError("each prompt must be an object")
    if not isinstance(row.get("id"), str) or not re.fullmatch(r"[a-z][a-z0-9-]*", row["id"]):
        raise ValueError("invalid prompt id")
    if not isinstance(row.get("text"), str) or not row["text"].strip():
        raise ValueError("prompt needs non-empty text")
    choices = dict(
        size=get_args(SizeClass),
        ground=tuple(BASEMAPS),
        mode=("new", "add"),
    )
    for key, values in choices.items():
        if row.get(key, values[0]) not in values:
            raise ValueError(f"invalid {key}")
    if type(row.get("tier")) is not int or row["tier"] not in range(1, 5):
        raise ValueError("tier must be 1..4")
    if type(row.get("smoke", False)) is not bool:
        raise ValueError("smoke must be boolean")


def _prompt(row):
    _validate(row)
    values = dict(row)
    for key in ("look_for", "exercises"):
        items = values.get(key, [])
        if not isinstance(items, (list, tuple)) or any(not isinstance(s, str) for s in items):
            raise ValueError(f"{key} must contain strings")
        values[key] = tuple(items)
    return EvalPrompt(
        **{key: values[key] for key in EvalPrompt.__dataclass_fields__ if key in values}
    )


def load_eval_prompts(path: Path) -> list[EvalPrompt]:
    """Load validated inputs; e.g. ``load_eval_prompts(Path('evals/prompts.yaml'))``."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("prompts"), list):
        raise ValueError("eval file must contain a prompts list")
    prompts = [_prompt(row) for row in data["prompts"]]
    if len({p.id for p in prompts}) != len(prompts):
        raise ValueError("duplicate prompt id")
    return prompts


def select(prompts, subsets: list[str]) -> list[EvalPrompt]:
    """Union named subsets in file order; e.g. ``select(prompts, ['smoke', 'tier4'])``."""
    subsets = subsets or ["all"]
    known = {"all", "smoke", *(f"tier{i}" for i in range(1, 5)), *(p.id for p in prompts)}
    if set(subsets) - known:
        raise ValueError(f"unknown subsets: {sorted(set(subsets) - known)}")
    return [
        p
        for p in prompts
        if set(subsets) & {"all", p.id, f"tier{p.tier}", "smoke" if p.smoke else ""}
    ]


def _write(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _config_for(config, prompt):
    if config.llm.provider == "fake" and not config.llm.fake.responses_dir:
        fixture = "creeper" if prompt.id == "creeper" else "generic"
        llm = replace(config.llm, fake=FakeConfig(str(ROOT / "tests/fixtures/llm" / fixture)))
        return replace(config, llm=llm)
    return config


def _read(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def _save(directory, row, started):
    row.update(
        attempts=len(list(directory.glob("build.[0-9]*.py"))),
        llm_seconds=sum(_read(p).get("elapsed_seconds", 0) for p in directory.glob("llm/*.json")),
        wall_seconds=0 if row["status"] == "not-run" else monotonic() - started,
    )
    report = directory / "report.json"
    row["report_status"] = _read(report).get("status")
    _write(directory / "result.json", row)


def _run_one(prompt, output, config, budget):
    directory, started = output / prompt.id, monotonic()
    directory.mkdir()
    row = dict(id=prompt.id, tier=prompt.tier, status="not-run", stage="pending", error=None)
    events = []

    def emit(event):
        events.append(event)
        row["stage"] = event.stage
        _save(directory, row, started)

    try:
        budget.check()
        row.update(status="failed", stage="provider")
        config = _config_for(config, prompt)
        request = BuildRequest(prompt.text, prompt.size, prompt.ground, prompt.mode)
        ctx = JobContext(directory, config, make_provider(config.llm), emit, request=request)
        for stage, operation in (
            ("plan", plan.run),
            ("design", design.run),
            ("run", repair.build_with_repair),
        ):
            row["stage"] = stage
            _save(directory, row, started)
            operation(ctx)
        row.update(status="ok", stage="done")
    except Exception as error:
        row["error"] = f"{type(error).__name__}: {error}"
        if budget.stop_on_provider_error(error) and row["status"] != "not-run":
            row["status"] = "aborted"
    finally:
        (directory / "log.jsonl").write_text(
            "".join(json.dumps(e.to_dict()) + "\n" for e in events), encoding="utf-8"
        )
        _save(directory, row, started)
    return row


def run_evals(
    prompts, out_root: Path, config: Config, *, jobs: int = 1, max_seconds: int = 7200
) -> Path:
    """Run through preview; stop starting prompts after a provider error or time limit."""
    if type(jobs) is not int or not 1 <= jobs <= 4:
        raise ValueError("jobs must be 1..4")
    if type(max_seconds) is not int or not 60 <= max_seconds <= 7200:
        raise ValueError("max-seconds must be 60..7200")
    for prompt in prompts:
        _validate(asdict(prompt))
    if not prompts or len({p.id for p in prompts}) != len(prompts):
        raise ValueError("need non-empty unique prompts")
    started, budget = datetime.now(UTC), Budget(max_seconds)
    output = out_root / f"{started:%Y%m%dT%H%M%SZ}-{uuid4().hex[:8]}"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.mkdir(exist_ok=False)
    print(f"run dir: {output}", flush=True)
    manifest = dict(
        status="running",
        started_at=started.isoformat(),
        ended_at=None,
        provider=config.llm.provider,
        prompts=[p.id for p in prompts],
        jobs=jobs,
        max_seconds=max_seconds,
        abort=None,
    )
    _write(output / "run.json", manifest)
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        list(pool.map(lambda p: _run_one(p, output, config, budget), prompts))
    abort = abort_summary(budget.failure)
    status = "complete" if abort is None else "budget" if abort["class"] == "budget" else "aborted"
    manifest.update(ended_at=datetime.now(UTC).isoformat(), abort=abort, status=status)
    _write(output / "run.json", manifest)
    return output


def run_cli(
    config_path: Path | None,
    prompts: Path,
    out: Path,
    subset: list[str],
    jobs: int,
    max_seconds: int,
) -> int:
    """Run offline unless configured; exit 0 ok, 1 job failure, 2 bad input, 3 aborted."""
    try:
        if config_path is not None and not config_path.is_file():
            raise ValueError(f"config file does not exist: {config_path}")
        config = (
            load_config(config_path, env={})
            if config_path
            else Config(llm=LlmConfig(provider="fake"))
        )
        output = run_evals(
            select(load_eval_prompts(prompts), subset),
            out,
            config,
            jobs=jobs,
            max_seconds=max_seconds,
        )
        if json.loads((output / "run.json").read_text())["status"] != "complete":
            return 3
        return int(
            any(json.loads(p.read_text())["status"] != "ok" for p in output.glob("*/result.json"))
        )
    except (ValueError, OSError, yaml.YAMLError) as error:
        print(f"Eval input error: {error}", file=sys.stderr)
        return 2
