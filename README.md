# agent-safeguards

Safeguards for AI coding agents. Checks judge what agents produce, guards block risky actions, and skills guide how agents write code, tests and pull requests.

Each release is a `v*` tag: `git ls-remote --tags --refs --sort=-v:refname origin 'v*'` in a kit clone lists the newest first, and [CHANGELOG.md](CHANGELOG.md) records what each one changes. Repositories pin the kit to a release and copy only the files they need.

New to the kit? [Start here](docs/start-here.md) for a reading order, a glossary of the kit's terms and a map of its parts.

## What it provides

- **Checks** run before commits and in CI. A check that cannot run fails closed.
- **Guards** run in Claude Code and Codex and block actions such as pushing to the default branch, merging with `gh pr merge --admin` or without a pull request, and reading secrets.
- **Skills** load project conventions when an agent needs them instead of adding every rule to every session.

[Work types](docs/work-types.md) define a repository's checks, [change classes](docs/change-classes.md) define review depth, and [promotion](docs/promotion.md) defines when agents may work unattended.

## Adopt the kit in a repository

The kit is public so that any repository can pin it. Only its owner changes it, and it accepts no outside issues or pull requests.

1. Create `.agent-safeguards.toml` with the repository's work types, `fast` and `full` checks, and repository commands. See [work types](docs/work-types.md). Until the base branch contains this file, CI warns and uses the pull request's copy. CI runs the kit's checks first, then the action's optional `setup` script in the pull request's checkout to install the tools the repository commands need, then the repository commands; a failing kit check stops the job before `setup` runs.
2. Copy `templates/repo/`, replace `OWNER` with the kit owner's GitHub name, `<tag>` with the newest release tag, and `<sha>` with that tag's commit:

   | Pin | File | Access requirement |
   |---|---|---|
   | CI action | `.github/workflows/agentic.yml` | None |
   | Pre-commit hook | `.pre-commit-config.yaml` | None: the template clones over HTTPS |
   | Claude Code plugin | `.claude/settings.json` | A trusted repository folder. Without a GitHub SSH key, set `CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1`. |
   | Renovate preset | `renovate.json` | The Renovate app installed on the kit repository |

   The templates also include the pull request template, an empty `docs/plans/` folder for agents' plans, and `AGENTS.kit.md`, whose rules belong in the repository's `AGENTS.md`.
3. Update `AGENTS.md`, then generate `CLAUDE.md` from it with pre-commit 4.4.0 or newer. `instructions-lint` fails while `CLAUDE.md` is missing or stale. The hook reports a failure when it writes the file; that is expected.

   ```bash
   pre-commit run sync-claude-md --all-files
   ```

   A repository that keeps each `CLAUDE.md` as a symlink to its `AGENTS.md` passes `instructions-lint` as is. It drops `- id: sync-claude-md` from `.pre-commit-config.yaml`, because the hook replaces a symlink with a generated copy for tools and Windows checkouts that do not follow links.

4. Open two pull requests. First add the pull request template, `docs/plans/`, `AGENTS.md` and `CLAUDE.md`. Then add `.agent-safeguards.toml` and the four pin files in a gate-only pull request; `gate-change` rejects a pull request that mixes these files, or any path listed in `protected_paths`, with other changes.
5. Set pull requests to merge by rebase only, so each branch commit lands on the default branch as written, and to delete the branch once its pull request merges:

   ```bash
   gh repo edit OWNER/REPO --enable-rebase-merge --enable-squash-merge=false --enable-merge-commit=false --delete-branch-on-merge
   ```

6. Require the `agentic` workflow's `check` job on the default branch.
7. After trusting the repository folder, each developer installs the project plugin and the pre-commit hooks once per clone. The hooks run the fast checks and regenerate `CLAUDE.md` on each commit:

   ```bash
   claude plugin install agent-safeguards@agent-safeguards --scope project
   pre-commit install
   ```

