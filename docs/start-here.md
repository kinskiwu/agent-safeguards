# Start here

This page gives the reading order, the kit's terms and a map of its parts. Adopters start with the README, and the kit's owner starts with [CONTRIBUTING.md](../CONTRIBUTING.md).

## Reading order

### Adopting the kit

1. [README](../README.md): what the kit provides and the short adoption path.
2. [Repository adoption](adoption.md): the full file, pull request and repository setup.
3. [Work types](work-types.md): choose work types and write the `fast` and `full` lists for `.agent-safeguards.toml`.
4. [`templates/repo/`](../templates/repo/): the files a repo copies, including the `AGENTS.kit.md` rules for its `AGENTS.md`.
5. [Change classes](change-classes.md): how deeply to review each agent PR.
6. [Promotion](promotion.md): when agents may work unattended.
7. [README: Install the machine safeguards](../README.md#install-the-machine-safeguards): the per-machine guards and `doctor`.
   [Machine safeguards](machine-safeguards.md) covers what the installers change and what each guard sees.
   [Threat model](threat-model.md) says what the guards defend against and where they stop.
8. [`gh` cheatsheet](gh-cheatsheet.md): the `gh` commands that set up a repo and run the PR flow.

### Maintaining the kit

1. [CONTRIBUTING.md](../CONTRIBUTING.md): setup, the code map, the PR workflow and how a release works.
2. [AGENTS.md](../AGENTS.md): the rules every agent working on this repo follows.
3. [`conventions`](../skills/conventions/SKILL.md): the house rules for issues, PRs, commits, code and tests.
4. [Work types](work-types.md): how the `fast` and `full` lists run, and which files are gate files.
5. [Change classes](change-classes.md): what the kit enforces on every PR and how deeply each PR is reviewed.
6. [Decision 0010](decisions/0010-reviewer-workflow.md): how the reviewer workflow reviews this repo's PRs.

## Glossary

| Term | Meaning | Source |
|---|---|---|
| adopter, downstream repo | A repository that uses the kit. It owns a `.agent-safeguards.toml`, pins the kit in three files and copies the rest of `templates/repo/` once. | [repository adoption](adoption.md) |
| `always_protected` | The kit's default gate files, as root-relative paths. Every repo gets them whatever its config says. | [`defaults.toml`](../lib/agentic/defaults.toml), [work types](work-types.md#gate-files) |
| `app-token` | `harness/app-token` makes git and `gh` act as the agents' GitHub App in the owner's repos, with no fallback to another login there. | [machine safeguards](machine-safeguards.md#agent-identity) |
| base-branch config | The CI gate runs the `full` list with the `.agent-safeguards.toml` from the PR's base branch, so a PR that edits its own checks is judged by the list it started from. When the base has no config yet, the gate warns and uses the PR's own. | [work types](work-types.md#how-the-lists-run), [`ci/gate`](../ci/gate) |
| change class | One of three review depths for an agent PR: light, full or owner only, set by what the change does. The kit defines the classes and assigns none. | [change classes](change-classes.md) |
| check | An executable at `checks/<name>/check`, run from the repo root. Exit 0 passes; any other exit, a crash or a timeout fails. | [`checks/run`](../checks/run) |
| `docs_with_gate` | The Markdown docs a gate-only PR may change too: `docs/**/*.md` other than plans under `docs/plans/`, `README.md`, `CHANGELOG.md` and `CONTRIBUTING.md`. | [`defaults.toml`](../lib/agentic/defaults.toml), [work types](work-types.md#gate-files) |
| `doctor` | `harness/doctor` runs the guard contract, deny-rule and parity tests on a machine, and records each harness version only when every check passes. `doctor --repo` checks a repo's remote and server rules. | [machine safeguards](machine-safeguards.md#doctor), [README](../README.md#install-the-machine-safeguards) |
| eval | A prompt with its expected output in `evals/<skill>/evals.json`, run with and without the skill on Claude Code and Codex by `evals/run.py`, which commits `evals/<skill>/result.json`. `skills-lint` fails a kit-authored skill with no evals, or a result not better than baseline. A missing or stale result fails only with `--release`. | [`evals/run.py`](../evals/run.py) |
| `fast`, `full` | The two check lists in a repo's config. The pre-commit hook runs `fast` before each commit and the CI gate runs `full`; `full` does not include `fast`. | [work types](work-types.md#how-the-lists-run) |
| gate file | A path that `gate-change` protects: a PR that changes one together with any file other than Markdown docs fails. Gate files wire the gate, hold a kit pin, or change how the checks run. | [work types](work-types.md#gate-files) |
| gate-only PR | A PR that changes only gate files and Markdown docs, the one way to change gate files. A kit pin bump and a kit release are both gate-only PRs. | [work types](work-types.md#gate-files), [CONTRIBUTING](../CONTRIBUTING.md#release) |
| guard | A hook the harness runs before a tool call. It reads the hook JSON on stdin, exits 0 to allow or 2 to block, and blocks on its own errors. | [`guards/run`](../guards/run) |
| harness | The agent CLI the kit supports: Claude Code or Codex. `harness/` holds each one's installer and the shared `update`, `doctor`, `session-start`, `app-token` and `mine-sessions`. | [`harness/`](../harness/) |
| kit | This repository, `agent-safeguards`, released as `v*` tags: the checks, guards, skills, harness tools and templates other repos pin. | [README](../README.md) |
| learned case | A guard test case, in `LEARNED_CASES`, that records a real miss or false block. `guards/learn-case` appends it, and `just test` fails until the guard decides the way the case says. | [machine safeguards](machine-safeguards.md#learn-from-a-guard-miss-or-false-block) |
| mandatory check | `instructions-lint`, `gate-change` and `pr-evidence`. `full` always runs them, whether or not the list names them. | [work types](work-types.md#how-the-lists-run) |
| pin | An exact kit version a downstream repo references. The three pins are the CI action by commit SHA, the pre-commit hooks by `rev` and the Renovate preset by tag; Renovate bumps all three in one PR. | [README](../README.md#adopt-the-kit-in-a-repository) |
| plan | A short plan an agent commits to `docs/plans/` before the code it plans, naming the goal, the files and the checks that prove it. The work type sets when one is needed, and the PR that finishes the work deletes it, or the next PR when that one may hold only gate files. | [work types](work-types.md#starting-sets) |
| promotion | The four steps by which agents earn autonomy for one change class within one work type, from interactive only to auto-merge. A revert drops a step; the owner decides each promotion. | [promotion](promotion.md) |
| `protected_names` | File names protected in every folder, such as `conftest.py` and the pytest, ruff and ShellCheck config files, because those tools read the nearest copy. | [`defaults.toml`](../lib/agentic/defaults.toml), [work types](work-types.md#gate-files) |
| `protected_paths` | A repo's own gate files in its config, as root-relative paths; an entry ending in `/` covers a folder. They add to the defaults. | [work types](work-types.md#gate-files) |
| repo command | An entry in a repo config's `[commands]` table, run through `/bin/sh -c` at the repo root when a check list names it. One that shares a kit check's name runs as `commands.<name>` beside the kit check, with a warning. | [work types](work-types.md#how-the-lists-run) |
| reviewer workflow | [`reviewer.yml`](../.github/workflows/reviewer.yml) and `ci/reviewer`, which post an advisory review on this repo's PRs as a second GitHub App. Adopters do not get it. | [decision 0010](decisions/0010-reviewer-workflow.md) |
| `session-start` | `harness/session-start`, a hook in both harnesses that warns when the running harness version has no `doctor` record or differs from it. It also warns when the repository's CI action pins another kit release. It only warns; the CI gate is the control that fails closed. | [machine safeguards](machine-safeguards.md#doctor), [`harness/session-start`](../harness/session-start) |
| skill | Agent guidance in `skills/<name>/SKILL.md` that an agent loads when its task needs it. The plugin serves skills to Claude Code, and the Codex installer links them into Codex. | [`skills/`](../skills/) |
| work type | A kind of repo named in `work_types`: `iac`, `python`, `docs`, `fullstack`, `dbt` or `kit`. The kit checks the names and selects nothing from them; the work types doc gives each one's starting checks and planning weight. | [work types](work-types.md) |

## Component map

The top box is what a downstream repo holds; the bottom box is the kit. Solid arrows from the repo are pins and config the kit reads; the dotted arrow is the one-time copy from `templates/repo/`.

```mermaid
%%{init: {'theme':'base','flowchart':{'htmlLabels':false,'wrappingWidth':760}}}%%
flowchart TB
    subgraph repo["A downstream repo"]
        workflow[".github/workflows/agentic.yml<br/>runs the kit's action on each PR"]
        precommit[".pre-commit-config.yaml<br/>runs the kit's hooks on each commit"]
        settings[".claude/settings.json<br/>holds copied deny rules"]
        renovate["renovate.json<br/>extends the kit's preset"]
        config[".agent-safeguards.toml<br/>written by the repo: work types, fast and full lists, repo commands"]
        agents["AGENTS.md and generated CLAUDE.md<br/>include the AGENTS.kit.md rules"]
    end

    subgraph kit["The kit, at the pinned release"]
        action["action.yml and ci/gate<br/>CI gate: full list, base-branch config"]
        hookdefs[".pre-commit-hooks.yaml<br/>fast list and CLAUDE.md sync"]
        plugin[".claude-plugin/<br/>plugin and marketplace manifests"]
        preset["renovate/default.json<br/>preset that bumps all three pins"]
        runner["checks/run<br/>runs the fast or full list"]
        checks["checks/#lt;name#gt;/check<br/>kit checks"]
        hooks["hooks/hooks.json<br/>Claude Code guard and session-start wiring"]
        skills["skills/#lt;name#gt;/SKILL.md<br/>agent guidance, loaded when needed"]
        guards["guards/hooks and guards/impl<br/>no-main-push, no-secret-read, no-iac-mutation"]
        guardrun["guards/run<br/>Codex entry point for each guard"]
        harness["harness/<br/>installers, doctor, session-start"]
        templates["templates/repo/<br/>pin files, PR template, AGENTS.kit.md, docs/plans/"]
    end

    workflow -->|"pins SHA"| action
    precommit -->|"pins rev"| hookdefs
    renovate -->|"pins tag"| preset
    config -->|"read by"| runner
    templates -.->|"copied once"| repo

    action --> runner
    hookdefs --> runner
    runner --> checks
    plugin --> hooks
    plugin --> skills
    hooks --> guards
    hooks -->|"session-start"| harness
    harness -->|"Codex install"| guardrun
    guardrun --> guards
```

TL;DR: read the README, repository adoption and work types to adopt the kit, or CONTRIBUTING and
AGENTS.md to maintain it. The glossary above defines each kit term.
