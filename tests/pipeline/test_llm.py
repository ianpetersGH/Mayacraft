"""LLM helper tests: offline prompting, exchange logs, JSON retries and Python extraction."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from mayacraft.config import CodexCliConfig, Config, LimitsConfig, LlmConfig
from mayacraft.models import BuildRequest
from mayacraft.pipeline import llm
from mayacraft.pipeline.context import JobContext
from mayacraft.pipeline.llm import recorded_responses
from mayacraft.providers.base import Message, ProviderError
from mayacraft.providers.fake import FakeProvider


@pytest.fixture(autouse=True)
def llm_inputs(ctx):
    ctx.job_dir /= "job"
    ctx.config = Config(limits=LimitsConfig(llm_timeout_s=42))
    ctx.provider = FakeProvider(["reply", "next"])


@pytest.fixture
def messages() -> list[Message]:
    return [{"role": "system", "content": "Be helpful"}, {"role": "user", "content": "Build it"}]


@pytest.fixture
def schema() -> dict[str, Any]:
    return {"type": "object", "properties": {"size": {"type": "integer"}}}


def test_render_prompt_formats_values_and_escaped_braces(tmp_path: Path) -> None:
    (tmp_path / "plan.md").write_text("Build {thing}: {{block}}", encoding="utf-8")
    assert llm.render_prompt("plan", {"thing": "a château"}, prompts_dir=tmp_path) == (
        "Build a château: {block}"
    )


def test_render_prompt_uses_repository_default(monkeypatch: pytest.MonkeyPatch) -> None:
    paths = []

    def read_text(path: Path, *, encoding: str) -> str:
        assert encoding == "utf-8"
        paths.append(path)
        return "Build {thing}"

    monkeypatch.setattr(Path, "read_text", read_text)
    assert llm.render_prompt("design", {"thing": "a castle"}) == "Build a castle"
    assert paths == [Path(llm.__file__).resolve().parents[2] / "prompts" / "design.md"]


def test_render_prompt_reports_missing_keys_and_files(tmp_path: Path) -> None:
    (tmp_path / "plan.md").write_text("Build {thing}", encoding="utf-8")
    with pytest.raises(KeyError, match="thing"):
        llm.render_prompt("plan", {}, prompts_dir=tmp_path)
    with pytest.raises(FileNotFoundError):
        llm.render_prompt("missing", {}, prompts_dir=tmp_path)


def test_complete_forwards_options_and_records_exchange(
    ctx: JobContext,
    messages: list[Message],
    schema: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider_call = Mock(wraps=ctx.provider.complete)
    monkeypatch.setattr(ctx.provider, "complete", provider_call)
    times = iter((10.0, 10.25))
    monkeypatch.setattr(llm, "monotonic", lambda: next(times))

    assert llm.complete(ctx, "plan", messages, json_schema=schema) == "reply"

    provider_call.assert_called_once_with(
        messages, json_schema=schema, timeout_s=42, reasoning_effort=None
    )
    assert json.loads((ctx.job_dir / "llm/1-plan.json").read_text()) == {
        "messages": messages,
        "json_schema": schema,
        "reasoning_effort": None,
        "response": "reply",
        "error": None,
        "elapsed_seconds": 0.25,
    }
    assert provider_call.call_args.args[0] is not messages
    assert provider_call.call_args.kwargs["json_schema"] is not schema


@pytest.mark.parametrize("stage", ["plan", "design", "repair", "other", "model"])
@pytest.mark.parametrize("provider_name", ["fake", "codex_cli", "other"])
def test_complete_selects_effort_by_stage_and_actual_provider_name(
    ctx: JobContext, messages: list[Message], stage: str, provider_name: str
) -> None:
    efforts = {"plan": "low", "design": "high", "repair": "xhigh"}
    ctx.config = Config(
        llm=LlmConfig(
            provider="fake",
            codex_cli=CodexCliConfig(
                reasoning_effort="medium",
                plan_effort="low",
                design_effort="high",
                repair_effort="xhigh",
            ),
        )
    )
    provider = FakeProvider(["reply"])
    provider.name = provider_name
    ctx.provider = provider
    assert llm.complete(ctx, stage, messages) == "reply"
    expected = efforts.get(stage) if provider_name == "codex_cli" else None
    assert provider.reasoning_efforts == [expected]
    record = json.loads((ctx.job_dir / "llm" / f"1-{stage}.json").read_text())
    assert record["reasoning_effort"] == expected


def test_complete_preserves_inputs_and_log_when_provider_mutates(
    ctx: JobContext,
    messages: list[Message],
    schema: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_messages, original_schema = deepcopy(messages), deepcopy(schema)

    def mutate(request_messages: list[Message], *, json_schema: dict[str, Any], **_: Any) -> str:
        request_messages[0]["content"] = "changed"
        request_messages.append({"role": "assistant", "content": "extra"})
        json_schema["properties"]["size"]["type"] = "number"
        return "reply"

    monkeypatch.setattr(ctx.provider, "complete", mutate)
    llm.complete(ctx, "design", messages, json_schema=schema)
    record = json.loads((ctx.job_dir / "llm/1-design.json").read_text())
    assert messages == original_messages
    assert schema == original_schema
    assert record["messages"] == original_messages
    assert record["json_schema"] == original_schema


def test_complete_numbers_calls_across_stages_and_restarts(
    ctx: JobContext, messages: list[Message]
) -> None:
    llm.complete(ctx, "plan", messages)
    llm.complete(ctx, "design", messages)
    restarted = JobContext(
        ctx.job_dir, ctx.config, FakeProvider(["repaired"]), request=BuildRequest("test")
    )
    llm.complete(restarted, "repair", messages)

    assert sorted(path.name for path in (ctx.job_dir / "llm").iterdir()) == [
        "1-plan.json",
        "2-design.json",
        "3-repair.json",
    ]
    for number, (stage, response) in enumerate(
        [("plan", "reply"), ("design", "next"), ("repair", "repaired")], start=1
    ):
        record = json.loads((ctx.job_dir / "llm" / f"{number}-{stage}.json").read_text())
        assert record["messages"] == messages
        assert record["json_schema"] is None
        assert record["reasoning_effort"] is None
        assert record["response"] == response
        assert record["error"] is None
        assert record["elapsed_seconds"] >= 0


def test_complete_continues_largest_existing_exchange_number(
    ctx: JobContext, messages: list[Message]
) -> None:
    directory = ctx.job_dir / "llm"
    directory.mkdir(parents=True)
    for name in ("1-plan.json", "12-design.json", "9-repair.json", "README", "50-plan.json.bak"):
        (directory / name).write_text("existing", encoding="utf-8")
    (directory / "90-design.json").mkdir()

    llm.complete(ctx, "repair", messages)
    assert (directory / "13-repair.json").is_file()
    assert (directory / "12-design.json").read_text() == "existing"


@pytest.mark.parametrize("json_mode", [False, True])
def test_provider_error_is_logged_and_not_retried(
    ctx: JobContext, messages: list[Message], schema: dict[str, Any], json_mode: bool
) -> None:
    provider = FakeProvider([])
    provider.name = "codex_cli"
    ctx.provider = provider
    ctx.config = Config(llm=LlmConfig(codex_cli=CodexCliConfig(plan_effort="low")))
    helper = llm.complete_json if json_mode else llm.complete
    with pytest.raises(ProviderError) as raised:
        helper(ctx, "plan", messages, json_schema=schema)

    assert len(provider.calls) == 1
    files = list((ctx.job_dir / "llm").iterdir())
    assert len(files) == 1
    record = json.loads(files[0].read_text())
    assert record["response"] is None
    assert record["error"] == str(raised.value)
    assert record["messages"] == messages
    assert record["json_schema"] == schema
    assert record["reasoning_effort"] == "low"
    assert provider.reasoning_efforts == ["low"]
    assert record["elapsed_seconds"] >= 0


def test_complete_json_parses_object_without_validating_schema(
    ctx: JobContext, messages: list[Message]
) -> None:
    provider = FakeProvider(['{"size": 4}'])
    ctx.provider = provider
    assert llm.complete_json(
        ctx, "plan", messages, json_schema={"type": "object", "required": ["missing"]}
    ) == {"size": 4}
    assert len(provider.calls) == 1


@pytest.mark.parametrize("invalid", ["not JSON", "[]", "null", '"text"', "42", "true"])
def test_complete_json_retries_parse_failure_with_context_without_mutating_first_call(
    ctx: JobContext, messages: list[Message], schema: dict[str, Any], invalid: str
) -> None:
    original = deepcopy(messages)
    provider = FakeProvider([invalid, '{"size": 4}', "unused"])
    provider.name = "codex_cli"
    ctx.provider = provider
    ctx.config = Config(llm=LlmConfig(codex_cli=CodexCliConfig(plan_effort="low")))

    assert llm.complete_json(ctx, "plan", messages, json_schema=schema) == {"size": 4}
    assert len(provider.calls) == 2
    assert messages == original
    assert provider.calls[0] == (original, schema)
    retry_messages = provider.calls[1][0]
    assert retry_messages[:-2] == original
    assert retry_messages[-2] == {"role": "assistant", "content": invalid}
    assert retry_messages[-1]["role"] == "user"
    assert "JSON parse error:" in retry_messages[-1]["content"]
    first = json.loads((ctx.job_dir / "llm/1-plan.json").read_text())
    second = json.loads((ctx.job_dir / "llm/2-plan.json").read_text())
    assert first["messages"] == original
    assert first["response"] == invalid
    assert second["messages"] == retry_messages
    assert second["response"] == '{"size": 4}'
    assert first["reasoning_effort"] == second["reasoning_effort"] == "low"
    assert provider.reasoning_efforts == ["low", "low"]


@pytest.mark.parametrize("second", ["still invalid", "[]"])
def test_complete_json_second_parse_failure_raises_without_third_call(
    ctx: JobContext, messages: list[Message], schema: dict[str, Any], second: str
) -> None:
    provider = FakeProvider(["invalid", second, '{"size": 4}'])
    provider.name = "codex_cli"
    ctx.provider = provider
    ctx.config = Config(llm=LlmConfig(codex_cli=CodexCliConfig(plan_effort="low")))
    with pytest.raises(ValueError):
        llm.complete_json(ctx, "plan", messages, json_schema=schema)
    assert len(provider.calls) == 2
    assert len(list((ctx.job_dir / "llm").iterdir())) == 2
    assert provider.reasoning_efforts == ["low", "low"]
    for path in (ctx.job_dir / "llm").iterdir():
        assert json.loads(path.read_text())["reasoning_effort"] == "low"


def test_complete_json_provider_error_on_retry_propagates(
    ctx: JobContext, messages: list[Message], schema: dict[str, Any]
) -> None:
    provider = FakeProvider(["invalid"])
    provider.name = "codex_cli"
    ctx.provider = provider
    ctx.config = Config(llm=LlmConfig(codex_cli=CodexCliConfig(plan_effort="low")))
    with pytest.raises(ProviderError):
        llm.complete_json(ctx, "plan", messages, json_schema=schema)
    assert len(provider.calls) == 2
    record = json.loads((ctx.job_dir / "llm/2-plan.json").read_text())
    assert record["error"] is not None
    assert record["response"] is None
    assert record["reasoning_effort"] == "low"
    assert provider.reasoning_efforts == ["low", "low"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Before\n```python\nif True:\n    pass\n```\nAfter", "if True:\n    pass\n"),
        ("```Py\r\n\tpass\r\n```\r\n", "\tpass\r\n"),
        ("```js\nwrong\n```\n```PYTHON\nfirst\n```\n```py\nsecond\n```", "first\n"),
        ("   ```py \n    pass\n   ```", "    pass\n"),
        ("````python\npass\n````", "pass\n"),
        ("~~~python\npass\n~~~", "pass\n"),
        ("```python\n```", ""),
    ],
)
def test_extract_python_returns_first_matching_block(text: str, expected: str) -> None:
    assert llm.extract_python(text) == expected


@pytest.mark.parametrize(
    "text", ["pass", "```\npass\n```", "```js\npass\n```", "```pythonic\npass\n```", "```py\npass"]
)
def test_extract_python_rejects_absent_or_unclosed_python_fence(text: str) -> None:
    with pytest.raises(ValueError, match="fenced Python block"):
        llm.extract_python(text)


def test_order_filter_null_and_ignored_names(tmp_path):
    for name, response in {
        "10-repair.json": "last",
        "02-design.json": "second",
        "2-design.json": "third",
        "1-plan.json": "plan",
        "3-design.json": None,
        "4-other-stage.json": "other",
    }.items():
        (tmp_path / name).write_text(json.dumps({"response": response}), encoding="utf-8")
    (tmp_path / "README").write_bytes(b"invalid JSON")
    (tmp_path / "design.json").symlink_to(tmp_path / "absent")
    (tmp_path / "0-plan.txt").mkdir()
    assert recorded_responses(tmp_path, {"design", "repair"}) == [
        ("design", "second"),
        ("design", "third"),
        ("repair", "last"),
    ]
    assert recorded_responses(tmp_path, {"other-stage"}) == [("other-stage", "other")]
    assert recorded_responses(tmp_path, set()) == []


def test_missing_directory(tmp_path):
    assert recorded_responses(tmp_path / "missing", {"design"}) == []


def test_invalid_json_raises(tmp_path):
    (tmp_path / "1-design.json").write_text("{")
    with pytest.raises(ValueError):
        recorded_responses(tmp_path, {"design"})
