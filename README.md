# agent-safeguards

[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Python 3.14](https://img.shields.io/badge/python-3.14-3776AB?logo=python&logoColor=white)](.python-version)
![Claude Code](https://img.shields.io/badge/Claude_Code-supported-D97757?logo=claude&logoColor=white)
![Codex](https://img.shields.io/badge/Codex-supported-111111)
![GitHub Actions](https://img.shields.io/badge/CI-GitHub_Actions-2088FF?logo=githubactions&logoColor=white)

I work on a lot of personal projects with coding agents, and I want to move fast on them. But I kept giving Claude Code and Codex the same prompts: open an issue first, write the test, don't push to main. So I turned those prompts into one kit that each of my repositories pins.

I built it for my own work. If you find it useful, feel free to use it. I'm the only one who changes it, so I don't take outside issues or pull requests.

## What you get

- **Checks** judge what agents produce. They run before commits and in CI, and a check that cannot run fails closed.
- **Guards** block risky actions in Claude Code and Codex. Examples: pushes to the default branch, `gh pr merge --admin`, merges without a pull request, secret reads and state-changing Terraform commands.
- **Skills** guide how agents write code, tests and pull requests. They load project conventions when an agent needs them, not in every session.

It isn't a library: you pin a release and copy a few files. Each release is a `v*` tag, and [CHANGELOG.md](CHANGELOG.md) lists what each one changes.

There are two installs, and you can do either one or both:

1. [Adopt the kit in a repository](#adopt-the-kit-in-a-repository): CI, pre-commit and plugin pins, shared by everyone who works there.
2. [Install the machine safeguards](#install-the-machine-safeguards): the guards, once per developer machine.

Terms such as pin, gate file and work type are defined in [start here](docs/start-here.md). Repository policy lives in [work types](docs/work-types.md) (which checks run), [change classes](docs/change-classes.md) (review depth) and [promotion](docs/promotion.md) (when agents may work unattended).

## Adopt the kit in a repository

1. Create `.agent-safeguards.toml` with the repository's work types, `fast` and `full` checks, and repository commands. See [work types](docs/work-types.md). Until the base branch has this file, CI warns and uses the pull request's copy. CI runs the kit's checks, then the optional `setup` script, then the repository commands.
2. Copy `templates/repo/`. Replace `OWNER` with the kit owner's GitHub name, `<tag>` with the newest release tag, and `<sha>` with that tag's commit. The copy pins the kit in four files:

   | Pin | File |
   |---|---|
   | CI action | `.github/workflows/agentic.yml` |
   | Pre-commit hook | `.pre-commit-config.yaml` |
   | Claude Code plugin | `.claude/settings.json` |
   | Renovate preset | `renovate.json` |

   The plugin pin needs a trusted repository folder. Without a GitHub SSH key, set `CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1`.

   The copy also holds the pull request template, an empty `docs/plans/` folder for agents' plans, and `AGENTS.kit.md`. Merge the rules in `AGENTS.kit.md` into the repository's `AGENTS.md`.
3. Update `AGENTS.md`, then generate `CLAUDE.md` from it with pre-commit 4.4.0 or newer. `instructions-lint` fails while `CLAUDE.md` is missing or stale. The hook reports a failure when it writes the file; that is expected.

   ```bash
   pre-commit run sync-claude-md --all-files
   ```

   If each `CLAUDE.md` is a symlink to its `AGENTS.md`, `instructions-lint` passes as is. Then drop `- id: sync-claude-md` from `.pre-commit-config.yaml`, because the hook would replace the symlink with a copy.
4. Open two pull requests. First add the pull request template, `docs/plans/`, `AGENTS.md` and `CLAUDE.md`. Then add `.agent-safeguards.toml` and the four pin files in a gate-only pull request. `gate-change` rejects a pull request that mixes these files, or any path in `protected_paths`, with other changes.
5. Merge by rebase only, so each branch commit lands on the default branch as written, and delete branches after merge:

   ```bash
   gh repo edit OWNER/REPO --enable-rebase-merge --enable-squash-merge=false --enable-merge-commit=false --delete-branch-on-merge
   ```

6. Require the `agentic` workflow's `check` job on the default branch.
7. After trusting the repository folder, each developer installs the project plugin and the pre-commit hooks once per clone:

   ```bash
   claude plugin install agent-safeguards@agent-safeguards --scope project
   pre-commit install
   ```

   The hooks run the fast checks and regenerate `CLAUDE.md` on each commit.

Renovate proposes one pull request per kit release and updates all four pins. It does not update the deny rules copied into `.claude/settings.json`.

## Install the machine safeguards

Requirements:

- Python 3.14 or newer as `python3`. The installers, `doctor` and the session-start hook use it. The guards run on `python3.14` or `python3` from `PATH`; without one, every guard blocks and names an install command.
- `uv` and Claude Code 2.1.295 or newer for `doctor`. Older versions do not block on a [guard timeout](docs/machine-safeguards.md#guard-timeouts).

Work from a clone at the newest release tag. Replace `OWNER` with the kit owner's GitHub name and `<tag>` with that tag. Install the Claude Code plugin and safeguards once per config folder. `CLAUDE_CONFIG_DIR` selects the folder; the default is `~/.claude`.

```bash
claude plugin marketplace add 'OWNER/agent-safeguards#<tag>'
claude plugin install agent-safeguards@agent-safeguards --scope user
python3 harness/claude/install --config-dir "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
```

Then install the Codex safeguards once per machine and verify both harnesses. Add one `--config-dir` for each additional Claude Code config folder.

```bash
python3 harness/codex/install
python3 harness/doctor --config-dir "$HOME/.claude"
```

With only one harness, skip the other's installer and pass `--harness claude` or `--harness codex` to `doctor`. Run `/hooks` in Codex to review and trust the installed hooks.

What the installers change, which tools each guard covers, and what a guard timeout does are in [machine safeguards](docs/machine-safeguards.md).

## Update the machine safeguards

`claude plugin marketplace update` keeps the marketplace on the tag it was added at. To move to a new tag, remove the marketplace and add it again, as [kit versions](docs/machine-safeguards.md#kit-versions) explains. Run these in the kit clone at the new release tag, not in a repository that pins the kit: its `.claude/settings.json` also declares the marketplace. Replace `OWNER` and `<tag>` as above.

```bash
claude plugin marketplace remove agent-safeguards --scope user
claude plugin marketplace add 'OWNER/agent-safeguards#<tag>'
claude plugin install agent-safeguards@agent-safeguards --scope user
python3 harness/claude/install --config-dir "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
python3 harness/doctor --harness claude --config-dir "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
```

## Tech stack

| Area | Tools |
|---|---|
| Runtime | ![Python](https://img.shields.io/badge/Python_3.14-3776AB?logo=python&logoColor=white) Standard library only in anything a repository runs |
| Harnesses | ![Claude Code](https://img.shields.io/badge/Claude_Code-D97757?logo=claude&logoColor=white) ![Codex](https://img.shields.io/badge/Codex-111111) |
| CI and pins | ![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-2088FF?logo=githubactions&logoColor=white) ![pre-commit](https://img.shields.io/badge/pre--commit-FAB040?logo=precommit&logoColor=black) ![Renovate](https://img.shields.io/badge/Renovate-1A1F6C?logo=renovate&logoColor=white) |
| Development | ![uv](https://img.shields.io/badge/uv-DE5FE9?logo=uv&logoColor=white) ![Ruff](https://img.shields.io/badge/Ruff-D7FF64?logo=ruff&logoColor=black) ![pytest](https://img.shields.io/badge/pytest-0A9EDC?logo=pytest&logoColor=white) ![just](https://img.shields.io/badge/just-1E1E1E?logo=just&logoColor=white) ![mise](https://img.shields.io/badge/mise-2B2B2B) |

## License

MIT. Adopted skills retain the licences in their own folders.
