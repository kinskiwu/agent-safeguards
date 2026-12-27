# Machine safeguards

What `harness/claude/install`, `harness/codex/install`, `harness/update`, `harness/doctor` and `harness/app-token` do, and where the guards stop. The install commands are in the [README](../README.md#install-the-machine-safeguards). The [threat model](threat-model.md) says what the guards defend against.

## What the installers change

The Claude Code installer:

- keeps existing settings and the owner's deny rules;
- installs the kit's current deny rules and removes ones a later kit drops;
- disables auto-updates and, by default, plugin auto-updates (see [plugin updates](#plugin-updates));
- lists the kit's rules in `settings.agent-safeguards.json` beside each `settings.json`. For a symlink, the record sits beside the target and takes its name.

The Codex installer keeps existing configuration, adds the guards, disables the update check and links the kit's skills.

Codex calls each guard through `guards/run`. A call passes only when the kit's wiring no longer lists that guard, so a kit update cannot lock Codex out. A missing hook for a listed guard blocks. `doctor` and each Codex session name entries for dropped guards.

## `doctor`

`doctor` runs three test sets:

- the guard contract tests, which call the guards directly;
- the deny-rule tests, which check the deny rules directly;
- the parity tests, which route sample payloads through the kit's hook wiring for both harnesses.

It records each running harness version only when every check passes, both harnesses included. `--skip-tests` runs the other checks and records nothing.

`doctor` also fails when Codex enables the kit as a plugin. `harness/update` never moves that copy, so it falls behind.

The session-start hook runs once, when a new session starts. It warns when the running harness has no recorded version, or runs a different one.

## Agent identity

`harness/app-token` makes git and `gh` act as the agents' GitHub App in the owner's repos. It reads `~/.config/agent-safeguards/app-token.json`:

```json
{"client_id": "Iv23...", "installation_id": 12345678, "private_key": "~/keys/agents-app.pem", "owner": "OWNER"}
```

`setup` scopes both tools to `https://github.com/OWNER/`:

- git gets a credential helper under `credential.https://github.com/OWNER/.helper`, which first clears every other helper.
- git rewrites the owner's remotes to HTTPS, so pushes reach the helper, even under a wider SSH rewrite.
- A `gh` shim in `--bin-dir` sets `GH_TOKEN` when the command targets the owner. A repo flag or `GH_REPO` decides alone. Otherwise an argument starting with the owner's URL, API path or `OWNER/`, or a remote, does.

Repos of other owners, such as a work organisation, keep their normal login.

Inside the scope nothing falls back. A missing config or key, or a failed mint, stops git and `gh` with the next step. After the App helper, a last helper prints `quit=1`, so git stops even when the App helper crashes.

`app-token token` prints the installation token. It caches the token in `~/.cache/agent-safeguards/app-token.json`, mode 0600, and mints a new one when under 5 minutes remain.

git matches the scope's path case-sensitively, so a remote spelled `https://github.com/Owner/` escapes it. Keep remotes spelled as the scope is.

`doctor --repo` checks only the current repo's remote and server rules, with the `gh` token an agent gets there. It reads, and changes nothing. It fails when:

- any `origin` push URL goes over SSH, holds a password, or reaches another credential helper before the App's;
- no ruleset protects the default branch;
- the token can bypass a ruleset, or a ruleset lists bypass actors;
- the branch needs no pull request; a pull request rule with `0` approvals passes;
- the branch requires no status check, or a required check has no pinned source;
- the token can list deploy keys, which needs Administration access;
- GitHub's answer cannot be read, or holds more rules than one page.

### Reviewer identity

Three identities keep the duties apart: the author App writes, the reviewer App reviews and only the owner approves. The [reviewer workflow](../.github/workflows/reviewer.yml) posts reviews as the reviewer App. That App needs only **Pull requests: Read and write**. It never approves, and an approval from it would not count.

The workflow reads these settings, which only the owner changes:

| Where | Name | Holds |
|---|---|---|
| Repository variable | `REVIEWER_LOGIN` | The reviewer App's login, ending in `[bot]` |
| Repository variable | `AUTHOR_LOGIN` | The author App's login, ending in `[bot]` |
| `reviewer-model` environment secret | `CLAUDE_CODE_OAUTH_TOKEN` | The owner's subscription token, from `claude setup-token` |
| `reviewer-post` environment variable | `REVIEWER_CLIENT_ID` | The reviewer App's client ID |
| `reviewer-post` environment secret | `REVIEWER_PRIVATE_KEY` | The reviewer App's private key |

The subscription token is static and valid for one year. Runs draw on the plan's usage limits, and the workflow sets no cap across runs. The owner replaces it before it expires. Keep [usage credits](https://support.claude.com/en/articles/12429409-extra-usage-for-paid-claude-plans) off, or set their monthly spend limit.

To revoke it, the owner uses [claude.ai settings](https://support.claude.com/en/articles/10310342-how-do-i-log-out-of-all-active-sessions). Deleting the GitHub secret does not revoke the token.

Both environments must accept only the `main` branch. [This command](gh-cheatsheet.md#reviewer-workflow) checks it. An Actions policy allows `pull_request_target` for this workflow file only. The author App has no Workflows, Secrets, Environments or Variables permission.

## What each guard sees

In Claude Code:

| Guard | Tools it sees |
|---|---|
| `no-main-push` | `Bash` and MCP tools |
| `no-iac-mutation` | `Bash` |
| `no-secret-read` | `Bash`, `Read`, `Edit`, `Write`, `NotebookEdit`, `Grep`, `Glob`, `Artifact`, `SendUserFile` |

A `Bash` guard also reads the files a command runs as shell, and judges their text as if typed:

- A shell script run as `./x.sh`, `sh x.sh`, `bash x.sh`, `source x.sh` or `. x.sh`, and the scripts it runs in turn.
- The recipe a `make` or `just` call names, with its dependencies.

It blocks when the files hold more than 64 KiB in all, give more than 128 KiB of text to judge, nest more than 4 deep, or cannot be read. It reads a path that starts with `$PWD` or `$HOME`. It blocks any other path the shell builds when a shell runs it or its name ends in `.sh`, and a script the same command writes with a redirect or `tee`. A file run as `./x` whose `#!` line names another interpreter, such as `python3`, is not read, and neither is a program on any other built path.

Gaps:

- `Monitor` and `PowerShell` run commands without passing a guard. `PowerShell` is opt-in on macOS, Linux and WSL.
- `LSP` queries code through a language server without passing a guard. It stays inactive until a code-intelligence plugin is installed.
- An MCP server that reads local files does so without passing `no-secret-read`.

Before running `doctor` for a new Claude Code version, check its tools reference. Look for new tools that run commands, or read or send files.

## Learn from a guard miss or false block

A miss is an unsafe command a guard allowed. A false block is a safe command a guard blocked. Record each one as a case before fixing it:

```bash
guards/learn-case <guard> '<command text>' --blocks   # a miss: the guard should block it
guards/learn-case <guard> '<command text>' --allows   # a false block: the guard should allow it
```

The command runs the guard on the text in the current directory and prints today's decision. The saved case runs in a plain test repo, so a `no-main-push` decision that depends on your repo's config can differ. It then appends a `bash(...)` case to `LEARNED_CASES` in [`guards/tests/cases.py`](../guards/tests/cases.py). It refuses an unknown guard and a guard and command that already have a case.

`just test` now fails on that case until the guard decides the other way. Commit the failing case first, then the fix. A guard fix goes in a pull request of its own. Keep the case afterwards, because a known-bad case is never deleted.

Only the owner runs `guards/learn-case`, on a command from a real session; `harness/mine-sessions --candidates` proposes them. The [threat model](threat-model.md#reporting-a-miss-or-a-false-block) says why a guard changes only on such a case.

Two things are not built, because the cases already carry what they would add:

- A log of block events cannot see a miss, and cannot tell a false block from a correct one. It would also add a write path to a guard that must fail closed.
- Release notes come from the fix pull requests, as [CONTRIBUTING](../CONTRIBUTING.md#release) describes. `CHANGELOG.md` is a gate file, so a case never edits it.

### Find false blocks in past sessions

[`harness/mine-sessions`](../harness/mine-sessions) reads Claude Code transcripts and Codex session logs. It counts guard blocks, skill loads and CI failures. It reads only sessions from repos that `~/.config/agent-safeguards/learn.toml` lists by folder name:

```toml
include = ["agent-safeguards", "my-app"]
```

With no file it collects nothing, and a session in any other repo leaves no record.

```bash
harness/mine-sessions --since 2026-12-01
harness/mine-sessions --since 2026-12-01 --candidates
```

The first prints blocks by guard and reason code, and each guard's unjudged share: blocks the guard could not read or crashed on. The second also prints a `guards/learn-case ... --allows` command for each unjudged block. Records go to `~/.local/state/agent-safeguards/` with mode 0600, never into a repo.

Rewrite each candidate in a generic form before running it, with no private project, person, host or path, because `cases.py` is public.

The `retro` skill runs `mine-sessions` and reads its summary instead of raw session logs.

## Guard timeouts

A guard that runs past its 10-second timeout blocks the call in Claude Code. The hook's `"onFailure": "block"` does this and needs [Claude Code 2.1.295 or later](https://code.claude.com/docs/en/hooks). Codex has no such setting and [lets the call through](https://github.com/openai/codex/blob/7194b2177643f3c639cfc5b29f6398c545b0e7e2/codex-rs/hooks/src/events/pre_tool_use.rs#L211-L217).

## Kit versions

`harness/update` moves a machine to a kit release.

Each session warns when the repository's CI action pin differs from the running kit. For a newer pin, the warning names the `harness/update` command. For an older pin, it asks you to update the repository's pins.

### Update the machine safeguards

Run `harness/update` with the new release tag from any kit clone:

```bash
python3 harness/update <tag>
```

It runs these steps and stops at the first that fails:

1. It checks out the tag in `${XDG_DATA_HOME:-~/.local/share}/agent-safeguards/<tag>`. It refuses a folder at another commit or with local changes.
2. It points the user-scope `agent-safeguards` marketplace at that folder, then installs and updates the plugin at user scope.
3. It removes the kit's project-scope plugin installs. It names and skips a project that still enables the plugin in `.claude/settings.json`. It also skips a deleted project folder it cannot recreate.
4. It runs that folder's Claude Code and Codex installers, then `doctor` for both harnesses.

`--config-dir` selects a Claude Code config folder; repeat it for each folder. The default is `$CLAUDE_CONFIG_DIR`, or `~/.claude`.

### Plugin updates

The Claude Code installer sets `DISABLE_AUTOUPDATER=1`, which stops Claude Code and plugin auto-updates. Pass `--no-freeze-plugins` to `harness/update` or `harness/claude/install` to set `FORCE_AUTOUPDATE_PLUGINS=1` as well. Plugins then update again, while Claude Code stays frozen.

Frozen is the default. An updated plugin can add hooks that run beside the guards, and `doctor` never tested them.
