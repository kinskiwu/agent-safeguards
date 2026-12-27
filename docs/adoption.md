# Repository adoption

The [README](../README.md#adopt-the-kit-in-a-repository) gives the short path. This page gives
the full order, including repository settings and the cases that need different setup.

## Add the repository files

1. Create `.agent-safeguards.toml` with the repository's work types, `fast` and `full` checks,
   and repository commands. [Work types](work-types.md) defines the lists and starting sets.
   Until the base branch has this file, CI warns and uses the pull request's copy. CI runs the
   kit's checks, then the optional `setup` script, then the repository commands.
2. Copy `templates/repo/`. Replace `OWNER` with the kit owner's GitHub name, `<tag>` with the
   newest release tag, and `<sha>` with that tag's commit. The three pins and their files are in
   the [README](../README.md#adopt-the-kit-in-a-repository).
3. Merge the rules in `AGENTS.kit.md` into the repository's `AGENTS.md`. The copy also holds the
   pull request template and an empty `docs/plans/` folder for agents' plans.
4. Generate `CLAUDE.md` from `AGENTS.md` with pre-commit 4.4.0 or newer. The hook reports a
   failure when it writes the file; that is expected.

   ```bash
   pre-commit run sync-claude-md --all-files
   ```

   If each `CLAUDE.md` is a symlink to its `AGENTS.md`, `instructions-lint` passes it as is. Drop
   `- id: sync-claude-md` from `.pre-commit-config.yaml`, because the hook would replace the
   symlink with a copy.

## Merge in two pull requests

Open the instructions pull request first. It adds the pull request template, `docs/plans/`,
`AGENTS.md` and `CLAUDE.md`.

After it merges, open a gate-only pull request with `.agent-safeguards.toml`,
`.claude/settings.json` and the three pin files. `gate-change` rejects a pull request that
mixes these files, or any path in `protected_paths`, with changes other than Markdown docs.

## Set the repository policy

Enable rebase merges, delete merged branches and disable the other merge methods:

```bash
gh repo edit OWNER/REPO --enable-rebase-merge --enable-squash-merge=false --enable-merge-commit=false --delete-branch-on-merge
```

Require the `agentic` workflow's `check` job on the default branch. Where agents act as the GitHub
App, use a ruleset that lists no bypass actors. Also require one approval, unless a
standing permission lets agents merge. The [`gh` cheatsheet](gh-cheatsheet.md#ruleset) shows a
ruleset. `python3 harness/doctor --repo` checks its pull request rule, required checks and bypass
actors.

## Set up each clone

Each developer installs the pre-commit hooks once per clone. The guards come from the
[machine safeguards](../README.md#install-the-machine-safeguards), not from the repository.

```bash
pre-commit install
```

The hooks run the fast checks and regenerate `CLAUDE.md` on each commit. Renovate proposes one
pull request per kit release and updates all three pins. It does not update the deny rules copied
into `.claude/settings.json`.

A repository adopted earlier also declares the plugin in `.claude/settings.json`. Remove
`extraKnownMarketplaces` and `enabledPlugins` from it in a gate-only pull request. The next
`harness/update` on each machine then removes that repository's project-scope plugin install.
