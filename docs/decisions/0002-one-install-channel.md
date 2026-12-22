# 0002: Install the plugin once per machine

Status: Accepted.

## Context

Each adopting repo used to declare the kit plugin in `.claude/settings.json`, through `extraKnownMarketplaces` and `enabledPlugins`. Claude Code then installed the plugin per project, so every worktree held its own copy.

That pin never decided what loaded. The installs on one machine ran a release behind the repo pin. Moving a machine to a new release took five commands. Each new session printed a version skew warning.

A repo also pins the kit in three files: the CI action, the pre-commit hook and the Renovate preset.

## Options

- **Keep the repo-declared plugin.** Each repo controls its version, but installs multiply per worktree and drift from the pin.
- **One machine install.** One user-scope plugin serves every repo. The repo pins keep deciding what CI and pre-commit run.
- **Drop every repo pin.** This leaves CI with no fixed version to run, so it was not considered further.

## Decision

**One user-scope install per machine is the only plugin channel. Repos keep their CI action and pre-commit pins.**

- `harness/update <tag>` checks out the release, points the user-scope marketplace at it and installs the plugin there.
- It removes the kit's project-scope installs, then runs both installers and `harness/doctor`.
- `templates/repo/.claude/settings.json` no longer declares the plugin. It keeps the deny rules.
- `harness/session-start` compares the running kit with the repo's CI action pin, in `ci_pin`.

[Machine safeguards](../machine-safeguards.md) describes `harness/update`. [Repository adoption](../adoption.md) says how an older repo drops its plugin pin.

## Consequences

- **Gained.** One command moves both harnesses to a release.
- **Gained.** No worktree holds its own plugin copy, so no copy lags.
- **Kept.** CI and pre-commit still run the version each repo pins, and Renovate bumps those pins.
- **Cost.** A repo cannot hold its agents to an older plugin than the machine runs. The session-start warning names the skew instead.
- **Cost.** A cloud session gets no plugin from the repo.

## What would change the decision

- Claude Code loads a repo-declared plugin reliably in cloud sessions, and the kit needs it there.
- Two repos on one machine need different kit releases at the same time.
