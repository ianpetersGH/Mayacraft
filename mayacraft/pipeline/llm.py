"""LLM call helpers: prompt loading, completion with retry, and response extraction."""

from __future__ import annotations

import json
import re
from collections.abc import Collection
from copy import deepcopy
from pathlib import Path
from time import monotonic
from typing import Any

from mayacraft import paths
from mayacraft.pipeline.context import JobContext
from mayacraft.pipeline.script_check import ALLOWED_IMPORTS
from mayacraft.providers.base import Message

_EXCHANGE_NAME = re.compile(r"^(\d+)-.+\.json$")
_PYTHON_BLOCK = re.compile(
    r"^[ \t]*(?P<fence>`{3,}|~{3,})(?:python|py)[ \t]*\r?\n"
    r"(?P<code>.*?)^[ \t]*(?P=fence)[ \t]*(?:\r?\n|$)",
    re.IGNORECASE | re.MULTILINE | re.DOTALL,
)


def _exchange_path(job_dir: Path, stage: str) -> Path:
    directory = job_dir / paths.LLM_DIR
    directory.mkdir(parents=True, exist_ok=True)
    numbers = [
        int(match.group(1))
        for path in directory.iterdir()
        if path.is_file() and (match := _EXCHANGE_NAME.match(path.name))
    ]
    return paths.llm_exchange(job_dir, max(numbers, default=0) + 1, stage)


def _json_object(text: str) -> dict[str, Any]:
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def render_prompt(name: str, values: dict[str, Any], *, prompts_dir: Path | None = None) -> str:
    """Format prompts/<name>.md with values; escape literal braces and supply every placeholder."""
    directory = prompts_dir if prompts_dir is not None else Path(__file__).resolve().parents[2]
    if prompts_dir is None:
        directory /= "prompts"
    return (directory / f"{name}.md").read_text(encoding="utf-8").format(**values)


def build_rules() -> str:
    """Render the shared design/repair rules with the script checker's import list."""
    return render_prompt(
        "rules", {"allowed_imports": ", ".join(f"`{name}`" for name in sorted(ALLOWED_IMPORTS))}
    )


def complete(
    ctx: JobContext,
    stage: str,
    messages: list[Message],
    *,
    json_schema: dict[str, Any] | None = None,
) -> str:
    """Call the provider with stage effort/timeout and save the exchange to llm/<n>-<stage>.json."""
    path = _exchange_path(ctx.job_dir, stage)
    request_messages = deepcopy(messages)
    request_schema = deepcopy(json_schema)
    reasoning_effort = None
    if ctx.provider.name == "codex_cli" and stage in {"plan", "design", "repair"}:
        reasoning_effort = getattr(ctx.config.llm.codex_cli, f"{stage}_effort") or None
    record: dict[str, Any] = {
        "messages": deepcopy(request_messages),
        "json_schema": deepcopy(request_schema),
        "reasoning_effort": reasoning_effort,
        "response": None,
        "error": None,
    }
    started = monotonic()
    try:
        response = ctx.provider.complete(
            request_messages,
            json_schema=request_schema,
            timeout_s=ctx.config.limits.llm_timeout_s,
            reasoning_effort=reasoning_effort,
        )
        record["response"] = response
        return response
    except Exception as error:
        record["error"] = str(error)
        raise
    finally:
        record["elapsed_seconds"] = monotonic() - started
        path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def complete_json(
    ctx: JobContext,
    stage: str,
    messages: list[Message],
    *,
    json_schema: dict[str, Any],
) -> dict[str, Any]:
    """Return a JSON object, retrying one parse failure; schema validation belongs to the caller."""
    request_messages = deepcopy(messages)
    for attempt in range(2):
        response = complete(ctx, stage, request_messages, json_schema=json_schema)
        try:
            return _json_object(response)
        except ValueError as error:
            if attempt == 1:
                raise ValueError(
                    f"Could not parse a JSON object after two attempts: {error}"
                ) from error
            request_messages.extend(
                [
                    {"role": "assistant", "content": response},
                    {
                        "role": "user",
                        "content": f"JSON parse error: {error}. Return a valid JSON object.",
                    },
                ]
            )
    raise AssertionError("JSON parsing attempts exhausted")


def extract_python(text: str) -> str:
    """Return the first fenced python/py block, preserving indentation; ValueError if absent."""
    match = _PYTHON_BLOCK.search(text)
    if match is None:
        raise ValueError("Response has no fenced Python block")
    return match.group("code")


def recorded_responses(llm_dir: Path, stages: Collection[str]) -> list[tuple[str, str]]:
    """Return responses for selected stages in call order, or [] when no exchanges exist."""
    names = sorted(
        (int(match.group(1)), path)
        for path in llm_dir.glob("*.json")
        if (match := _EXCHANGE_NAME.match(path.name))
    )
    responses = []
    for _, path in names:
        stage = path.name.split("-", 1)[1].removesuffix(".json")
        response = json.loads(path.read_text(encoding="utf-8"))["response"]
        if response is not None and stage in stages:
            responses.append((stage, response))
    return responses
