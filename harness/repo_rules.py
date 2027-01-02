"""Read and judge the rules on a repo's default branch."""

import json
import subprocess
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any

# More rules than one page holds would hide some from the checks.
RULES_PAGE = 100


class ApiError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        status = message.rpartition("(HTTP ")[2].partition(")")[0]
        self.status = int(status) if status.isdigit() else None


class TooManyRulesError(ApiError):
    def __init__(self, branch: str) -> None:
        super().__init__(f"{branch} has {RULES_PAGE} or more rules, more than can be read")
        self.branch = branch


type Json = dict[str, Any] | list[Any]
type Api = Callable[..., Json]


def gh_api(path: str, method: str = "GET", body: object = None, *, gh: str = "gh") -> Json:
    command = [gh, "api", path]
    if method != "GET":
        command += ["--method", method, "--input", "-"]
    sent = None if body is None else json.dumps(body)
    try:
        result = subprocess.run(  # noqa: S603
            command, input=sent, capture_output=True, text=True, check=False
        )
    except OSError as error:
        raise ApiError(f"cannot run {gh} ({error})") from error
    if result.returncode != 0:
        raise ApiError(f"gh api {path}: {result.stderr.strip()}")
    return json.loads(result.stdout)


def default_branch_rules(api: Api, repo: str) -> tuple[str, list[Any]]:
    branch = api(f"repos/{repo}")["default_branch"]
    rules = api(f"repos/{repo}/rules/branches/{branch}?per_page={RULES_PAGE}")
    if len(rules) >= RULES_PAGE:
        raise TooManyRulesError(branch)
    return branch, rules


def rulesets_behind(api: Api, repo: str, rules: Sequence[Any]) -> dict[int, Any]:
    ids = sorted({rule["ruleset_id"] for rule in rules})
    return {ruleset_id: api(f"repos/{repo}/rulesets/{ruleset_id}") for ruleset_id in ids}


def required_checks(rules: Sequence[Any]) -> list[Any]:
    return [
        check
        for rule in rules
        if rule["type"] == "required_status_checks"
        for check in rule["parameters"]["required_status_checks"]
    ]


def unpinned_checks(rules: Sequence[Any]) -> list[str]:
    checks = required_checks(rules)
    # Rules add up, so one pinned entry holds its check to that source.
    pinned = {check["context"] for check in checks if check.get("integration_id")}
    return list(dict.fromkeys(c["context"] for c in checks if c["context"] not in pinned))


def rule_problems(
    repo: str, branch: str, rules: Sequence[Any], rulesets: Mapping[int, Any]
) -> Iterator[str]:
    if not rules:
        yield f"{repo}: no ruleset protects {branch}; add one in the repo settings"
        return

    for ruleset_id, ruleset in rulesets.items():
        if ruleset.get("bypass_actors"):
            yield f"{repo}: ruleset {ruleset_id} has bypass actors; remove them"

    if not any(rule["type"] == "pull_request" for rule in rules):
        yield f"{repo}: {branch} needs no pull request; require one in the ruleset"

    if not required_checks(rules):
        yield f"{repo}: {branch} requires no status check; require one in the ruleset"

    if unpinned := unpinned_checks(rules):
        yield f"{repo}: required checks with no pinned source: {', '.join(unpinned)}"
