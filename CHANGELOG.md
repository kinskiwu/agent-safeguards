# Changelog

Every release of agent-safeguards, newest first, in the [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) form with [semantic versions](https://semver.org/spec/v2.0.0.html). A repo reviewing a pin-bump PR reads the entries between its old and new version.

Releases before 0.14.0 predate this repository's history, so only the `v0.14.0` tag exists here. Repos still pinned to an earlier version read its entry below.

## Unreleased

### Added

- `checks/merge-pr <PR>` rebase-merges a PR once the agents' App posted its records and no blocking finding stands. `--check` prints what is missing and changes nothing. It needs `app-token.json` and git 2.39 or newer.
- While an "Agent merges paused" issue is open, `merge-pr` merges only the broken merge's exact revert. The App or owner opens the issue, naming that one PR. The revert needs no reviewer comment, and must need fewer than two review rounds.
- The `agent-safeguards:reviewer` agent reviews one PR, or the same change in several repos. It posts each record and has no Edit or Write tool.
- `two_round_paths` in `.agent-safeguards.toml` lists files and folders that `review-depth` gives two rounds. An older kit rejects the key, so bump the pin before setting it.
- `harness/rulesets.py` shows which repos differ from the standard ruleset, and `--apply` sets it. The owner runs it.
- `conventions` states a branch naming rule: `<type>/<short-slug>`, such as `feat/reviewer-script`. Rename a generated branch before its first push.
- In `conventions`, the tech lead asks for all folders and foreseeable questions in one message, before work starts. At the end, each owner step arrives as one script that the owner runs. It prints one result to paste, with no secrets in it.

### Changed

- `no-main-push` blocks direct merges in the owner's repos, by `gh pr merge` or API, and points at `merge-pr`. The owner is whom `app-token.json` names, and without that file these merges pass. Agents still need the owner's approval or a standing permission their rules name.
- `no-main-push` also blocks MCP tools that merge a PR or arm auto-merge, in every repo. It blocks more MCP approvals, such as a review decision of `approve`.
- `no-main-push` blocks an agent running `harness/rulesets.py --apply`.
- The reviewer posts one comment and updates it, and the tech lead posts one short comment. `merge-pr` reads both, so they follow the Records format in `conventions`. A `Settled` line with evidence, in the tech lead's comment, clears a disputed blocking finding.
- One reviewer may cover the same change in several repos. It opens every new or changed picture, and private data in one blocks the PR.
- The PR flow adds merge turns, takeovers and one session for Renovate's PRs. In the owner's repos, approval comes in chat, not at a permission prompt.
- `review-depth` gives two rounds to root `.agent-safeguards.toml`, `.claude/settings.json` and `action.yml`. It fails on an invalid config.
- `review-depth` gives at least one round to plans under `docs/plans/`, agent files under `docs/` and `SECURITY.md`. The root `LICENSE` needs none.
- The Renovate preset waits 14 days after a release, in every repo that extends it. Fixes raised from a vulnerability alert skip the wait and the monthly schedule.
- The Renovate preset groups minor, patch and digest updates monthly. Major updates and kit releases still come on their own. GitHub raises no alert for an action pinned by commit, so its security fix waits for the monthly group.
- To request such a fix sooner, a repo needs Renovate's Dependency Dashboard. The preset does not turn it on, so add `:dependencyDashboard` to `extends`.
- `harness/doctor --repo` passes a required check that any one ruleset pins, even if another leaves it unpinned.

### Fixed

- `checks/run` shows a passing check's `warning:` lines under its PASS line. A stale eval result now shows in `just check` and CI.
- `no-secret-read` allows Python's `set(...)` call in a plain, quoted heredoc that `python` runs.
- Checks list every changed file even where git sets `diff.relative`.

### Removed

- The kit's reviewer workflow, which ran in this repo only, is gone. `conventions` drops its PR flow steps and the `pull_request_target` exception.

## 0.18.0 - 2026-12-27

### Changed

- The PR flow in `conventions` has three roles. A tech lead opens the issues and merges, and a developer writes the code. A fresh reviewer reviews each PR that `review-depth` gives a round. With no tech lead, the session that wrote the code takes every step, with a fresh reviewer. PR comments start with the writer's role.
- An agent merges a PR with the owner's approval of it, or under a standing permission. A permission counts only from `AGENTS.md` or `CLAUDE.md` on the default branch, or the owner's global agent instructions. Under one, an agent merges no code it wrote and no PR that adds or changes a standing permission. It also merges no PR with an unsettled blocking finding.
- Agents merge with `gh pr merge --rebase --match-head-commit <sha>`, then run the repo's checks on the default branch.
- `harness/doctor --repo` no longer requires an approval, so a pull request rule with a count of 0 passes. It fails a default branch with no pull request rule or no required status check. A repo that requires no check adds one. To use a standing permission, set the ruleset's `required_approving_review_count` to `0`. That removes GitHub's hold on every PR, covered by the permission or not.
- The owner may record a standing permission without first counting clean PRs. [Promotion](docs/promotion.md#standing-permission) says what that gives up.

## 0.17.0 - 2026-12-25

### Added

- `review-depth` prints the minimum review rounds for a PR and the changed path that set them, so a code file among docs still gets reviewed. The kit's `full` list runs it; a repo adds it to its own list.
- `harness/app-token` mints GitHub App tokens and wires git and `gh` to the App in the owner's repos. Agents then act under their own identity, and a ruleset that requires one approval makes the owner's approval gate every merge. [Machine safeguards](docs/machine-safeguards.md#agent-identity) gives the setup.
- `harness/doctor --repo` checks the current repo's remote and server rules with the agent's `gh` token: the approval, the bypass actors and the pinned checks.
- `harness/update <tag>` moves the machine to a kit release with one command and ends in `doctor`. The installer gains a plugin freeze flag, and session start checks the machine against the CI pin.
- `harness/mine-sessions` counts guard blocks in the sessions of the repos that `~/.config/agent-safeguards/learn.toml` lists, and skill loads and CI failures in their Claude Code sessions. `retro` reads its summary instead of raw session logs.
- `conventions` gains a section on pushing back on flawed requests, a rule to reuse installed libraries, and a review step that runs `review-depth`.
- `conventions` adds PR flow steps for a repo with `.github/workflows/reviewer.yml`: mark the PR ready once CI passes, so the workflow reviews it beside one local round. The workflow itself runs in this repo only.
- The Code Review Rules block names the perspectives a review covers, after Google's guide, plus security and reuse.
- Decision records 0002 to 0010 state the install channel, merge identity, guard scope, eval cost, plugin updates, review depth, ticket keys, library reuse and the reviewer workflow.

### Changed

- `pr-evidence` checks substance, not format: it drops the word limits, the box ticks and the assignee rule, and accepts `ENG-123` ticket keys. `conventions` matches it.
- `conventions` keeps a PR description high level, with nothing after the boxes, and opens issues and PRs without `--assignee @me`.
- The PR flow in `conventions` asks the owner to merge, then merges with `--rebase` once the owner approves that PR.
- `skills-lint` warns on a missing or stale eval result in a pull request and fails it only with `--release`. `evals/run.py` reuses the last result's without-skill arms while the suite and the runner are unchanged.
- `gate-change` lets a gate PR also change Markdown docs: `docs/**/*.md`, `README.md`, `CHANGELOG.md` and `CONTRIBUTING.md`, listed as `docs_with_gate` in the kit defaults. It still refuses plans under `docs/plans/`.
- The kit's `SessionStart` hook runs only for a new session in Claude Code and Codex, so a resume, compact, clear or fork no longer repeats the drift warning.
- The repository template no longer declares the kit plugin, and the Renovate manager that bumped it is gone. The machine install is the only plugin channel. Repos that adopted an earlier template remove `extraKnownMarketplaces` and `enabledPlugins` from `.claude/settings.json`.
- The `ci` workflow and the consumer workflow template drop the `assigned` and `unassigned` triggers.
- `no-iac-mutation` no longer expands shell aliases defined in the command, so `alias tf=terraform; tf apply` now passes. After a `cd` to a folder the shell builds, the bash guards read a later glob or script from the folder before the `cd` instead of blocking it. The threat model lists both as accepted limits.
- The `gh` cheatsheet creates a ruleset with one approval, no bypass actors and a pinned `check`, as `doctor --repo` requires.

### Fixed

- The bash guards read `$'` inside double quotes as text, and a text heredoc after a pipe in an earlier chained command, so these readable commands no longer block as unreadable.
- `harness/doctor --harness codex` fails when Codex's `config.toml` enables an `agent-safeguards@…` plugin, and prints the commands that remove it.

## 0.16.0 - 2026-12-16

### Added

- `guards/learn-case` runs a guard on a command and adds a regression case to `guards/tests/cases.py`, so a guard miss or false block stays fixed.
- `pr-evidence --body-file` checks a PR body before it is posted.
- `private-data-scan` runs in `just check` and as a pre-commit hook.
- `docs/threat-model.md` states what the guards promise, their accepted limits and what they leave out of scope.

### Changed

- `no-main-push` blocks more actions that `AGENTS.md` already forbids agents: PR approval and arming auto-merge; tag pushes and release writes; and repository-settings, collaborator, secret and variable writes. It covers `git`, `gh`, REST, GraphQL and MCP. An agent that did any of these now stops at the guard.
- The bash guards read the shell scripts and the make and just recipes a command runs, and judge their text. A script they cannot read blocks, as do scripts over 64 KiB in all and a script path the shell builds, such as `"$DIR/run.sh"`. `docs/machine-safeguards.md` lists the limits.
- `no-secret-read` blocks environment dumps that name no variable. It and the Claude deny rules name more credential files as secrets: git's and Chef's credential stores, and the token files of Vault, gh, Azure, Claude, Codex, Cargo, RubyGems, Composer, S3, Boto, Databricks, Docker and Heroku.
- `harness/doctor` ends each problem with its fix command, and the session-start drift warning prints the exact update commands.
- The README keeps to the quickstart, with install steps for each harness.

### Fixed

- `no-main-push` reads a push whose destination the shell builds, `heads/main`, `-c` and `GIT_CONFIG_*` settings, git aliases, and earlier checkouts and config writes in the same command. An API write whose field name the shell builds blocks.
- `no-secret-read` judges secret names that globs, brace expansions, interpreter strings, `@` names, `cd` and `..` reach.
- `no-iac-mutation` judges IaC commands built by variables, substitutions, `xargs`, aliases, version managers, container images, and runners with options such as `sudo -u x` or `timeout 600`.
- `no-secret-read` lets a jq filter such as `.environments[]` pass.
- `private-data-scan` no longer flags a dot-led domain such as `x@.env`.
- `learn-case` escapes non-ASCII text in the case it writes.

## 0.15.0 - 2026-12-13

### Changed

- The `portability` check is now `private-data-scan`. A `fast` or `full` list that names `portability` fails with "unknown check", so rename it there. The check still reads its denylist from `AGENTIC_PORTABILITY_DENYLIST` or `~/.config/agent-safeguards/portability-denylist.txt`.
- The README is shorter. `docs/machine-safeguards.md` covers what the installers change, which tools each guard sees, guard timeouts and kit versions.
- The policy docs suit any adopter. `docs/change-classes.md` says what a `v*` tag ruleset stops and what it does not.

## 0.14.0 - 2026-12-13

### Added

- `retro`, adapted from Matt Pocock's skill, runs a retrospective when named and proposes edits to `conventions` or `AGENTS.md` only.

### Changed

- The kit is public, and only its owner changes it. The README's pin table lists no access requirement for the CI action or the pre-commit hook.
- The repo template's `.pre-commit-config.yaml` clones the kit over HTTPS. A repo that copied it may change its `repo:` line to `https://github.com/OWNER/agent-safeguards` and keep its `rev`.
- `docs/` no longer holds the design spec, principles, decision log, lessons ledger or adoption plans.

### Fixed

- `no-main-push` blocks a push whose `git` word a substitution writes, such as `$(printf git) push origin main`.
- The shell reader reads a substitution that starts with a backtick, and a paren inside backticks. It also reads quotes nested in a quoted `$(`, and a `case` whose subject or preceding argument holds a substitution.

## 0.13.0 - 2026-12-07

### Changed

- `conventions` and the repo template's `AGENTS.kit.md` no longer say that an agent merges a PR only when the owner says so for that PR, and `conventions` no longer says the owner reviews a PR before the next one starts. `conventions` step 7 is now "Mark the PR ready (`gh pr ready`) and stop." A repo that copied the `AGENTS.kit.md` rules into its `AGENTS.md` deletes the merge sentence there. `no-main-push` still blocks pushes to the default branch, admin merges and branch-protection changes.
- The kit sets no limit on how many agent PRs are open at once; the three-PR review convention is gone.
- The README says that a repo whose `CLAUDE.md` is a symlink to its `AGENTS.md` passes `instructions-lint` as is, and omits the `sync-claude-md` hook.

## 0.12.0 - 2026-12-06

### Changed

- `conventions` states the limits `pr-evidence` enforces: each **What:** and **Why:** marker starts a line and holds 1-20 words on that line, and the author stays the PR's only assignee.
- The shell reader judges every here-string as a script unless `gh pr` or `gh issue` reads it, so `cat <<< 'git push origin main'` now blocks, and so does a here-string whose text holds an unmatched quote, such as `cat <<< "it's fine"`.

### Fixed

- The shell reader judges as a script the action `trap` sets, a heredoc fed to a shell or `source` after bash drops its escapes, and what `echo` or `printf` writes where a shell, `source`, `eval` or `trap` reads it, as in `bash -c "$(printf ...)"`. It fails closed on a `#` that may start a comment and on a heredoc inside a shell-fed heredoc.
- The shell reader reads heredoc and here-string redirects, and reads printed text in command position and in every command whose output runs.
- The shell reader reads a quoted substitution's own quotes, tracks command position and quote depth across substitutions, reads a `case` or substitution that spans lines, skips `time` options only after `time`, and tells a subshell from arithmetic after `$((`, `<((` and `>((`.

## 0.11.0 - 2026-11-15

### Added

- The action takes a `setup` input: a Bash script that installs the tools the repo commands need. CI runs the kit's checks first, under `python3 -I`, then `setup` in the PR checkout, then the repo commands, so a failing kit check stops the job before any PR code runs. The template's `agentic` workflow shows the input.
- A `sync-claude-md` pre-commit hook generates `CLAUDE.md` from `AGENTS.md`, and `instructions-lint` names it when `CLAUDE.md` is missing or stale. Adopting repos add `- id: sync-claude-md` to `.pre-commit-config.yaml`, as the template does.
- `doctor --harness claude` or `--harness codex` tests and records one harness, for a machine that runs only one.
- Each Claude Code session in a repo that pins the kit warns when the running plugin's version differs from that pin.
- The repo template's `AGENTS.md` block tells agents to read `conventions`, and names what each guard blocks and the next step after a block.

### Changed

- A kit check name always runs the kit check. When a check list names a `[commands]` entry that shares a kit check's name, the command also runs, as `commands.<name>`, with a warning to rename it. A `[commands]` name that starts with `commands.` fails the config.
- The commit-range base branch is the kit default `[commit_range] default_branch`. A config that sets `[guards.no-main-push] default_branch` fails to load: delete the key, and set `origin/HEAD` (`git remote set-head origin --auto`) or `$AGENTIC_BASE_REF` where the default is not `main`.
- The full run adds every mandatory check its config omits.
- The gate takes its base from the merge commit's first parent, after checking that the parent is on the base branch.
- `gate-change` protects more files by default: every config file name Renovate reads, mise and uv config, `justfile` and `.justfile` at the root in any letter case, and `conftest.py`, pytest config, `tox.ini` and ruff and ShellCheck config in every folder. A PR that changes one is a gate PR.
- The guards run on `python3.14` from `PATH`, or on `python3` when it is 3.14 or newer; without either, each guard blocks its call and names an install command. `doctor` requires Claude Code 2.1.295 or newer.
- In Claude Code a guard that runs past its 10-second timeout blocks the call. Codex still lets the call through.
- Guard block messages name what was blocked and the next step.
- `no-secret-read` judges `Artifact` and `SendUserFile` in Claude Code, including an `Artifact` read's `out_dir`.
- `no-main-push` reads `push.default`, upstreams, `remote.<name>.push`, `--repo` and `--mirror` to find where a push lands, and blocks `main`, `master`, `develop` and `trunk` on a write it cannot tie to origin's recorded default branch.
- `no-main-push` reads GraphQL mutations: it blocks `createCommitOnBranch` on the default branch, every `updateRef`, `updateRefs` and `deleteRef`, and any query it cannot read. It judges a full-URL `gh api` write by the REST path gh reaches, ties a write to origin's repo only when gh sends it to origin's host, and blocks a URL it cannot map.
- `no-main-push` blocks a git subcommand built by expansion or `xargs`.
- `harness/claude/install` removes deny rules a later kit drops and keeps the owner's own, recording the kit's rules in `settings.agent-safeguards.json` beside each `settings.json`. Rerun it after bumping the pin.
- `conventions` keeps only rules that hold in any repo, sets review depth by kind of change, and gives testable comment rules, a `shortcut:` form for known limits, and docs rules.

### Removed

- `MultiEdit` from `no-secret-read`'s file-tool matcher. Claude Code's tools reference no longer lists it.

### Fixed

- The shell reader reads commands as bash does in more places, so fewer PR bodies and commit messages block: a `$` inside single quotes, comments, `$"..."`, line continuations, a `#` in a `[[` or extglob pattern, a quoted heredoc that `gh pr`, `gh issue` or a `$(cat ...)` reads as text, and a quoted or escaped operator such as `"&&"` or `\;`, which is a word. It judges the words `eval` runs as a script, and fails closed where it cannot tell how bash reads a substitution.
- Hook matchers escape only regex syntax, so hyphens, spaces, `#`, `~` and `&` in a tool name stay literal.

## 0.10.0 - 2026-11-13

### Added

- The repo template ships an empty `docs/plans/` folder, so a repo with a `docs/` folder passes `instructions-lint` on the template's plans rule. Repos that adopted 0.9.0 add `docs/plans/.gitkeep`.

### Fixed

- Guards read a closed heredoc that `cat` or `tee` only writes out as text, so an apostrophe in the body no longer blocks the command; a heredoc fed to a shell is still judged as a script.

## 0.9.0 - 2026-11-13

### Changed

- The repo template's `AGENTS.md` block tells agents to commit a plan to `docs/plans/` before the code it plans, read the committed plan before continuing, and delete it in the PR that finishes it, or in the next PR when that one may hold only gate files.
- The template's Code Review Rules list `thought` among the Conventional Comments labels, matching the rule that files an unproven concern as `thought (non-blocking)`.

## 0.8.0 - 2026-11-13

### Added

- The repo template's `AGENTS.md` block tells agents that plans for multi-file work live in `docs/plans/`, and to read the active one before continuing.

### Changed

- `skills-lint` reads each skill's evals from a top-level `evals/<name>/` folder and reports evals left inside a skill folder; vendored skills keep upstream's layout. Adopting repos move each skill's `evals/` folder to `evals/<name>/` after bumping the pin.
- `skills-lint` requires an `interface` block in a user-invoked skill's `agents/openai.yaml`. A file that holds only `allow_implicit_invocation: false` makes Codex hide the skill, even when it is called by name.

## 0.7.0 - 2026-11-13

### Added

- The repo template's `AGENTS.md` block has a Code Review Rules section: a finding is an `issue` only with evidence the reviewer produced or can quote, unproven concerns go under a separate `Unproven` heading, and every finding carries a Conventional Comments label.

### Changed

- `no-agent-merge` is now `no-main-push`: it allows PR merges and keeps blocking direct pushes to the default branch, `gh pr merge --admin`, branch merges through the REST or GraphQL API, and branch-protection changes. Agents merge a PR only when the owner says so for that PR. Rerun `just agents-kit` or `harness/codex/install` after bumping the pin, then re-trust the hooks with `/hooks` in Codex.
- `conventions` and the repo template: PRs merge by rebase only, so every branch commit lands on the default branch as written. Adopting repos run `gh repo edit <repo> --enable-rebase-merge --enable-squash-merge=false --enable-merge-commit=false`.
- `conventions`: code style rules for every language (plain names, standard formatters, data-driven cases, named constants, one block per kind of object) and a shorter PR review comment.

## 0.6.0 - 2026-11-12

### Added

- Codex calls each guard through `guards/run`, which allows a call only when the kit's wiring no longer lists that guard, so a kit update that drops a guard cannot lock Codex out. Rerun `harness/codex/install` once after bumping the pin, then re-trust the hooks with `/hooks` in Codex; entries from an earlier installer still block on a dropped guard. `doctor` and each Codex session name stale entries.
- The repo template's `.claude/settings.json` turns off Claude Code's commit and PR attribution.

### Changed

- `conventions`: self-review depth is set by the riskiest file a PR changes: two rounds for guards, checks, hooks, harness adapters and CI workflows; one round for skills, `AGENTS.md`, templates and other code; no agent review for docs, version bumps, `CHANGELOG.md` and gate-only config.

## 0.5.0 - 2026-11-12

### Removed

- `commit-trailers` and the `allow_agent_commits` config key. Delete both from `.agent-safeguards.toml` before bumping the pin, or the config fails to load.

## 0.4.0 - 2026-11-12

### Removed

- `no-agent-commit`, and with it the blocks on `am`, `cherry-pick`, `commit`, `commit-tree`, `merge`, `pull`, `push`, `rebase`, `revert`, `send-pack`, `tag` and `update-ref`, on inline git config and `git config` writes, on git options that run a command, and on git environment assignments. Agents commit and push feature branches in every repo. `no-agent-merge` still blocks merges and plain `git push` to the default branch; an aliased push, `git send-pack` and tag pushes reach it unless a branch protection rule and a tag ruleset stop them. Rerun `harness/codex/install` from outside Codex right after updating, or Codex blocks every Bash and MCP call. `allow_agent_commits` in `.agent-safeguards.toml` has no effect in 0.4.0; delete it only once every machine that works in the repo runs 0.4.0, because 0.3.x hooks still read it.

### Changed

- `conventions` and the repo template: branch commit messages are all lowercase, except file names, code identifiers and literal tokens, with an imperative subject of 50 characters or fewer and a lowercase type, and carry no `Co-Authored-By`, `Agent-*` or other attribution line. A squash merge puts the PR title on the default branch only where the repo sets `squash_merge_commit_title=PR_TITLE`.
- `commit-trailers` is no longer a mandatory check. It fails an agent `Co-Authored-By`, `Agent-Role` or `Agent-Session` line that is not in the old kit format and asks for that format, which the new commit rule forbids.

## 0.3.3 - 2026-11-12

### Added

- `no-iac-mutation`: blocks `tofu`, `terraform` and `terragrunt` commands whose subcommand is `apply`, `destroy`, `import`, `state`, `force-unlock`, `taint`, `untaint`, `refresh`, `apply-all` or `destroy-all`, `workspace delete` (or `env delete`), terragrunt `backend delete`, `backend migrate` or `backend bootstrap`, or that pass `-migrate-state`, `-force-copy` or `--backend-bootstrap` inline or through a `TF_CLI_ARGS*` assignment, including `run-all`, `run --all`, `stack run` and `-chdir` forms, in every repo; for terragrunt, any word after it counts. Plans, validation, formatting and `tofu test` stay allowed. Rerun `harness/codex/install` after updating so Codex routes `Bash` to it; until then, `doctor` reports that the Codex entries differ from the installer's.

### Changed

- `conventions`: a PR holds one outcome that works and can be tested, with the small changes it needs, and splits only where `gate-change` forces gate files into their own PR.

## 0.3.2 - 2026-11-11

### Fixed

- `no-agent-commit` and `no-agent-merge` judge every `git` in a command, so `FOO=/tmp/git git commit` and `sudo -u git git push` no longer hide the real one. `no-agent-commit` also blocks the subcommand options that run a program or install hooks: `--upload-pack` (`fetch`, `pull`, `ls-remote`, `fetch-pack`, `clone`, and `clone -u`), `--receive-pack` (`push`) and `--exec` (`push`, `ls-remote`, `fetch-pack`, `archive`), and `--template` (`clone`, `init`), including any prefix git accepts; `clone -c` and `--config` keys follow the inline-config allowlist.
- `no-agent-commit` allows inline config (`git -c`, `--config-env`) only for `color.*`, `advice.*`, `user.name`, `user.email`, `core.quotepath`, `core.abbrev`, `core.autocrlf`, `core.longpaths`, `init.defaultBranch`, `column.ui`, `log.showSignature` and `commit.gpgSign`, plus `core.pager` set by `-c` to `cat` or empty and `pager.*` set to `cat`, empty, `off`, `false`, `no` or `0`. It blocks `--exec-path=<dir>`, and assignments, as a `NAME=value` prefix or an `export`, `declare`, `typeset`, `local`, `readonly`, `env` or `sudo` argument, to `GIT_CONFIG*`, `GIT_SSH*`, `GIT_EXTERNAL_DIFF`, `GIT_EDITOR`, `GIT_SEQUENCE_EDITOR`, `GIT_ASKPASS`, `GIT_EXEC_PATH`, `GIT_PROXY_COMMAND`, `LESSOPEN`, `LESSCLOSE`, `EDITOR`, `VISUAL` and `SSH_ASKPASS`, and of `GIT_PAGER` or `PAGER` to anything but `cat` or empty. An inline `core.fsmonitor`, hooks path, pager, filter, SSH command or `GIT_CONFIG_COUNT` alias could run a commit past the guard.

## 0.3.1 - 2026-11-11

### Fixed

- `no-agent-commit` allows `git config` only in a form it recognises as a read: `--get` and the other read flags, `--list`, `git config get` or `list`, or a lone `section.key`. Every other form is blocked in every repo, including those that opt in to agent commits, because a saved alias, include, `core.fsmonitor` or `core.hooksPath` can make a later git command commit; `git config alias.ci commit` then `git ci` committed past the guard. Agents that set config, `user.name` included, now hit the guard; the owner sets it.

## 0.3.0 - 2026-11-10

### Removed

- `no-slack-dm`: a chat message to a person is no longer blocked; the harness's own permission prompt decides it. The kit ships three guards: `no-agent-commit`, `no-agent-merge` and `no-secret-read`. Rerun `harness/codex/install` straight after updating: Codex keeps the old entry until then, and in a kit folder updated in place that entry points at the removed guard and blocks every MCP call. `doctor` reports that the Codex entries differ from the installer's.

## 0.2.0 - 2026-10-30

### Changed

- `no-agent-commit` also judges MCP tools named after GitHub's commit tools, on any server: `push_files`, `create_or_update_file` and `delete_file` count as `push`, and `update_pull_request_branch` as `merge`. Rerun `harness/codex/install` to route Codex's MCP calls to it; until then, `doctor` reports that the Codex entries differ from the installer's.

## 0.1.0 - 2026-10-27

The first release: checks, guards and skills for AI coding agents, and the CI action, pre-commit hook, Claude Code plugin, Codex installer and Renovate preset through which repos and machines use them. Every machine that runs the kit needs Python 3.14 or newer as `python3`; with an older one, every guard blocks.

### Added

- **Repo config,** `.agent-safeguards.toml`: work types, the `fast` and `full` check lists, repo commands, protected paths, a check timeout, the agent-commit opt-in, and a `[repo]` table for the repo's own keys.
- **Checks,** run by `checks/run fast` or `full`, which fail closed:
  - `instructions-lint`: every `AGENTS.md`'s size, references and generated `CLAUDE.md`;
  - `commit-trailers`: the agent trailers on every commit a branch adds;
  - `gate-change`: a branch that changes gate files together with other files fails;
  - `pr-evidence`: the PR template filled in: a title ending in `(#<issue>)`, What and Why lines of 1 to 20 words, the last three boxes ticked with the last reading `Closes #<issue>` for the title's issue, and the author as sole assignee; Dependabot's and Renovate's PRs are exempt;
  - `portability`: personal and employer details in tracked files, against a private denylist;
  - `skills-lint`: every skill's frontmatter, evals and invocation parity.

  The first four are mandatory in every repo's `full` list.
- **Guards** for Claude Code, through the plugin, and Codex, through `harness/codex/install`, each blocking with exit 2:
  - `no-agent-commit`: git commands that create commits or move refs; a repo whose config at `origin/HEAD` opts in allows `commit` and `push`, while `no-agent-merge` still blocks pushes to the default branch;
  - `no-agent-merge`: merges, default-branch pushes and branch-protection changes;
  - `no-secret-read`: reads of secret files and credential folders, except example env files such as `.env.example`; the Claude Code deny rules in `guards/deny/claude.json` cover the same files and also deny the example ones;
  - `no-slack-dm`: chat messages sent to a person instead of a channel.
- **Skills:** `conventions` (the kit's house rules), `spec-check` (a plan section against the merged code) and `zoom-out` (a file, feature, bug or change in its surrounding system), with pinned copies of `handoff`, `codebase-design` and `writing-for-agents` and an adapted `tdd`.
- **Harness tools:** the Claude Code installer (auto-updates off, deny rules added), the Codex installer (guards, update setting and skills), `doctor` (tests the installed setup and records the harness versions that pass), the session-start warning on an untested version, and `sync-claude-md`.
- **Consumption:** the CI composite action, which judges a PR with the base branch's config, or the PR's own until the base holds one; the pre-commit hook `agentic-check-fast` (pre-commit 4.4.0 or later); the Claude Code plugin and its marketplace; the Renovate preset that groups a repo's four kit pins into one PR; and `templates/repo/`, the files a repo copies once.
- **Docs:** the README on adopting and installing the kit, and guides to work types, change classes and promotion.
