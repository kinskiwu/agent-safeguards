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

- **Workload identity federation.** [The more secure alternative](#more-secure-alternative-federation).
- **An API key.** A static secret, billed per use through the Console.
- **A subscription token from `claude setup-token`.** A static secret, valid one year, that uses the owner's plan.

## Decision

**[`reviewer.yml`](../../.github/workflows/reviewer.yml) reviews each ready pull request and posts one comment-only review as the reviewer App.**

- It reviews same-repository pull requests from the owner or the author App, once they are not drafts.
- It skips a pull request that changes only `docs/**/*.md`, `README.md` and `CHANGELOG.md`.
- Over 2,000 changed lines, it posts a size notice instead of a review.
- It runs on `pull_request_target`. No job checks out the pull request, so the workflow, script and prompt come from the default branch.
- The `review` job runs the model with `Read`, `Grep` and `Glob` only, and a read-only `GITHUB_TOKEN`.
- The `post` job runs no model. It mints a reviewer App token narrowed to `pull-requests: write`.
- Each job has its own environment, which the owner limits to `main`.
- The model credential is the owner's subscription token, a secret in the `reviewer-model` environment.
- The review is advisory. `ci/reviewer` always sends `COMMENT`, and neither job is a required check. [0003](0003-owner-approves-merges.md) stands.
- At most two model reviews are posted per pull request, with or without findings. Skipped-size notices and failed runs do not count.
- The second review reads the commits since the first. After a rebase or a merge commit, it reads the whole diff.

## Departures from recorded rules

| Rule | Departure |
|---|---|
| Conventions: workflows run on `pull_request` only | This workflow runs on `pull_request_target`. Conventions name it as the one exception. |
| [0007](0007-review-depth.md): the author agent runs the review rounds | The workflow reviews beside the author agent, which runs one round on the same commit. The reviewer's second review replaces its second round. It does the work of any reviewer review that does not arrive. The check still sets the minimum, and the author agent still decides the findings. |
| 0007 rejected a check that writes to pull requests | This workflow posts them: at most two model reviews per pull request, plus a size notice for each head it finds too large. |
| 0003 records one App key, on disk | The reviewer App's key sits in a GitHub environment secret. |

## Consequences

- **Gained.** A review starts without the author agent.
- **Gained.** The model never holds a GitHub write token.
- **Cost.** Runs draw on the plan's usage limits, which the owner's own work shares. The workflow sets no cap across runs. Keep [usage credits](https://support.claude.com/en/articles/12429409-extra-usage-for-paid-claude-plans) off, or set their monthly spend limit.
- **Cost.** The owner creates, replaces and revokes the token by hand.
- **Cost.** An Actions policy exception and one zizmor ignore.
- **Risk.** Text in a pull request can steer the findings. The [threat model](../threat-model.md#the-reviewer-workflow) bounds what that reaches.
- **Risk.** The token is static and valid for one year. Its environment must accept only `main`.

## What would change the decision

After 30 days of use, keep the workflow only when both hold:

- At least 30% of its findings led to a fix or an issue.
- Its runs never left the owner without plan usage for their own work.

The author agent's round beside it stays until the reviewer misses no blocking issue across 10 pull requests, each reviewed by both on the same commit. It missed one in its first four.

## More secure alternative: federation

Workload identity federation is the stronger option. Its tokens expire within minutes, and GitHub stores no secret. A Console workspace has its own monthly spend limit. It is not in use because it needs a Claude Console account and API billing.

Move to it when one of these holds:

- Reviews use up the plan's usage limits.
- Someone else contributes to the repo.
- The owner wants a separate spending cap.

To move, follow [GitHub Actions with federation](https://platform.claude.com/docs/en/manage-claude/wif-providers/github-actions):

1. In the Claude Console, create a workspace and set its monthly spend limit.
2. Select **Connect workload**, then **GitHub Actions**. Use these values:
   - Subject: the `sub_claim_prefix` that `gh api repos/OWNER/agent-safeguards/actions/oidc/customization/sub` prints, then `:environment:reviewer-model`
   - Audience: `https://api.anthropic.com`
3. Add these variables to the `reviewer-model` environment: `ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID` and `ANTHROPIC_SERVICE_ACCOUNT_ID`.
4. In `reviewer.yml`, give the `review` job `id-token: write`.
5. In the model step, replace `claude_code_oauth_token` with `anthropic_federation_rule_id`, `anthropic_organization_id` and `anthropic_service_account_id`. Each reads its variable.
6. After a run succeeds, revoke the subscription token and delete its secret.
