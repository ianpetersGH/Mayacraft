"""Server version: the Bedrock version BDS prints when it starts."""

from __future__ import annotations

import re

_VERSION = re.compile(r"\bVersion:?\s+(\d+(?:\.\d+){2,3})\b")


def bedrock_version(lines: list[str]) -> str | None:
    """Return the version from a BDS startup log line, or None if absent."""
    for line in lines:
        found = _VERSION.search(line)
        if found:
            return found.group(1)
    return None
