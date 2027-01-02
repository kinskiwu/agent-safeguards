# Change classes

Every agent PR falls into one of three classes, and the class sets how deeply the owner reviews it: light, full, or owner only. Checks carry the load; review depth is spent where a check cannot reach.

## What the kit enforces

These limits hold whatever the class:

- **Default-branch writes blocked:** in Claude Code and Codex, the `no-main-push` guard blocks `git push` to the default branch, branch merges through the API, GraphQL commits and ref writes that can reach the default branch, `gh pr merge --admin`, direct merges in the owner's repos, and default-branch, branch-protection, ruleset, repository-settings, collaborator, webhook, deploy-key, secret or variable writes through `gh`, run with the `Bash` tool. For MCP tools it blocks tools whose names mark branch protection or a ruleset, and `push_files`, `create_or_update_file` and `delete_file` calls that name no branch or the default branch.
- **Commits on feature branches only:** agents commit and push feature branches in every repo. `no-main-push` blocks pushes to the default branch; branch protection is the bound against deliberate evasion such as an aliased push or `git send-pack`. `no-main-push` also blocks tag pushes and release writes through `git`, `gh` and the GitHub API. Branch protection does not cover tags, and the kit sets no tag ruleset. A ruleset that blocks updating or deleting `v*` tags keeps released tags fixed.
- **Merges the owner allows:** in the owner's repos, an agent merges only through [`checks/merge-pr`](machine-safeguards.md#merging-with-merge-pr), which needs the review records. `no-main-push` blocks the other ways to merge there, MCP tools included. In every repo it blocks `gh pr merge --admin` and `--auto`. The `conventions` PR flow lets an agent merge only with the owner's approval of the PR or standing permission. A ruleset that requires an approval enforces the approval on the server.
- **Gate files alone, with their docs:** `gate-change` fails a PR that changes a [gate file](work-types.md#gate-files) together with any file other than Markdown docs (`docs/**/*.md`, `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`; not plans under `docs/plans/`). `.agent-safeguards.toml`, where a repo's own check commands live, is one.
- **Failing closed:** a check that cannot run, crashes or times out fails the gate; a check that does not apply, such as `pr-evidence` outside a PR, passes as skipped.

Branch protection, which the owner sets, is the server-side backstop. The kit does not set it, and [`doctor --repo`](machine-safeguards.md#agent-identity) verifies it in each personal repo. Draft PRs are a convention the owner holds in review.

The kit assigns no class. A repo that can classify from evidence builds its own check, such as an IaC check that reads each resource's actions from the plan JSON, and keeps its thresholds in the `[repo]` table of its config. The kit only requires `[repo]` to be a table and to hold none of its top-level key names.

## The classes

| Work | Light: skim the diff and CI output | Full: read the diff and the plan | Owner only; an agent may draft or advise |
|---|---|---|---|
| `iac` | The plan only creates allowlisted object types, in one environment, under the repo's size cap | Updates to existing objects; schema changes; anything over the cap | Deletes and replaces (drafts get full review); provider, backend and auth config; state operations; secrets; apply |
| `python` | Tests and refactors that leave decision logic, safety gates and write paths unchanged | Logic that reads or writes personal data or access rights; infrastructure | Production deploys; running anything against a production system |
| `docs` | Documentation and notes | New scripts or checks | None |
| `kit` | Lint and docs | Any check, guard or template change, in its own PR | Releasing a kit version |

A `dbt` or `fullstack` repo maps its changes onto the same three depths. The class comes from what the change does, never from the agent's claim about it.

## Review alone

A repo with one owner has no second human reviewer. In the owner's personal repos, agents act as a GitHub App, so the owner's approval comes from a second identity. Where the ruleset requires that approval, an agent never merges alone. Under a standing permission, an agent merges without the owner reading the PR. These stand in for a second reviewer:

- a reviewer agent that did not write the code;
- the owner's approval, where no standing permission covers the merge;
- the CI gate as the independent check;
- review in the PR view, not in the agent's session;
- gate changes in their own PRs.

Nothing proves a full-review PR was read in full, and approvals wear thin with volume. So every rule that can be a check becomes one. Where a team adopts the kit, full-review classes need a second person.

## Is light review too light?

- **Outcome counts by class.** Count, per class, the PRs reverted within 14 days. Also count the commits that correct `AGENTS.md`, a check or a skill after an agent's mistake. Give those commits the `agent-fix:` type so git can count them. The kit ships no report and records no class, so counting by class needs the repo to record each PR's class, for example from its classification check. Commits carry no attribution lines, so git does not separate agent commits from a person's. The App authors every agent PR in the owner's personal repos, so PRs can be counted by author.
- **A monthly audit.** Once a month, re-read one merged light-class PR in full and record whether it would have been classed or reviewed differently. Two such findings in a quarter move that kind of change to full review.
