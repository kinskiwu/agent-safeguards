import base64
import io
import json
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest
from support import KIT_ROOT, load_script, run_script

SCRIPT = KIT_ROOT / "checks/merge-pr"
merge_pr = load_script(SCRIPT)

HEAD, OLD, BASE, PARENT = ("a" * 40, "b" * 40, "c" * 40, "d" * 40)
URL = "https://github.com/o/r/pull/7"
DIFF = b"\n".join(
    (b"diff --git a/f b/f", b"--- a/f", b"+++ b/f", b"@@ -1 +1 @@", b"-a", b"+b", b"")
)
APP = {"client_id": "Iv-test"}
ROOT = "e" * 40
PULL = "repos/o/r/pulls/7"
FILES = "repos/o/r/pulls/7/files?per_page=100"
COMMENTS = "repos/o/r/issues/7/comments?per_page=100"
PAUSES = "repos/o/r/issues?state=open&per_page=100"
OPEN_FINDING = "- issue (blocking): token is logged. Open"
OPEN_SOCKETS = "- issue (blocking): retry fails. Open sockets leak on timeout. Open"
RETRY = "- issue (blocking): retry fails. Open"
SETTLED_RETRY = "- retry fails: Settled. `pytest` printed 1 passed"
FAKE_GH = """#!{python}
import json, sys
from pathlib import Path

answers = json.loads(Path({answers!r}).read_text())
args = sys.argv[1:]
if args[:2] == ["pr", "merge"]:
    Path({merged!r}).write_text(json.dumps(args))
elif args[:3] == ["api", "--paginate", "--slurp"]:
    print(json.dumps([answers[args[3]]]))
elif "-H" in args:
    sys.stdout.write(answers[args[1]])
else:
    print(json.dumps(answers[args[1]]))
"""

type Answers = dict[str, Any]
type Change = Callable[[Answers], None]


class Pages(list):
    """A paginated answer of more than one page."""


def introduced_by(sha: str) -> str:
    return f"repos/o/r/commits/{sha}/pulls?per_page=100"


def comment(body: str, app: dict[str, str] | None = APP) -> dict[str, object]:
    return {"body": body, "performed_via_github_app": app}


def turn(sha: str = HEAD, *lines: str) -> dict[str, object]:
    return comment("\n".join((f"**Tech lead:** **Merge {sha}.** Review: link", *lines)))


def review(sha: str = HEAD, *lines: str) -> dict[str, object]:
    opened = sum(". Open" in line for line in lines)
    first = f"**Reviewer:** **Review of {sha}: {len(lines)} findings, {opened} open.** tool"
    return comment("\n".join((first, *lines)))


def compare(sha: str) -> str:
    return f"repos/o/r/compare/{BASE}...{sha}"


def commit(tree: str, *parents: str) -> dict[str, object]:
    return {"commit": {"tree": {"sha": tree}}, "parents": [{"sha": sha} for sha in parents]}


def pause(body: str = "#5 broke main", association: str = "OWNER") -> dict[str, object]:
    return {"title": "Agent merges paused", "body": body, "author_association": association}


def ready() -> Answers:
    return {
        PULL: {
            "state": "open",
            "draft": False,
            "head": {"sha": HEAD},
            "base": {"ref": "main"},
            "changed_files": 1,
        },
        FILES: [{"filename": "src/app.py"}],
        "repos/o/r/commits/main": {"sha": BASE, **commit("t-base", PARENT)},
        "repos/o/r/git/trees/t-base": {"tree": [], "truncated": False},
        COMMENTS: [turn(), review()],
        PAUSES: [],
        compare(HEAD): DIFF.decode(),
        compare(OLD): DIFF.decode().replace("@@ -1 +1 @@", "@@ -9 +9 @@"),
    }


def revert(answers: Answers) -> None:
    answers[COMMENTS] = [turn()]
    answers[PAUSES] = [pause()]
    answers["repos/o/r/pulls/5"] = {
        "merged": True,
        "base": {"ref": "main"},
        "merge_commit_sha": BASE,
        "commits": 1,
    }
    answers[f"repos/o/r/commits/{BASE}"] = commit("t-base", PARENT)
    answers[f"repos/o/r/commits/{PARENT}"] = commit("t-before")
    answers[f"repos/o/r/commits/{HEAD}"] = commit("t-before", BASE)
    answers[introduced_by(BASE)] = [{"number": 5}]


