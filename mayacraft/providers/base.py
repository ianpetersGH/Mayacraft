"""Provider protocol: `complete(messages, json_schema=None) -> str` and its errors."""

from __future__ import annotations

from typing import Any, Literal, Protocol, TypedDict


class Message(TypedDict):
    """One chat message, e.g. `{"role": "user", "content": "a pink castle"}`."""

    role: Literal["system", "user", "assistant"]
    content: str


class ProviderError(RuntimeError):
    """A completion failed: timeout, bad exit, missing output or non-JSON schema output."""


class Provider(Protocol):
    """LLM completion backend; the pipeline owns prompts and retries."""

    name: str

    def complete(
        self,
        messages: list[Message],
        *,
        json_schema: dict[str, Any] | None = None,
        timeout_s: float = 900,
        reasoning_effort: str | None = None,
    ) -> str:
        """Return text/JSON per json_schema; reasoning_effort=None keeps provider defaults."""
        ...
