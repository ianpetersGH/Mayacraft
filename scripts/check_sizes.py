"""Size gate: fails on source files over 400 lines and test files over 500.

Usage: `python scripts/check_sizes.py [paths...]`. With no paths it scans the Python files in
mayacraft/, scripts/ and tests/ (skipping tests/fixtures/) and exporter/*.go. Files over the
250-line target are reported but do not fail (AGENTS.md). Exits 1 on any file over its cap.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY_DIRS = ("mayacraft", "scripts", "tests")
EXCLUDED = ("tests/fixtures",)
TARGET = 250
CAP = 400
TEST_CAP = 500


def relative(path: Path, root: Path) -> str:
    """`path` as a POSIX string relative to `root`, or as given when outside it.

    Example: relative(ROOT / "tests" / "test_x.py", ROOT) -> "tests/test_x.py"
    """
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def excluded(path: Path, root: Path) -> bool:
    """True if `path` lies under an excluded directory such as tests/fixtures/.

    Example: excluded(ROOT / "tests/fixtures/sizes/big.py", ROOT) -> True
    """
    rel = relative(path, root)
    return any(rel == ex or rel.startswith(ex + "/") for ex in EXCLUDED)


def expand(path: Path, root: Path) -> list[Path]:
    """The files to check for one path: a file itself, or a directory's .py and .go files.

    Example: expand(ROOT / "scripts", ROOT) -> [.../scripts/check_sizes.py, ...]
    """
    if not path.is_dir():
        return [path]
    found = [*path.rglob("*.py"), *path.rglob("*.go")]
    return [p for p in found if not excluded(p, root)]


def default_files(root: Path) -> list[Path]:
    """The files scanned when no paths are given: PY_DIRS' .py files plus exporter/*.go.

    Example: default_files(ROOT) -> [.../mayacraft/__init__.py, ...]
    """
    py = [p for d in PY_DIRS if (root / d).is_dir() for p in expand(root / d, root)]
    return [p for p in py if p.suffix == ".py"] + sorted((root / "exporter").glob("*.go"))


def cap_for(path: Path, root: Path) -> int:
    """The hard line cap for `path`: TEST_CAP under tests/, CAP elsewhere.

    Example: cap_for(ROOT / "tests" / "test_x.py", ROOT) -> 500
    """
    return TEST_CAP if relative(path, root).split("/")[0] == "tests" else CAP


def line_count(path: Path) -> int:
    """Number of lines in `path`.

    Example: line_count(ROOT / "mayacraft" / "__init__.py") -> 1
    """
    return len(path.read_text(encoding="utf-8").splitlines())


def scan(files: list[Path], root: Path) -> tuple[list[str], list[str]]:
    """Check `files`; return (failures over the cap, notes over the target).

    Example: scan([ROOT / "big.py"], ROOT) -> (["big.py: 401 lines (cap 400)"], [])
    """
    failures, notes = [], []
    for path in sorted(set(files)):
        lines, cap = line_count(path), cap_for(path, root)
        rel = relative(path, root)
        if lines > cap:
            failures.append(f"{rel}: {lines} lines (cap {cap})")
        elif lines > TARGET:
            notes.append(f"{rel}: {lines} lines (target {TARGET}, cap {cap})")
    return failures, notes


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    """Run the gate on `argv` paths (default: the repo scan); return the exit code.

    Example: main(["mayacraft/models.py"]) -> 0
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="*", type=Path, help="files or directories to check")
    args = parser.parse_args(argv)

    if args.paths:
        files = [f for p in args.paths for f in expand(p, root)]
    else:
        files = default_files(root)
    failures, notes = scan(files, root)
    for note in notes:
        print(f"check_sizes: over target: {note}")
    for failure in failures:
        print(f"check_sizes: OVER CAP: {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
