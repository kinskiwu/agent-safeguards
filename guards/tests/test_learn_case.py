import os
import shutil
import subprocess
import sys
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


@pytest.mark.parametrize(
    "command",
    (
        pytest.param(ENV_FILE_READ, id="plain"),
        pytest.param(f'{ENV_FILE_READ} "a"', id="double-quotes"),
        pytest.param(f"{ENV_FILE_READ} 'a'", id="single-quotes"),
        pytest.param(f'{ENV_FILE_READ} "a" "b" \'c\'', id="mostly-double-quotes"),
        pytest.param(f"{ENV_FILE_READ} \"a\" 'b' 'c'", id="mostly-single-quotes"),
        pytest.param(f"{ENV_FILE_READ}\xa0\u2028\x7f", id="non-printing"),
        pytest.param(f"{ENV_FILE_READ} \u0430 \U0001f600", id="confusable-and-astral"),
        pytest.param(f'{ENV_FILE_READ} "\xa0" "\u0430" \'b\'', id="non-printing-mostly-double"),
        pytest.param(f"{ENV_FILE_READ} {'\u65e5' * 16}", id="long-once-escaped"),
    ),
)
def test_learned_case_joins_cases_and_shows_todays_decision(
    command: str, cases_copy: Path, tmp_path: Path
) -> None:
    status, output = learn(cases_copy, "no-secret-read", command, "--allows", cwd=tmp_path)

    assert status == 0
    assert "today the guard blocks" in output
    module = load_script(cases_copy)
    *earlier, learned = module.LEARNED_CASES
    assert len(earlier) == len(load_script(KIT_CASES).LEARNED_CASES)
    assert (learned.guard, learned.tool_input, learned.blocks) == (
        "no-secret-read",
        {"command": command},
        False,
    )
    assert learned in module.CASES
    for ruff_args in (
        ("format", "--check"),
        ("check", "--config", str(KIT_ROOT / "pyproject.toml"), "--select", "E501,RUF001"),
    ):
        ruff = subprocess.run(
            [sys.executable, "-m", "ruff", *ruff_args, str(cases_copy)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert ruff.returncode == 0, ruff.stdout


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
