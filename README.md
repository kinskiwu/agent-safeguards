# agent-safeguards

I work on a lot of personal projects with coding agents, and I want to move fast on them. But I kept giving my agents the same prompts, so I turned them into one kit that all my repos pin.

I mainly built it for myself, but feel free to use it if you find it useful.

## What you get

- **Checks** judge what agents produce. They run before commits and in CI, and a check that cannot run fails closed.
- **Guards** block risky actions in Claude Code and Codex. Examples: pushes to the default branch, `gh pr merge --admin`, merges without a pull request, secret reads and state-changing Terraform commands.
- **Skills** guide how agents write code, tests and pull requests. They load project conventions when an agent needs them, not in every session.

It isn't a library: you pin a release and copy a few files. Each release is a `v*` tag, and [CHANGELOG.md](CHANGELOG.md) lists what each one changes.

There are two installs, and you can do either one or both:

1. [Adopt the kit in a repository](#adopt-the-kit-in-a-repository): CI, pre-commit and plugin pins, shared by everyone who works there.
2. [Install the machine safeguards](#install-the-machine-safeguards): the guards, once per developer machine.

Definitions and the documentation map are in [start here](docs/start-here.md).

## Adopt the kit in a repository

1. Create `.agent-safeguards.toml` with the repository's work types, `fast` and `full`
   checks, and repository commands. See [work types](docs/work-types.md).
2. Copy `templates/repo/`. Replace `OWNER` with the kit owner's GitHub name, `<tag>` with the newest release tag, and `<sha>` with that tag's commit. The copy pins the kit in four files:

   | Pin | File |
   |---|---|
   | CI action | `.github/workflows/agentic.yml` |
   | Pre-commit hook | `.pre-commit-config.yaml` |
   | Claude Code plugin | `.claude/settings.json` |
   | Renovate preset | `renovate.json` |

3. Merge `AGENTS.kit.md` into the repository's `AGENTS.md`, then generate `CLAUDE.md`:

   ```bash
   pre-commit run sync-claude-md --all-files
   ```

4. Open the instructions pull request, then the gate-only config and pins pull request. The
   [repository adoption guide](docs/adoption.md) gives the full order, repository settings and
   SSH and symlink exceptions.
5. After trusting the repository folder, each developer installs the project plugin and hooks
   once per clone:

   ```bash
   claude plugin install agent-safeguards@agent-safeguards --scope project
   pre-commit install
   ```

Renovate proposes one pull request per kit release and updates all four pins.

## Install the machine safeguards

Requirements:

- Python 3.14 or newer as `python3`. The installers, `doctor` and the session-start hook use it. The guards run on `python3.14` or `python3` from `PATH`; without one, every guard blocks and names an install command.
- `uv` and Claude Code 2.1.295 or newer for `doctor`. Older versions do not block on a [guard timeout](docs/machine-safeguards.md#guard-timeouts).

Work from a clone at the newest release tag. Replace `OWNER` with the kit owner's GitHub name and `<tag>` with that tag. Do the steps for each harness you use. To move an installed machine to a later release, run `python3 harness/update <tag>` from any kit clone.

### Claude Code

Install the plugin and safeguards once per config folder. `CLAUDE_CONFIG_DIR` selects the folder; the default is `~/.claude`. For each additional folder, repeat the last two commands with its path.

```bash
claude plugin marketplace add 'OWNER/agent-safeguards#<tag>'
claude plugin install agent-safeguards@agent-safeguards --scope user
python3 harness/claude/install --config-dir "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
python3 harness/doctor --harness claude --config-dir "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
```

`doctor` prints `doctor: recorded claude <version> as contract-tested` when everything passes.

In each personal repo, `python3 harness/doctor --repo` checks the remote and the server rules agents rely on.

### Codex

Install once per machine. Then run `/hooks` in Codex to review and trust the installed hooks.

```bash
python3 harness/codex/install
python3 harness/doctor --harness codex
```

### Agent identity

In the owner's personal repos, agents act as a GitHub App. Write the App's config as [machine safeguards](docs/machine-safeguards.md#agent-identity) shows, then wire git and `gh` once per machine. `--bin-dir` must come before the real `gh` on `PATH`.

```bash
python3 harness/app-token setup --bin-dir "$HOME/.local/bin"
```

What the installers change, which tools each guard covers, how timeouts behave and how to update
an installation are in [machine safeguards](docs/machine-safeguards.md).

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
