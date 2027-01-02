import ast
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from support import KIT_ROOT

# Consuming repos and machines run these with no packages installed.
CONSUMER_RUN_DIRS = ("checks", "guards", "harness", "lib/agentic", "ci")
FIRST_PARTY = frozenset({"agentic", "repo_rules"})
PYTHON_SHEBANG_WORDS = (b"python", b"uv run")


def outside_stdlib(source: str) -> set[str]:
    # shortcut: import statements only, not importlib; add on first use.
    modules: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        match node:
            case ast.Import(names=aliases):
                modules.update(alias.name for alias in aliases)
            case ast.ImportFrom(module=str(module), level=0):
                modules.add(module)

    top_levels = {module.partition(".")[0] for module in modules}
    return top_levels - sys.stdlib_module_names - FIRST_PARTY


def is_python(path: Path) -> bool:
    with path.open("rb") as file:
        first_line = file.readline()
    is_shebang = first_line.startswith(b"#!")
    return path.suffix == ".py" or (
        is_shebang and any(word in first_line for word in PYTHON_SHEBANG_WORDS)
    )


def consumer_run_sources() -> Iterator[Path]:
    for folder in CONSUMER_RUN_DIRS:
        for path in (KIT_ROOT / folder).rglob("*"):
            in_tests = "tests" in path.relative_to(KIT_ROOT).parts
            if path.is_file() and not in_tests and is_python(path):
                yield path


def test_consumer_run_code_imports_only_the_standard_library() -> None:
    sources = list(consumer_run_sources())
    offenders = {
        str(path.relative_to(KIT_ROOT)): modules
        for path in sources
        if (modules := outside_stdlib(path.read_text()))
    }

    assert sources
    assert offenders == {}


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param("import os.path\nfrom json import loads\n", set(), id="stdlib"),
        pytest.param("from agentic import report\n", set(), id="first-party"),
        pytest.param("from . import sibling\n", set(), id="relative"),
        pytest.param("import yaml\n", {"yaml"}, id="third-party"),
        pytest.param("from requests.adapters import HTTPAdapter\n", {"requests"}, id="from"),
        pytest.param("def run() -> None:\n    import rich\n", {"rich"}, id="nested"),
    ],
)
def test_outside_stdlib_names_each_third_party_module(source: str, expected: set[str]) -> None:
    assert outside_stdlib(source) == expected
