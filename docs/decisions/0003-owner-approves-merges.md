# 0003: Agents act as a GitHub App and merge after the owner approves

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

**In the owner's personal repos, agents act as a GitHub App. Every PR needs one approval from the owner. An agent merges only after the owner says so, with `gh pr merge --rebase`.**

- `harness/app-token` mints the App's installation token. `setup` wires git and `gh` to it for the owner's repos only.
- Inside that scope nothing falls back to another login. A failed mint stops git and `gh`.
- `harness/doctor --repo` fails when the branch needs no approval, a ruleset has bypass actors or a check has no pinned source.
- `conventions`, PR flow step 9, waits for the owner's approval in chat or at the `gh pr merge` permission prompt.
- `no-main-push` blocks `gh pr merge --admin` and `--auto`.

This repo has a second App for reviews, which never approves. [0010](0010-reviewer-workflow.md) records it, with its key in a GitHub environment secret.

The owner creates the App, installs it and sets the one-approval ruleset. These are settings steps, not code. [Machine safeguards](../machine-safeguards.md#agent-identity) shows the App config and what `doctor --repo` checks. [Change classes](../change-classes.md) and the [threat model](../threat-model.md) describe the approval.

## Consequences

- **Gained.** A merge the owner has not approved fails on the server, not only in the agent's instructions.
- **Gained.** Agent PRs are countable by author.
- **Kept.** Repos of other owners keep their normal login.
- **Cost.** The owner approves every PR by hand.
- **Cost.** The App's private key sits on disk. The deny rules and `no-secret-read` block reads of `*.pem` files.
- **Exception.** This repo's `AGENTS.md` lets an agent merge a simple release PR without asking first. The ruleset still needs the owner's approval.

## What would change the decision

- A second person joins and reviews agent PRs.
- The owner records an auto-merge decision for a change class, as [promotion](../promotion.md) step 4 requires.
