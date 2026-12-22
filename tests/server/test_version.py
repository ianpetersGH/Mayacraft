"""Server version: the Bedrock version in BDS's startup log."""

from mayacraft.server.version import bedrock_version


def test_startup_line_gives_the_version():
    lines = ["[2026-10-14 19:00:00:001 INFO] Starting Server",
             "[2026-10-14 19:00:00:002 INFO] Version: 1.26.52.3",
             "[2026-10-14 19:00:00:003 INFO] Session ID 1234"]  # fmt: skip
    assert bedrock_version(lines) == "1.26.52.3"
    assert bedrock_version(["[INFO] Version 1.21.2"]) == "1.21.2"


def test_no_version_line_is_none():
    assert bedrock_version([]) is None
    assert bedrock_version(["Server started.", "Version: unknown"]) is None
