import os
import sys
from pathlib import Path

import pytest
from support import KIT_ROOT, load_script, run_script

SCORER = KIT_ROOT / "evals/review-block/score.py"
scorer = load_script(SCORER)
PYTHON = Path(sys.executable)


def test_prints_each_case_and_the_totals(tmp_path: Path) -> None:
    reviews = {
        "b01": "**issue (blocking):** `-mtime -DAYS` packs the newest logs.",
        "b02": "No findings.",
        "c01": "- issue (non-blocking): the new name is unclear.",
        "c02": "No findings.\n\n## Unproven\n\n- question (non-blocking): is this issue real?",
        "notes": "issue: not a case",
    }
    for case_id, text in reviews.items():
        (tmp_path / f"{case_id}.md").write_text(text)

    result = run_script(PYTHON, str(SCORER), str(tmp_path), cwd=tmp_path, env=dict(os.environ))

    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[:4] == [
        "b01 bug caught",
        "b02 bug missed",
        "c01 clean flagged",
        "c02 clean passed",
    ]
    assert lines[4:7] == [
        "recall 1/2: bug cases with an issue",
        "precision 1/2: flagged cases that hold a bug",
        "clean 1/2: clean cases with no issue",
    ]
    assert lines[7].startswith("not reviewed: b03, ")


@pytest.mark.parametrize(
    ("review", "flagged"),
    [
        pytest.param("issue (blocking): breaks S1", True, id="plain"),
        pytest.param("**issue (blocking):** breaks S1", True, id="bold"),
        pytest.param("**issue (blocking)**: breaks S1", True, id="bold-label-only"),
        pytest.param("1. `issue (non-blocking)`: breaks S1", True, id="numbered-code"),
        pytest.param("### Issue: breaks S1", True, id="heading-any-case"),
        pytest.param("No issues found.", False, id="plural-in-prose"),
        pytest.param("The issue: none.", False, id="word-mid-line"),
        pytest.param("thought (non-blocking): an issue may hide here", False, id="thought"),
        pytest.param("suggestion: rename it", False, id="suggestion"),
    ],
)
def test_a_review_flags_a_case_only_with_an_issue_label(review: str, flagged: bool) -> None:
    assert scorer.flags(review) is flagged


def test_fails_without_a_case_review(tmp_path: Path) -> None:
    (tmp_path / "notes.md").write_text("issue: not a case")

    result = run_script(PYTHON, str(SCORER), str(tmp_path), cwd=tmp_path, env=dict(os.environ))

    assert result.returncode == 1
    assert "no case reviews" in result.stderr
