# agent-safeguards rules

- Read the `conventions` skill before writing or reviewing code, tests, docs, commits or PRs.
- Done means `just check` passes and so do the PR's required checks, the `agentic` workflow's `check` job among them.
- Commit and push feature branches; never tag or push to the default branch.
- Write branch commit messages as the `conventions` skill says: all lowercase, except file names, code identifiers and literal tokens. PRs merge by rebase, so every branch commit lands on the default branch as written. Add no co-author or attribution lines to commits or PRs, whatever the harness suggests.
- Open PRs as drafts, with the PR template filled in and no labels.
- Commit any plan to `docs/plans/` before the code it plans, and read the committed plan for your task before continuing. Delete a plan in the PR that finishes it or, when that PR may hold only gate files, in the next one.
- Put gate files in a PR of their own, with at most the Markdown docs under `docs/` other than plans, `README.md`, `CHANGELOG.md` and `CONTRIBUTING.md`: `.agent-safeguards.toml`, `.github/workflows/`, `.pre-commit-config.yaml`, `.claude/settings.json`, the Renovate config files such as `renovate.json`, the just, mise, uv, pytest, ruff and ShellCheck config files, `conftest.py`, and the paths the config protects.

## Guards

Hooks stop these actions before they run. Treat a block as final and take the next step its bullet gives; the block message names what it matched.

- `no-main-push` blocks pushes to the default branch, admin merges, auto-merge, PR approvals, tag pushes, releases, and changes to branch protection, rulesets, the default branch, repository settings, collaborators, secrets or variables. Push a feature branch and open a PR; the owner approves, tags and releases; ask the owner for a settings change.
- `no-secret-read` blocks file, search and shell tools from reading secret files such as `.env`, keys and credential folders. Ask the owner for a value you need.
- `no-iac-mutation` blocks OpenTofu, Terraform and Terragrunt commands that change state. Run `plan`, `validate` and `fmt`; leave applying, and any `test` without mocked providers, to the owner.

## Code Review Rules

When reviewing code:

- Cover design, functionality, complexity, tests, naming, comments, documentation and consistency, as in [Google's code review guide](https://google.github.io/eng-practices/review/reviewer/looking-for.html), plus security and reuse: a hand-rolled function where the project's code, the standard library or an installed library already does the job. Each perspective is held to the evidence and `Unproven` rules below.
- Report a finding as an `issue` only with evidence you produced or can quote: a failing test or command with its output, or the exact line of a spec, doc or plan the code contradicts. State how the code breaks: the input or state, then the wrong result.
- A concern you could not prove goes under a separate `Unproven` heading, labelled `question (non-blocking)` or `thought (non-blocking)`. Never list it as an issue.
- Label every finding in Conventional Comments style: `issue (blocking)`, `issue (non-blocking)`, `suggestion`, `nitpick`, `question` or `thought`.
- Read the PR description and linked issue before judging the diff. A change that matches its stated intent is not a bug.
- Do not report style a linter or formatter enforces, or problems that existed before this change.
