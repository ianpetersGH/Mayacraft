"""Tests for the fake provider: in-order replay from a list or a numbered fixture dir."""

from pathlib import Path

import pytest

from mayacraft.providers.base import Message, ProviderError
from mayacraft.providers.fake import FakeProvider, load_responses

FIXTURES = Path(__file__).parent.parent / "fixtures" / "llm" / "tiny"
MSG: list[Message] = [{"role": "user", "content": "a tower"}]


def test_replays_list_in_order_then_raises() -> None:
    fake = FakeProvider(["one", "two"])
    assert fake.complete(MSG) == "one"
    assert fake.complete(MSG, json_schema={"type": "object"}) == "two"
    with pytest.raises(ProviderError, match="exhausted"):
        fake.complete(MSG)
    assert fake.calls[1] == (MSG, {"type": "object"})


def test_replays_fixture_dir_in_order() -> None:
    fake = FakeProvider(FIXTURES)
    assert fake.complete(MSG).startswith('{"title": "Tiny Tower"')
    assert fake.complete(MSG).startswith("```python")
    with pytest.raises(ProviderError):
        fake.complete(MSG)


def test_numeric_order_and_unnumbered_files_skipped(tmp_path: Path) -> None:
    for name, text in [("10-c.txt", "c"), ("2-b.txt", "b"), ("1-a.txt", "a"), ("notes.md", "x")]:
        (tmp_path / name).write_text(text)
    assert load_responses(tmp_path) == ["a", "b", "c"]


def test_delay_pauses_before_each_reply(monkeypatch) -> None:
    naps = []
    monkeypatch.setattr("mayacraft.providers.fake.time.sleep", naps.append)
    fake = FakeProvider(["one", "two"], delay_s=2)
    assert [fake.complete(MSG), fake.complete(MSG)] == ["one", "two"]
    assert naps == [2, 2]
    FakeProvider(["one"]).complete(MSG)
    assert naps == [2, 2]


def test_metadata() -> None:
    fake = FakeProvider([])
    assert fake.name == "fake"


@pytest.mark.parametrize("effort", [None, "", "minimal", "low", "medium", "high", "xhigh"])
def test_records_effort_for_success_and_exhaustion(effort: str | None) -> None:
    fake = FakeProvider(["reply"])
    assert fake.complete(MSG, reasoning_effort=effort) == "reply"
    with pytest.raises(ProviderError, match="exhausted"):
        fake.complete(MSG, reasoning_effort=effort)
    assert fake.calls == [(MSG, None), (MSG, None)]
    assert fake.reasoning_efforts == [effort, effort]
