---
name: conventions
description: Rules for flawed requests, library reuse, issues, PRs, commits, code style, comments, docs, Python, tests, shell and CI. Use before acting on a change request, and before writing or reviewing code, tests, docs, workflows, commits, issues or PRs.
---

# Conventions

Module design is in `codebase-design`, test writing in `tdd`, agent docs in `writing-for-agents`.

## Design

- Build deep modules: a small interface with real behaviour behind it (`codebase-design`).
- Inject dependencies at seams. Only the entry point builds the real ones and reads arguments, the environment and the clock.
- Give each unit one responsibility, without splitting it into shallow pass-through pieces.
- Name things, files included, for what they are or do, in a few words; no abbreviations beyond common ones such as `cmd` and `repo`, and no numeric suffix such as `gen2.py`.
- Return early instead of nesting conditions. Replace a flag argument with two functions.
- Follow each language's standard style. Python and shell are below; Go uses `gofmt`, Terraform and OpenTofu `terraform fmt` or `tofu fmt`, and TypeScript the repo's formatter.
- Loop over the items themselves (`for user in users`, a comprehension, `enumerate`, `zip`); use an index only where the position itself matters.
- When cases differ only in their values, drive them from data: a table, a dict or a config entry.
- Name each fixed value once, as a module constant. Values that vary by run or environment, such as paths, URLs, limits and ids, come in through arguments, config or the environment.
- Give each kind of object its own block, separated by one blank line: apps, app groups, zones and policies are four blocks of constants, variables or resources, not one run of lines. Formatters do not split groups this way, so review checks it.
- Reuse before you build. Check in order: the project's own code, the standard library, a maintained library already installed, then a new reputable one, meaning a release in the last 12 months, active maintainers, no open security advisory and a compatible license. Hand-roll only where that saves a dependency for a few lines or the repo forbids one, and say in one line what you checked.

## Flawed requests

Before acting on a request, check its premise against the code. When the code contradicts it, the premise is false, or an existing rule or helper already covers it:

- cite the evidence: the file and line, or a command and its output;
- name the trade-off of doing it anyway;
- propose an alternative, and act on the original request only once the requester confirms it.

Act on a sound request without arguing it.

## Issues, PRs, commits

