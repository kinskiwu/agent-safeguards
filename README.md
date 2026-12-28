# agent-safeguards

I work on a lot of personal projects with coding agents, and I want to move fast on them. But I kept giving my agents the same prompts, so I turned them into one kit that all my repos pin.

A prompt only asks, though. An agent can still push to `main`, read a secret or loosen the checks that judge its work. So the kit has three parts:

- **Skills** tell an agent how I want code, tests and pull requests done.
- **Guards** refuse a risky action in Claude Code or Codex before it runs.
- **Checks** judge the result on each commit, and again in CI.

## How it works

```mermaid
%%{init: {'theme':'base','themeVariables':{'primaryColor':'#f6f8fa','primaryTextColor':'#1f2328','primaryBorderColor':'#57606a','lineColor':'#768390','clusterBkg':'#ffffff','clusterBorder':'#8c959f','titleColor':'#1f2328','edgeLabelBackground':'#ffffff'},'flowchart':{'htmlLabels':false,'wrappingWidth':760}}}%%
flowchart TB
    accTitle: The path of an agent's change through the kit

    subgraph machine["On each machine"]
        direction LR
        skills["Skills<br/>say how the work is done"]
        agent["Agent<br/>Claude Code or Codex"]
        guards["Guards<br/>refuse a risky action"]
        skills -->|"guide"| agent
        agent -->|"tool call"| guards
    end

    subgraph repo["In each repository"]
        direction LR
        fast["Fast checks<br/>pre-commit, on each commit"]
        full["Full checks<br/>CI, on each pull request"]
        fast -->|"push"| full
    end

    merge["Merge<br/>only as I allow"]

    machine -->|"commit"| repo
    repo -->|"checks pass"| merge
```

Guards act first, but they only read a command's text. CI judges the result, whatever happened on the machine. An agent then merges only with my approval, or under a rule I wrote for that kind of pull request. [How it works](docs/how-it-works.md) shows the files behind each box.

## What it looks like

An agent tries to push to `main`. A guard stops it:

```text
no-main-push: blocked a push that can reach the default branch main: open a PR instead
```

The agent opens a pull request instead, but it changes both the app and the list of checks that judge it. A check fails in CI:

```text
gate-change FAIL 0.15s 1 finding
  .agent-safeguards.toml: gate file changed together with files other than docs; move it to its own PR
```

## Design choices

- **A pull request cannot pick its own checks.** CI takes the [list from the base branch](docs/work-types.md#how-the-lists-run).
- **When in doubt, block.** A check that cannot run fails, and a guard refuses a command it cannot read. The [threat model](docs/threat-model.md) lists what still gets past.
- **Agents have their own identity.** They act as a [GitHub App without admin or workflow rights](docs/machine-safeguards.md#agent-identity), so they cannot change the rules and [I can approve their work](docs/decisions/0003-owner-approves-merges.md).
- **Guards change only on evidence.** New behaviour needs [a case from a real session](docs/decisions/0004-freeze-guard-scope.md), because false blocks slow real work.
- **No runtime dependencies.** Guards run on the machine's own Python. The cost is [a hand-written shell parser](docs/decisions/0001-shell-parser.md).
- **Skills must earn their place.** Before a release, each skill I wrote has to [outscore the same agent without it](docs/decisions/0005-skill-evals-at-release.md).

## Use it

There are two installs, and each works alone. `OWNER` is this repo's owner and `<tag>` is the newest release.

**On a machine**, for guards and skills. For Claude Code, run this in a clone at that tag:

```bash
claude plugin marketplace add 'OWNER/agent-safeguards#<tag>'
claude plugin install agent-safeguards@agent-safeguards --scope user
python3 harness/claude/install --config-dir "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
python3 harness/doctor --harness claude --config-dir "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
```

The last command tests the guards. [Requirements and Codex steps](docs/machine-safeguards.md#install).

**In a repository**, for checks. Copy [`templates/repo/`](templates/repo/), fill in the tag and list the repo's checks in `.agent-safeguards.toml`. [Each step](docs/adoption.md).

## Read more

- **Design:** [how it works](docs/how-it-works.md), [threat model](docs/threat-model.md), [decision records](docs/decisions/), [glossary](docs/glossary.md)
- **Setup:** [machine safeguards](docs/machine-safeguards.md), [repository adoption](docs/adoption.md), [`gh` cheatsheet](docs/gh-cheatsheet.md)
- **Policy:** [which checks run](docs/work-types.md), [how deeply to review](docs/change-classes.md), [when agents may work unattended](docs/promotion.md)
- **The kit itself:** [developing](docs/developing.md), [changelog](CHANGELOG.md)

MIT licensed. Skills from other authors keep their own licences.
