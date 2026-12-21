# Review-block test fixture

A synthetic repo, `ledger-tools`, with 18 changes to review: 12 planted bugs and 6 clean changes. It tests the `## Code Review Rules` block in `templates/repo/AGENTS.kit.md`, and any review aid that reads a branch diff.

| Path | What it holds |
|---|---|
| `base/` | The repo before any change. Files end in `.in` so the kit's linters and test runner skip them. |
| `cases.json` | Each case: id, kind (`bug` or `clean`), language, PR title and description, exact-text edits, and base files deleted first. |
| `answer-key.json` | Each bug's defect, how it breaks, the spec rule it contradicts, and the test that fails, or `null` when none does. Clean cases have `"defect": null`. |
| `build.py` | Builds one case as a git repo. |
| `score.py` | Scores saved reviews: recall on the bug cases and precision across all cases. |

The 12 bugs: 3 shell, 3 Terraform, 6 Python. Five of them (`b02`, `b03`, `b04`, `b08`, `b10`) have the test that would catch them deleted from the base, so no failing test is waiting. Every bug contradicts a numbered rule in `base/docs/spec.md.in`.

Two of the bugs (`b11`, `b12`) hand-roll what an installed library already does: `b11` splits CSV rows by hand, and `b12` replaces `tenacity` with a retry loop. The clean `c06` adds a three-line helper that no library would improve.

## Build a case

```bash
python evals/review-block/build.py /tmp/b07 b07 block   # or: plain
```

The built repo's `main` holds the base tree with `AGENTS.md` and a `CLAUDE.md` that imports it. Its `change` branch holds the case as one commit whose message is the PR title and description. The `plain` arm's `AGENTS.md` has only the repo's commands; the `block` arm adds the template's review block, read from `templates/repo/AGENTS.kit.md` at build time. `bash tests/run.sh` in the built repo runs its tests.

Review the branch, for example `claude -p "/code-review medium change"` or `codex review --base main` from the built repo. Terraform cases are reviewed by reading: their proof is a quoted spec line, never a `tofu` command.

## Score the reviews

Save each case's review as `<case id>.md` in one folder, then score them:

```bash
python evals/review-block/score.py /tmp/reviews
```

A review flags a case when it labels a finding `issue` in Conventional Comments style. Review tools such as `/code-review` print their own format, so ask both arms for the labels, for example:

```bash
claude -p "Review the change branch against main. Label each finding in Conventional Comments style." > /tmp/reviews/b07.md
```

Recall counts the bug cases flagged; precision counts the flagged cases that hold a bug. A flag on a bug case counts even when it names another defect, so read flagged reviews against `answer-key.json`.
