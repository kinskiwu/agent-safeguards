# 0003: Agents act as a GitHub App and merge only as the owner allows

Status: Accepted.

## Context

Agents used the owner's `gh` login, an OAuth token with admin rights. With it, an agent could set a green status on a failing commit and merge the PR.

- The required checks had no pinned source app, so any writer could set their status.
- The default-branch ruleset required no approval.
- `no-main-push` allowed both a status write and a plain `gh pr merge`.

## Options

- **Keep the owner's token.** No setup, but an agent can fake a check and merge alone.
- **A fine-grained token without admin rights.** It closes the admin path. It still acts as the owner, so the owner cannot approve the agent's PR.
- **A GitHub App for agents, plus one required approval.** The App has no admin and no status writes. The owner approves each PR as a second identity.
- **Wait until agents run unattended.** This leaves the merge gap open in the meantime.

## Decision

**In the owner's personal repos, agents act as a GitHub App. An agent merges only with the owner's approval of the PR, or under a standing permission the owner wrote.**

- `harness/app-token` mints the App's installation token. `setup` wires git and `gh` to it for the owner's repos only.
- Inside that scope nothing falls back to another login. A failed mint stops git and `gh`.
- `harness/doctor --repo` fails when the branch needs no pull request or status check, a ruleset has bypass actors or a check has no pinned source.
- `conventions`, PR flow step 7, waits for the owner's approval in chat or at the `gh pr merge` permission prompt, unless a standing permission covers the merge. It counts from `AGENTS.md` or `CLAUDE.md` on the default branch, or the owner's global agent instructions.
- In the owner's repos, agents merge with [`checks/merge-pr`](../machine-safeguards.md#merging-with-merge-pr). It runs `gh pr merge --rebase --match-head-commit <sha>` once the review records are in.
- A ruleset that requires one approval makes GitHub hold each merge for the owner. Merging without that approval needs a ruleset that requires none. A count of `0` removes GitHub's hold on every PR, covered by a permission or not. This repo's ruleset requires none, so GitHub holds no merge for the owner.
- `no-main-push` blocks `gh pr merge --admin` and `--auto`. In the owner's repos it also blocks every direct merge.

The owner creates the App, installs it and sets the ruleset. These are settings steps, not code. [Machine safeguards](../machine-safeguards.md#agent-identity) shows the App config and what `doctor --repo` checks. [Change classes](../change-classes.md) and the [threat model](../threat-model.md) describe the approval and the permission.

## Consequences

- **Gained.** Where the ruleset requires an approval, an unapproved merge fails on the server.
- **Gained.** Agent PRs are countable by author.
- **Kept.** Repos of other owners keep their normal login.
- **Cost.** The owner approves by hand every PR that no standing permission covers.
- **Cost.** Under a standing permission, GitHub enforces the checks but no review. Only the agent's instructions hold its conditions.
- **Cost.** The App's private key sits on disk. The deny rules and `no-secret-read` block reads of `*.pem` files.
- **This repo.** `AGENTS.md` lets an agent merge a simple release PR without asking first. The ruleset requires no approval, so GitHub enforces the checks but not the owner's approval.

## What would change the decision

- A second person joins and reviews agent PRs.