def broken(**fields: object) -> Change:
    return lambda answers: answers["repos/o/r/pulls/5"].update(fields)


def two_commits(tree: str, earlier: int) -> Change:
    """Give the broken PR two commits, the first from PR `earlier`."""

    def change(answers: Answers) -> None:
        answers["repos/o/r/pulls/5"]["commits"] = 2
        answers[f"repos/o/r/commits/{PARENT}"] = commit("t-before", ROOT)
        answers[f"repos/o/r/commits/{ROOT}"] = commit("t-root")
        answers[f"repos/o/r/commits/{HEAD}"] = commit(tree, BASE)
        answers[introduced_by(PARENT)] = [{"number": earlier}]

    return change


def docs_only(answers: Answers) -> None:
    answers[FILES] = [{"filename": "docs/guide.md"}]
    answers[COMMENTS] = [turn()]


def listed_docs(answers: Answers) -> None:
    docs_only(answers)
    text = b'work_types = ["docs"]\ntwo_round_paths = ["docs"]\n'
    text += b'[checks]\nfast = ["lint"]\nfull = ["lint"]\n'
    answers["repos/o/r/git/trees/t-base"]["tree"] = [
        {"path": ".agent-safeguards.toml", "sha": "b1"}
    ]
    answers["repos/o/r/git/blobs/b1"] = {"content": base64.b64encode(text).decode()}


def setting(key: str, value: object) -> Change:
    return lambda answers: answers.update({key: value})


def also(first: Change, second: Change) -> Change:
    def change(answers: Answers) -> None:
        first(answers)
        second(answers)

    return change


def fake_gh(answers: Answers, merged: list[Sequence[str]]) -> Callable[[Sequence[str]], bytes]:
    def gh(args: Sequence[str]) -> bytes:
        match list(args):
            case ["pr", "merge", *_]:
                merged.append(args)
                return b""
            case ["api", "--paginate", "--slurp", path] if path in answers:
                found = answers[path]
                return json.dumps(found if isinstance(found, Pages) else [found]).encode()
            case ["api", path, "-H", _] if path in answers:
                return answers[path].encode()
            case ["api", path] if path in answers:
                return json.dumps(answers[path]).encode()
        raise merge_pr.MergeError(f"gh {' '.join(args)}: HTTP 404")

    return gh


def run(change: Change, *options: str) -> tuple[int, str, list[Sequence[str]]]:
    answers = ready()
    change(answers)
    merged: list[Sequence[str]] = []
    out = io.StringIO()

    status = merge_pr.main([*options, URL], os.environ, out, fake_gh(answers, merged))

    return status, out.getvalue(), merged


