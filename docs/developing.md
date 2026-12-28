# Developing the kit

How to set up a clone, change the kit, run the skill evals and release. [AGENTS.md](../AGENTS.md) and the [`conventions`](../skills/conventions/SKILL.md) skill are the source of truth for changes. The kit is public so that other repositories can pin it.

## Setup

```bash
mise install
uv sync --locked
uv run pre-commit install
mise exec -- just check
```

`just check` is the required gate before every push. CI also runs `private-data-scan` beside `check`. It is the only job that holds the denylist.

[How it works](how-it-works.md#where-each-part-lives) maps the folders.

## Tools

| Area | Tools |
|---|---|
| Runtime | Python 3.14, with only the standard library in anything a repository runs |
| Harnesses | Claude Code, Codex |
| CI and pins | GitHub Actions, pre-commit, Renovate |
| Development | uv, Ruff, pytest, just, mise |

## Workflow

Open an issue before editing and make one core change per feature branch and pull request, as `conventions` defines it: one outcome that works and can be tested. Open the pull request as a draft and pass CI. Then follow the `conventions` PR flow.

Two identities take part. The author App writes and only the owner approves. The `main` ruleset needs a pull request and the `check` and `private-data-scan` jobs, and requires no approval. It allows only rebase merges and has no bypass actors.

An agent merges only after the owner approves the pull request, or under a standing permission the owner wrote. `AGENTS.md` grants one for a simple release pull request. The ruleset requires no approval, so GitHub enforces the checks but not the owner's approval.

Put a check, guard, eval, `ci/` or `lib/` change in a pull request of its own, with only the Markdown docs that describe it. `gate-change` enforces this, because the kit config protects `guards/`, `checks/`, `ci/`, `evals/` and `lib/`.

## Skill evals

Each skill the kit wrote has a suite in `evals/<skill>/evals.json` and a committed result in `evals/<skill>/result.json`. Vendored skills, the ones with an `UPSTREAM` file, are exempt.

`skills-lint` fails when:

- the skill does not beat the no-skill baseline on Claude Code or on Codex;
- the result records a provider error, or a delta its arms' pass rates do not give;
- the skill folder or suite holds a symlink, because the hash reads files only.

A missing result, or one whose hash no longer matches the skill folder and suite, only warns. `skills-lint --release` fails it. CI only compares hashes, so it needs no secret.

A skill pull request needs no eval run. Before a release, run the evals on your own machine for each skill `skills-lint --release` names:

```bash
uv run --locked python evals/run.py <skill> [<skill> ...]
```

The runner needs Node 22.22 or newer, a Claude Code login and a Codex login (`codex login`). It reads no API key.

What a run does:

- It turns the suite into a promptfoo config. The promptfoo version, the SDKs and the models are pinned in `evals/run.py`.
- It runs four arms: Claude Code and Codex, each with and without the skill. Each case runs once per arm.
- It reuses the last result's without-skill arms while the suite and the runner are unchanged.
- It runs one agent call at a time per promptfoo process, up to four at once, and at most one of them a Codex call.
- The result lists each arm's failed expectations as case and position: `4.5` is the fifth expectation of case 4.
- A run that stops early or has a provider error writes no result.

What limits its cost, in API-equivalent dollars:

| Limit | Amount |
|---|---|
| Each Claude agent call, as an SDK budget | $0.75 |
| Each Codex call, as a reservation, because its promptfoo provider has no spend cap | $0.75 |
| Each grader call, as an SDK budget | $0.25 for `conventions`, $0.10 for every other skill |
| Each skill's run | $50 for `conventions`, $5 for every other skill |

- A `conventions` run has 56 calls, or 28 when it reuses the without-skill arms.
- Before a call starts, the runner reserves its agent budget or Codex reservation plus twice each grader call's budget. The grader budget is doubled because grader input is priced at Sonnet 5.5's 1-hour cache-write rate.
- A grader call's cost depends mainly on the workspace `evals/show-workspace.js` passes it: up to 20,000 characters of each file, adding files until past 60,000 in all.
- The runner starts no call whose reservation would take the run past the cap. It stops after any call that costs more than its reservation or reports no cost.
- The SDK lets the response that reaches a budget complete, so a call can pass its budget by that response. A run passes its cap by at most one Codex call's overspend plus the last response of a Claude call at its budget.
- The stop message says whether the run stayed within the cap.

If a skill does not beat its baseline on a harness, report the result to the owner. Do not tune the skill or its suite just to make it pass.

## Learn from a guard miss or false block

A miss is an unsafe command a guard allowed. A false block is a safe command a guard blocked. Record each one as a case before fixing it:

```bash
guards/learn-case <guard> '<command text>' --blocks   # a miss: the guard should block it
guards/learn-case <guard> '<command text>' --allows   # a false block: the guard should allow it
```

The command runs the guard on the text in the current directory and prints today's decision. The saved case runs in a plain test repo, so a `no-main-push` decision that depends on your repo's config can differ. It then appends a `bash(...)` case to `LEARNED_CASES` in [`guards/tests/cases.py`](../guards/tests/cases.py). It refuses an unknown guard and a guard and command that already have a case.

`just test` now fails on that case until the guard decides the other way. Commit the failing case first, then the fix. A guard fix goes in a pull request of its own. Keep the case afterwards, because a known-bad case is never deleted.

Only the owner runs `guards/learn-case`, on a command from a real session; `harness/mine-sessions --candidates` proposes them. The [threat model](threat-model.md#reporting-a-miss-or-a-false-block) says why a guard changes only on such a case.

Two things are not built, because the cases already carry what they would add:

- A log of block events cannot see a miss, and cannot tell a false block from a correct one. It would also add a write path to a guard that must fail closed.
- Release notes come from the fix pull requests, as [Release](#release) describes. `CHANGELOG.md` is a gate file, so a case never edits it.

### Find false blocks in past sessions

[`harness/mine-sessions`](../harness/mine-sessions) reads Claude Code transcripts and Codex session logs. It counts guard blocks, skill loads and CI failures. It reads only sessions from repos that `~/.config/agent-safeguards/learn.toml` lists by folder name:

```toml
include = ["agent-safeguards", "my-app"]
```

With no file it collects nothing, and a session in any other repo leaves no record.

```bash
harness/mine-sessions --since 2026-12-01
harness/mine-sessions --since 2026-12-01 --candidates
```

The first prints blocks by guard and reason code, and each guard's unjudged share: blocks the guard could not read or crashed on. The second also prints a `guards/learn-case ... --allows` command for each unjudged block. Records go to `~/.local/state/agent-safeguards/` with mode 0600, never into a repo.

Rewrite each candidate in a generic form before running it, with no private project, person, host or path, because `cases.py` is public.

The `retro` skill runs `mine-sessions` and reads its summary instead of raw session logs.

## Release

Before the release pull request, run `python3 checks/skills-lint/check --release`. For each missing or stale result it names, run the evals and commit the new results in their own pull request. The README quotes the `conventions` pass rates, so update them with a new result.

A release is one gate-only pull request and then the owner's tag. `CHANGELOG.md`, `VERSION`, `pyproject.toml`, `uv.lock` and `.claude-plugin/plugin.json` are protected paths, and the release pull request changes only them:

- It adds `## <version> - <date>` under `## Unreleased`, in the owner's local date, with the entries an adopter needs, written from the pull requests merged since the last tag. Feature pull requests leave `CHANGELOG.md` alone.
- It bumps `VERSION`, `pyproject.toml`, `uv.lock` (regenerated with `uv lock`) and the `version` in `.claude-plugin/plugin.json`. `ci/tests/test_release.py` requires `VERSION`, `pyproject.toml` and `plugin.json` to match the newest CHANGELOG heading, and `uv sync --locked` and `uv run --locked` fail while `uv.lock` lags `pyproject.toml`.

Nothing else names the version: `templates/repo/` and the README use the `<tag>` placeholder. The owner tags `main` once the release pull request has merged and `just check` passes on it. If the tag day differs from the entry's date, a gate-only pull request corrects the date before the tag.

Public history begins at v0.14.0, from a privacy-preserving snapshot. [CHANGELOG.md](../CHANGELOG.md) lists the earlier releases.
