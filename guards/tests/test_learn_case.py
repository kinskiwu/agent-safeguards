import os
import shutil
from pathlib import Path

import pytest
from support import KIT_ROOT, load_script, run_script

LEARN_CASE = KIT_ROOT / "guards/learn-case"
KIT_CASES = KIT_ROOT / "guards/tests/cases.py"
ENV_FILE_READ = "cat .env.learned"
MISSING_FLAG_OR_GUARD = (
    pytest.param(("no-such-guard", ENV_FILE_READ, "--blocks"), id="unknown-guard"),
    pytest.param(("no-secret-read", ENV_FILE_READ), id="no-decision"),
    pytest.param(("no-secret-read", ENV_FILE_READ, "--blocks", "--allows"), id="both-decisions"),
)


def learn(cases: Path, *args: str, cwd: Path) -> tuple[int, str]:
    result = run_script(LEARN_CASE, *args, "--cases", str(cases), cwd=cwd, env=dict(os.environ))
    return result.returncode, result.stdout + result.stderr


@pytest.fixture
def cases_copy(tmp_path: Path) -> Path:
    copy = tmp_path / "cases.py"
    shutil.copy(KIT_CASES, copy)
    return copy


def test_learned_case_joins_cases_and_shows_todays_decision(
    cases_copy: Path, tmp_path: Path
) -> None:
    status, output = learn(cases_copy, "no-secret-read", ENV_FILE_READ, "--allows", cwd=tmp_path)

    assert status == 0
    assert "today the guard blocks" in output
    module = load_script(cases_copy)
    (learned,) = module.LEARNED_CASES
    assert (learned.guard, learned.tool_input, learned.blocks) == (
        "no-secret-read",
        {"command": ENV_FILE_READ},
        False,
    )
    assert learned in module.CASES


@pytest.mark.parametrize("args", MISSING_FLAG_OR_GUARD)
def test_refuses_bad_input_and_writes_nothing(
    args: tuple[str, ...], cases_copy: Path, tmp_path: Path
) -> None:
    before = cases_copy.read_text()

    status, _ = learn(cases_copy, *args, cwd=tmp_path)

    assert status != 0
    assert cases_copy.read_text() == before


def test_refuses_a_command_already_learned(cases_copy: Path, tmp_path: Path) -> None:
    args = ("no-secret-read", ENV_FILE_READ, "--blocks")
    learn(cases_copy, *args, cwd=tmp_path)
    before = cases_copy.read_text()

    status, output = learn(cases_copy, *args, cwd=tmp_path)

    assert status != 0
    assert "already" in output
    assert cases_copy.read_text() == before
