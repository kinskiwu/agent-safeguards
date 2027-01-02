# Spend reviews where they find something

Status: approved by the owner.

**Goal:** cheaper reviews and fewer dependency reviews, with more reviews where the risk is. This plan extends [the pull request workflow](pr-workflow.md). The owner still merges anything that applies infrastructure.

**Target:** an average review costs 85,000 tokens, down from 130,000. The score on `evals/review-block` must not drop.

## Decisions

| Question | Decision |
|---|---|
| 1. Does any Terraform change need no review? | **No.** Required checks never see a real plan. Use 1 round, or 2 for listed paths |
| 2. May Renovate merge its own updates with no review? | **No.** Group them monthly and review each group once. Automatic merges would save at most 2% more |
| 3. Do reviewers run with a short tool list? | **Yes.** It is the largest saving, about 45,000 tokens a review |
| 4. Do files that set the rules need 2 rounds? | **Yes.** They score 1 today, and one could empty a repo's list of risky paths |
| 5. Which paths does each repo list? | [These](#how-a-repo-declares-it) |

## Order

1. **Merge pull request 271**, which adds the reviewer agent with its short tool list. The owner first approves the paid [quality run](#risks-that-remain).
2. **Add the three new depth rules** to `depth.py` in one kit pull request, with tests. `merge-pr` already uses that file.
3. **Add the monthly group** to [`renovate/default.json`](../../renovate/default.json) in its own kit pull request. [`test_preset.py`](../../tests/test_preset.py) allows only one named group today, so change it too.
4. **Update the flow text** in [another kit pull request](#changes-to-pr-workflowmd).
5. **Release the kit.** First fix any config that holds a key the kit rejects, or `merge-pr` stops there.
6. **Give each repo its path list**, after bumping its kit pin. A repo with no config also needs `work_types` and `checks`. A repo outside the shared Renovate preset extends it in this step.

## Rounds by kind of change

| Change | Rounds |
|---|---|
| Docs that only people read | 0 |
| [Simple changes](#simple-changes) | 0, 1 or 2, by file |
| The [exact revert](pr-workflow.md#3-decisions-that-stay-with-the-owner) of a broken merge, with no 2-round file | 0 |
| Formatting, generated files, tests only | 1 |
| Dependency updates: patch and minor | 1 for each monthly group |
| Dependency updates: major, or a security fix that skips the 14-day wait | 1 each |
| Terraform values, provider or module versions, or a new resource that grants no access | 1, or 2 in a listed path |
| Terraform for identity, access, network, secrets, state or lifecycle | 2, by listed path |
| Destroy or replace | 2. The tech lead raises it, because the script sees only paths |
| Workflows, guards, checks, CI, hooks, harness, shared library | 2 |
| `.agent-safeguards.toml`, `.claude/settings.json`, the kit's `action.yml` (new) | 2 |

The strictest file wins, so a dependency update that edits a workflow needs 2. A clean first review still ends a 2-round change.

### What makes a change 0 rounds

`merge-pr` checks the file list on GitHub. It takes the rules from the installed kit and the repo's path list from the base branch. Every changed file, old names included, must meet all of these:

- It is `README.md`, `CHANGELOG.md` or `docs/**/*.md`. **New:** or the root `LICENSE`.
- It is not under `docs/plans/` or in `two_round_paths`.
- **New:** it is not a file agents follow, in any letter case:
  - `AGENTS*.md`, `CLAUDE*.md` or `SKILL.md`
  - a pull request template
  - a spec or plan under `docs/superpowers/`, which needs 1 round as other plans do
  - anything under a folder whose name starts with a dot

GitHub's ruleset, not `merge-pr`, requires a green `check`, where the repo requires one.

### Simple changes

The file decides, not the size of the change:

| Change | Target files | Rounds | Why |
|---|---|---|---|
| Licence, such as MIT | Root `LICENSE` | 0 (new) | It is standard text that the owner chooses |
| Screenshots and photos | `.png`, `.jpg`, `.jpeg`, `.webp` and `.gif`, in any folder | 1, a [safety check](#the-picture-safety-check) | No automatic check reads pictures for private data |
| Diagrams | `.svg` | 1 | They state facts. Reviews found wrong access claims in them |
| Security policy | `SECURITY.md` | 1 | Reviews found problems in 3 of 4 changes, one of them blocking |
| Release | `VERSION`, `CHANGELOG.md` and version fields | 1 | Reviews found problems in 3 of 4 releases, such as a missing upgrade step |
| Ignore rules | `.gitignore` | 1 | Removing one line can let a secret file be committed |
| Pull request template | `.github/pull_request_template.md` | 1 | Agents follow it |
| Tests only | Test folders | 1 | It can remove the test that guards a rule |
| One Terraform value | `.tf`, `.tfvars` | 1, or 2 in a listed path | It can make a private repo public |
| Security rule | Guards, rulesets, access, secrets | 2 | One wrong line can open access |

### The picture safety check

The reviewer opens every new or changed picture. An image reader shows only a GIF's first frame, so the reviewer extracts the other frames through the shell. They look for:

- keys and tokens
- names, emails, addresses and account IDs
- private repo names
- browser tools left open

A private detail is a blocking finding. The reviewer names the file but never repeats the detail, and the tech lead tells the owner. The developer removes the picture from the branch's history, because a rebase merge puts every commit on `main`.

## What the checks prove

| Infrastructure repos | On a pull request | Required |
|---|---|---|
| Private settings repo | Format, validate, tests with mocked providers | Yes, plus the owner's approval |
| `iac-shared-workflows` | Format, workflow lint, unit tests | Yes. Its real plan and apply of test fixtures is not required |

Three of the nine repos have no required check, and none runs a policy check. Green checks therefore miss:

- **A wrong but valid value, or a wider permission.** [`validate`](https://opentofu.org/docs/cli/commands/validate/) checks consistency only. Tests with a [mocked provider](https://opentofu.org/docs/cli/commands/test/) call no real API.
- **A destroy.** `prevent_destroy` [does not help](https://developer.hashicorp.com/terraform/language/block/resource) once the whole block is removed.
- **A misleading plan.** The real plan runs when the owner comments `/plan`, and it [cannot be a required check](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks). The pull request's own code can forge its text, as the threat model in `iac-shared-workflows` says.

## What reviews caught

The sample is 546 merged pull requests: the latest from nine repos, at most 100 each. Early records carry no severity, so "serious" is this plan's reading.

| Change | Merged | Reviewed | Serious problems that checks missed |
|---|---|---|---|
| Dependency updates | 38 | 28 | 0. Two were blocked for a stale branch, which GitHub now refuses to merge |
| Terraform values only | 17 | 17 | 0 |
| Other Terraform | 34 | 33 | 10, such as a setting that removed every collaborator but the owner |
| Infrastructure workflows | 32 | 29 | 6, such as a cut plan text that could show part of a secret |
| Guards | 18 | 16 | 8 of 12 second rounds found a further bypass |
| Docs at 0 rounds | 59 | 7 | 1 |

**Too thin to judge:** tests only (4), and the smallest repos.

**The path rules alone would miss one past blocking finding: pull request 345 in `trailblzrs`.** Its production steps let the development seed run. Those docs score 0 today too, so `trailblzrs` must list them. The other 20 pull requests with a finding labelled blocking all score 1 or 2.

## How a repo declares it

The shared default stays in the kit, in [`depth.py`](../../lib/agentic/depth.py) and [`renovate/default.json`](../../renovate/default.json). A repo adds only its own risky paths to `two_round_paths`:

| Repo | List |
|---|---|
| `trailblzrs` | `docs/deploy.md`, `docs/setup.md`, `render.yaml` |
| `iac-shared-workflows` | `modules/`, `docs/design.md`, `docs/setup.md`, `docs/google-cloud.md` |
| `agent-safeguards` | `docs/machine-safeguards.md`, `docs/adoption.md` |
| Private settings repo | Everything in Terraform except the plain lists of repos, plus its runbooks |
| Other private Terraform repos | Access, network, secrets and state |

List a doc when the owner runs its commands or `AGENTS.md` tells agents to follow it. Prefer folders, so a new file is covered.

## Savings that catch the same problems

1. **Short tool list.** The new reviewer agent gets only shell, read, search, skill and web tools. General-purpose agents started at a median of 62,000 tokens, before any work. Three agents with only shell and read tools started at 17,000. Two design reviewers with those two tools finished at 92,000 and 97,000. The skill and web tools may raise the start, so measure it in the quality run.
2. **Monthly grouping.** Put patch and minor updates in one group in the shared preset. Major, kit and security updates stay separate.
3. **One reviewer for the same change in several repos.** One agent reviewed five matching config changes for 196,000 tokens. Five reviews would take about 665,000.

**Not recommended:**

- **Dropping a 2-round kind to 1.** Second rounds on guards keep finding bypasses.
- **Skipping the second reviewer when a fix touches only docs.** That fits 4 of 64 fixes and needs new code.
- **A lighter model.** Only 7 such reviews were measured.
- **Automatic Renovate merges.** They [suit development tools](https://docs.renovatebot.com/key-concepts/automerge/), but some of those build the production bundle. They would also ignore the "Agent merges paused" issue.

## Cost and expected saving

In local agent records, 61 first reviews had a median of 133,000 tokens and 3.4 minutes. 15 reviews of fixes had 100,000 and 1.9. Tokens are the agent's final context.

This estimate applies the rules to the 621 pull requests merged from 3 December 2026 to 2 January 2027:

| | Reviews | Tokens | Agent time |
|---|---|---|---|
| Current rules | 631 | 81.8 million | 34.2 hours |
| Monthly grouping, where it is missing | -38 | -5.1 million | -2.2 hours |
| Listed paths, specs and files that set the rules | +62 | +6.8 million | +2.4 hours |
| Short tool list | 0 | -29.5 million | Not measured |
| **This plan** | **655** | **54.0 million** | **34.4 hours** |

The plan adds 24 reviews but costs a third less, because each one is cheaper. That month was a build-out, so later months should be smaller. Only 436 of the 621 have a review on record, so the real spend was lower.

## Changes to `pr-workflow.md`

| Section | Change |
|---|---|
| Roles, the reviewer's row | One reviewer may cover the same change in several repos |
| Roles, the reviewer's row | The reviewer opens every new or changed picture and looks for private data |
| Roles, "No edit tools" | The reviewer agent has only shell, read, search, skill and web tools |
| Review depth, the 2-round row | Add the three files that set the rules |
| Review depth, the docs row | Add the root `LICENSE`, and exclude files agents follow under `docs/` |
| Review depth, "The two-round folders" | Name what to list |
| Many pull requests and repos at once, "Renovate" | Patch and minor updates arrive as one monthly group |

The matching lines in `conventions` and [decision 0007](../decisions/0007-review-depth.md) change too.

## Risks that remain

- **A risky file nobody lists** gets 1 round, or 0 if it is a doc.
- **Known limit: no automatic check reads pictures for private data.** Only the reviewer's safety check can catch a private detail. The picture is already on GitHub by then, so look before you push.
- **A short tool list may weaken reviews.** Score `evals/review-block` before and after.
