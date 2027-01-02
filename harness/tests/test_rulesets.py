import copy
import itertools
import json
import os
from pathlib import Path
from typing import Any

import pytest
from support import KIT_ROOT, load_script, run_script

SCRIPT = KIT_ROOT / "harness/rulesets.py"
RULESETS = load_script(SCRIPT)
ACTIONS = 15368
CHECK = {"context": "check", "integration_id": ACTIONS}
ACTOR = {"actor_id": 5}
DEPLOY = {"context": "deploy", "integration_id": ACTIONS}
PULL_REQUEST = {
    "required_approving_review_count": 0,
    "dismiss_stale_reviews_on_push": False,
    "require_code_owner_review": False,
    "require_last_push_approval": False,
    "required_review_thread_resolution": False,
    "allowed_merge_methods": ["rebase"],
}


def ruleset(
    name: str = "protect main",
    *,
    pull_request: dict[str, Any] | None = None,
    checks: tuple[dict[str, Any], ...] = (CHECK,),
    strict: bool = True,
    extra: tuple[str, ...] = (),
    bypass: tuple[dict[str, Any], ...] = (),
) -> dict[str, Any]:
    status = {
        "strict_required_status_checks_policy": strict,
        "required_status_checks": list(checks),
    }
    return {
        "name": name,
        "target": "branch",
        "enforcement": "active",
        "bypass_actors": list(bypass),
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "rules": [
            {"type": "deletion"},
            {"type": "non_fast_forward"},
            {"type": "pull_request", "parameters": PULL_REQUEST | (pull_request or {})},
            {"type": "required_status_checks", "parameters": status},
            *({"type": rule} for rule in extra),
        ],
    }


class FakeGitHub:
    """Repos with rulesets, whose active rules add up as GitHub's do."""

    def __init__(self, repos: dict[str, list[dict[str, Any]]]) -> None:
        ids = itertools.count(1)
        self.repos = {
            repo: {next(ids): copy.deepcopy(found) for found in rulesets}
            for repo, rulesets in repos.items()
        }
        self.ids = ids
        self.writes: list[tuple[str, str]] = []
        self.answers: dict[str, object] = {}
        self.admin = dict.fromkeys(repos, True)

    def __call__(self, path: str, method: str = "GET", body: object = None) -> object:
        key = path if method == "GET" else f"{path} {method}"
        if method == "POST":
            key = path
        if key in self.answers:
            answer = self.answers[key]
            if isinstance(answer, str):
                raise RULESETS.ApiError(answer)
            return answer

        route, _, _ = path.partition("?")
        _, owner, name, *rest = route.split("/")
        repo = f"{owner}/{name}"
        rulesets = self.repos[repo]
        if method != "GET":
            self.writes.append((method, path))
            key = int(rest[1]) if method == "PUT" else next(self.ids)
            rulesets[key] = copy.deepcopy(body)
            return {"id": key}

        match rest:
            case ["branches", "main", "protection"]:
                raise RULESETS.ApiError("gh: Branch not protected (HTTP 404)")
            case []:
                return {"default_branch": "main", "permissions": {"admin": self.admin[repo]}}
            case ["rules", "branches", "main"]:
                return [
                    rule | {"ruleset_id": key}
                    for key, found in rulesets.items()
                    if found["enforcement"] == "active"
                    for rule in found["rules"]
                ]
            case ["rulesets"]:
                return [{"id": key, "name": found["name"]} for key, found in rulesets.items()]
            case ["rulesets", key]:
                return copy.deepcopy(rulesets[int(key)])
            case ["pulls"]:
                return [{"head": {"sha": "abc"}}]
            case ["commits", ref, "check-runs"]:
                name = "deploy" if ref == "main" else "check"
                app = {"id": ACTIONS, "slug": "github-actions"}
                return {"check_runs": [{"name": name, "app": app}]}
        raise AssertionError(path)


