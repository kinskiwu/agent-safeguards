# How it works

The [README](../README.md#how-it-works) shows where a change can be stopped. This page covers the two parts that stop it: the guards on the machine and the gate in CI. It ends with how releases arrive and where each part lives. The [glossary](glossary.md) defines the terms.

## How the guards run

Claude Code and Codex share one set of guards, so each rule is written once.

```mermaid
%%{init: {'theme':'base','themeVariables':{'primaryColor':'#f6f8fa','primaryTextColor':'#1f2328','primaryBorderColor':'#57606a','lineColor':'#768390','clusterBkg':'#ffffff','clusterBorder':'#8c959f','titleColor':'#1f2328','edgeLabelBackground':'#ffffff'},'flowchart':{'htmlLabels':false,'wrappingWidth':760}}}%%
flowchart TB
    accTitle: How one set of guards serves two harnesses, and what blocks a call

    claude["Claude Code<br/>hooks from the plugin"]
    codex["Codex<br/>hooks from the installer"]
    wrapper["Wrapper<br/>finds Python, starts the guard"]
    guard["Guard<br/>parses the call and judges it"]
    allowed["The call runs"]
    blocked["The call is blocked<br/>and the agent is told why"]

    claude -->|"tool call"| wrapper
    codex -->|"tool call"| wrapper
    wrapper --> guard
    wrapper -->|"guard cannot run or crashes"| blocked
    guard -->|"allowed"| allowed
    guard -->|"risky or unreadable"| blocked
```

- **A guard that cannot run blocks.** Exit code 2 blocks a call, and a harness may let other failures through. The wrapper turns a missing Python, a missing guard or a crash into exit code 2.
- **Unreadable means blocked.** A guard parses a shell command before it judges it. When it cannot, it blocks and asks for a simpler form.
- **A guard never sees run time.** It judges a call before the call runs. The [threat model](threat-model.md) lists what gets through.
- **Codex has one gap.** It [lets a call through](machine-safeguards.md#guard-timeouts) when a guard times out.

`guards/hooks/` holds the wrappers and `guards/impl/` the guards. Claude Code calls the wrappers from `hooks/hooks.json`, and Codex calls them through `guards/run`. [Machine safeguards](machine-safeguards.md#what-each-guard-sees) lists the tools each guard covers. The plugin also gives Claude Code the skills, and the Codex installer links them into Codex.

## What the CI gate trusts

A pull request is untrusted input. The gate takes the list of checks from the base branch and the kit checks from the pinned release.

```mermaid
%%{init: {'theme':'base','themeVariables':{'primaryColor':'#f6f8fa','primaryTextColor':'#1f2328','primaryBorderColor':'#57606a','lineColor':'#768390','clusterBkg':'#ffffff','clusterBorder':'#8c959f','titleColor':'#1f2328','edgeLabelBackground':'#ffffff'},'flowchart':{'htmlLabels':false,'wrappingWidth':760}}}%%
flowchart TB
    accTitle: What the CI gate takes from each source, and when it fails

    base["Base branch<br/>list of checks and commands"]
    head["Pull request<br/>code and tool config"]

    subgraph gate["CI gate"]
        direction LR
        kit["1. Kit checks<br/>from the pinned release,<br/>read the pull request"]
        repo["2. The repository's commands<br/>such as lint and tests,<br/>run the pull request's code"]
        kit -->|"pass"| repo
    end

    passed["Gate passes"]
    failed["Gate fails"]

    base -->|"trusted: what runs"| gate
    head -->|"untrusted: what is judged"| gate
    gate -->|"both pass"| passed
    gate -->|"either fails or cannot run"| failed
```

- **The old list judges a new list.** A pull request that edits its own checks is judged by the base branch's copy. The edit takes effect for later pull requests.
- **An edited list travels alone.** `gate-change` fails a pull request that mixes gate files with code. The edit is then easy to see in review.
- **Kit checks run first** and cannot be replaced by a command of the same name. `full` always adds `instructions-lint`, `gate-change` and `pr-evidence`.

What this leaves open:

- **What a command does.** A command runs the pull request's code, so a changed test script changes the result. The kit protects common tool config, but not manifests such as `package.json`. A repository adds those to [`protected_paths`](work-types.md#gate-files).
- **The workflow file.** A pull request that edits it could skip the gate. The agents' [GitHub App](machine-safeguards.md#agent-identity) has no Workflows permission, so GitHub refuses that push from the App.
- **The first pull request.** Until the base branch has a config, the gate warns and uses the pull request's own.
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
| `guards/` | The guards `no-main-push`, `no-secret-read` and `no-iac-mutation`, their test cases and the deny rules |
| `hooks/hooks.json` | Claude Code wiring for the guards and the session-start hook |
| `checks/` | The kit checks, and `checks/run`, which runs them with the repository's commands |
| `action.yml`, `ci/gate` | The CI gate |
| `.pre-commit-hooks.yaml` | The pre-commit hooks: the fast list and the `CLAUDE.md` sync |
| `harness/` | Installers, `update`, `doctor` and `session-start` for both harnesses, the `CLAUDE.md` and hook sync scripts, plus `app-token` and `mine-sessions` |
| `.claude-plugin/` | The Claude Code plugin and marketplace manifests |
| `renovate/default.json` | The Renovate preset that bumps all three pins in one pull request |
| `templates/repo/` | The files a repository copies: pins, deny rules, pull request template, `AGENTS.kit.md` and `docs/plans/` |
| `lib/agentic/` | Shared standard-library code, and the defaults in `defaults.toml` |
| `evals/` | Each skill's eval suite and result, and the runner that produces them |
