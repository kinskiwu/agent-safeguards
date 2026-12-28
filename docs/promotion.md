# Promotion

Agents earn autonomy one step at a time, separately for each change class within each work type, and drop back a step when their work is reverted. The kit automates none of the steps: it supplies CI results and `doctor`'s record of harness versions, and the owner counts streaks and decides each promotion.

## The four steps

1. **Interactive only.** An agent works in a session the owner is watching.
2. **A report-only unattended job,** once corrections stop: the class's tasks fit a one-paragraph prompt and a pass/fail check command with no mid-session steering, and the last 10 agent PRs in the class were clean. The job is scripted locally on an API key with a spending budget, and reports without changing anything.
3. **Unattended draft PRs,** after 20 consecutive clean PRs and two weeks of good reports.
4. **Auto-merge,** only after the owner records the decision in the repo. The decision names an automated test strong enough to judge the class, a recovery drill, and demotion on the first revert. The decision takes effect once `AGENTS.md` or `CLAUDE.md` on the default branch, or the owner's global agent instructions, states it.

A PR is clean when CI passed on its first run and it was not reverted within 14 days. Commits carry no attribution lines, so owner edits on a PR are not counted. In the owner's personal repos the App authors every agent PR, so streaks can count PRs by author. Counting per class needs the repo to record each PR's class, as [change classes](change-classes.md#is-light-review-too-light) describes.

A streak counts one class only: ten clean light-class PRs promote light-class work, never another kind of change in the same work type.

Each step also needs a passing [`doctor`](machine-safeguards.md#doctor) run and one recovery drill for the class.

## Standing permission

The four steps cover unattended work. A standing permission for a session the owner gave work to sits outside them. The owner may record it without first counting clean PRs. It takes effect once `AGENTS.md` or `CLAUDE.md` on the default branch, or the owner's global agent instructions, states it.

The owner gives up the evidence the steps provide. No streak, named test, recovery drill or demotion rule stands behind the merge. A bad change can merge before the owner sees it, and a revert is the first signal.

## Losing a step

- **A revert.** A reverted agent-authored change ends the class's streak, and a promoted class drops to the previous step.
- **A model change.** When a harness's default model changes, unattended streaks restart, and `AGENTS.md` is re-read for lines the new model no longer needs.

## Effort

Agents run at effort `high` by default and `xhigh` for multi-file or unfamiliar work, never `max`. This is a convention, not a check.
