# How it works

The [README](../README.md#how-it-works) shows the path of one change. This page shows the files behind it, how a new kit version reaches a machine and a repository, and where each part lives. The [glossary](glossary.md) defines the terms.

## How a repository runs the checks

Two of a repository's files pin the kit's hooks and CI action, and one names the checks. The kit holds everything else.

```mermaid
%%{init: {'theme':'base','themeVariables':{'primaryColor':'#f6f8fa','primaryTextColor':'#1f2328','primaryBorderColor':'#57606a','lineColor':'#768390','clusterBkg':'#ffffff','clusterBorder':'#8c959f','titleColor':'#1f2328','edgeLabelBackground':'#ffffff'},'flowchart':{'htmlLabels':false,'wrappingWidth':760}}}%%
flowchart TB
    accTitle: How a repository's files reach the kit's check runner

    subgraph repo["The repository"]
        precommit[".pre-commit-config.yaml<br/>pins the hooks"]
        config[".agent-safeguards.toml<br/>names the checks to run"]
        workflow[".github/workflows/agentic.yml<br/>pins the CI action"]
    end

    subgraph kit["The kit"]
        hooks[".pre-commit-hooks.yaml"]
        gate["action.yml and ci/gate"]
        runner["checks/run"]
        checks["Kit checks<br/>checks/#lt;name#gt;/check"]
    end

    commands["The repository's own commands<br/>such as lint and tests"]

    precommit -->|"each commit"| hooks
    workflow -->|"each pull request"| gate
    hooks -->|"fast list"| runner
    config -->|"both lists"| runner
    gate -->|"full list"| runner
    runner --> checks
    runner --> commands
```

- **On a commit,** the runner reads the config in the working copy.
- **On a pull request,** `ci/gate` reads the config from the base branch. A pull request that edits its own checks is still judged by the old list. Until the base branch has a config, the gate warns and uses the pull request's own.
- **A pull request that edits the workflow** could skip the gate. The agents' GitHub App has no Workflows permission, so GitHub refuses that push from an agent. [Agent identity](machine-safeguards.md#agent-identity) shows the setup.
- **Kit checks run first** and cannot be replaced by a command of the same name. `full` always adds `instructions-lint`, `gate-change` and `pr-evidence`.

[Work types](work-types.md#how-the-lists-run) has the full rules.

## How a machine runs the guards

Both harnesses call a guard before each tool call it covers, and pass the call as JSON. Exit 0 allows the call and exit 2 blocks it.

- **Claude Code** loads the plugin. Its `hooks/hooks.json` calls each guard in `guards/hooks/`.
- **Codex** gets hook entries from `harness/codex/install`. They call each guard through `guards/run`.

`guards/hooks/` holds small shell scripts that find Python and block when they cannot. They start the guard itself, in `guards/impl/`. [Machine safeguards](machine-safeguards.md#what-each-guard-sees) lists the tools each guard covers.

The plugin also gives Claude Code the skills. The Codex installer links them into Codex.

## How a new version arrives

A repository and a machine update separately. The third pin is the Renovate preset, which bumps all three. A session warns when the two differ.

```mermaid
%%{init: {'theme':'base','themeVariables':{'primaryColor':'#f6f8fa','primaryTextColor':'#1f2328','primaryBorderColor':'#57606a','lineColor':'#768390','clusterBkg':'#ffffff','clusterBorder':'#8c959f','titleColor':'#1f2328','edgeLabelBackground':'#ffffff'},'flowchart':{'htmlLabels':false,'wrappingWidth':760}}}%%
flowchart TB
    accTitle: How a kit release reaches a repository and a machine

    release["New release tag"]

    subgraph repo["In each repository"]
        renovate["Renovate opens one pull request<br/>that bumps all three pins"]
        merged["Merged pull request<br/>pre-commit and CI use the new release"]
        renovate --> merged
    end

    subgraph machine["On each machine"]
        update["The owner runs harness/update<br/>with the tag"]
        doctor["doctor tests the guards<br/>and records the harness versions"]
        update --> doctor
    end

    start["Session start<br/>warns when the CI pin and the machine differ"]

    release --> repo
    release --> machine
    repo --> start
    machine --> start
```

[Repository adoption](adoption.md#pin-the-kit) lists the three pins. [Machine safeguards](machine-safeguards.md#update-the-machine-safeguards) lists what `harness/update` does.

## Where each part lives

| Path | What it holds |
|---|---|
| `skills/` | Agent guidance, one `SKILL.md` per skill |
| `guards/` | The guards `no-main-push`, `no-secret-read` and `no-iac-mutation`, their test cases and the deny rules |
| `hooks/hooks.json` | Claude Code wiring for the guards and the session-start hook |
| `checks/` | The kit checks, and `checks/run`, which runs them with the repository's commands |
| `action.yml`, `ci/gate` | The CI gate |
| `.pre-commit-hooks.yaml` | The pre-commit hooks: the fast list and the `CLAUDE.md` sync |
| `harness/` | Installers, `update`, `doctor` and `session-start` for both harnesses, plus `app-token` and `mine-sessions` |
| `.claude-plugin/` | The Claude Code plugin and marketplace manifests |
| `renovate/default.json` | The Renovate preset that bumps all three pins in one pull request |
| `templates/repo/` | The files a repository copies: pins, deny rules, pull request template, `AGENTS.kit.md` and `docs/plans/` |
| `lib/agentic/` | Shared standard-library code, and the defaults in `defaults.toml` |
| `evals/` | Each skill's eval suite and result, and the runner that produces them |
