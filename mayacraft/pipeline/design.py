"""Stage design: brief.json -> build.py via one LLM call."""

from __future__ import annotations

import json
from pathlib import Path
from typing import get_args

from mayacraft.models import Brief, SizeClass
from mayacraft.palette.summary import palette_summary
from mayacraft.paths import BRIEF, BUILD_SCRIPT
from mayacraft.pipeline import llm
from mayacraft.pipeline.context import JobContext
from mayacraft.sdk.animals import KINDS
from mayacraft.sdk.reference import render_reference

_EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "prompts" / "examples"
_SIZE_CLASSES = get_args(SizeClass)


def _example_sizes(size_class: str, available: set[str]) -> set[str]:
    wanted = ("small", "medium") if size_class in {"small", "medium"} else ("medium", "big")
    selected = set()
    for size in wanted:
        smaller = reversed(_SIZE_CLASSES[: _SIZE_CLASSES.index(size) + 1])
        chosen = next((candidate for candidate in smaller if candidate in available), None)
        if chosen is not None:
            selected.add(chosen)
    return selected


def _format_example(path: Path, brief: dict) -> str:
    compact = json.dumps(brief, separators=(",", ":"), ensure_ascii=False)
    script = (path / BUILD_SCRIPT).read_text(encoding="utf-8")
    return (
        f"### {path.name} ({brief['size_class']})\n"
        f"```json\n{compact}\n```\n```python\n{script}\n```"
    )


def _examples(size_class: str) -> str:
    examples = [
        (path, json.loads((path / BRIEF).read_text(encoding="utf-8")))
        for path in _EXAMPLES_DIR.glob("*")
        if path.is_dir()
    ]
    sizes = _example_sizes(size_class, {brief["size_class"] for _, brief in examples})
    selected = [(path, brief) for path, brief in examples if brief["size_class"] in sizes]
    selected.sort(key=lambda item: (_SIZE_CLASSES.index(item[1]["size_class"]), item[0].name))
    return "\n\n".join(_format_example(path, brief) for path, brief in selected)


def run(ctx: JobContext) -> None:
    """Turn brief.json into build.py using the first Python block in the LLM response."""
    brief = Brief.from_dict(json.loads((ctx.job_dir / BRIEF).read_text(encoding="utf-8")))
    prompt = llm.render_prompt(
        "design",
        {
            "sdk_reference": render_reference(),
            "rules": llm.build_rules(),
            "animal_kinds": ", ".join(KINDS),
            "palette": palette_summary(),
            "brief": json.dumps(brief.to_dict(), indent=2, ensure_ascii=False),
            "examples": _examples(brief.size_class),
        },
    )
    if ctx.source is not None:
        prompt += "\n\n" + llm.render_prompt(
            "change", {"change": ctx.request.text, "script": ctx.source.script}
        )
    response = llm.complete(ctx, "design", [{"role": "user", "content": prompt}])
    script = llm.extract_python(response)
    (ctx.job_dir / BUILD_SCRIPT).write_text(script, encoding="utf-8")
