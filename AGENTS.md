# Agent instructions

This repo is agent-safeguards: checks and guards that judge agent output, and skills that guide how agents write code, tests and PRs. Edit `AGENTS.md`; `harness/claude/sync-claude-md` generates `CLAUDE.md` from it.

## Commands

Install the pinned tools, set up the style hook once per clone, and run `just check` before every push:

```bash
mise install
uv sync --locked
uv run pre-commit install
mise exec -- just check
```

`just check-fast` runs the fast list instead. Both run `checks/run` through `uv run --locked python`, on the Python that `.python-version` pins. Both also need the login shell's `python3` to be Python 3.14 or newer, because `harness/tests/test_parity.py` runs Codex's hook commands in a login shell. CI judges with the base branch's config and also runs `private-data-scan`, which needs the denylist.

## Rules

- Read `skills/conventions/SKILL.md` before writing or reviewing code, tests, docs, workflows, commits, issues or PRs. Skills live in `skills/<name>/SKILL.md`.
- Work on a feature branch and follow the PR flow in `conventions`.
- Never push to `main`, approve, tag, or change repository settings, branch protection or secrets.

## Kit rules

These add to `conventions` in this repo:

- Python is 3.14, in the PEP 8 style that the ruff rules in `pyproject.toml` set; the pre-commit hook fixes it and CI checks it. Anything a consuming repo runs uses only the standard library; dev tools run through `uv run --locked`.
- Import test helpers from `tests/support.py`. Keep `just test` under 60 seconds, and mark `timing` a test whose result depends on wall-clock time, which then runs serially.
- For review depth, `checks/`, `ci/` and harness adapters count as CI gate code.
- Pin tools in `.tool-versions` and `uv.lock`, and pin mise to its newest release at least 14 days old.
- The kit is public only so the owner's public repos can pin it, and it keeps working with the owner's private repos. Only the owner contributes: no outside issues, PRs or collaborators, and forks are fine. Put no employer or personal content in the public tree or history.
- Build for the owner's own projects, not general reuse: no core and add-on splits, adopter docs or settings for every rule. Add no contributor-facing docs, `SECURITY.md` or issue templates unless asked.

## Standing permissions

- Merge a simple release PR with `gh pr merge <n> --rebase` once CI passes and it is ready for review. A simple release PR changes `VERSION` and otherwise only `.claude-plugin/plugin.json`, `pyproject.toml`, `uv.lock` and `CHANGELOG.md`. Feature and gate PRs are not covered. The owner pushes the release tag; agents never tag.

## Code Review Rules

When reviewing code:

- Cover design, functionality, complexity, tests, naming, comments, documentation and consistency, as in [Google's code review guide](https://google.github.io/eng-practices/review/reviewer/looking-for.html), plus security and reuse: a hand-rolled function where the project's code, the standard library or an installed library already does the job. Each perspective is held to the evidence and `Unproven` rules below.
- Report a finding as an `issue` only with evidence you produced or can quote: a failing test or command with its output, or the exact line of a spec, doc or plan the code contradicts. State how the code breaks: the input or state, then the wrong result.
- A concern you could not prove goes under a separate `Unproven` heading, labelled `question (non-blocking)` or `thought (non-blocking)`. Never list it as an issue.
- Label every finding in Conventional Comments style: `issue (blocking)`, `issue (non-blocking)`, `suggestion`, `nitpick`, `question` or `thought`.
- Read the PR description and linked issue before judging the diff. A change that matches its stated intent is not a bug.
- Do not report style a linter or formatter enforces, or problems that existed before this change.
