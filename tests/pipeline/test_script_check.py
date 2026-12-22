"""Static script check tests: allowed scripts and precise AST violations."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from mayacraft.pipeline.script_check import ALLOWED_IMPORTS, ScriptIssue, check_script

_BUILD = "\ndef build(c, brief):\n    pass\n"
_FIXTURES = Path(__file__).parents[1] / "fixtures" / "scripts"


def test_contract() -> None:
    assert ALLOWED_IMPORTS == frozenset({"mayacraft.sdk", "math", "random", "itertools", "numpy"})
    issue = ScriptIssue("import", 3, "reason")
    with pytest.raises(FrozenInstanceError):
        issue.line = 4


@pytest.mark.parametrize(
    "statement",
    [
        "import mayacraft.sdk",
        "import mayacraft.sdk.canvas",
        "import math, random, itertools",
        "import numpy",
        "import numpy.random as r",
        "from mayacraft.sdk import Canvas, parts",
        "from mayacraft.sdk.canvas import Canvas",
        "from numpy.random import default_rng",
    ],
)
def test_allowed_imports(statement: str) -> None:
    assert check_script(statement + _BUILD) == []


@pytest.mark.parametrize(
    "statement, module",
    [
        ("import os", "os"),
        ("import subprocess", "subprocess"),
        ("from socket import socket", "socket"),
        ("import mayacraft", "mayacraft"),
        ("import numpy_extra", "numpy_extra"),
        ("import mayacraft.sdk_extra", "mayacraft.sdk_extra"),
        ("from . import parts", "."),
        ("from ..numpy import random", "..numpy"),
    ],
)
def test_disallowed_imports(statement: str, module: str) -> None:
    issues = check_script("\n\n" + statement + _BUILD)
    assert issues == [
        ScriptIssue(
            "import",
            3,
            f"line 3: import of '{module}' is not allowed; "
            "use only itertools, math, mayacraft.sdk, numpy, random",
        )
    ]


@pytest.mark.parametrize(
    "name", ["open", "exec", "eval", "compile", "__import__", "input", "breakpoint"]
)
def test_forbidden_calls(name: str) -> None:
    issues = check_script(_BUILD + f"{name}('os')\n")
    assert issues == [ScriptIssue("forbidden_call", 4, f"line 4: call to '{name}' is not allowed")]


def test_forbidden_calls_in_nested_functions() -> None:
    issues = check_script("def build(c, brief):\n    def helper():\n        open('file')\n")
    assert [issue.rule for issue in issues] == ["forbidden_call"]
    assert issues[0].line == 3


def test_names_and_strings_are_not_calls() -> None:
    assert check_script(_BUILD + "name = open\ntext = '__import__(os)'\nprint(text)\n") == []


@pytest.mark.parametrize(
    "source",
    [
        "",
        "def helper(c, brief): pass",
        "def build(c): pass",
        "def build(*args): pass",
        "def build(c, *, brief): pass",
        "async def build(c, brief): pass",
        "def helper():\n    def build(c, brief): pass",
        "class Builder:\n    def build(c, brief): pass",
        "if True:\n    def build(c, brief): pass",
    ],
)
def test_missing_build(source: str) -> None:
    issues = check_script(source)
    assert len(issues) == 1
    assert issues[0].rule == "missing_build"
    assert issues[0].line is None
    assert "build(c, brief)" in issues[0].message


@pytest.mark.parametrize(
    "definition",
    [
        "def build(c, brief): pass",
        "def build(c, /, brief): pass",
        "def build(c, brief, extra=1): pass",
    ],
)
def test_build_positional_parameters(definition: str) -> None:
    assert check_script(definition) == []


def test_syntax_error_is_only_issue() -> None:
    issues = check_script("import os\nopen('file')\ndef build(:\n")
    assert len(issues) == 1
    assert issues[0].rule == "syntax"
    assert issues[0].line == 3
    assert "line 3" in issues[0].message


def test_issues_are_in_line_order() -> None:
    source = "def helper():\n    open('file')\nimport os, subprocess\neval('1')\n"
    issues = check_script(source)
    assert [(issue.rule, issue.line) for issue in issues] == [
        ("forbidden_call", 2),
        ("import", 3),
        ("import", 3),
        ("forbidden_call", 4),
        ("missing_build", None),
    ]
    assert "'os'" in issues[1].message
    assert "'subprocess'" in issues[2].message


def test_spec_generated_script_passes() -> None:
    source = """# build.py — produced by the LLM
from mayacraft.sdk import Canvas, parts
import math, random

def build(c: Canvas, brief: dict) -> None:
    random.seed(brief["seed"])
    W, D, H = c.width, c.depth, c.height
    c.heightmap(lambda x, z: 20 * math.exp(-(((x-W/2)**2 + (z-D/2)**2) / (2*45**2))))
    top = c.height_at(W//2, D//2)
    c.stamp(parts.wall(70, 12, "pink_concrete"), W//2-35, top, D//2-35)
    for dx, dz in [(-35,-35),(35,-35),(-35,35),(35,35)]:
        c.stamp(parts.tower(5, 24, "pink_concrete", roof="purple_concrete"),
                W//2+dx-5, top, D//2+dz-5)
    # ... keep, gate, dragon
"""
    assert check_script(source) == []


@pytest.mark.parametrize("path", sorted(_FIXTURES.glob("*.py")), ids=lambda path: path.name)
def test_fixture_results_are_deterministic(path: Path) -> None:
    source = path.read_text()
    assert check_script(source) == check_script(source) == []


def test_source_is_never_executed() -> None:
    assert check_script(_BUILD + "raise RuntimeError('must not execute')\n") == []
