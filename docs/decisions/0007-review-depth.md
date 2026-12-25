# 0007: A check sets the minimum review depth

Status: Accepted.

## Context

The PR flow in `conventions` asks the author agent for fresh-context review rounds before a PR is ready. The agent used to choose the number of rounds from a list of change kinds. Gate-only config needed no review at all.

That left the depth to the agent's judgment. A docs PR with one code file in a subfolder could pass as docs and get no review. The rounds also had no shared list of what to look for.

## Options

- **Keep the agent's judgment.** No new code, but a mislabelled PR gets too little review.
- **A check that posts the depth as a PR comment.** Visible, but CI then writes to PRs, and each push adds noise.
- **A check that prints the minimum depth.** The agent runs it and reads one line. The strictest changed path wins.

## Decision

**A check sets the minimum review rounds from the changed paths. Agents may raise the depth, never lower it.**

`checks/review-depth/check` prints the rounds and the path that set them. It runs in this repo's `full` list.

| Changed path | Minimum rounds |
|---|---|
| `guards/`, `checks/`, `ci/`, `hooks/`, `harness/`, `lib/`, `.github/workflows/` | 2 |
| Any other path, gate-only config included | 1 |
| `docs/**/*.md`, `README.md`, `CHANGELOG.md` | 0 |

`conventions`, PR flow step 4, runs the check. The author agent reviews in at least that many rounds. A security control gets two rounds wherever it lives.

In a repo with the [reviewer workflow](0010-reviewer-workflow.md), the work splits:

- With one round or more, the author agent runs one local round beside the reviewer's first review.
- A push after that review starts the reviewer's second review. It replaces the local second round.
- When a reviewer review does not arrive, the author agent does its work.

Each round covers the same perspectives. The `## Code Review Rules` block in `AGENTS.md` and `templates/repo/AGENTS.kit.md` names them. They follow [Google's code review guide](https://google.github.io/eng-practices/review/reviewer/looking-for.html), plus security and reuse. A perspective with no evidence goes under `Unproven`, never as an issue.

## Consequences

- **Gained.** A code file hidden in a docs PR raises the depth to at least one round.
- **Gained.** Gate-only config now gets one round.
- **Kept.** The check passes whatever depth it prints. It fails only when it cannot read the changed paths.
- **Cost.** The check cannot see risk inside a path, so a risky docs change still relies on the agent raising the depth.

## What would change the decision

- Review rounds miss bugs that a deeper default would catch, as the `evals/review-block` scorer measures.
- A new folder holds gate code. Then it joins the two-round list.
