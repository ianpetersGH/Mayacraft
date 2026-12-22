"""Static script checks: AST rules on build.py before it runs."""

from __future__ import annotations

import ast
from dataclasses import dataclass

ALLOWED_IMPORTS: frozenset[str] = frozenset(
    {"mayacraft.sdk", "math", "random", "itertools", "numpy"}
)
_FORBIDDEN_CALLS = frozenset(
    {"open", "exec", "eval", "compile", "__import__", "input", "breakpoint"}
)


@dataclass(frozen=True)
class ScriptIssue:
    """One static violation with its source line and actionable reason."""

    rule: str
    line: int | None
    message: str


def check_script(source: str) -> list[ScriptIssue]:
    """Return static violations in source order without executing the script."""
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return [ScriptIssue("syntax", error.lineno, f"line {error.lineno}: {error.msg}")]

    issues = []
    for node in ast.walk(tree):
        issues.extend(_node_issues(node))
    if not any(_is_build(node) for node in tree.body):
        issues.append(
            ScriptIssue(
                "missing_build",
                None,
                "missing top-level def build(c, brief) with at least two positional parameters",
            )
        )
    return sorted(issues, key=lambda issue: issue.line if issue.line is not None else float("inf"))


def _is_build(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.FunctionDef)
        and node.name == "build"
        and len(node.args.posonlyargs) + len(node.args.args) >= 2
    )


def _node_issues(node: ast.AST) -> list[ScriptIssue]:
    if isinstance(node, ast.Import):
        return [
            _import_issue(alias.name, node.lineno)
            for alias in node.names
            if not _allowed(alias.name)
        ]
    if isinstance(node, ast.ImportFrom):
        module = "." * node.level + (node.module or "")
        if node.level or not _allowed(module):
            return [_import_issue(module, node.lineno)]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        name = node.func.id
        if name in _FORBIDDEN_CALLS:
            return [
                ScriptIssue(
                    "forbidden_call",
                    node.lineno,
                    f"line {node.lineno}: call to '{name}' is not allowed",
                )
            ]
    return []


def _allowed(module: str) -> bool:
    return any(module == allowed or module.startswith(allowed + ".") for allowed in ALLOWED_IMPORTS)


def _import_issue(module: str, line: int) -> ScriptIssue:
    allowed = ", ".join(sorted(ALLOWED_IMPORTS))
    return ScriptIssue(
        "import",
        line,
        f"line {line}: import of '{module}' is not allowed; use only {allowed}",
    )
