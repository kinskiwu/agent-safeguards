#!/usr/bin/env python3
"""Compare repos with the standard ruleset, and set it with --apply."""

import argparse
import functools
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import repo_rules
from repo_rules import RULES_PAGE, Api, ApiError

# Rulesets add up and the strictest rule wins: adding one never loosens.
NAME = "agent-safeguards standard"
READ_ERRORS = (ApiError, AttributeError, KeyError, TypeError, ValueError)
PLAIN_RULES = {"deletion": "deletion", "non_fast_forward": "force pushes"}
STANDARD_RULES = {*PLAIN_RULES, "pull_request", "required_status_checks"}
REVIEW_FLAGS = {
    "dismiss_stale_reviews_on_push": "stale reviews dismissed",
    "require_code_owner_review": "code owner review",
    "require_last_push_approval": "last push approval",
    "required_review_thread_resolution": "resolved review threads",
}
NO_REVIEW = {"required_approving_review_count": 0, **dict.fromkeys(REVIEW_FLAGS, False)}
MERGE_METHODS = frozenset({"merge", "squash", "rebase"})
SENT_FIELDS = ("name", "target", "enforcement", "conditions", "rules")
RECENT_PULLS = 10
SHIM_HINT = "; if gh is the agents' shim, pass --gh with the path of the gh it wraps"


@dataclass(frozen=True)
class Standard:
    checks: tuple[str, ...]
    approvals: int


@dataclass(frozen=True)
class Found:
    settings: dict[str, Any]
    branch: str
    rules: list[Any]
    rulesets: dict[int, Any]


@dataclass(frozen=True)
class Write:
    method: str
    path: str
    body: dict[str, Any]


class Outcome(StrEnum):
    MATCH = "match"
    CHANGED = "changed"
    DIFFER = "differ"
    PARTLY = "partly changed"
    FAILED = "failed"


def read(api: Api, repo: str) -> Found:
    settings = api(f"repos/{repo}")
    branch, rules = repo_rules.default_branch_rules(api, repo)
    return Found(settings, branch, rules, repo_rules.rulesets_behind(api, repo, rules))


def classic_protection_signs(api: Api, repo: str, branch: str) -> bool:
    """Return whether classic branch protection needs signed commits."""
    try:
        protection = api(f"repos/{repo}/branches/{branch}/protection")
    except ApiError as error:
        # The docs name no 404 body; this one means unprotected.
        if error.status == 404 and "Branch not protected" in str(error):
            return False
        raise
    return protection["required_signatures"]["enabled"]


def pull_requests(found: Found) -> list[dict[str, Any]]:
    return [rule["parameters"] for rule in found.rules if rule["type"] == "pull_request"]


def approvals(found: Found) -> int:
    counts = [parameters["required_approving_review_count"] for parameters in pull_requests(found)]
    return max(counts, default=0)


def merge_methods(found: Found) -> frozenset[str]:
    methods = MERGE_METHODS
    for parameters in pull_requests(found):
        methods &= frozenset(parameters.get("allowed_merge_methods", MERGE_METHODS))
    return methods


def contexts(found: Found) -> list[str]:
    return [check["context"] for check in repo_rules.required_checks(found.rules)]


def up_to_date(found: Found) -> bool:
    return any(
        rule["parameters"]["strict_required_status_checks_policy"]
        for rule in found.rules
        if rule["type"] == "required_status_checks"
    )


def differences(repo: str, found: Found, standard: Standard) -> list[str]:
    reasons = list(repo_rules.rule_problems(repo, found.branch, found.rules, found.rulesets))
    if not found.rules:
        return reasons

    types = {rule["type"] for rule in found.rules}
    reasons += [
        f"{repo}: {found.branch} allows {action}"
        for rule, action in PLAIN_RULES.items()
        if rule not in types
    ]
    if pull_requests(found) and merge_methods(found) != {"rebase"}:
        reasons.append(f"{repo}: {found.branch} allows merges other than rebase")
    if (count := approvals(found)) < standard.approvals:
        reasons.append(
            f"{repo}: {found.branch} requires {count} approvals, fewer than {standard.approvals}"
        )
    if contexts(found) and not up_to_date(found):
        reasons.append(f"{repo}: {found.branch} does not need an up-to-date branch")
    if missing := [name for name in standard.checks if name not in contexts(found)]:
        reasons.append(f"{repo}: {found.branch} does not require: {', '.join(missing)}")
    return reasons


