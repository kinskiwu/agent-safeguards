# Machine safeguards

What `harness/claude/install`, `harness/codex/install` and `harness/doctor` do, and where the guards stop. The install commands are in the [README](../README.md#install-the-machine-safeguards).

## What the installers change

The Claude Code installer:

- keeps existing settings and the owner's deny rules;
- installs the kit's current deny rules and removes ones a later kit drops;
- disables auto-updates;
- lists the kit's rules in `settings.agent-safeguards.json` beside each `settings.json`. For a symlink, the record sits beside the target and takes its name.

The Codex installer keeps existing configuration, adds the guards, disables the update check and links the kit's skills.

Codex calls each guard through `guards/run`. It allows a call only when the kit's wiring no longer lists that guard, so a kit update cannot lock Codex out. A missing hook for a listed guard blocks. `doctor` and each Codex session name entries for dropped guards.

## `doctor`

`doctor` runs the guard contract and parity tests, then records the harness versions that passed. Each session warns when its own harness runs an unrecorded version.

## What each guard sees

In Claude Code:

| Guard | Tools it sees |
|---|---|
| `no-main-push` | `Bash` and MCP tools |
| `no-iac-mutation` | `Bash` |
| `no-secret-read` | `Bash`, `Read`, `Edit`, `Write`, `NotebookEdit`, `Grep`, `Glob`, `Artifact`, `SendUserFile` |

Gaps:

- `Monitor` and `PowerShell` run commands without passing a guard. `PowerShell` is opt-in on macOS, Linux and WSL.
- `LSP` queries code through a language server without passing a guard. It stays inactive until a code-intelligence plugin is installed.
- An MCP server that reads local files does so without passing `no-secret-read`.

Before running `doctor` for a new Claude Code version, check its tools reference for new tools that run commands, or read or send files.

## Guard timeouts

A guard that runs past its 10-second timeout blocks the call in Claude Code, through the hook's `"onFailure": "block"`, which needs [Claude Code 2.1.295 or later](https://code.claude.com/docs/en/hooks). Codex has no such setting and [lets the call through](https://github.com/openai/codex/blob/7194b2177643f3c639cfc5b29f6398c545b0e7e2/codex-rs/hooks/src/events/pre_tool_use.rs#L211-L217).

## Kit versions

The user-scope plugin stays on the tag installed on the machine. Renovate updates only repository pins. Running different kit versions at machine and repository scope is untested, so each Claude Code session in a repository that pins the kit warns when the running plugin's version differs from that pin.