def test_merges_the_checked_commit_by_rebase(tmp_path: Path) -> None:
    answers, merged = tmp_path / "answers.json", tmp_path / "merged.json"
    answers.write_text(json.dumps(ready()))
    gh = tmp_path / "gh"
    gh.write_text(FAKE_GH.format(python=sys.executable, answers=str(answers), merged=str(merged)))
    gh.chmod(0o755)
    env = dict(os.environ) | {"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}

    result = run_script(SCRIPT, "7", "-R", "o/r", cwd=tmp_path, env=env)

    assert (result.returncode, result.stdout) == (0, f"merge-pr: merged o/r#7 at {HEAD}\n")
    assert json.loads(merged.read_text()) == [
        *("pr", "merge", "7", "-R", "o/r", "--rebase", "--match-head-commit", HEAD),
    ]


@pytest.mark.parametrize(
    ("change", "missing"),
    [
        pytest.param(setting(COMMENTS, [turn(), review()]), None, id="clean-review"),
        pytest.param(setting(COMMENTS, [turn(OLD), review(OLD)]), None, id="same-patch-rebased"),
        pytest.param(docs_only, None, id="no-review-for-zero-rounds"),
        pytest.param(revert, None, id="exact-revert-while-paused"),
        pytest.param(
            setting(
                COMMENTS,
                [
                    turn(HEAD, "- token is logged: Settled. `pytest` printed 1 passed"),
                    review(HEAD, OPEN_FINDING),
                ],
            ),
            None,
            id="open-finding-settled-in-the-turn",
        ),
        pytest.param(
            setting(
                COMMENTS,
                [
                    turn(),
                    review(
                        HEAD,
                        f"- issue (blocking): retry loses a page. Fixed in {OLD}",
                        "- issue (blocking): slow. #41",
                        "- issue (blocking): odd. Rejected, it matches the API",
                        "- nitpick: name is vague. Open",
                    ),
                ],
            ),
            None,
            id="closed-findings",
        ),
        pytest.param(
            setting(
                COMMENTS,
                [
                    turn(),
                    comment(
                        f"**Reviewer:** **Review of {HEAD}: 1 finding, 0 open.**\n"
                        "- issue (blocking): retry fails. Open sockets leak. Fixed in abc1234"
                    ),
                ],
            ),
            None,
            id="open-mid-sentence",
        ),
        pytest.param(setting(COMMENTS, [review()]), "no tech lead turn", id="no-turn"),
        pytest.param(setting(COMMENTS, [turn()]), "no reviewer comment", id="no-review"),
        pytest.param(listed_docs, "no reviewer comment", id="base-lists-the-docs"),
        pytest.param(
            setting(COMMENTS, [turn(), comment(str(review()["body"]), None)]),
            "no reviewer comment",
            id="review-not-from-the-app",
        ),
        pytest.param(
            setting(COMMENTS, [comment(str(turn()["body"]), {"client_id": "other"}), review()]),
            "no tech lead turn",
            id="turn-from-another-app",
        ),
        pytest.param(
            setting(COMMENTS, [turn(), review(), review()]),
            "more than one reviewer comment",
            id="two-reviews",
        ),
        pytest.param(
            also(
                setting(compare(OLD), DIFF.decode().replace("+b", "+b ")),
                setting(COMMENTS, [turn(), review(OLD)]),
            ),
            f"the reviewer comment names {OLD}",
            id="whitespace-changed-after-review",
        ),
        pytest.param(
            also(
                setting(compare(OLD), DIFF.decode().replace("+b", "+c")),
                setting(COMMENTS, [turn(OLD), review()]),
            ),
            f"the tech lead turn names {OLD}",
            id="turn-for-an-older-patch",
        ),
        pytest.param(
            setting(COMMENTS, [turn(), review(HEAD, OPEN_FINDING)]),
            "blocking finding still open: token is logged",
            id="open-finding",
        ),
        pytest.param(
            setting(
                COMMENTS,
                [turn(HEAD, SETTLED_RETRY), review(HEAD, OPEN_SOCKETS, RETRY)],
            ),
            "blocking finding still open: retry fails. Open sockets leak on timeout",
            id="settled-line-clears-only-its-whole-defect",
        ),
        pytest.param(
            setting(
                COMMENTS,
                [
                    turn(),
                    review(
                        HEAD,
                        "- issue (blocking): wrong message. Rejected PRs show as merged. "
                        "Fixed in abc1234",
                    ),
                ],
            ),
            "the finding's text holds a second outcome, so reword it",
            id="outcome-words-in-the-finding",
        ),
        pytest.param(
            setting(COMMENTS, [turn(HEAD, SETTLED_RETRY), review(HEAD, OPEN_FINDING)]),
            "the Settled line names 0 open findings, not one",
            id="settled-line-for-no-finding",
        ),
        pytest.param(
            setting(COMMENTS, [turn(HEAD, SETTLED_RETRY), review(HEAD, RETRY, RETRY)]),
            "the Settled line names 2 open findings, not one",
            id="settled-line-for-two-findings",
        ),
        pytest.param(
            setting(
                COMMENTS,
                [
                    turn(HEAD, "- token is logged: Settled."),
                    review(HEAD, OPEN_FINDING),
                ],
            ),
            "blocking finding still open",
            id="settled-with-no-evidence",
        ),
        pytest.param(
            setting(
                COMMENTS,
                [
                    turn(),
                    review(
                        HEAD,
                        "- issue (blocking): token. Open. Rejected by the developer, "
                        "I stand by it",
                    ),
                ],
            ),
            "blocking finding still open: token",
            id="open-wins-over-rejected",
        ),
        pytest.param(
            setting(
                COMMENTS,
                [
                    turn(),
                    review(
                        HEAD, "- issue (blocking): token. Open. Fixed in abc1234 for stdout only"
                    ),
                ],
            ),
            "blocking finding still open: token",
            id="open-wins-over-fixed",
        ),
        pytest.param(
            setting(
                COMMENTS,
                [
                    turn(),
                    review(
                        HEAD, "- issue (blocking): token. Open, see the log. #41 is a duplicate"
                    ),
                ],
            ),
            "blocking finding still open: token",
            id="open-wins-over-number",
        ),
        pytest.param(
            setting(COMMENTS, [turn(), review(HEAD, "- Issue (Blocking): lost. Open")]),
            "cannot read the line: - Issue (Blocking): lost. Open",
            id="capitals",
        ),
        pytest.param(
            setting(COMMENTS, [turn(), review(HEAD, "- issue (security, blocking): lost. Open")]),
            "cannot read the line: - issue (security, blocking): lost. Open",
            id="two-decorations",
        ),
        pytest.param(
            setting(COMMENTS, [turn(), review(HEAD, "- issue [blocking]: lost. Open")]),
            "cannot read the line: - issue [blocking]: lost. Open",
            id="square-brackets",
        ),
        pytest.param(
            setting(COMMENTS, [turn(), review(HEAD, "- **issue:** lost. Open")]),
            "cannot read the line: - **issue:** lost. Open",
            id="bold-label",
        ),
        pytest.param(
            setting(COMMENTS, [turn(), review(HEAD, "* issue (blocking): lost. Open")]),
            "cannot read the line: * issue (blocking): lost. Open",
            id="star-bullet",
        ),
        pytest.param(
            setting(COMMENTS, [turn(), review(HEAD, "- issue (blocking): lost. Fixed in part")]),
            "cannot read the line: - issue (blocking): lost. Fixed in part",
            id="no-commit",
        ),
        pytest.param(
            setting(COMMENTS, [turn(), review(HEAD, "- issue (blocking): lost")]),
            "cannot read the line: - issue (blocking): lost",
            id="no-outcome",
        ),
        pytest.param(
            setting(
                COMMENTS,
                [turn(), review(HEAD, "- issue (blocking): lost. Fixed in abc1234. Rejected, no")],
            ),
            "holds a second outcome, so reword it: - issue (blocking): lost.",
            id="two-outcomes",
        ),
        pytest.param(
            setting(COMMENTS, [turn(), comment(f"{review()['body']}".replace("0 f", "1 f"))]),
            "counts differ from its lines",
            id="header-counts-a-missing-line",
        ),
        pytest.param(
            setting(
                COMMENTS,
                [turn(), review(), comment("**Reviewer:** **Review of abc1234: 0 findings.**")],
            ),
            "cannot read the line: **Reviewer:** **Review of abc1234",
            id="second-review-with-a-short-commit",
        ),
        pytest.param(
            setting(COMMENTS, [turn(), review(), comment("Reviewer: token is logged. Open")]),
            "cannot read the line: Reviewer: token",
            id="lead-not-bold",
        ),
        pytest.param(
            setting(COMMENTS, [turn(), review(), comment("**Reviewer**: token is logged. Open")]),
            "cannot read the line: **Reviewer**: token",
            id="colon-not-bold",
        ),
        pytest.param(
            setting(COMMENTS, Pages([[turn()], [review(HEAD, OPEN_FINDING)]])),
            "blocking finding still open",
            id="review-on-a-later-page",
        ),
        pytest.param(
            also(
                setting(FILES, [{"filename": "docs/a.md", "previous_filename": "guards/x.py"}]),
                setting(COMMENTS, [turn()]),
            ),
            "no reviewer comment",
            id="file-moved-out-of-a-guarded-folder",
        ),
        pytest.param(
            also(
                setting(FILES, [{"filename": "docs/a.md", "previous_filename": "docs/AGENTS.md"}]),
                setting(COMMENTS, [turn()]),
            ),
            "no reviewer comment",
            id="file-agents-follow-renamed",
        ),
        pytest.param(also(revert, two_commits("t-root", 5)), None, id="revert-of-two-commits"),
        pytest.param(also(revert, two_commits("t-root", 4)), "paused", id="revert-of-a-squash"),
        pytest.param(also(revert, broken(merged=False)), "paused", id="revert-of-an-unmerged-pr"),
        pytest.param(
            also(revert, broken(base={"ref": "next"})), "paused", id="revert-on-another-branch"
        ),
        pytest.param(
            also(revert, setting(f"repos/o/r/commits/{BASE}", commit("t-base", PARENT, OLD))),
            "paused",
            id="revert-of-a-merge-commit",
        ),
        pytest.param(setting(PAUSES, [pause("main is broken")]), "paused", id="paused"),
        pytest.param(also(revert, setting(PAUSES, [pause(), pause()])), "paused", id="two-pauses"),
        pytest.param(
            also(revert, setting(PAUSES, [pause("#5 and #6 broke main")])),
            "paused",
            id="pause-names-two",
        ),
        pytest.param(
            also(revert, setting(PAUSES, [pause(association="NONE")])),
            "paused",
            id="outsider-pause-gives-no-exemption",
        ),
        pytest.param(
            also(revert, setting(f"repos/o/r/commits/{HEAD}", commit("t-other", BASE))),
            "paused",
            id="revert-that-is-not-exact",
        ),
        pytest.param(
            also(revert, setting(FILES, [{"filename": "guards/x.py"}])),
            "paused",
            id="revert-of-two-round-files",
        ),
        pytest.param(
            also(revert, setting("repos/o/r/commits/main", {"sha": OLD, **commit("t-base")})),
            "paused",
            id="revert-after-a-later-merge",
        ),
        pytest.param(setting(PULL, {**ready()[PULL], "draft": True}), "is a draft", id="draft"),
        pytest.param(
            setting(COMMENTS, [turn(), turn(), review()]),
            "more than one tech lead turn",
            id="two-tech-lead-turns",
        ),
        pytest.param(
            also(
                setting(COMMENTS, [turn(OLD), review(OLD)]),
                also(setting(compare(HEAD), ""), setting(compare(OLD), "")),
            ),
            "not the patch of head",
            id="empty-patch",
        ),
        pytest.param(
            setting(PULL, {**ready()[PULL], "state": "closed"}), "is not open", id="closed"
        ),
    ],
)
def test_each_condition(change: Change, missing: str | None) -> None:
    status, out, merged = run(change, "--check")

    assert merged == []
    if missing is None:
        assert (status, out) == (0, f"merge-pr: o/r#7 at {HEAD} is ready\n")
    else:
        assert status == 1
        assert missing in out


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(lambda answers: answers.pop(COMMENTS), id="unreadable-comments"),
        pytest.param(lambda answers: answers.pop(PAUSES), id="unreadable-issues"),
        pytest.param(setting(PULL, {"state": "open"}), id="answer-missing-a-field"),
        pytest.param(setting(FILES, []), id="file-list-cut-short"),
        pytest.param(
            setting("repos/o/r/git/trees/t-base", {"tree": [], "truncated": True}),
            id="tree-cut-short",
        ),
    ],
)
def test_stops_when_it_cannot_read_an_answer(change: Change) -> None:
    status, out, merged = run(change)

    assert (status, merged) == (1, [])
    assert out.startswith("merge-pr: stopped: ")


@pytest.mark.parametrize(
    ("failing", "message"),
    [
        pytest.param("config", "no record can be trusted", id="no-app-config"),
        pytest.param("git", "git patch-id --verbatim failed", id="patch-id-fails"),
        pytest.param("gh", "gh api repos/o/r/pulls/7: HTTP 500", id="gh-fails"),
    ],
)
def test_stops_when_a_tool_or_the_config_fails(
    failing: str, message: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if failing == "config":
        monkeypatch.setenv("AGENTIC_APP_CONFIG", str(tmp_path / "none.json"))
    else:
        tool = tmp_path / failing
        tool.write_text("#!/bin/sh\necho HTTP 500 >&2\nexit 1\n")
        tool.chmod(0o755)
        monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    # A commit other than the head needs `git patch-id` to compare.
    answers = ready() | {COMMENTS: [turn(OLD), review(OLD)]}
    merged: list[Sequence[str]] = []
    gh = merge_pr.run_gh if failing == "gh" else fake_gh(answers, merged)
    out = io.StringIO()

    status = merge_pr.main([URL], os.environ, out, gh)

    assert (status, merged) == (1, [])
    assert out.getvalue().startswith("merge-pr: stopped: ")
    assert message in out.getvalue()
