"""Hot-copy parser and polling tests: file lengths, pending saves and failure cleanup."""

import pytest

from mayacraft.server.hotcopy import hot_copy, parse_save_query

READY = "Data saved. Files are now ready to be copied."


def test_query_parser():
    """Pending, malformed and ordered lists. Example: `parse_save_query(lines)`."""
    assert parse_save_query(["A previous save has not been completed."]) is None
    assert parse_save_query([READY]) is None
    lines = ["[INFO] " + READY, "[INFO] active/db/CURRENT: 0, active/level.dat:4"]
    parsed = parse_save_query(lines)
    assert [(str(p), n) for p, n in parsed] == [("db/CURRENT", 0), ("level.dat", 4)]
    for entry in ["active/x:-2", "x:2, bad"]:
        with pytest.raises(ValueError):
            parse_save_query([READY, entry])


def test_polling_and_timeout_resume(tmp_path):
    """Retry pending responses and resume on timeout. Example: `hot_copy(c, src, dst, ...)`."""

    class Console:
        def __init__(self):
            self.commands = []

        def send_command(self, command):
            self.commands.append(command)

    console = Console()
    source = tmp_path / "source"
    source.mkdir()
    (source / "file").write_text("fixture")
    responses = iter([["not ready"], [READY, "file:0"]])
    hot_copy(
        console,
        source,
        tmp_path / "copy",
        read_logs=lambda s: next(responses),
        poll_interval_s=0.001,
    )
    assert console.commands == ["save hold", "save query", "save query", "save resume"]
    assert (tmp_path / "copy/file").read_bytes() == b""
    with pytest.raises(TimeoutError):
        hot_copy(
            console,
            source,
            tmp_path / "other",
            read_logs=lambda s: [],
            timeout_s=0.005,
            poll_interval_s=0.001,
        )
    assert console.commands[-1] == "save resume"


@pytest.mark.parametrize("late_operation", ["query", "logs"])
def test_late_query_response_is_rejected(tmp_path, monkeypatch, late_operation):
    """Late valid responses never authorize a copy. Example: `hot_copy(c, src, dst, ...)`."""
    clock = [0.0]
    commands = []
    monkeypatch.setattr("mayacraft.server.hotcopy.time.monotonic", lambda: clock[0])

    class Console:
        def send_command(self, command):
            commands.append(command)
            if command == "save query" and late_operation == "query":
                clock[0] += 0.03

    def read_logs(remaining):
        assert 0 < remaining <= 0.01
        clock[0] += 0.03
        return [READY, "file:7"]

    source = tmp_path / "source"
    source.mkdir()
    (source / "file").write_bytes(b"fixture")
    with pytest.raises(TimeoutError):
        hot_copy(Console(), source, tmp_path / "copy", read_logs=read_logs, timeout_s=0.01)
    assert commands == ["save hold", "save query", "save resume"]
    assert (source / "file").read_bytes() == b"fixture"
    assert not (tmp_path / "copy").exists()
