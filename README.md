# agent-safeguards

Coding agents work in my repos with real credentials. A prompt can ask one not to push to `main`, read a secret or weaken its own checks. It cannot stop it. This kit puts the limits outside the agent.

- **Skills** tell an agent how I want code, tests and pull requests done.
- **Guards** refuse a risky action in Claude Code or Codex before it runs, such as a push to `main`, a secret read or a Terraform change.
- **Checks** judge the result on each commit and again in CI. They cover the repo's lint and tests and the kit's pull request rules.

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

    subgraph github["On GitHub: enforced by a ruleset, outside the agent"]
        direction LR
        base["Check list<br/>from the base branch"]
        ci["CI gate<br/>full checks"]
        ruleset["Ruleset<br/>required checks, optional approval"]
        main["Default branch"]
        stop["No merge"]
        base -->|"decides what runs"| ci
        ci -->|"result"| ruleset
        ruleset -->|"pass"| main
        ruleset -->|"fail or cannot run"| stop
    end

    machine -->|"pull request"| github
```

Guards catch mistakes early, but a program that builds its command at run time gets through. For the default branch, GitHub is the boundary. Secrets and infrastructure need their own: secrets kept outside the repo and a read-only cloud identity. The [threat model](docs/threat-model.md) lists each accepted limit.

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

- **A pull request cannot change the list that judges it.** Once a repo has a list, CI reads it from the base branch. The checks still run the pull request's code, so [some limits remain](docs/how-it-works.md#what-the-ci-gate-trusts).
- **Agents have their own identity.** They act as a [GitHub App without admin or workflow rights](docs/machine-safeguards.md#agent-identity), so GitHub can tell their work from mine. A ruleset can then require my approval. This repo's requires a pull request and passing checks, so [approval rests on the agents' instructions](docs/decisions/0003-owner-approves-merges.md).
- **I stopped hardening the guards.** Reviews kept finding bypasses the threat model accepts, while real sessions hit false blocks. [New behaviour now needs a real case](docs/decisions/0004-freeze-guard-scope.md). The cost is that a known bypass can stay open.
- **When in doubt, block.** A check that cannot run fails, and a guard refuses a command it cannot read. One exception: Codex [lets a call through](docs/machine-safeguards.md#guard-timeouts) when a guard times out.
- **Standard library only.** Guards run on the machine's own Python. The cost is a hand-written shell parser, which I kept after [testing three existing ones](docs/decisions/0001-shell-parser.md) on 689 commands.
- **Skills are measured.** Evals run each skill I wrote [with and without it](docs/decisions/0005-skill-evals-at-release.md). On [2026-12-27](evals/conventions/result.json), Claude Code met 96% of expectations with `conventions` and 54% without, over 42 runs each. Codex met 85% and 41%.

## Use it

There are two installs, and each works alone:

1. **On a machine**, for guards and skills. Install a release, then let `doctor` test the guards: [machine safeguards](docs/machine-safeguards.md#install).
2. **In a repository**, for checks. Copy [`templates/repo/`](templates/repo/), pin a release and list the repo's checks: [repository adoption](docs/adoption.md).

## Read more

- **Design:** [how it works](docs/how-it-works.md), [threat model](docs/threat-model.md), [decision records](docs/decisions/)
- **Policy:** [which checks run](docs/work-types.md), [how deeply to review](docs/change-classes.md), [when agents may work unattended](docs/promotion.md)
- **Reference:** [glossary](docs/glossary.md), [`gh` cheatsheet](docs/gh-cheatsheet.md), [developing the kit](docs/developing.md), [changelog](CHANGELOG.md)

MIT licensed. Skills from other authors keep the licences in their own folders.
