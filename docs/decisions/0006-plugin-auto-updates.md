# 0006: Freeze plugin updates unless the installer flag allows them

Status: Accepted.

## Context

The Claude Code installer sets `DISABLE_AUTOUPDATER=1`. That freezes Claude Code at the version `doctor` tested, which is the intended control. It also freezes every other plugin on the machine as a side effect.

An updated plugin can add a hook that runs beside the guards, and `doctor` never tested it.

## Options

- **Freeze everything, as before.** Safe, but the owner has no switch for plugin updates.
- **Always let plugins update.** Set `FORCE_AUTOUPDATE_PLUGINS=1`. Third-party code then changes silently, and `doctor` never tested it.
- **An explicit installer flag, frozen by default.** The owner chooses, and the safe choice needs no flag.

## Decision

**An explicit installer flag controls plugin updates, and frozen stays the default.**

- `harness/claude/install` takes `--freeze-plugins`, the default, and `--no-freeze-plugins`.
- `--no-freeze-plugins` adds `FORCE_AUTOUPDATE_PLUGINS=1`. Claude Code itself stays frozen either way.
- `harness/update` passes the same flag through to the installer.

[Machine safeguards](../machine-safeguards.md#plugin-updates) says what the flag changes.

## Consequences

- **Kept.** By default, no plugin changes without the owner running an update.
- **Gained.** The owner can let plugins update with one flag, and the choice is visible in the command.
- **Cost.** A frozen machine misses plugin fixes until the owner updates.

## What would change the decision

- Claude Code lets the owner allow updates for named plugins only.
- `doctor` tests the hooks of every installed plugin, not only the kit's.
