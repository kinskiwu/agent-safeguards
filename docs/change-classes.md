# Change classes

Every agent PR falls into one of three classes, and the class sets how deeply the owner reviews it: light, full, or owner only. Checks carry the load; review depth is spent where a check cannot reach.

## What the kit enforces

These limits hold whatever the class:

- **Default-branch writes blocked:** in Claude Code and Codex, the `no-main-push` guard blocks `git push` to the default branch, branch merges through the API, GraphQL commits and ref writes that can reach the default branch, `gh pr merge --admin`, and default-branch, branch-protection or ruleset writes through `gh`, run with the `Bash` tool. For MCP tools it blocks tools whose names mark branch protection or a ruleset, and `push_files`, `create_or_update_file` and `delete_file` calls that name no branch or the default branch.
- **Commits on feature branches only:** agents commit and push feature branches in every repo. `no-main-push` blocks pushes to the default branch; branch protection is the bound against deliberate evasion such as an aliased push or `git send-pack`. No guard blocks tag pushes, branch protection does not cover tags, and no tag ruleset exists; the owner watching the session bounds them.
- **Gate files alone:** `gate-change` fails a PR that changes a protected path together with any other file. The defaults always protect `.agent-safeguards.toml`, where a repo's own check commands live, the workflows, `.pre-commit-config.yaml`, `.claude/settings.json` and every Renovate config file, such as `renovate.json` or `.github/renovate.json`.
- **Failing closed:** a check that cannot run, crashes or times out fails the gate; a check that does not apply, such as `pr-evidence` outside a PR, passes as skipped.

Branch protection, which the owner sets, is the server-side backstop; the kit neither sets nor verifies it. Draft PRs are a convention the owner holds in review, and so, in the kit itself, is a check or guard change in a PR of its own: the kit's check code is not a protected path.

The kit assigns no class. A repo that can classify from evidence builds its own check, such as an IaC check that reads each resource's actions from the plan JSON, and keeps its thresholds in the `[repo]` table of its config. The kit only requires `[repo]` to be a table and to hold none of its top-level key names.

## The classes

| Work | Light: skim the diff and CI output | Full: read the diff and the plan | Owner only; an agent may draft or advise |
|---|---|---|---|
| `iac` | The plan only creates allowlisted object types, in one environment, under the repo's size cap | Updates to existing objects; schema changes; anything over the cap | Deletes and replaces (drafts get full review); provider, backend and auth config; state operations; secrets; apply |
| `python` | Tests and refactors that leave decision logic, safety gates and write paths unchanged | Logic that reads or writes identity or HR data; infrastructure | Production deploys; running anything against a real tenant |
| `docs` | Documentation and notes | New scripts or checks | None |
| `kit` | Lint and docs | Any check, guard or template change, in its own PR | Releasing a kit version |

A `dbt` or `fullstack` repo maps its changes onto the same three depths. The class comes from what the change does, never from the agent's claim about it.

## Review alone

A repo with one owner has no second reviewer, so three things stand in for one:

- the CI gate as the independent check;
- review in the PR view, not in the agent's session;
- gate changes in their own PRs.

Nothing proves a full-review PR was read in full, and approvals wear thin with volume. So every rule that can be a check becomes one. Where a team adopts the kit, full-review classes need a second person.

## Is light review too light?

- **Outcome counts by class.** Count, per class, the PRs reverted within 14 days and the `agent-fix:` commits, the corrections to `AGENTS.md`, a check or a skill that an agent's mistake prompted. The kit ships no report and records no class, so counting by class needs the repo to record each PR's class, for example from its classification check. Commits carry no attribution lines, so git does not separate agent commits from a person's.
- **A monthly audit.** Once a month, re-read one merged light-class PR in full and record whether it would have been classed or reviewed differently. Two such findings in a quarter move that kind of change to full review.