def test_apply_sets_what_differs_keeps_what_is_stricter_and_then_changes_nothing(
    capsys: pytest.CaptureFixture[str],
) -> None:
    loose = ruleset(
        strict=False,
        checks=({"context": "check"},),
        bypass=(ACTOR,),
    )
    stricter = ruleset(
        pull_request={"require_code_owner_review": True, "required_reviewers": [{"id": 7}]},
        checks=(CHECK, {"context": "lint", "integration_id": ACTIONS}),
    )
    own = ruleset(
        RULESETS.NAME,
        strict=False,
        pull_request={"required_approving_review_count": 2},
        extra=("required_linear_history",),
    )
    github = FakeGitHub(
        {"o/empty": [], "o/loose": [loose], "o/strict": [stricter], "o/own": [own]}
    )
    repos = ["o/empty", "o/loose", "o/strict", "o/own"]

    assert RULESETS.main([*repos, "--check", "check", "--apply"], github) == 0

    output = capsys.readouterr().out
    assert "o/empty: no ruleset protects main" in output
    assert "o/loose: required checks with no pinned source: check" in output
    assert "o/loose: main does not need an up-to-date branch" in output
    assert (
        "o/strict: left alone, stricter than the standard:"
        " code owner review, required reviewers, also requires: lint"
    ) in output
    removed = 'o/loose: bypass actors to remove from ruleset 1 (protect main): [{"actor_id": 5}]'
    assert removed in output
    assert "o/loose: pin check to github-actions (app 15368)" in output
    assert not any("o/strict" in path for _, path in github.writes)
    (mine,) = github.repos["o/own"].values()
    assert {"type": "required_linear_history"} in mine["rules"]
    assert mine["rules"][2]["parameters"]["required_approving_review_count"] == 2
    assert mine["rules"][3]["parameters"]["strict_required_status_checks_policy"] is True
    kept = github.repos["o/loose"][1]
    assert kept["bypass_actors"] == []
    assert kept["rules"] == loose["rules"]

    first = len(github.writes)
    assert RULESETS.main([*repos, "--check", "check", "--apply"], github) == 0
    assert len(github.writes) == first
    assert "o/empty: matches" in capsys.readouterr().out

    assert RULESETS.main(["o/empty", "--approvals", "1", "--apply"], github) == 0
    (kept,) = github.repos["o/empty"].values()
    assert github.writes[-1][0] == "PUT"
    assert kept["rules"][2]["parameters"]["required_approving_review_count"] == 1
    assert kept["rules"][3]["parameters"]["required_status_checks"] == [
        {"context": "check", "integration_id": ACTIONS}
    ]


