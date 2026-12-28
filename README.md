# agent-safeguards

I work on a lot of personal projects with coding agents, and I want to move fast on them. But I kept giving my agents the same prompts, so I turned them into one kit that all my repos pin.

I mainly built it for myself, but feel free to use it if you find it useful.

## What you get

- **Checks** judge what agents produce. They run before commits and in CI, and a check that cannot run fails closed.
- **Guards** block risky actions in Claude Code and Codex. Examples: pushes to the default branch, `gh pr merge --admin`, merges without a pull request, secret reads and state-changing Terraform commands.
- **Skills** guide how agents write code, tests and pull requests. They load project conventions when an agent needs them, not in every session.

## How it works

![On the machine, guards refuse a risky tool call and pre-commit runs fast checks. An agent can bypass both. On GitHub, the CI gate runs the check list from the base branch. A ruleset then lets a pull request reach main only when its rules are met.](docs/diagrams/change-path.svg)

Guards catch mistakes early, and GitHub is the boundary for the default branch. You set its ruleset, and `doctor --repo` checks it. The [threat model](docs/threat-model.md) covers what a guard cannot see, and how to protect secrets and infrastructure.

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

- **The base branch decides what judges a pull request.** CI reads the list of checks from there, so an edited list never judges its own pull request once a repo has one. [How it works](docs/how-it-works.md#what-the-ci-gate-trusts) covers what the gate trusts.
- **Agents have their own identity.** In my repos they act as a [GitHub App without admin or workflow rights](docs/machine-safeguards.md#agent-identity). A ruleset can then require [my approval](docs/decisions/0003-owner-approves-merges.md) for their pull requests.
- **Review depth follows risk.** A check reads the changed files and prints the [minimum number of review rounds](docs/decisions/0007-review-depth.md). The pull request flow follows it, with a fresh agent that did not write the code.
- **The skills I wrote are measured.** In the last recorded [eval](evals/conventions/result.json), Claude Code met 96% of expectations with the `conventions` skill and 54% without it. Codex met 85% and 41%.

## Use it

It isn't a library: you pin a release and copy a few files. There are two installs, and you can do either one or both:

1. **On a machine**, for guards and skills. Install a release, then let `doctor` test the guards: [machine safeguards](docs/machine-safeguards.md#install).
2. **In a repository**, for checks. Copy [`templates/repo/`](templates/repo/), pin a release and list the repo's checks: [repository adoption](docs/adoption.md).

## Read more

- **Design:** [how it works](docs/how-it-works.md), [threat model](docs/threat-model.md), [decision records](docs/decisions/)
- **Policy:** [which checks run](docs/work-types.md), [how deeply to review](docs/change-classes.md), [when agents may work unattended](docs/promotion.md)
- **Reference:** [glossary](docs/glossary.md), [`gh` cheatsheet](docs/gh-cheatsheet.md), [developing the kit](CONTRIBUTING.md), [changelog](CHANGELOG.md)

## Tech stack

| Area | Tools |
|---|---|
| Runtime | ![Python](https://img.shields.io/badge/Python_3.14-3776AB?logo=python&logoColor=white) Standard library only in anything a repository runs |
| Harnesses | ![Claude Code](https://img.shields.io/badge/Claude_Code-D97757?logo=claude&logoColor=white) ![Codex](https://img.shields.io/badge/Codex-111111) |
| CI and pins | ![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-2088FF?logo=githubactions&logoColor=white) ![pre-commit](https://img.shields.io/badge/pre--commit-FAB040?logo=precommit&logoColor=black) ![Renovate](https://img.shields.io/badge/Renovate-1A1F6C?logo=renovate&logoColor=white) |
| Development | ![uv](https://img.shields.io/badge/uv-DE5FE9?logo=uv&logoColor=white) ![Ruff](https://img.shields.io/badge/Ruff-D7FF64?logo=ruff&logoColor=black) ![pytest](https://img.shields.io/badge/pytest-0A9EDC?logo=pytest&logoColor=white) ![just](https://img.shields.io/badge/just-1E1E1E?logo=just&logoColor=white) ![mise](https://img.shields.io/badge/mise-2B2B2B) |

## License

MIT. Adopted skills retain the licences in their own folders.

## History

Public history begins at v0.14.0 from a privacy-preserving snapshot; earlier releases are
listed in [CHANGELOG.md](CHANGELOG.md).
