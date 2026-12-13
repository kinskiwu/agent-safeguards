# Promotion

Agents earn autonomy one step at a time, separately for each change class within each work type, and drop back a step when their work is reverted. The kit automates none of the steps: it supplies CI results and `doctor`'s record of harness versions, and the owner counts streaks and decides each promotion.

## The four steps

1. **Interactive only.** An agent works in a session the owner is watching.
2. **A report-only unattended job,** once corrections stop: the class's tasks fit a one-paragraph prompt and a pass/fail check command with no mid-session steering, and the last 10 agent PRs in the class were clean. The job is scripted locally on an API key with a spending budget, and reports without changing anything.
3. **Unattended draft PRs,** after 20 consecutive clean PRs and two weeks of good reports.
4. **Auto-merge,** only by a new recorded decision that names a strong oracle for the class, a drilled undo, and automatic demotion on the first revert.

A PR is clean when CI passed on its first run and it was not reverted within 14 days. Commits carry no attribution lines, so owner edits on a PR are not counted. The kit records no PR's class, so counting per class needs the repo to record it, as [change classes](change-classes.md) describes.

A streak counts one class only: ten clean light-class PRs promote light-class work, never another kind of change in the same work type.

Each step also needs passing guard contract tests and one recovery drill for the class. `doctor` runs the guard contract and deny-rule tests, which call the guards and deny rules directly, and the parity tests, which route sample payloads through the kit's hook wiring for both harnesses. It records each running harness version only when every check passes, both harnesses included; `--skip-tests` runs the other checks and records nothing. The session-start hook warns when no version is recorded for the running harness, or when the running version differs from the recorded one.

## Losing a step

- **A revert.** A reverted agent-authored change ends the class's streak, and a promoted class drops to the previous step.
- **A model change.** When a harness's default model changes, unattended streaks restart, and `AGENTS.md` is re-read for lines the new model no longer needs.
