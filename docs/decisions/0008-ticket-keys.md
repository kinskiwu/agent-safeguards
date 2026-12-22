# 0008: Accept GitHub, Linear and Jira ticket keys

Status: Accepted.

## Context

`pr-evidence` required a GitHub issue on every PR, as `Closes #12`. Repos that track work in Linear or Jira had no GitHub issue to name. The check also capped the **What:** and **Why:** lines by word count, and that cap caused most of its CI failures.

## Options

- **GitHub issues only.** Simple, but a tracker-based repo must open a duplicate issue for each PR.
- **Let an agent mark a PR as needing no ticket.** Flexible, but the agent then decides its own exemption.
- **Accept any tracker's key in fixed places.** Every PR still names a ticket, and the check still reads it mechanically.

## Decision

**Every PR names a ticket: a GitHub issue such as `#12`, or a Linear or Jira key such as `ENG-123`. On personal repos, the agent still opens a GitHub issue first.**

- `checks/pr-evidence/check` matches `TICKET`, which accepts `#12` and `ENG-123`.
- The ticket must end the PR title in parentheses and appear on a `Closes` or `Refs` line. A key only in prose does not count.
- The word cap, the ticked-box count and the assignee rule are gone. **What:** and **Why:** each need at least one word.
- `conventions` keeps "open the issue first" for personal repos, and lets a work repo's tracker ticket stand in.

## Consequences

- **Gained.** A repo on Linear or Jira passes `pr-evidence` with its own keys.
- **Gained.** No CI round fails on word count.
- **Kept.** No PR merges without a ticket the check can find.
- **Cost.** The check cannot tell whether a key names a real ticket.

## What would change the decision

- A repo uses a tracker whose keys do not match `TICKET`.
- PR bodies grow long enough that review suffers without a cap.
