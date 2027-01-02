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
    checks: tuple[dict[str, Any], ...] = ({"context": "check", "integration_id": ACTIONS},),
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
        if path in self.answers:
            answer = self.answers[path]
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
            case ["commits", _, "check-runs"]:
                return {"check_runs": [{"name": "check", "app": {"id": ACTIONS}}]}
        raise AssertionError(path)


def test_apply_sets_what_differs_keeps_what_is_stricter_and_then_changes_nothing(
    capsys: pytest.CaptureFixture[str],
) -> None:
    loose = ruleset(
        strict=False,
        checks=({"context": "check"},),
        pull_request={"required_approving_review_count": 1, "allowed_merge_methods": ["rebase"]},
        bypass=({"actor_id": 5},),
    )
    stricter = ruleset(pull_request={"require_code_owner_review": True})
    github = FakeGitHub({"o/empty": [], "o/loose": [loose], "o/strict": [stricter]})
    repos = ["o/empty", "o/loose", "o/strict"]

    assert RULESETS.main([*repos, "--check", "check", "--apply"], github) == 0

    output = capsys.readouterr().out
    assert "o/empty: no ruleset protects main" in output
    assert "o/loose: required checks with no pinned source: check" in output
    assert "o/loose: main does not need an up-to-date branch" in output
    assert "o/strict: left alone, stricter than the standard: code owner review" in output
    assert not any("o/strict" in path for _, path in github.writes)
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
            "o/r: not changed: name a required check with --check; the repo runs: check",
            id="no-check-named-blocks",
        ),
        pytest.param(
            [ruleset()],
            ["--check", "lint"],
            1,
            "o/r: not changed: no recent run of lint to pin it to",
            id="check-the-repo-does-not-run",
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


@pytest.mark.parametrize(
    ("admin", "path", "answer", "line", "written"),
    [
        pytest.param(
            False,
            None,
            None,
            "o/b: this login has no Administration access",
            [],
            id="no-permission",
        ),
        pytest.param(
            True,
            "repos/o/b",
            "gh: Bad credentials (HTTP 401)",
            "o/b: cannot check access (gh: Bad credentials (HTTP 401))",
            [],
            id="not-signed-in",
        ),
        pytest.param(
            True,
            "repos/o/b/rules/branches/main?per_page=100",
            "gh: Server Error (HTTP 500)",
            "o/b: stopped: gh: Server Error (HTTP 500)",
            ["repos/o/a/rulesets"],
            id="unreadable-answer",
        ),
        pytest.param(
            True,
            "repos/o/b/rulesets/1",
            HIDDEN,
            "o/b: stopped: GitHub did not show the bypass actors of ruleset 1",
            ["repos/o/a/rulesets"],
            id="hidden-bypass-actors",
        ),
    ],
)
def test_apply_fails_closed(
    admin: bool,
    path: str | None,
    answer: object,
    line: str,
    written: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    github = FakeGitHub({"o/a": [], "o/b": [ruleset(strict=False)]})
    github.admin["o/b"] = admin
    if path:
        github.answers[path] = answer

    assert RULESETS.main(["o/a", "o/b", "--check", "check", "--apply"], github) == 1

    assert any(found.startswith(line) for found in capsys.readouterr().out.splitlines())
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
        "rulesets: checked 1: 0 match, 0 changed, 1 differ (o/r), 0 failed"
        " (dry run, nothing changed)"
    )
