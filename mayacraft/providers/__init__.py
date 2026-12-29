"""LLM providers: text/JSON completion backends."""

from __future__ import annotations

from pathlib import Path

from mayacraft.config import LlmConfig
from mayacraft.providers.base import Message, Provider, ProviderError
from mayacraft.providers.codex_cli import CodexCliProvider
from mayacraft.providers.fake import FakeProvider

__all__ = ["CodexCliProvider", "FakeProvider", "Message", "Provider", "ProviderError"]


def make_provider(llm: LlmConfig) -> Provider:
    """Create the provider; fake uses responses_dir, and unknown names raise ValueError."""
    if llm.provider == "codex_cli":
        return CodexCliProvider(llm.codex_cli)
    elif llm.provider == "fake":
        responses_dir = llm.fake.responses_dir
        return FakeProvider(Path(responses_dir) if responses_dir else [], llm.fake.delay_s)
    raise ValueError(f"unknown LLM provider {llm.provider!r} (expected codex_cli or fake)")