@pytest.mark.parametrize(
    ("rulesets", "arguments", "code", "line"),
    [
        pytest.param([ruleset()], [], 0, "o/r: matches", id="matching"),
        pytest.param([], [], 1, "o/r: no ruleset protects main", id="no-ruleset"),
        pytest.param(
            [ruleset(checks=())],
            [],
            1,
            "o/r: main requires no status check; require one in the ruleset",
            id="no-check-named",
        ),
        pytest.param(
            [ruleset(checks=())],
            [],
            1,
            "o/r: not changed: name a required check with --check;"
            " recent pull requests ran: check",
            id="no-check-named-blocks",
        ),
        pytest.param(
            [ruleset()],
            ["--check", "lint"],
            1,
            "o/r: not changed: no recent pull request ran lint, so it cannot be pinned",
            id="check-the-repo-does-not-run",
        ),
        pytest.param(
            [ruleset(checks=())],
            ["--check", "deploy"],
            1,
            "o/r: not changed: no recent pull request ran deploy, so it cannot be pinned",
            id="check-that-runs-only-on-main",
        ),
        pytest.param(
            [ruleset(checks=())],
            ["--check", "check"],
            1,
            "o/r: pin check to github-actions (app 15368)",
            id="dry-run-shows-the-pin",
        ),
        pytest.param(
            [ruleset(extra=("update",), bypass=(ACTOR,))],
            [],
            1,
            "o/r: not changed: ruleset 1 has bypass actors and holds update;"
            " emptying the list could stop every merge",
            id="bypass-of-a-restrict-updates-rule",
        ),
        pytest.param(
            [ruleset(strict=False, extra=("required_signatures",))],
            [],
            1,
            "o/r: not changed: signed commits are required, which rebase merges cannot meet",
            id="signed-commits",
        ),
        pytest.param(
            [ruleset(pull_request={"allowed_merge_methods": ["squash"]})],
            [],
            1,
            "o/r: not changed: a ruleset or repo setting forbids rebase merges",
            id="rebase-forbidden",
        ),
        pytest.param(
            [ruleset()],
            ["--approvals", "1"],
            1,
            "o/r: main requires 0 approvals, fewer than 1",
            id="approvals",
        ),
    ],
)
def test_dry_run_says_why_a_repo_differs_and_changes_nothing(
    rulesets: list[dict[str, Any]],
    arguments: list[str],
    code: int,
    line: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    github = FakeGitHub({"o/r": rulesets})

    assert RULESETS.main(["o/r", *arguments], github) == code

    assert any(found.startswith(line) for found in capsys.readouterr().out.splitlines())
    assert github.writes == []


HIDDEN = {key: value for key, value in ruleset().items() if key != "bypass_actors"}
LOOSE = [ruleset(strict=False)]
SERVER_ERROR = "gh: Server Error (HTTP 500)"
CLASSIC = "repos/o/b/branches/main/protection"
NO_REBASE = {
    "default_branch": "main",
    "permissions": {"admin": True},
    "allow_rebase_merge": False,
}
TWO_APPS = {
    "check_runs": [
        {"name": "check", "app": {"id": ACTIONS, "slug": "github-actions"}},
        {"name": "check", "app": {"id": 7, "slug": "other"}},
    ]
}


@pytest.mark.parametrize(
    ("rulesets", "admin", "answers", "lines", "written"),
    [
        pytest.param(
            [ruleset(pull_request={"required_approving_review_count": 2}, bypass=(ACTOR,))],
            True,
            {},
            [
                "o/b: not changed: ruleset 1 has bypass actors and needs"
                " 2 approvals (--approvals 2 requires them);"
            ],
            ["repos/o/a/rulesets"],
            id="bypass-of-required-approvals",
        ),
        pytest.param(
            [
                ruleset(
                    pull_request={
                        "require_code_owner_review": True,
                        "required_reviewers": [{"id": 7}],
                    },
                    bypass=(ACTOR,),
                )
            ],
            True,
            {},
            [
                "o/b: not changed: ruleset 1 has bypass actors and needs"
                " code owner review, required reviewers;"
            ],
            ["repos/o/a/rulesets"],
            id="bypass-of-a-named-reviewer",
        ),
        pytest.param(
            [ruleset(pull_request={"require_last_push_approval": True}, bypass=(ACTOR,))],
            True,
            {},
            ["o/b: not changed: ruleset 1 has bypass actors and needs last push approval;"],
            ["repos/o/a/rulesets"],
            id="bypass-of-last-push-approval",
        ),
        pytest.param(
            [ruleset()],
            True,
            {"repos/o/b": NO_REBASE},
            ["o/b: not changed: a ruleset or repo setting forbids rebase merges"],
            ["repos/o/a/rulesets"],
            id="matching-repo-forbids-rebase",
        ),
        pytest.param(
            [ruleset()],
            True,
            {CLASSIC: {"required_signatures": {"enabled": True}}},
            ["o/b: not changed: signed commits are required, which rebase merges cannot meet"],
            ["repos/o/a/rulesets"],
            id="matching-repo-with-classic-signed-commits",
        ),
        pytest.param(
            [ruleset(extra=("required_signatures",))],
            True,
            {},
            ["o/b: not changed: signed commits are required, which rebase merges cannot meet"],
            ["repos/o/a/rulesets"],
            id="matching-ruleset-with-signed-commits",
        ),
        pytest.param(
            LOOSE,
            False,
            {},
            ["o/b: this login has no Administration access"],
            [],
            id="no-permission",
        ),
        pytest.param(
            LOOSE,
            True,
            {"repos/o/b": "gh: Bad credentials (HTTP 401)"},
            ["o/b: cannot check access (gh: Bad credentials (HTTP 401))"],
            [],
            id="not-signed-in",
        ),
        pytest.param(
            LOOSE,
            True,
            {"repos/o/b/rules/branches/main?per_page=100": SERVER_ERROR},
            [f"o/b: stopped: {SERVER_ERROR}"],
            ["repos/o/a/rulesets"],
            id="unreadable-answer",
        ),
        pytest.param(
            LOOSE,
            True,
            {"repos/o/b/rulesets/1": HIDDEN},
            ["o/b: stopped: GitHub did not show the bypass actors of ruleset 1"],
            ["repos/o/a/rulesets"],
            id="hidden-bypass-actors",
        ),
        pytest.param(
            [ruleset(extra=("update",), bypass=(ACTOR,))],
            True,
            {},
            ["o/b: not changed: ruleset 1 has bypass actors and holds update"],
            ["repos/o/a/rulesets"],
            id="blocked-before-any-change",
        ),
        pytest.param(
            [ruleset(checks=(CHECK, DEPLOY), bypass=(ACTOR,))],
            True,
            {},
            ["o/b: not changed: no recent pull request ran deploy from app 15368"],
            ["repos/o/a/rulesets"],
            id="pinned-check-that-no-pull-request-runs",
        ),
        pytest.param(
            LOOSE,
            True,
            {CLASSIC: {"required_signatures": {"enabled": True}}},
            ["o/b: not changed: signed commits are required, which rebase merges cannot meet"],
            ["repos/o/a/rulesets"],
            id="classic-signed-commits",
        ),
        pytest.param(
            LOOSE,
            True,
            {CLASSIC: "gh: Not Found (HTTP 404)"},
            ["o/b: stopped: gh: Not Found (HTTP 404)"],
            ["repos/o/a/rulesets"],
            id="unreadable-classic-protection",
        ),
        pytest.param(
            LOOSE,
            True,
            {"repos/o/b": NO_REBASE},
            ["o/b: not changed: a ruleset or repo setting forbids rebase merges"],
            ["repos/o/a/rulesets"],
            id="repo-forbids-rebase",
        ),
        pytest.param(
            [ruleset(checks=())],
            True,
            {"repos/o/b/commits/abc/check-runs?per_page=100": TWO_APPS},
            ["o/b: not changed: check runs from several apps; pin it by hand"],
            ["repos/o/a/rulesets"],
            id="check-from-several-apps",
        ),
        # GitHub accepts the write, and the branch still differs.
        pytest.param(
            LOOSE,
            True,
            {"repos/o/b/rulesets": {}},
            [
                "o/b: main does not need an up-to-date branch (still, after the change)",
                "rulesets: checked 2: 0 match, 1 changed (o/a), 0 differ,"
                " 1 partly changed (o/b), 0 failed (applied)",
            ],
            ["repos/o/a/rulesets"],
            id="still-differs-after-the-change",
        ),
        pytest.param(
            LOOSE,
            True,
            {"repos/o/b/rulesets": SERVER_ERROR},
            [f"o/b: partly changed: {SERVER_ERROR}"],
            ["repos/o/a/rulesets"],
            id="first-write-server-error",
        ),
        pytest.param(
            [ruleset(RULESETS.NAME) | {"enforcement": "disabled"}],
            True,
            {},
            ["o/b: stopped: ruleset 'agent-safeguards standard' is not in force on main"],
            ["repos/o/a/rulesets"],
            id="own-ruleset-switched-off",
        ),
        pytest.param(
            [ruleset(strict=False, bypass=(ACTOR,))],
            True,
            {"repos/o/b/rulesets": SERVER_ERROR},
            [
                f"o/b: partly changed: {SERVER_ERROR}",
                "rulesets: checked 2: 0 match, 1 changed (o/a), 0 differ,"
                " 1 partly changed (o/b), 0 failed (applied)",
            ],
            ["repos/o/a/rulesets", "repos/o/b/rulesets/1"],
            id="second-write-fails",
        ),
        pytest.param(
            [ruleset(strict=False, bypass=(ACTOR,))],
            True,
            {"repos/o/b/rulesets/1 PUT": "gh: Validation Failed (HTTP 422)"},
            ["o/b: stopped: gh: Validation Failed (HTTP 422)"],
            ["repos/o/a/rulesets"],
            id="first-write-refused",
        ),
    ],
)
def test_apply_fails_closed(
    rulesets: list[dict[str, Any]],
    admin: bool,
    answers: dict[str, object],
    lines: list[str],
    written: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    github = FakeGitHub({"o/a": [], "o/b": rulesets})
    github.admin["o/b"] = admin
    github.answers = answers

    assert RULESETS.main(["o/a", "o/b", "--check", "check", "--apply"], github) == 1

    output = capsys.readouterr().out.splitlines()
    for line in lines:
        assert any(found.startswith(line) for found in output), output
    assert [found for _, found in github.writes] == written


def test_the_script_reads_through_the_gh_it_is_given(tmp_path: Path) -> None:
    gh = tmp_path / "gh"
    repo = {"default_branch": "main", "permissions": {"admin": False}}
    (tmp_path / "repo.json").write_text(json.dumps(repo))
    (tmp_path / "runs.json").write_text(json.dumps({"check_runs": []}))
    gh.write_text(
        "#!/bin/sh\n"
        'case "$2" in\n'
        f'    repos/o/r) cat "{tmp_path}/repo.json" ;;\n'
        f'    *check-runs*) cat "{tmp_path}/runs.json" ;;\n'
        '    */protection) echo "gh: Branch not protected (HTTP 404)" >&2; exit 1 ;;\n'
        '    *) echo "[]" ;;\n'
        "esac\n"
    )
    gh.chmod(0o755)

    result = run_script(
        SCRIPT, "o/r", "--gh", str(gh), cwd=tmp_path, env={"PATH": os.environ["PATH"]}
    )

    assert result.returncode == 1
    assert "o/r: no ruleset protects main" in result.stdout
    assert result.stdout.splitlines()[-1] == (
        "rulesets: checked 1: 0 match, 0 changed, 1 differ (o/r),"
        " 0 partly changed, 0 failed (dry run, nothing changed)"
    )
