# Repository adoption

This page adds the kit's checks to a repository. It covers the files to copy, the pull requests to
open and the settings to change. The [glossary](glossary.md) defines the terms.

You need:

- **Python 3.14 or newer** as `python3`, and **pre-commit 4.4.0 or newer**, on each machine that
  commits. The kit's pre-commit hooks run on them.
- **Renovate** enabled on the repository, for updates.
- **Your own login** with admin access to the repository, for its settings and workflow file. The
  agents' [GitHub App](machine-safeguards.md#agent-identity) can change neither.

## Add the repository files

1. Create `.agent-safeguards.toml` with the repository's work types, `fast` and `full` checks,
   and repository commands. [Work types](work-types.md) defines the lists and starting sets.
   CI runs the kit's checks, then the optional `setup` script, then the repository commands.
2. Copy the files in [`templates/repo/`](../templates/repo/), hidden ones included, and
   [pin the kit](#pin-the-kit).
3. Merge the rules in `AGENTS.kit.md` into the repository's `AGENTS.md`, then delete
   `AGENTS.kit.md`. The rules call the repository's gate `just check`; add that recipe, or name
   your own command. A `justfile` goes in the [gate-only pull request](#merge-in-two-pull-requests).
   `templates/repo/` also holds the pull request template and an empty `docs/plans/` folder for
   agents' plans.
4. Generate `CLAUDE.md` from `AGENTS.md`. The hook needs the filled-in `.pre-commit-config.yaml`
   on disk, not committed. It reports a failure when it writes the file; that is expected.

   ```bash
   pre-commit run sync-claude-md --all-files
   ```

   If each `CLAUDE.md` is a symlink to its `AGENTS.md`, `instructions-lint` passes it as is. Drop
   `- id: sync-claude-md` from `.pre-commit-config.yaml`, because the hook would replace the
   symlink with a copy.

### Pin the kit

The copied files pin the kit in three places:

| Pin | File |
|---|---|
| CI action | `.github/workflows/agentic.yml` |
| Pre-commit hooks | `.pre-commit-config.yaml` |
| Renovate preset | `renovate.json` |

In all three, replace `OWNER` with the kit owner's GitHub name. Replace `<tag>` with the newest
release tag and `<sha>` with that tag's commit. This lists the newest tags, each after its commit.
Where a tag has a second line ending in `^{}`, use that one:

```bash
git ls-remote --tags --sort=-v:refname https://github.com/OWNER/agent-safeguards | head -4
```

If your commands need tools in CI, install them in the workflow's `setup` input. The copied
workflow has it commented out.

## Merge in two pull requests

Open the instructions pull request first. It adds the pull request template, `docs/plans/`,
`AGENTS.md` and `CLAUDE.md`.

After it merges, open a gate-only pull request with `.agent-safeguards.toml`,
`.claude/settings.json` and the three pin files. Add the `justfile` if you wrote one.
`gate-change` rejects a pull request that mixes gate files with other changes.
[Work types](work-types.md#gate-files) lists the gate files and the docs that may go with them.

## Set the repository policy

Enable rebase merges, delete merged branches and disable the other merge methods:

```bash
gh repo edit OWNER/REPO --enable-rebase-merge --enable-squash-merge=false --enable-merge-commit=false --delete-branch-on-merge
```

Require the `agentic` workflow's `check` job on the default branch. Where agents act as the GitHub
App, use a ruleset that lists no bypass actors. Also require one approval, unless a
standing permission lets agents merge. The [`gh` cheatsheet](gh-cheatsheet.md#ruleset) shows the
script that sets one. From the repository, run the kit clone's `harness/doctor --repo` to check its pull request
rule, required checks and bypass actors.

## Set up each clone

Each developer installs the pre-commit hooks once per clone. The guards come from the
[machine safeguards](machine-safeguards.md#install), not from the repository.

```bash
pre-commit install
```

The hooks run the fast checks and regenerate `CLAUDE.md` on each commit. Renovate proposes one
pull request per kit release and updates all three pins. `pr-evidence` lets that
pull request pass without naming an issue. Renovate does not update the deny rules copied into
`.claude/settings.json`.

The preset groups minor, patch and digest updates into one pull request,
[opened on the first day of each month](https://docs.renovatebot.com/key-concepts/scheduling/)
(UTC). A digest update moves a pinned commit or image digest, such as an action's `# v7` pin.
An open group can still take a new update after the 1st.
Major updates and kit releases come on their own, as soon as they are ready.

The preset makes Renovate wait 14 days after any release. A fix that Renovate raises from a
[vulnerability alert](https://docs.renovatebot.com/configuration-options/#vulnerabilityalerts)
skips the wait and the monthly schedule. On GitHub, alerts need the dependency graph and Dependabot alerts enabled.
GitHub
[raises no alert](https://docs.github.com/en/code-security/dependabot/dependabot-alerts/about-dependabot-alerts)
for any action pinned by commit.
So a fix for a `# v7` pin lands in the monthly group, as a digest update.
You can request it sooner on the Dependency Dashboard.
A repo that extends only the kit's preset must first
[add `:dependencyDashboard`](https://docs.renovatebot.com/key-concepts/dashboard/) to its `extends`.
The kit
has published no security advisory, so its own guard fixes wait too. Renovate
[holds a release with no timestamp](https://docs.renovatebot.com/key-concepts/minimum-release-age/)
until you request it on the Dependency Dashboard.
The same hold applies to a digest update with no timestamp, such as a GHCR image.

### Remove an old plugin pin

A repository adopted earlier also declares the plugin in `.claude/settings.json`. Remove
`extraKnownMarketplaces` and `enabledPlugins` from it in a gate-only pull request. The next
`harness/update` on each machine then removes that repository's project-scope plugin install.
