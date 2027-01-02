# How it works

The [README](../README.md#how-it-works) shows where a change can be stopped. This page covers the two parts that stop it: the guards on the machine and the gate in CI. It ends with how releases arrive and where each part lives. The [glossary](glossary.md) defines the terms.

## How the guards run

Claude Code and Codex share one set of guards, so each rule is written once.

![A coding agent, Claude Code or Codex, sends each tool call a guard covers to a wrapper, which starts the guard. An allowed call runs. A call is blocked when the guard refuses it, cannot read it, cannot run or crashes.](diagrams/guards.svg)

- **A guard that cannot run blocks.** Exit code 2 blocks a call, and a harness may let other failures through. The wrapper turns a missing Python, a missing guard or a crash into exit code 2.
- **Unreadable means blocked.** A guard parses a shell command before it judges it. When it cannot, it blocks and asks for a simpler form.
- **A guard never sees run time.** It judges a call before the call runs. The [threat model](threat-model.md) lists what gets through.
- **Codex has one gap.** It [lets a call through](machine-safeguards.md#guard-timeouts) when a guard times out.

`guards/hooks/` holds the wrappers and `guards/impl/` the guards. Claude Code calls the wrappers from `hooks/hooks.json`, and Codex calls them through `guards/run`. [Machine safeguards](machine-safeguards.md#what-each-guard-sees) lists the tools each guard covers. The plugin gives Claude Code the hooks and the skills. The Codex installer adds both to Codex.

## What the CI gate trusts

A pull request is untrusted input. The gate takes the list of checks and commands from the base branch. The kit checks come from the pinned release.

![The base branch supplies the trusted list of checks and commands, and the pull request supplies untrusted code. The CI gate runs the kit checks, then the repository's commands. It fails if either fails or cannot run.](diagrams/ci-gate.svg)

- **The old list judges a new list.** A pull request that edits its own checks is judged by the base branch's copy. The edit takes effect for later pull requests.
- **An edited list travels alone.** `gate-change` fails a pull request that mixes gate files with code. The edit is then easy to see in review.
- **Kit checks run first** and cannot be replaced by a command of the same name. `full` always adds `instructions-lint`, `gate-change` and `pr-evidence`.

What this leaves open:

- **What a command does.** A command runs the pull request's code, so a changed test script changes the result. The kit protects common tool config, but not manifests such as `package.json`. A repository adds those to [`protected_paths`](work-types.md#gate-files).
- **The workflow file.** A pull request that edits it could skip the gate. The agents' [GitHub App](machine-safeguards.md#agent-identity) has no Workflows permission, so GitHub refuses that push from the App.
- **The first pull request.** It has no older list to be judged by, as [work types](work-types.md#how-the-lists-run) explains.
- **The merge.** A weaker list can still merge if nobody objects. Only a ruleset that requires an approval holds that merge on the server.

The pre-commit hook runs the same runner, `checks/run`, with the `fast` list and the config in the working copy. [Work types](work-types.md#how-the-lists-run) has the full rules.

## How a new version arrives

A repository and a machine update separately:

- **A repository** updates by pull request. Renovate bumps the CI action, the pre-commit hooks and its own preset together. If CI fails, the old release stays pinned.
- **A machine** updates when the owner runs `harness/update`, which ends with `doctor`. It does not roll back. After a failed `doctor`, fix what it reports and run it again.

The two can drift, so a session warns at its start when the CI pin and the machine differ. [Repository adoption](adoption.md#pin-the-kit) lists the pins. [Machine safeguards](machine-safeguards.md#update-the-machine-safeguards) lists what `harness/update` does.

## Where each part lives

| Path | What it holds |
|---|---|
| `skills/` | Agent guidance, one `SKILL.md` per skill |
| `agents/` | The Claude Code reviewer agent, which has no Edit or Write tools |
| `guards/` | The guards `no-main-push`, `no-secret-read` and `no-iac-mutation`, their test cases and the deny rules |
| `hooks/hooks.json` | Claude Code wiring for the guards and the session-start hook |
| `checks/` | The kit checks, and `checks/run`, which runs them with the repository's commands |
| `action.yml`, `ci/gate` | The CI gate |
| `.pre-commit-hooks.yaml` | The pre-commit hooks: the fast list and the `CLAUDE.md` sync |
| `harness/` | Installers, `update`, `doctor` and `session-start` for both harnesses, the `CLAUDE.md` and hook sync scripts, plus `app-token` and `mine-sessions` |
| `.claude-plugin/` | The Claude Code plugin and marketplace manifests |
| `renovate/default.json` | The Renovate preset that bumps all three pins in one pull request and groups minor, patch and digest updates monthly |
| `templates/repo/` | The files a repository copies: pins, deny rules, pull request template, `AGENTS.kit.md` and `docs/plans/` |
| `lib/agentic/` | Shared standard-library code, and the defaults in `defaults.toml` |
| `evals/` | Each skill's eval suite and result, and the runner that produces them |