def stricter(found: Found, standard: Standard) -> list[str]:
    extras = []
    if (count := approvals(found)) > standard.approvals:
        extras.append(f"required approvals: {count}")
    extras += [
        label
        for flag, label in REVIEW_FLAGS.items()
        if any(parameters.get(flag) for parameters in pull_requests(found))
    ]
    if any(parameters.get("required_reviewers") for parameters in pull_requests(found)):
        extras.append("required reviewers")
    # Without --check no check is named, so none counts as extra.
    beyond = [name for name in dict.fromkeys(contexts(found)) if name not in standard.checks]
    if standard.checks and beyond:
        extras.append(f"also requires: {', '.join(beyond)}")
    extras += sorted({rule["type"] for rule in found.rules} - STANDARD_RULES)
    return extras


def empties_bypass(found: Found) -> bool:
    return any(ruleset["bypass_actors"] for ruleset in found.rulesets.values())


def review_demands(ruleset: dict[str, Any], standard: Standard) -> list[str]:
    """Name the reviews the ruleset asks for beyond the standard."""
    demands = []
    for rule in ruleset["rules"]:
        if rule["type"] != "pull_request":
            continue
        parameters = rule["parameters"]
        if (count := parameters["required_approving_review_count"]) > standard.approvals:
            demands.append(f"{count} approvals (--approvals {count} requires them)")
        if parameters.get("require_code_owner_review"):
            demands.append("code owner review")
        if parameters.get("require_last_push_approval"):
            demands.append("last push approval")
        if parameters.get("required_reviewers"):
            demands.append("required reviewers")
    return demands


def unpinned(found: Found, standard: Standard) -> list[str]:
    checks = repo_rules.required_checks(found.rules)
    pinned = {check["context"] for check in checks if check.get("integration_id")}
    needed = dict.fromkeys([*contexts(found), *standard.checks])
    return [name for name in needed if name not in pinned]


def check_sources(api: Api, repo: str) -> dict[str, dict[int, str]]:
    """Map each check run on a pull request to the apps that ran it."""
    query = f"state=all&sort=updated&direction=desc&per_page={RECENT_PULLS}"
    sources: dict[str, dict[int, str]] = {}
    # A check that runs on main alone would block every merge.
    for pull in api(f"repos/{repo}/pulls?{query}"):
        ref = pull["head"]["sha"]
        for run in api(f"repos/{repo}/commits/{ref}/check-runs?per_page=100")["check_runs"]:
            sources.setdefault(run["name"], {})[run["app"]["id"]] = run["app"]["slug"]
    return sources


def blockers(
    found: Found, standard: Standard, sources: dict[str, dict[int, str]], classic_signs: bool
) -> list[str]:
    """Say why setting it would take a guess or stop every merge."""
    reasons = []
    if found.settings.get("allow_rebase_merge") is False or "rebase" not in merge_methods(found):
        reasons.append("a ruleset or repo setting forbids rebase merges")
    # GitHub rebases without signing, so the two cannot both hold.
    if classic_signs or any(rule["type"] == "required_signatures" for rule in found.rules):
        reasons.append("signed commits are required, which rebase merges cannot meet")
    for ruleset_id, ruleset in found.rulesets.items():
        beyond = sorted({rule["type"] for rule in ruleset["rules"]} - STANDARD_RULES)
        if ruleset["bypass_actors"] and beyond:
            reasons.append(
                f"ruleset {ruleset_id} has bypass actors and holds {', '.join(beyond)};"
                " emptying the list could stop every merge"
            )
        if ruleset["bypass_actors"] and (demands := review_demands(ruleset, standard)):
            reasons.append(
                f"ruleset {ruleset_id} has bypass actors and needs {', '.join(demands)};"
                " emptying the list could stop every merge"
            )
    # With no bypass, a required check nothing runs stops every merge.
    if empties_bypass(found):
        reasons += [
            f"no recent pull request ran {check['context']} from app {app};"
            " emptying the bypass list could stop every merge"
            for check in repo_rules.required_checks(found.rules)
            if (app := check.get("integration_id"))
            and app not in sources.get(check["context"], {})
        ]
    if not contexts(found) and not standard.checks:
        running = ", ".join(sorted(sources)) or "none"
        reasons.append(f"name a required check with --check; recent pull requests ran: {running}")
    for name in unpinned(found, standard):
        match len(sources.get(name, ())):
            case 0:
                reasons.append(f"no recent pull request ran {name}, so it cannot be pinned")
            case 1:
                pass
            case _:
                reasons.append(f"{name} runs from several apps; pin it by hand")
    return reasons


