"""Code map: writes one line per module, from its docstring, between markers in AGENTS.md.

Usage: `python scripts/codemap.py` rewrites the map; `--check` exits 1 if any module has a
missing or empty docstring, or if the map in AGENTS.md is stale.
"""

from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ("mayacraft", "scripts")
AGENTS = ROOT / "AGENTS.md"
START = "<!-- codemap:start -->"
END = "<!-- codemap:end -->"


def modules() -> list[Path]:
    """All Python modules under SOURCES, packages before their contents."""
    found = [p for src in SOURCES for p in (ROOT / src).rglob("*.py")]
    return sorted(found, key=lambda p: (p.parent.as_posix(), p.name != "__init__.py", p.name))


def summary(path: Path) -> str | None:
    """The first line of the module docstring, or None if it is missing or empty."""
    doc = ast.get_docstring(ast.parse(path.read_text(encoding="utf-8")))
    first = doc.strip().splitlines()[0].strip() if doc and doc.strip() else ""
    return first or None


def render(entries: list[tuple[Path, str]]) -> str:
    """The map body: one Markdown bullet per module."""
    lines = []
    for path, text in entries:
        rel = path.relative_to(ROOT)
        name = f"{rel.parent.as_posix()}/" if path.name == "__init__.py" else rel.as_posix()
        lines.append(f"- `{name}` — {text}")
    return "\n".join(lines)


def splice(doc: str, body: str) -> str:
    """AGENTS.md text with the region between the markers replaced by `body`."""
    head, sep, rest = doc.partition(START)
    _, sep2, tail = rest.partition(END)
    if not sep or not sep2:
        raise SystemExit(f"codemap: markers {START} / {END} not found in {AGENTS.name}")
    return f"{head}{START}\n{body}\n{END}{tail}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail instead of rewriting")
    args = parser.parse_args(argv)

    entries, missing = [], []
    for path in modules():
        text = summary(path)
        if text is None:
            missing.append(path.relative_to(ROOT).as_posix())
        else:
            entries.append((path, text))
    for name in missing:
        print(f"codemap: missing or empty module docstring: {name}", file=sys.stderr)

    current = AGENTS.read_text(encoding="utf-8")
    updated = splice(current, render(entries))
    if args.check:
        if updated != current:
            print("codemap: AGENTS.md code map is stale; run `make codemap`", file=sys.stderr)
            return 1
        return 1 if missing else 0
    if updated != current:
        AGENTS.write_text(updated, encoding="utf-8")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
