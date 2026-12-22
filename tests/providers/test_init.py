"""Tests for `make_provider`: picks the provider class by `[llm] provider` name."""

from pathlib import Path

import pytest

from mayacraft.config import CodexCliConfig, FakeConfig, LlmConfig
from mayacraft.providers import CodexCliProvider, FakeProvider, ProviderError, make_provider
from mayacraft.providers.fake import load_responses


def test_codex_cli_by_default_with_its_config() -> None:
    config = CodexCliConfig(model="gpt-5-codex")
    provider = make_provider(LlmConfig(codex_cli=config))
    assert isinstance(provider, CodexCliProvider) and provider.config == config


def test_fake_by_name_starts_empty() -> None:
    provider = make_provider(LlmConfig(provider="fake"))
    assert isinstance(provider, FakeProvider)
    with pytest.raises(ProviderError):
        provider.complete([{"role": "user", "content": "hi"}])


def test_unknown_name_raises() -> None:
    with pytest.raises(ValueError, match="openai_compat"):
        make_provider(LlmConfig(provider="openai_compat"))


def test_fake_reads_responses_dir_from_config() -> None:
    fixtures = Path(__file__).resolve().parents[1] / "fixtures" / "llm" / "tiny"
    llm = LlmConfig(provider="fake", fake=FakeConfig(responses_dir=str(fixtures)))
    provider = make_provider(llm)
    assert provider.complete([{"role": "user", "content": "hi"}]) == load_responses(fixtures)[0]