def standard_ruleset(
    current: dict[str, Any], checks: set[tuple[str, int]], minimum_approvals: int
) -> dict[str, Any]:
    """Add the standard to the rules, dropping no requirement."""
    rules = {rule["type"]: rule for rule in current["rules"]}
    for plain in PLAIN_RULES:
        rules.setdefault(plain, {"type": plain})

    review = NO_REVIEW | rules.get("pull_request", {}).get("parameters", {})
    review["required_approving_review_count"] = max(
        review["required_approving_review_count"], minimum_approvals
    )
    review["allowed_merge_methods"] = ["rebase"]
    rules["pull_request"] = {"type": "pull_request", "parameters": review}

    status = rules.get("required_status_checks", {}).get("parameters", {})
    pinned_names = {name for name, _ in checks}
    required = [
        check
        for check in status.get("required_status_checks", [])
        if check["context"] not in pinned_names
    ]
    required += [{"context": name, "integration_id": app} for name, app in sorted(checks)]
    rules["required_status_checks"] = {
        "type": "required_status_checks",
        "parameters": status
        | {"strict_required_status_checks_policy": True, "required_status_checks": required},
    }

    include = current["conditions"]["ref_name"]["include"]
    return {
        "name": NAME,
        "target": "branch",
        "enforcement": "active",
        "bypass_actors": [],
        "conditions": {
            "ref_name": {"include": sorted({*include, "~DEFAULT_BRANCH"}), "exclude": []}
        },
        "rules": list(rules.values()),
    }


def planned_writes(
    api: Api, repo: str, found: Found, standard: Standard, sources: dict[str, dict[int, str]]
) -> list[Write]:
    writes = [
        Write(
            "PUT",
            f"repos/{repo}/rulesets/{ruleset_id}",
            {field: ruleset[field] for field in SENT_FIELDS} | {"bypass_actors": []},
        )
        for ruleset_id, ruleset in found.rulesets.items()
        if ruleset["bypass_actors"] and ruleset["name"] != NAME
    ]
    own_bypass = any(r["bypass_actors"] and r["name"] == NAME for r in found.rulesets.values())
    # Without its rulesets, only what the rules themselves lack is left.
    if not own_bypass and not differences(repo, replace(found, rulesets={}), standard):
        return writes

    listed = api(f"repos/{repo}/rulesets?includes_parents=false&per_page={RULES_PAGE}")
    existing = next((ruleset["id"] for ruleset in listed if ruleset["name"] == NAME), None)
    path = f"repos/{repo}/rulesets"
    method = "POST"
    current = {"conditions": {"ref_name": {"include": []}}, "rules": []}
    if existing is not None:
        # Rules not in force were never checked and could stop merges.
        if existing not in found.rulesets:
            raise ApiError(
                f"ruleset '{NAME}' is not in force on {found.branch}; enable or delete it"
            )
        path, method, current = f"{path}/{existing}", "PUT", found.rulesets[existing]

    checks = {
        (check["context"], check["integration_id"])
        for check in repo_rules.required_checks(found.rules)
        if check.get("integration_id")
    }
    checks |= {(name, app) for name in unpinned(found, standard) for app in sources[name]}
    return [*writes, Write(method, path, standard_ruleset(current, checks, standard.approvals))]


def apply_writes(api: Api, repo: str, writes: Sequence[Write], standard: Standard) -> Outcome:
    sent = 0
    try:
        for write in writes:
            api(write.path, write.method, write.body)
            sent += 1
        left = differences(repo, read(api, repo), standard)
    except READ_ERRORS as error:
        # Only a refused first write is sure to have changed nothing.
        status = getattr(error, "status", None)
        if not sent and status is not None and status < 500:
            raise
        print(f"{repo}: partly changed: {error}")
        return Outcome.PARTLY

    for reason in left:
        print(f"{reason} (still, after the change)")
    if left:
        return Outcome.PARTLY
    print(f"{repo}: changed to the standard")
    return Outcome.CHANGED


