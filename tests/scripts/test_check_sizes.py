"""Tests for scripts/check_sizes.py: the 400-line source cap, 500-line test cap and default scan."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_sizes.py"
_spec = importlib.util.spec_from_file_location("check_sizes", SCRIPT)
check_sizes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_sizes)


def write(root: Path, rel: str, lines: int) -> Path:
    """Write a file of `lines` lines at root/rel and return its path."""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"x_{i} = {i}\n" for i in range(lines)), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("rel", "lines", "code"),
    [
        ("mayacraft/big.py", 401, 1),
        ("mayacraft/ok.py", 400, 0),
        ("scripts/big.py", 401, 1),
        ("tests/test_ok.py", 450, 0),
        ("tests/test_ok.py", 500, 0),
        ("tests/test_big.py", 501, 1),
    ],
)
def test_caps_for_explicit_paths(tmp_path: Path, rel: str, lines: int, code: int) -> None:
    path = write(tmp_path, rel, lines)
    assert check_sizes.main([str(path)], root=tmp_path) == code


def test_offenders_are_printed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(tmp_path, "mayacraft/big.py", 401)
    write(tmp_path, "mayacraft/mid.py", 300)
    assert check_sizes.main([], root=tmp_path) == 1
    out, err = capsys.readouterr()
    assert "mayacraft/big.py: 401 lines (cap 400)" in err
    assert "mayacraft/mid.py: 300 lines" in out


def test_default_scan_skips_fixtures(tmp_path: Path) -> None:
    write(tmp_path, "tests/fixtures/sizes/huge.py", 900)
    write(tmp_path, "mayacraft/ok.py", 10)
    assert check_sizes.main([], root=tmp_path) == 0


def test_directory_argument_skips_fixtures(tmp_path: Path) -> None:
    write(tmp_path, "tests/fixtures/sizes/huge.py", 900)
    assert check_sizes.main([str(tmp_path / "tests")], root=tmp_path) == 0


def test_default_scan_includes_exporter_go(tmp_path: Path) -> None:
    write(tmp_path, "exporter/level.go", 401)
    assert check_sizes.main([], root=tmp_path) == 1


def test_default_scan_ignores_non_python(tmp_path: Path) -> None:
    write(tmp_path, "mayacraft/palette/blocks.json", 900)
    assert check_sizes.main([], root=tmp_path) == 0


def test_cli_exit_code(tmp_path: Path) -> None:
    big = write(tmp_path, "big.py", 401)
    run = subprocess.run([sys.executable, str(SCRIPT), str(big)], capture_output=True, text=True)
    assert run.returncode == 1
    assert "401 lines (cap 400)" in run.stderr


def test_repo_is_within_caps() -> None:
    assert check_sizes.main([]) == 0