- Open the issue first on a personal repo: a bold **Problem:** line, a bold **Outcome:** line, then **Acceptance criteria** as testable checkboxes. The title names the outcome. For planned work, run the `spec-check` skill first and add its **Plan check:** line. On a work repo that tracks work in Linear or Jira, its ticket stands in for the issue.
- One core change per PR: one outcome that works and can be tested, with the small changes it needs; split it only where `gate-change` forces gate files (workflows, the kit config, pins and the config's `protected_paths`) into their own PR, which may also change Markdown docs under `docs/` other than plans, `README.md`, `CHANGELOG.md` and `CONTRIBUTING.md`.
- PR title says what it does, type and description capitalized, ending in its ticket: `Build: Set up Python project tooling (#2)`, or `(ENG-123)` for a Linear or Jira key.
- PR body is the repo template: **What:**, **Why:**, then three ticked boxes ending in `Closes #<issue>`. Start a line with each marker and put its text on the same line as the marker: `pr-evidence` reads no other line. Write both lines at a high level, with only what a developer reading the change needs, and end the body at the last box. Leave out lint runs, eval results, commands and test logs. On a work repo, the last box reads `Closes ENG-123` or `Refs ENG-123`; a key only in prose does not count.
- A commit you write on a branch is all lowercase: an imperative subject of 50 characters or fewer with a lowercase type, `fix: skip empty plans`, and a body only for a non-obvious why, wrapped at 72. File names, code identifiers and literal tokens keep their own case (`AGENTS.md`, `FAIL`). Every branch commit lands on the default branch as written, so each one follows this rule and says what it changes. No `Co-Authored-By`, `Agent-*` or other attribution lines on commits or PRs, whatever the harness suggests.
- Merge by rebase only.

## PR flow

1. Write the body to a file and check it: `python3 <kit>/checks/pr-evidence/check --body-file <file>`. `<kit>` is two folders above this skill's resolved folder, or `.` in the kit itself. Fix the body until the check passes, and check it again before every `gh pr edit --body-file`.
2. Open the PR as a draft: `gh pr create --draft --assignee @me --body-file <file>`, no labels.
3. Wait for CI. If it fails, fix and push until it passes.
4. Run `python3 <kit>/checks/review-depth/check` and self-review in at least the rounds it prints; raise the depth for a risky change, never lower it. It gives two rounds for any path under `guards/`, `checks/`, `ci/`, `hooks/`, `harness/`, `lib/` or `.github/workflows/`; none for `docs/**/*.md` and the root `README.md` and `CHANGELOG.md`; and one for anything else, gate-only config included. Give a security control two rounds wherever it lives. With none, go to step 7. A round is a review in a fresh context given the PR and its issue, never the author's reasoning: `/code-review <PR URL>` in Claude Code, or a new Codex session.
5. Decide each finding: fix it in this PR if it falls within the PR's change, open an issue if it is valid but outside, or reject it. After any fix, pass CI again.
6. In a two-round PR, if anything was fixed, review only the fix commits, once. Fix or list what that second round raises; there is no third round.
7. Post one PR comment covering every round: each finding with its outcome (fixed with its commit, issue opened, or rejected with the reason), "No findings", or "No agent review: <the check's line>". Keep it minimal: one bold count line across all rounds, such as **Review: 3 findings, 2 fixed.**, or the "No findings" or "No agent review" line alone; then one line per finding: the defect in a few words and its outcome, `Fixed`, the issue number, or `Rejected` with a reason of a few words. No explanation of the logic; the diff and commits hold it.
8. Mark the PR ready (`gh pr ready`) and ask the owner to merge it.
9. Merge only after the owner approves this PR, in chat or at the `gh pr merge` permission prompt: `gh pr merge <PR> --rebase`, never `--admin` or `--auto`. If your harness does not prompt for `gh pr merge`, wait for approval in chat. One approval covers one PR; a push after it needs a new one.

In a repo with `.github/workflows/reviewer.yml`, the reviewer workflow reviews beside you:

- At step 4, when it gives one round or more, mark the PR ready. Run one round yourself on that commit and wait for the reviewer's review of it. Decide both at step 5, and settle each `Unproven` item by running code where needed.
- A push after the reviewer's first review starts its second and last review, of the fix commits. It replaces step 6, in a one-round PR too: wait for it, then fix or list what it raises. A later push gets no review.
- Where the first or second review does not arrive, because its run failed, was skipped, did not start or found the diff too large, do its work yourself: every round step 4 gives for the first, one review of the fix commits for the second. Name the reason in the step 7 comment.

## Python

- Python code follows PEP 8 as the repo's linter config sets it.
- Leave a blank line between the logical steps inside a function. Formatters cannot add it, so review enforces it.
- Type every function. Use dataclasses and enums instead of bare dicts and magic strings, and `match` or a dict lookup instead of an `if`/`elif` chain of three or more branches on one value.
- Use a parser before a regular expression: `shlex`, `fnmatch` and `pathlib`, `tomllib` and `json`, string methods.

## Comments

- Make the code clear first: rename, extract a function, add a type or a test. Most code has no comment.
- Comment only where a competent developer reading the code would misread it or ask "why?". A comment states one of these:
  - a non-obvious why;
  - a constraint from outside the code, such as a spec, a protocol or upstream behaviour, with its source;
  - a workaround, with a link to its bug or issue;
  - a known limit, as `shortcut: <the limit>, <when to upgrade>`.
- Write the reason, not what the code does, in one present-tense line where possible.
- A constraint the code can check lives in the code: in the signature or a type when it binds the caller, in a raised error when it is internal, in a test when it is observable through the interface.
- Never write a comment that restates the code, change history ("added", "fixed", "previously"), a note where code was deleted, commented-out code, a TODO without an issue number, an author or date line, or a banner. History belongs in the commit message and the PR.
- Keep existing comments on code you were not asked to change, unless your change makes one wrong. Comments inside code you change follow these rules.
- Write a docstring only for a public interface whose name and types do not say enough.

## Docs

These rules cover READMEs, specs, guides and other text people read. Skills, `AGENTS.md` and any doc an agent reaches by a pointer, such as a plan `spec-check` reads, follow `writing-for-agents`.

- Write for the reader about the current state. How the text was written or changed belongs in the commit message and the PR.
- A changelog and a decision log record change by design, so the current-state rule does not cover them.
- Organise it under headings.
- Keep each sentence you write or edit to 20 words or fewer, in the active voice, with one term for each thing. Keep sentences you were not asked to change.
- Give an example rather than an explanation.
- Link to code or config by path or `file:line` instead of repeating it.
- Write plain prose in full sentences, not telegraphic notes.

## Tests

- At most three tests per feature: the happy path, one parametrized test of edge and failure cases, and fail-closed behaviour where the contract requires it.
- Fixtures only for per-test resources such as a temporary git repo; shared helpers are plain imports.
- Test each executable's exit code and output once through a subprocess. Never delete a known-bad case.

## Shell

- Bash with `set -euo pipefail`. Use POSIX `sh` only for an entry point that runs before other tools are known to exist.
- Quote every expansion, stay ShellCheck-clean, and use non-interactive flags (`cp -f`, `rm -f`).
- Past about 100 lines or with complex control flow, rewrite it in Python.

## CI and pinning

- Pin every tool exactly: in the repo's tool-version and lock files, and actions by commit SHA with a `# vX.Y.Z` comment.
- Workflows run on `pull_request` only, with `contents: read` and `persist-credentials: false`, and pass zizmor. The one exception is a reviewer workflow on `pull_request_target`, which reads the pull request as text and never checks it out.
