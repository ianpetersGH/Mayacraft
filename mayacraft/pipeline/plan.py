"""Stage plan: request -> brief.json via one schema-constrained LLM call."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import get_args

from mayacraft.models import Brief, Facing, SizeClass
from mayacraft.palette import Palette, load_palette
from mayacraft.palette.summary import palette_summary
from mayacraft.paths import BRIEF
from mayacraft.pipeline import llm
from mayacraft.pipeline.context import JobContext
from mayacraft.sdk.animals import KINDS
from mayacraft.sdk.parts import catalogue
from mayacraft.world.basemaps import BASEMAPS

_PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
_SIZES = get_args(SizeClass)


def run(ctx: JobContext) -> None:
    """Plan the context's request and save its brief; e.g. ``run(ctx)``."""
    schema = json.loads((_PROMPTS_DIR / "brief.schema.json").read_text(encoding="utf-8"))
    schema["properties"]["size_class"]["enum"] = list(_SIZES)
    schema["properties"]["basemap"]["enum"] = list(BASEMAPS)
    schema["properties"]["spawn"]["properties"]["facing"]["enum"] = list(get_args(Facing))
    request = ctx.request.to_dict()
    ceiling = _SIZES.index(ctx.request.size_class)
    if ctx.request.mode == "change":
        old = ctx.source.brief
        request = {
            "text": ctx.request.text,
            "size_class": old["size_class"],
            "basemap": old["basemap"],
            "mode": "change",
            "changing": old,
        }
        ceiling = len(_SIZES) - 1  # "make it bigger" may grow it
    if (
        ctx.request.mode == "new"
        and request["basemap"] not in schema["properties"]["basemap"]["enum"]
    ):
        raise ValueError("unknown request basemap")
    palette = load_palette()
    prompt = llm.render_prompt(
        "plan",
        {
            "request": json.dumps(request),
            "sizes": ", ".join(_SIZES),
            "basemaps": ", ".join(BASEMAPS),
            "grounds": "; ".join(
                f"{name} = "
                + ", ".join(f"{count} {block} blocks" for block, count in ground.layers)
                for name, ground in BASEMAPS.items()
            ),
            "facings": ", ".join(get_args(Facing)),
            "budgets": json.dumps({size: _budget(ctx, size) for size in _SIZES}),
            "palette": palette_summary(),
            "animal_kinds": ", ".join(KINDS),
            "parts": "\n".join(
                f"- parts.{part.name}{part.signature}: {part.summary}" for part in catalogue()
            ),
        },
        prompts_dir=_PROMPTS_DIR,
    )
    ctx.emit("plan", "started", "Planning your build")
    raw = llm.complete_json(ctx, "plan", [{"role": "user", "content": prompt}], json_schema=schema)
    raw["size_class"] = _SIZES[min(ceiling, _SIZES.index(raw["size_class"]))]
    raw["budget"] = _budget(ctx, raw["size_class"])
    raw["footprint"] = {
        axis: max(1, min(value, raw["budget"][axis])) for axis, value in raw["footprint"].items()
    }
    if ctx.request.mode in ("new", "change"):
        raw["basemap"] = request["basemap"]
    raw["title"] = _safe_title(raw["title"])
    dropped: set[str] = set()
    raw["palette"] = _filter_ids(raw["palette"], palette, dropped)
    for component in raw["components"]:
        component["materials"] = _filter_ids(component["materials"], palette, dropped)
    if dropped:
        ctx.emit(
            "plan",
            "progress",
            "Warning: dropped unknown or invalid palette ids",
            {"palette_ids": sorted(dropped)},
        )
    raw["seed"] = int.from_bytes(
        hashlib.sha256(json.dumps(request, sort_keys=True).encode()).digest()[:8], "big"
    )
    brief = Brief.from_dict(raw)
    ctx.job_dir.mkdir(parents=True, exist_ok=True)
    (ctx.job_dir / BRIEF).write_text(json.dumps(brief.to_dict(), indent=2) + "\n", encoding="utf-8")
    ctx.emit("plan", "done", "Plan ready", {"title": brief.title})


def _budget(ctx: JobContext, size: str) -> dict[str, int]:
    side = getattr(ctx.config.limits.max_side, size)
    return {"w": side, "d": side, "h": getattr(ctx.config.limits.max_height, size)}


def _filter_ids(ids: list[str], palette: Palette, dropped: set[str]) -> list[str]:
    valid = []
    for block in ids:
        try:
            palette.resolve(block)
        except ValueError:
            dropped.add(block)
        else:
            valid.append(block)
    return valid


def _safe_title(title: str) -> str:
    title = re.sub(r"[^A-Za-z0-9 _-]", " ", title)
    return " ".join(title.split())[:40].strip(" _-") or "Untitled Build"
