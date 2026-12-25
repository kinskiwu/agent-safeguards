# 0010: A default-branch workflow reviews pull requests

Status: Accepted.

## Context

The author agent started its own review rounds, so it could skip or shorten one unseen. The reviewer App posted only through a wrapper on the owner's machine, where its private key sat. Its approval does not satisfy the default-branch ruleset.

## Options

Trigger:

- **`pull_request`, with an environment that accepts `refs/pull/*/merge`.** No Actions policy exception. It runs the pull request's workflow file with the secrets.
- **`workflow_run` after `ci`.** It reviews only green commits, with the same trust level, and cannot filter by path.
- **`issue_comment` with a `/review` command.** Anyone can comment on a public repo.
- **`pull_request_target`.** The workflow comes from the default branch. GitHub blocks it in public repositories until an Actions policy allows it.

Model credential:

- **An API key or a subscription token.** A static secret to store and rotate.
- **Workload identity federation.** A short-lived token and no stored model secret.

## Decision

**[`reviewer.yml`](../../.github/workflows/reviewer.yml) reviews each ready pull request and posts one comment-only review as the reviewer App.**

- It runs on `pull_request_target`. No job checks out the pull request, so the workflow, script and prompt come from the default branch.
- The `review` job runs the model with `Read`, `Grep` and `Glob` only, and a read-only `GITHUB_TOKEN`.
- The `post` job runs no model. It mints a reviewer App token narrowed to `pull-requests: write`.
- Each job has its own environment, which accepts only `main`.
- The model token comes from federation, scoped to a workspace with a monthly spend limit.
- The review is advisory. `ci/reviewer` always sends `COMMENT`, and neither job is a required check. [0003](0003-owner-approves-merges.md) stands.
- At most two model reviews are posted per pull request, with or without findings. Skipped-size notices and failed runs do not count.

## Departures from recorded rules

| Rule | Departure |
|---|---|
| Conventions: workflows run on `pull_request` only | This workflow runs on `pull_request_target`. |
| [0007](0007-review-depth.md): the author agent runs the review rounds | The workflow also reviews. The check still sets the minimum, and the author agent still decides the findings. |
| 0007 rejected a check that writes to pull requests | This workflow posts them: at most two model reviews per pull request, plus a size notice for each head it finds too large. |
| 0003 records one App key, on disk | The reviewer App's key sits in a GitHub environment secret. |

## Consequences

- **Gained.** A review starts without the author agent.
- **Gained.** The model never holds a GitHub write token.
- **Cost.** API spend, capped at $1 a run. A run can pass the cap, so the workspace limit is the hard stop.
- **Cost.** An Actions policy exception and one zizmor ignore.
- **Risk.** Text in a pull request can steer the findings. The [threat model](../threat-model.md#the-reviewer-workflow) bounds what that reaches.

## What would change the decision

After 30 days of use, keep the workflow only when all three hold:

- At least 30% of its findings led to a fix or an issue.
- The month's spend stayed under the workspace limit.
- In the first 10 reviews, it missed no blocking issue that a local round caught.
