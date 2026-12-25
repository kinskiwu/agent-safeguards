import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from support import KIT_ROOT

REVIEWER = KIT_ROOT / "ci/reviewer"
HEAD = "a" * 40
OLD = "b" * 40
BASE = "c" * 40
DIFF = "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1 +1 @@\n-old\n+new\n"
# Assembled so that no scanner reads this file as holding a token.
TOKEN = "ghs_" + "A1" * 18

# Answers `gh api` calls from a JSON table and records posted reviews.
FAKE_GH = f"""#!{sys.executable}
import json, os, sys
from pathlib import Path

args = sys.argv[2:]
home = Path(os.environ["HOME"])
if "--input" in args:
    with open(home / "posted.jsonl", "a") as log:
        log.write(sys.stdin.read() + "\\n")
    sys.exit()
key = args[0] + (" diff" if "-H" in args else "")
answers = json.loads((home / "answers.json").read_text())
if key not in answers:
    sys.exit("gh: Not Found (HTTP 404)")
answer = answers[key]
print(answer if isinstance(answer, str) else json.dumps(answer))
"""


def review(commit: str, mode: str, login: str = "rev[bot]") -> dict:
    body = f"text\n\n_Reviewer run: commit {commit}, mode {mode}._"
    return {"user": {"login": login}, "body": body}


def finding(**changes: object) -> dict:
    return {
        "label": "issue (blocking)",
        "proven": True,
        "path": "src/a.py",
        "line": 3,
        "summary": "Drops the last row.",
        "evidence": "rows[:-1]",
        "breaks": "one row, then none",
    } | changes


def reviewer(
    tmp_path: Path, command: list[str], env: dict[str, str], answers: dict | None = None
) -> subprocess.CompletedProcess[str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "gh").write_text(FAKE_GH)
    (bin_dir / "gh").chmod(0o755)
    (tmp_path / "answers.json").write_text(json.dumps(answers or {}))
    base_env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "GH_TOKEN": "x",
        "PR": "7",
        "HEAD_SHA": HEAD,
        "GITHUB_REPOSITORY": "o/r",
        "GITHUB_REPOSITORY_OWNER": "o",
        "GITHUB_OUTPUT": str(tmp_path / "output"),
        "REVIEWER_LOGIN": "rev[bot]",
        "AUTHOR_LOGIN": "author[bot]",
    }
    return subprocess.run(
        [sys.executable, "-I", str(REVIEWER), *command],
        env=base_env | env,
        capture_output=True,
        text=True,
    )


def plan_answers(
    reviews: list, size: int = 2, status: str = "ahead", issue_by: str = "o", parents: int = 1
) -> dict:
    pull = {
        "title": "Fix rows",
        "body": "**Why:** we fixed #88.\n\n- [x] Closes #5",
        "additions": size,
        "deletions": 0,
        "base": {"sha": BASE},
    }
    return {
        "repos/o/r/pulls/7": pull,
        "repos/o/r/pulls/7/reviews": [reviews[:1], reviews[1:]],
        f"repos/o/r/compare/{BASE}...{HEAD} diff": DIFF,
        f"repos/o/r/compare/{OLD}...{HEAD}": {
            "status": status,
            "commits": [{"parents": [{}] * parents}],
        },
        f"repos/o/r/compare/{OLD}...{HEAD} diff": DIFF,
        "repos/o/r/issues/5": {"user": {"login": issue_by}, "title": "Rows", "body": "Lost."},
    }


def planned(tmp_path: Path) -> tuple[str, set[str]]:
    out = tmp_path / "review"
    files = {path.name for path in out.iterdir()} if out.exists() else set()
    return (tmp_path / "output").read_text().strip(), files