def handle(api: Api, repo: str, standard: Standard, apply: bool) -> Outcome:
    found = read(api, repo)
    reasons = differences(repo, found, standard)
    for reason in reasons:
        print(reason)
    if extras := stricter(found, standard):
        print(f"{repo}: left alone, stricter than the standard: {', '.join(extras)}")

    # GitHub leaves the field out for a login that may not see it.
    for ruleset_id, ruleset in found.rulesets.items():
        if "bypass_actors" not in ruleset:
            raise ApiError(f"GitHub did not show the bypass actors of ruleset {ruleset_id}")

    # Printed before any write, so the owner can put them back.
    for ruleset_id, ruleset in found.rulesets.items():
        if actors := ruleset["bypass_actors"]:
            where = f"ruleset {ruleset_id} ({ruleset['name']})"
            print(f"{repo}: bypass actors to remove from {where}: {json.dumps(actors)}")

    needs_sources = not contexts(found) or unpinned(found, standard) or empties_bypass(found)
    sources = check_sources(api, repo) if needs_sources else {}
    classic_signs = classic_protection_signs(api, repo, found.branch)
    if blocked := blockers(found, standard, sources, classic_signs):
        for reason in blocked:
            print(f"{repo}: not changed: {reason}")
        return Outcome.DIFFER

    # After the blockers: a repo no merge can reach does not match.
    if not reasons:
        print(f"{repo}: matches")
        return Outcome.MATCH

    for name in unpinned(found, standard):
        for app_id, app in sources[name].items():
            print(f"{repo}: pin {name} to {app} (app {app_id})")
    if not apply:
        return Outcome.DIFFER

    writes = planned_writes(api, repo, found, standard, sources)
    return apply_writes(api, repo, writes, standard)


def access_refusals(api: Api, repos: Sequence[str]) -> list[str]:
    refusals = []
    for repo in repos:
        try:
            if api(f"repos/{repo}")["permissions"]["admin"] is not True:
                refusals.append(f"{repo}: this login has no Administration access{SHIM_HINT}")
        except READ_ERRORS as error:
            refusals.append(f"{repo}: cannot check access ({error})")
    return refusals


def repo_name(value: str) -> str:
    owner, _, name = value.partition("/")
    if not owner or not name or any(mark in name for mark in "/?#"):
        raise argparse.ArgumentTypeError(f"{value!r} is not OWNER/REPO")
    return value


def summary(results: dict[str, Outcome], apply: bool) -> str:
    counts = []
    for outcome in Outcome:
        repos = [repo for repo, found in results.items() if found is outcome]
        named = f" ({', '.join(repos)})" if repos and outcome is not Outcome.MATCH else ""
        counts.append(f"{len(repos)} {outcome}{named}")
    mode = "applied" if apply else "dry run, nothing changed"
    return f"rulesets: checked {len(results)}: {', '.join(counts)} ({mode})"


def main(argv: Sequence[str], api: Api | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repos", nargs="+", type=repo_name, metavar="OWNER/REPO")
    parser.add_argument("--apply", action="store_true", help="set the standard; needs admin")
    parser.add_argument(
        "--check",
        action="append",
        default=[],
        help="a status check every named repo must require; repeatable",
    )
    parser.add_argument("--approvals", type=int, default=0, help="the fewest approvals to require")
    parser.add_argument("--gh", default="gh", help="the gh to run, signed in as the owner")
    arguments = parser.parse_args(argv)
    api = api or functools.partial(repo_rules.gh_api, gh=arguments.gh)
    standard = Standard(tuple(dict.fromkeys(arguments.check)), arguments.approvals)
    repos = list(dict.fromkeys(arguments.repos))

    if arguments.apply and (refusals := access_refusals(api, repos)):
        print("\n".join(refusals))
        print(f"rulesets: access check failed for {len(refusals)} repos; nothing changed")
        return 1

    results = {}
    for repo in repos:
        try:
            results[repo] = handle(api, repo, standard, arguments.apply)
        except READ_ERRORS as error:
            print(f"{repo}: stopped: {error}")
            results[repo] = Outcome.FAILED

    print(summary(results, arguments.apply))
    return 0 if set(results.values()) <= {Outcome.MATCH, Outcome.CHANGED} else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
