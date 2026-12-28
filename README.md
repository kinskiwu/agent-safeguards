# agent-safeguards

Coding agents work in my repos with real credentials. A prompt can ask one not to push to `main`, read a secret or weaken its own checks. It cannot stop it. This kit puts the limits outside the agent, and all my repos pin it.

- **Skills** tell an agent how I want code, tests and pull requests done.
- **Guards** refuse a risky action in Claude Code or Codex before it runs: a push to the default branch, an admin merge, a secret read or a Terraform change.
- **Checks** judge the result on each commit and again in CI: the repo's own lint and tests, plus the kit's rules for pull requests.

## How it works

```mermaid
%%{init: {'theme':'base','themeVariables':{'primaryColor':'#f6f8fa','primaryTextColor':'#1f2328','primaryBorderColor':'#57606a','lineColor':'#768390','clusterBkg':'#ffffff','clusterBorder':'#8c959f','titleColor':'#1f2328','edgeLabelBackground':'#ffffff'},'flowchart':{'htmlLabels':false,'wrappingWidth':760}}}%%
flowchart TB
    accTitle: Where an agent's change can be stopped, and which controls it can bypass

    subgraph machine["On the machine: early feedback, can be bypassed"]
        direction LR
        agent["Agent<br/>guided by skills"]
        guards["Guards<br/>judge each tool call"]
        precommit["Pre-commit<br/>fast checks"]
        agent -->|"tool call"| guards
        guards -->|"refused, with a reason"| agent
        guards -->|"allowed"| precommit
    end

    subgraph github["On GitHub: enforced outside the agent"]
        direction LR
        base["Check list<br/>from the base branch"]
        ci["CI gate<br/>full checks"]
        ruleset["Ruleset<br/>required checks, optional approval"]
        stop["No merge"]
        base -->|"decides what runs"| ci
        ci -->|"pass"| ruleset
        ci -->|"fail or cannot run"| stop
    end

    main["Default branch"]

    machine -->|"pull request"| github
    github -->|"merge"| main
```

Guards catch a mistake early and say what to do instead. They judge a call before it runs, so a program that builds its command at run time gets through. GitHub is the boundary. The [threat model](docs/threat-model.md) lists each accepted limit with the control that covers it.

## What it looks like

An agent tries to push to `main`. A guard stops it:

```text
no-main-push: blocked a push that can reach the default branch main: open a PR instead
```

The agent opens a pull request instead. It changes both the app and the list of checks that judge it, so CI fails:

```text
gate-change FAIL 0.08s exit 1
  | gate-change FAIL 0.04s 1 finding
  |   .agent-safeguards.toml: gate file changed together with files other than docs; move it to its own PR
```

## Design choices

- **A pull request cannot change the list that judges it.** CI reads the checks from the base branch, and changing them takes a separate pull request. The checks still run the pull request's code, so [some limits remain](docs/how-it-works.md#what-the-ci-gate-trusts).
- **Agents have their own identity.** They act as a [GitHub App without admin or workflow rights](docs/machine-safeguards.md#agent-identity), so GitHub can tell their work from mine. A ruleset can then [require my approval](docs/decisions/0003-owner-approves-merges.md). This repo's ruleset requires only the checks, so here the approval rests on the agents' instructions.
- **I stopped hardening the guards.** Reviews kept finding bypasses the threat model accepts, while real sessions hit false blocks. [New behaviour now needs a real case](docs/decisions/0004-freeze-guard-scope.md). The cost is that a known bypass can stay open.
- **When in doubt, block.** A check that cannot run fails, and a guard refuses a command it cannot read. The exception is Codex, which [lets a call through](docs/machine-safeguards.md#guard-timeouts) when a guard times out.
- **Standard library only.** Guards run on the machine's own Python. The cost is a hand-written shell parser, which I kept after [testing three maintained ones](docs/decisions/0001-shell-parser.md) on 689 commands.
- **Skills are measured.** Evals run each skill I wrote [with and without it](docs/decisions/0005-skill-evals-at-release.md). In the [last run](evals/conventions/result.json), Claude Code met 96% of expectations with `conventions` and 54% without.

## Use it

There are two installs, and each works alone:

1. **On a machine**, for guards and skills: check out a release tag, install the plugin, run the installer, then let `doctor` test the guards. [Machine safeguards](docs/machine-safeguards.md#install) has the commands for Claude Code and Codex.
2. **In a repository**, for checks: copy [`templates/repo/`](templates/repo/), pin it to a release and list the repo's checks in `.agent-safeguards.toml`. [Repository adoption](docs/adoption.md) gives each step.

## Read more

- **Design:** [how it works](docs/how-it-works.md), [threat model](docs/threat-model.md), [decision records](docs/decisions/)
- **Policy:** [which checks run](docs/work-types.md), [how deeply to review](docs/change-classes.md), [when agents may work unattended](docs/promotion.md)
- **Reference:** [glossary](docs/glossary.md), [`gh` cheatsheet](docs/gh-cheatsheet.md), [developing the kit](docs/developing.md), [changelog](CHANGELOG.md)

MIT licensed. Skills from other authors keep the licences in their own folders.
