"""Prompt contracts: each str.format template exposes exactly its stage's fixed keys."""

from pathlib import Path
from string import Formatter

import pytest

_PROMPTS = Path(__file__).resolve().parents[2] / "prompts"
_CONTRACTS = {
    "plan": {
        "request",
        "budgets",
        "palette",
        "parts",
        "sizes",
        "basemaps",
        "grounds",
        "facings",
        "animal_kinds",
    },
    "design": {"sdk_reference", "palette", "brief", "examples", "rules", "animal_kinds"},
    "repair": {"brief", "script", "failure", "attempt", "total", "sdk_reference", "rules"},
    "rules": {"allowed_imports"},
    "change": {"change", "script"},
}


@pytest.mark.parametrize("name, keys", _CONTRACTS.items())
def test_template_contract(name, keys):
    template = (_PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    fields = {field for _, field, _, _ in Formatter().parse(template) if field is not None}
    assert fields == keys
    assert template.format(**dict.fromkeys(keys, "contract value"))