Renovate proposes one pull request for each kit release and updates all four pins. The deny rules copied into `.claude/settings.json` do not update with the plugin.

## Install the machine safeguards

Python 3.14 or newer must be available as `python3` for the installers, `doctor` and the session-start hook. The guards run on `python3.14` from `PATH`, or on `python3` when it is 3.14 or newer; without either, every guard blocks its tool call and names an install command. `doctor` also requires `uv`, and Claude Code 2.1.295 or newer, the first version that can block a call when a guard times out.

From a clone at the newest release tag, install the Claude Code plugin and safeguards once per Claude Code config folder, replacing `<tag>` with that tag. `CLAUDE_CONFIG_DIR` selects the folder; the default is `~/.claude`.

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

On a machine with only one harness, skip the other's installer and pass `--harness claude` or `--harness codex` to `doctor`, which then tests and records only that harness. `--config-dir` is needed only for Claude Code.

The Claude Code installer preserves existing settings and the owner's deny rules, installs the kit's current deny rules, removes ones a later kit drops, and disables auto-updates. It lists the kit's rules in `settings.agent-safeguards.json` beside each `settings.json`; for a symlink, the record sits beside the target and takes its name. The Codex installer preserves existing configuration, adds guards, disables the update check and links the kit's skills. Run `/hooks` in Codex to review and trust the installed hooks. Codex calls each guard through `guards/run`, which allows a call only when the kit's wiring no longer lists that guard, so a kit update cannot lock Codex out; a missing hook for a listed guard blocks. Entries written by an installer before `guards/run` existed still block on a dropped guard until `harness/codex/install` reruns. `doctor` and each Codex session name entries for dropped guards.

`doctor` runs the guard contract and parity tests, then records the harness versions that passed. Each session warns when its own harness runs an unrecorded version.

In Claude Code, `no-main-push` sees `Bash` and MCP tools; `no-iac-mutation` sees `Bash`; `no-secret-read` sees `Bash` and the file tools (`Read`, `Edit`, `Write`, `NotebookEdit`, `Grep`, `Glob`, `Artifact`, `SendUserFile`). `Monitor` and `PowerShell` run commands, and `LSP` queries code through a language server, without passing a guard; `PowerShell` is opt-in on macOS, Linux and WSL, and `LSP` stays inactive until a code-intelligence plugin is installed. An MCP server that reads local files does so without passing `no-secret-read`. A guard that runs past its 10-second timeout blocks the call, through the hook's `"onFailure": "block"`, which needs [Claude Code 2.1.295 or later](https://code.claude.com/docs/en/hooks). Codex has no such setting and [lets the call through](https://github.com/openai/codex/blob/7194b2177643f3c639cfc5b29f6398c545b0e7e2/codex-rs/hooks/src/events/pre_tool_use.rs#L211-L217) when a guard times out. Before running `doctor` for a new Claude Code version, check its tools reference for new tools that run commands, or read or send files.

The user-scope plugin stays pinned to the tag installed on the machine; Renovate updates only repository pins. Running different kit versions at machine and repository scope is untested, so each Claude Code session in a repository that pins the kit warns when the running plugin's version differs from that pin.

## Update the machine safeguards

`claude plugin marketplace update` keeps the marketplace on the tag it was added at. Adding it again at another tag fails while user settings still declare the old one, so remove the marketplace first. The remove also uninstalls every plugin installed from it, and the install step puts the plugin back.

In a clone at the new release tag, replacing `<tag>` with that tag:

```bash
claude plugin marketplace remove agent-safeguards --scope user
claude plugin marketplace add 'OWNER/agent-safeguards#<tag>'
claude plugin install agent-safeguards@agent-safeguards --scope user
python3 harness/claude/install --config-dir "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
python3 harness/doctor --harness claude --config-dir "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
```

Run these in the kit clone, not in a repository that pins the kit, whose `.claude/settings.json` also declares the marketplace.

## License

MIT. Adopted skills retain the licences in their own folders.
