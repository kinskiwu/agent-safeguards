# Machine safeguards

This page installs and updates the kit on a machine. It then says what the installers change and what each guard sees. The [threat model](threat-model.md) says what the guards defend against and where they stop.

## Install

You need:

- **Python 3.14 or newer** as `python3`. The installers, `doctor` and the session-start hook use it. The guards run on `python3.14` or `python3` from `PATH`. Without one, every guard blocks and names an install command.
- **`uv`**, for `doctor`.
- **Claude Code 2.1.295 or newer**, if you use Claude Code. Older versions do not block on a [guard timeout](#guard-timeouts), and `doctor` fails them.

Work from a clone at the newest release tag. In every command, replace `OWNER` with the kit owner's GitHub name and `<tag>` with that tag:

```bash
git clone https://github.com/OWNER/agent-safeguards.git
cd agent-safeguards
git checkout <tag>
```

Then do the steps for each harness you use.

### Claude Code

Install the plugin and safeguards once per config folder. `CLAUDE_CONFIG_DIR` selects the folder, and the default is `~/.claude`. Without a GitHub SSH key, set `CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1` first.

```bash
claude plugin marketplace add 'OWNER/agent-safeguards#<tag>'
claude plugin install agent-safeguards@agent-safeguards --scope user
python3 harness/claude/install --config-dir "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
python3 harness/doctor --harness claude --config-dir "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
```

**Expected result:** `doctor` prints `doctor: recorded claude <version> as contract-tested` when everything passes.

For each additional config folder, set `CLAUDE_CONFIG_DIR` to its path and run all four commands again.

### Codex

Install once per machine:

```bash
python3 harness/codex/install
python3 harness/doctor --harness codex
```

**Expected result:** `doctor` prints `doctor: recorded codex codex-cli <version> as contract-tested` when everything passes.

Then run `/hooks` in Codex to review and trust the installed hooks.

### Agents' GitHub App

This step is optional. It gives agents their own GitHub login in the owner's personal repos. [Agent identity](#agent-identity) shows it.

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

It records each running harness version only when every check passes. Without `--harness`, it checks both harnesses and both must pass. `--skip-tests` runs the other checks and records nothing.

`doctor` also fails when Codex enables the kit as a plugin. `harness/update` never moves that copy, so it falls behind.

The session-start hook runs once, when a new session starts. It warns when the running harness has no recorded version, or runs a different one.

## Agent identity

In the owner's personal repos, agents act as a GitHub App. `harness/app-token` makes git and `gh` use it there.

Write the App's config to `~/.config/agent-safeguards/app-token.json`:

```json
{"client_id": "Iv23...", "installation_id": 12345678, "private_key": "~/keys/agents-app.pem", "owner": "OWNER"}
```

Then wire git and `gh` once per machine. `--bin-dir` must come before the real `gh` on `PATH`:

```bash
python3 harness/app-token setup --bin-dir "$HOME/.local/bin"
```

In each personal repo, run the kit clone's `harness/doctor --repo`. It checks the remote and the server rules agents rely on.

`setup` scopes both tools to `https://github.com/OWNER/`:

- git gets a credential helper under `credential.https://github.com/OWNER/.helper`, which first clears every other helper.
- git rewrites the owner's remotes to HTTPS, so pushes reach the helper, even under a wider SSH rewrite.
- A `gh` shim in `--bin-dir` sets `GH_TOKEN` when the command targets the owner. A repo flag or `GH_REPO` decides alone. Otherwise an argument starting with the owner's URL, API path or `OWNER/`, or a remote, does.

Repos of other owners, such as a work organisation, keep their normal login.

The agents' App has no Workflows, Secrets, Environments or Variables permission.

Inside the scope nothing falls back. A missing config or key, or a failed mint, stops git and `gh` with the next step. After the App helper, a last helper prints `quit=1`, so git stops even when the App helper crashes.

`app-token token` prints the installation token. It caches the token in `~/.cache/agent-safeguards/app-token.json`, mode 0600, and mints a new one when under 5 minutes remain.

git matches the scope's path case-sensitively, so a remote spelled `https://github.com/Owner/` escapes it. Keep remotes spelled as the scope is.

`doctor --repo` reads only the current repo's remote and server rules, with the `gh` token an agent gets there. It changes nothing. It fails when:

- any `origin` push URL goes over SSH, holds a password, or reaches another credential helper before the App's;
- no ruleset protects the default branch;
- the token can bypass a ruleset, or a ruleset lists bypass actors;
- the branch needs no pull request; a pull request rule with `0` approvals passes;
- the branch requires no status check, or a required check has no pinned source;
- the token can list deploy keys, which needs Administration access;
- GitHub's answer cannot be read, or holds more rules than one page.

### Merging with `merge-pr`

In the owner's repos, `checks/merge-pr` is how an agent merges. Run it from a kit clone or release:

```bash
python3 <kit>/checks/merge-pr --check 12   # print what is missing, change nothing
python3 <kit>/checks/merge-pr 12           # merge when nothing is missing
```

Name another repo with `-R OWNER/REPO` or the pull request's URL. It merges only when:

- the pull request is open and not a draft;
- a `**Tech lead:**` comment from the App names the head commit's patch, as `**Merge <commit>.**`;
- a `**Reviewer:**` comment from the App names it too, unless the files need 0 review rounds;
- every blocking finding is closed, or settled in the tech lead's comment;
- no issue titled "Agent merges paused" is open.

A `**Reviewer:**` comment with a line outside the `conventions` record format stops the merge. So does a `Settled` line that does not start with one open finding's whole defect text.

The exact revert of a broken merge needs no review and passes the pause. The pause issue must name that one pull request, as `#12` or its URL. The App or the owner must open it. The broken pull request must have merged by rebase.

`merge-pr` and `no-main-push` read the owner from `app-token.json`. Without the file, `merge-pr` merges nothing, and the guard allows plain `gh` merges. `AGENTIC_APP_CONFIG` names another file, for tests.

## Standard ruleset

`harness/rulesets.py` compares repos with one standard ruleset. Only the owner runs it with `--apply`.

The standard for each default branch:

- no deletion and no force push;
- a pull request, merged by rebase only;
- an up-to-date branch before a merge;
- required status checks, each pinned to the app that runs it;
- no bypass actors.

Name the repos as arguments, and sign in as yourself:

```bash
python3 harness/rulesets.py OWNER/REPO OWNER/OTHER --check check --gh /opt/homebrew/bin/gh
```

| Flag | What it does |
|---|---|
| `--apply` | Sets the standard. Without it, the command changes nothing. |
| `--check NAME` | Requires this status check in every named repo. Repeat it for more checks. |
| `--approvals N` | Requires at least `N` approvals. The default is `0`. |
| `--gh PATH` | Runs this `gh`. Use the real one where the agents' shim comes first on `PATH`. |

GitHub hides bypass actors from a login that cannot edit the ruleset. Such a run reports the repo as failed.

With `--apply`, the command:

1. checks that the login administers every repo, and changes nothing if not;
2. adds or updates one ruleset, `agent-safeguards standard`;
3. prints, then empties, the bypass list of other rulesets on the default branch;
4. reads each changed repo again and reports what still differs.

[Rulesets add up](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets), and the strictest rule wins, so stricter rules stay. The command names them. With `--check`, it also names the other required checks.

A check counts as recent if it ran on one of the ten pull requests updated last, however old the run.

Before it changes a repo, it names the app each check will be pinned to. Keep the printed bypass actors to restore them by hand.

It leaves a repo unchanged, and says why, when:

- no check is required and you named none with `--check`;
- no recent pull request ran a required check, or several apps run it;
- a ruleset or repo setting forbids rebase merges;
- a ruleset or classic branch protection requires signed commits, because GitHub does not sign rebased commits;
- a ruleset with bypass actors holds a rule outside the standard, such as `update`;
- a ruleset with bypass actors needs a code owner, a named reviewer, last push approval or more approvals than `--approvals`;
- `agent-safeguards standard` exists but is not in force on the default branch.

It stops a repo when it cannot read the classic protection. Before it empties a bypass list, it checks every required check, pinned or not.

A repo is `partly changed` when a run stops or still differs after a write. Read its lines, then run the command again.

The last line is a short result to paste. The exit code is `0` only when every repo matches or changed to the standard.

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

## Guard timeouts

A guard that runs past its 10-second timeout blocks the call in Claude Code. The hook's `"onFailure": "block"` does this and needs [Claude Code 2.1.295 or later](https://code.claude.com/docs/en/hooks). Codex has no such setting and [lets the call through](https://github.com/openai/codex/blob/7194b2177643f3c639cfc5b29f6398c545b0e7e2/codex-rs/hooks/src/events/pre_tool_use.rs#L211-L217).