def posted(tmp_path: Path) -> list[dict]:
    log = tmp_path / "posted.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def test_plans_a_full_review_and_posts_its_findings(tmp_path: Path) -> None:
    plan = reviewer(tmp_path, ["plan", "--out", str(tmp_path / "review")], {}, plan_answers([]))
    findings = [
        finding(),
        finding(
            label="issue (non-blocking)",
            evidence=" ",
            summary="No\n`### <!-- @x ![i](u) &#64;y #1 o/r#1 GH-1",
        ),
        finding(label="thought", proven=False),
    ]
    post = reviewer(
        tmp_path, ["post"], {"MODE": "full", "FINDINGS": json.dumps({"findings": findings})}
    )

    assert (plan.returncode, post.returncode) == (0, 0), plan.stderr + post.stderr
    assert planned(tmp_path) == ("mode=full", {"title.txt", "body.md", "full.diff", "issue.md"})
    assert posted(tmp_path) == [
        {
            "event": "COMMENT",
            "commit_id": HEAD,
            "body": "**Reviewer: 3 findings.**\n\n"
            "- issue (blocking): `src/a.py:3` `Drops the last row.`\n\n"
            "### Unproven\n\n"
            "- question (non-blocking): `src/a.py:3` "
            "`No ### <!-- @x ![i](u) &#64;y #1 o/r#1 GH-1`\n"
            "- thought (non-blocking): `src/a.py:3` `Drops the last row.`\n\n"
            f"_Reviewer run: commit {HEAD}, mode full._",
        }
    ]

    many = [finding(proven=False)] * 20 + [finding(label="nitpick"), finding(summary="Kept.")]
    reviewer(tmp_path, ["post"], {"MODE": "full", "FINDINGS": json.dumps({"findings": many})})
    lines = posted(tmp_path)[-1]["body"].splitlines()
    assert [line for line in lines if line.startswith("- ")][:3] == [
        "- issue (blocking): `src/a.py:3` `Kept.`",
        "- nitpick: `src/a.py:3` `Drops the last row.`",
        "- question (non-blocking): `src/a.py:3` `Drops the last row.`",
    ]


@pytest.mark.parametrize(
    ("answers", "mode", "diff"),
    [
        pytest.param(plan_answers([review(OLD, "full")]), "fixes", "fixes.diff", id="after-one"),
        pytest.param(
            plan_answers([review(OLD, "full")], status="diverged"),
            "full",
            "full.diff",
            id="force-push",
        ),
        pytest.param(
            plan_answers([review(OLD, "full")], parents=2), "full", "full.diff", id="merge"
        ),
        pytest.param(plan_answers([review("d" * 40, "full")]), "full", "full.diff", id="sha-gone"),
        pytest.param(
            plan_answers([review(OLD, "full", login="someone")]),
            "full",
            "full.diff",
            id="forged-footer",
        ),
        pytest.param(
            plan_answers([review(OLD, "too-large")]), "full", "full.diff", id="notice-not-counted"
        ),
        pytest.param(plan_answers([review(HEAD, "too-large")]), "skip", None, id="same-commit"),
        pytest.param(
            plan_answers([review(OLD, "full"), review("d" * 40, "fixes")]),
            "skip",
            None,
            id="two-reviews",
        ),
        pytest.param(plan_answers([], size=2001), "too-large", None, id="too-large"),
        pytest.param(plan_answers([], issue_by="stranger"), "full", "full.diff", id="stranger"),
    ],
)
def test_plan_picks_the_mode_and_inputs(
    tmp_path: Path, answers: dict, mode: str, diff: str | None
) -> None:
    result = reviewer(tmp_path, ["plan", "--out", str(tmp_path / "review")], {}, answers)

    assert result.returncode == 0, result.stderr
    got_mode, files = planned(tmp_path)
    assert got_mode == f"mode={mode}"
    assert {name for name in files if name.endswith(".diff")} == ({diff} if diff else set())
    assert ("issue.md" in files) == (
        bool(diff) and answers["repos/o/r/issues/5"]["user"]["login"] == "o"
    )


def test_bad_output_or_missing_env_posts_nothing(tmp_path: Path) -> None:
    bad = [
        "not json",
        json.dumps({"findings": [finding(line="3")]}),
        json.dumps({"findings": [finding(label="praise")]}),
        json.dumps({"findings": [finding(evidence=TOKEN)]}),
        json.dumps({"findings": [finding(summary="x" * 290 + TOKEN)]}),
    ]
    results = [reviewer(tmp_path, ["post"], {"MODE": "full", "FINDINGS": text}) for text in bad]
    results.append(reviewer(tmp_path, ["post"], {"MODE": ""}))

    assert [result.returncode for result in results] == [1] * len(results)
    assert not any(TOKEN in result.stderr for result in results)
    assert posted(tmp_path) == []


@pytest.mark.parametrize(("result", "mode"), [("failure", "full"), ("cancelled", "")])
def test_a_failed_review_run_posts_a_notice(tmp_path: Path, result: str, mode: str) -> None:
    run = reviewer(tmp_path, ["post"], {"REVIEW_RESULT": result, "MODE": mode})

    assert run.returncode == 0, run.stderr
    assert posted(tmp_path) == [
        {"event": "COMMENT", "commit_id": HEAD, "body": "**Reviewer: no review, the run failed.**"}
    ]
