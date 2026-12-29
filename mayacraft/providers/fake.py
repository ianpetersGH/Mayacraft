"""Fake provider: replays recorded responses for offline tests and reruns."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from mayacraft.providers.base import Message, ProviderError

_NUMBERED = re.compile(r"^(\d+)")


def load_responses(directory: Path) -> list[str]:
    """Read numbered fixture files in numeric order, skipping files without a leading number."""
    numbered = []
    for path in directory.iterdir():
        match = _NUMBERED.match(path.name)
        if match and path.is_file():
            numbered.append((int(match.group(1)), path.name, path))
    return [path.read_text(encoding="utf-8") for _, _, path in sorted(numbered)]


class FakeProvider:
    """Replay responses or a fixture directory; record calls/efforts and raise when exhausted.

    `delay_s` pauses before each reply, as a live model would.
    """

    name = "fake"

    def __init__(self, responses: list[str] | Path, delay_s: int = 0) -> None:
        self._responses = (
            load_responses(responses) if isinstance(responses, Path) else list(responses)
        )
        self._delay_s = delay_s
        self.calls: list[tuple[list[Message], dict[str, Any] | None]] = []
        self.reasoning_efforts: list[str | None] = []

    def complete(
        self,
        messages: list[Message],
        *,
        json_schema: dict[str, Any] | None = None,
        timeout_s: float = 900,
        reasoning_effort: str | None = None,
    ) -> str:
        """Return the next recorded response, e.g. `fake.complete(msgs)` -> `"{...}"`."""
        index = len(self.calls)
        self.calls.append((messages, json_schema))
        self.reasoning_efforts.append(reasoning_effort)
        if index >= len(self._responses):
            raise ProviderError(f"fake provider exhausted after {len(self._responses)} responses")
        if self._delay_s > 0:
            time.sleep(self._delay_s)
        return self._responses[index]
