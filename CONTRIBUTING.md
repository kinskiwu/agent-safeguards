# Contributing

[AGENTS.md](AGENTS.md) and the [`conventions`](skills/conventions/SKILL.md) skill are the source of truth for changes to this repository.

The kit is public so that other repositories can pin it. Only its owner changes it, so it accepts no outside issues or pull requests.

## Setup

```bash
mise install
uv sync --locked
uv run pre-commit install
mise exec -- just check
```

`just check` is the required gate before every push. CI also runs `private-data-scan` beside `check`. It is the only job that holds the denylist.

## Code map

- `checks/` runs the kit checks and repository commands.
- `guards/` blocks risky agent actions in Claude Code and Codex.
- `harness/` installs, updates, verifies and synchronizes both harnesses. It also holds `app-token` and `mine-sessions`.
- `skills/` contains the kit's agent guidance.
- `evals/` holds each skill's eval suite and result, and the runner that produces them.
- `lib/agentic/` contains shared standard-library code and defaults.
- `action.yml` and `ci/gate` run the CI gate.
- `.github/workflows/reviewer.yml`, `ci/reviewer` and `ci/reviewer-prompt.md` review this repo's pull requests.
- `templates/repo/` contains the files adopted repositories copy.
- `docs/` defines work types, change classes and promotion, and holds a `gh` cheatsheet. [`docs/start-here.md`](docs/start-here.md) gives the reading order, a glossary and a component map.

## Workflow

Open an issue before editing and make one core change per feature branch and pull request, as `conventions` defines it: one outcome that works and can be tested. Open the pull request as a draft and pass CI. Then follow the `conventions` PR flow, where the [reviewer workflow](docs/decisions/0010-reviewer-workflow.md) reviews beside the reviewer agent.

Three identities take part. The author App writes, the reviewer App reviews and only the owner approves. The `main` ruleset needs one approval and the `check` and `private-data-scan` jobs. It allows only rebase merges and has no bypass actors.

An agent merges only after the owner approves the pull request, or under a standing permission the owner wrote. `AGENTS.md` grants one for a simple release pull request. The ruleset still needs the owner's approval on it.

Put a check, guard, eval, `ci/` or `lib/` change in a pull request of its own, with only the Markdown docs that describe it. `gate-change` enforces this, because the kit config protects `guards/`, `checks/`, `ci/`, `evals/` and `lib/`.

## Skill evals

Each skill the kit wrote has a suite in `evals/<skill>/evals.json` and a committed result in `evals/<skill>/result.json`. `skills-lint` fails when the skill does not beat the no-skill baseline on Claude Code or on Codex, or when the result records a provider error or a delta its arms' pass rates do not give. It also fails a symlink in the skill folder or suite, because the hash reads files only. A missing result, or one whose hash no longer matches the skill folder and suite, only warns. `skills-lint --release` fails it. Vendored skills, the ones with an `UPSTREAM` file, are exempt. CI only compares hashes, so it needs no secret.

A skill pull request needs no eval run. Before a release, run the evals on your own machine for each skill `skills-lint --release` names:

```bash
uv run --locked python evals/run.py <skill> [<skill> ...]
```

The runner needs Node 22.22 or newer, a Claude Code login and a Codex login (`codex login`); it reads no API key. It turns the suite into a promptfoo config and runs four arms: Claude Code and Codex, each with and without the skill. It reuses the last result's without-skill arms while the suite and the runner are unchanged. The promptfoo version, the SDKs and the models are pinned in `evals/run.py`. It runs one agent call at a time per promptfoo process, up to four at once, and at most one of them a Codex call. Each Claude agent call carries an SDK budget of $0.75 and each grader call one of $0.25 for `conventions` and $0.10 for every other skill; the SDK lets the response that reaches a budget complete, so a call can pass it by that response. Codex's promptfoo provider has no spend cap, so each Codex call is reserved at $0.75. Before a call starts, the runner reserves its agent budget or Codex reservation plus twice each grader call's budget, because it prices grader input at Sonnet 5.5's 1-hour cache-write rate. A grader call's cost depends mainly on the workspace `evals/show-workspace.js` passes it: up to 20,000 characters of each file, adding files until past 60,000 in all. The skill's cap is API-equivalent: $50 for `conventions`, whose run has 56 calls, or 28 when it reuses the without-skill arms, and $5 for every other skill. The runner starts no call whose reservation would take the run past the cap, and stops after any call that costs more than its reservation or reports no cost, so a run passes its cap by at most one Codex call's overspend plus the last response of a Claude call at its budget. The stop message says whether the run stayed within the cap. Each case runs once per arm. The result lists each arm's failed expectations as case and position: `4.5` is the fifth expectation of case 4. A run that stops early or has a provider error writes no result.

If a skill does not beat its baseline on a harness, report the result to the owner. Do not tune the skill or its suite just to make it pass.

## Release

Before the release pull request, run `python3 checks/skills-lint/check --release`. For each missing or stale result it names, run the evals and commit the new results in their own pull request.

A release is one gate-only pull request and then the owner's tag. `CHANGELOG.md`, `VERSION`, `pyproject.toml`, `uv.lock` and `.claude-plugin/plugin.json` are protected paths, and the release pull request changes only them:

- It adds `## <version> - <date>` under `## Unreleased`, in the owner's local date, with the entries an adopter needs, written from the pull requests merged since the last tag. Feature pull requests leave `CHANGELOG.md` alone.
- It bumps `VERSION`, `pyproject.toml`, `uv.lock` (regenerated with `uv lock`) and the `version` in `.claude-plugin/plugin.json`. `ci/tests/test_release.py` requires `VERSION`, `pyproject.toml` and `plugin.json` to match the newest CHANGELOG heading, and `uv sync --locked` and `uv run --locked` fail while `uv.lock` lags `pyproject.toml`.

Nothing else names the version: `templates/repo/` and the README use the `<tag>` placeholder. The owner tags `main` once the release pull request has merged and `just check` passes on it. If the tag day differs from the entry's date, a gate-only pull request corrects the date before the tag.
