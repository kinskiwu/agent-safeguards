import json
import re
import tomllib

import pytest
from agentic import config, defaults
from support import KIT_ROOT, load_script

NEWEST_RELEASE = next(
    line.split()[1]
    for line in (KIT_ROOT / "CHANGELOG.md").read_text().splitlines()
    if line.startswith("## ") and line != "## Unreleased"
)
RELEASE_PINS = {
    "VERSION": lambda text: text.strip().removeprefix("v"),
    "pyproject.toml": lambda text: tomllib.loads(text)["project"]["version"],
    ".claude-plugin/plugin.json": lambda text: json.loads(text)["version"],
}


@pytest.mark.parametrize("path", RELEASE_PINS)
def test_release_pins_match_the_changelog(path: str) -> None:
    assert RELEASE_PINS[path]((KIT_ROOT / path).read_text()) == NEWEST_RELEASE


GATE_CHANGE = load_script(KIT_ROOT / "checks/gate-change/check")
RELEASE_SENTENCE = next(
    line
    for line in (KIT_ROOT / "docs/developing.md").read_text().splitlines()
    if " are protected paths" in line
)
RELEASE_FILES = [
    "CHANGELOG.md",
    "VERSION",
    "pyproject.toml",
    "uv.lock",
    ".claude-plugin/plugin.json",
]
PROTECTED = [
    entry.rstrip("/")
    for entry in (
        *defaults.load().gate_change.always_protected,
        *config.load(KIT_ROOT, defaults.load()).protected_paths,
    )
]


def test_developing_doc_names_the_release_files() -> None:
    named = re.findall(r"`([^`]+)`", RELEASE_SENTENCE.split(" are protected paths")[0])
    assert set(named) == set(RELEASE_FILES)


@pytest.mark.parametrize("path", RELEASE_FILES)
def test_release_files_are_protected(path: str) -> None:
    assert GATE_CHANGE.is_protected(path, PROTECTED)
