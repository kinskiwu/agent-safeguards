# One pull request workflow for every repo

Status: approved by the owner.

**Goal:** a tech lead runs every pull request. A developer builds it, a fresh reviewer checks it, and the developer merges when nothing is disputed. The owner hears only about work that needs the owner.

**This plan replaces the existing pull request instructions.** [One home for each rule](#one-home-for-each-rule) lists what changes or goes.

It adds one merge script, one guard rule, one reviewer agent, one config key and one owner script. The rest rewrites the PR flow in the [`conventions`](../../skills/conventions/SKILL.md) skill.

## Decisions for the owner

| Decision | Recommendation |
|---|---|
| 1. May the developer merge undisputed changes? | Yes, through the new `merge-pr` script, if you accept the [forgery risk](#1-who-merges) |
| 2. Keep one login for every agent? | [Yes](#2-one-login-for-every-agent), until a record is forged or the script is bypassed |
| 3. Which of your decisions may move to the tech lead? | Only the [exact revert](#3-decisions-that-stay-with-the-owner) of a broken merge |
| 4. Should the scheduled Renovate session stop reviewing its own work? | Yes. You edit its prompt |
| 5. Is `trailblzrs` the pilot? | Yes. It has steady Renovate and feature work |
| 6. Run the paid `conventions` evals before the release? | Yes, once, after the flow text changes. The release check needs a fresh result |

## The flow

```mermaid
%%{init: {'theme':'base','flowchart':{'htmlLabels':false,'wrappingWidth':760}}}%%
flowchart TD
  claim["1. Tech lead: open the issue, start a developer"]
  build["2. Developer: build, open a draft pull request, pass CI"]
  review["3. Fresh reviewer: post findings that name the commit"]
  answer["4. Developer: fix each finding or reject it with a reason.<br/>Reviewer: read the answer and update the comment"]
  disputed{"Is a blocking<br/>finding disputed?"}
  turn["5. Tech lead: test the result,<br/>post the merge turn"]
  settle["5. Tech lead: settle it with evidence,<br/>or ask the owner"]
  devmerge["6. Developer: run merge-pr"]
  leadmerge["6. Tech lead: run merge-pr"]
  check["7. Whoever merged: run the checks on main"]
  claim --> build --> review --> answer --> disputed
  disputed -- no --> turn --> devmerge --> check
  disputed -- yes --> settle --> leadmerge --> check
```

- **No findings:** step 4 is skipped.
- **No review needed:** steps 3 and 4 are skipped, and the turn says so.
- **No tech lead:** a session that wrote the code still starts a fresh reviewer. It posts the turn only after the owner approves in chat, as today.
- **Checks fail on `main`:** whoever merged stops, opens the pause issue and tells the tech lead.

## Roles

| Role | Does | May not | Runs in | Model | Hands over |
|---|---|---|---|---|---|
| Tech lead | Opens issues, starts agents, settles disputes, tests acceptance criteria, marks pull requests ready, orders merges, talks to the owner | Write code or review it | The session the owner gave the work to | The session's model | An issue, then a merge turn |
| Developer | Builds test-first, opens the draft, answers findings, merges on its turn | Review its own code, or merge a disputed change | A subagent in its own worktree | A lighter model | A pull request with green CI |
| Reviewer | Reviews the change and the answers, looks through every new or changed picture for private data, and posts its own record. One may cover the same change in several repos | Edit the branch, merge, or see the developer's conversation | A fresh subagent in its own worktree | The tech lead's model | A comment naming the commit |

Developers and reviewers are subagents, not new sessions. A subagent has its own context, and the tech lead can start one at any time. In the Claude desktop app, a turn started by another session's report may not start a session. The app's instructions to agents say so; the public docs do not.

Three rules keep the roles apart:

- **Fixed brief:** the reviewer gets only the pull request link and the issue. It posts its first findings before it hears the developer's reasons.
- **No edit tools:** the kit's Claude Code reviewer agent has only shell, read, search, skill and web tools. The shell can still change files, so this stops slips, not intent. In Codex it stays an instruction.
- **One role per agent:** an agent that built a change never reviews it. A reviewer is never a fork of another role.

A private detail in a picture is a blocking finding, as the [picture safety check](review-depth-by-risk.md#the-picture-safety-check) says.

## The records

A pull request gets at most two comments: one from the reviewer and one from the tech lead. Each is updated in place, never posted again. The reviewer writes its own.

```text
**Reviewer:** **Review of <full commit>: 3 findings, 1 open.** <tool and model>
- issue (blocking): retry loses the last page. Fixed in <commit>
- issue (blocking): token is logged. Open
- nitpick: name is vague. Rejected, it matches the API field

**Tech lead:** **Merge <full commit>.** Review: <link>
- token is logged: Settled. <command> printed <output>
```

- **One line per finding.** A clean review is the first line alone.
- **A finding stays listed after it is closed.** GitHub keeps each comment's [edit history](https://docs.github.com/en/communities/moderating-comments-and-conversations/tracking-changes-in-a-comment).
- **The developer posts nothing.** It sends its answers to the tech lead, who passes them on. The reviewer adds a rejection's reason to that finding's line.
- **A second reviewer** updates the same comment and adds its tool and model.
- **No inline comments and no progress notes.** The one extra comment allowed is a [takeover](#many-pull-requests-and-repos-at-once).
- **A turn without a review** reads `No agent review: <the line review-depth printed>`.
- **The reviewer also reports straight to the tech lead.** The turn is given only when that report matches the comment.

## Review depth

[`review-depth`](../../checks/review-depth/check) still sets the minimum from the changed files. Agents may raise it, never lower it.

| Changed files | Rounds |
|---|---|
| Guards, checks, CI, hooks, harness, shared library, workflows, and the root `.agent-safeguards.toml`, `.claude/settings.json` and `action.yml` | 2 |
| Paths the repo lists in `two_round_paths` (new) | 2 |
| Everything else, plans included (new) | 1 |
| Docs that only people read, and the root `LICENSE`. [Files agents follow](review-depth-by-risk.md#what-makes-a-change-0-rounds) under `docs/` are not such docs | 0 |

Two gaps get fixed:

- **The two-round folders are this kit's own.** Terraform in another repo gets one round today. A repo will list its own paths, which can only raise the depth. The base branch's list counts. A repo lists Terraform for identity, access, network, secrets, state or lifecycle, and any doc whose commands the owner runs or that `AGENTS.md` tells agents to follow. Folders beat files, so a new file is covered.
- **Plans score 0 today, though agents follow them.**

In a one-round review, the same reviewer checks the fixes. In a two-round review, a second fresh reviewer reads them, then checks the fixes to its own findings. That is not a third round. A commit that does more than fix a finding needs a fresh reviewer.

## Disputes

1. **Raise:** the developer rejects a finding with a reason. The reviewer accepts the reason or stands by the finding.
2. **Settle:** only a blocking finding the reviewer stands by is a dispute. The tech lead runs code to decide.
3. **Record:** the turn gives the command and its output. The finding stays `Open` in the reviewer's comment.
4. **Merge:** the tech lead merges, not the developer.

Two cases go to the owner: a security finding that evidence cannot settle, and a change that weakens a guard or widens agent access.

## Merge conditions

One new kit script, `checks/merge-pr`, is the only way an agent merges in the owner's repos. It reads GitHub, never the local checkout. `merge-pr --check <PR>` prints what is missing and changes nothing.

| Condition | Held by |
|---|---|
| The pull request is ready, up to date and green | GitHub's ruleset |
| A tech lead turn names the head commit | `merge-pr` |
| The reviewer comment names it too, unless the files need 0 rounds or it is the exact revert | `merge-pr` |
| Every blocking finding is closed, or settled in the turn | `merge-pr` |
| Both comments come from the agents' GitHub App | `merge-pr` |
| No pause issue is open, unless it is the exact revert | `merge-pr` |
| The merged commit is the one checked | `merge-pr`, with `--match-head-commit` |
| Direct merges and approvals are blocked, MCP tools included | `no-main-push` |
| Each reviewer was fresh, and the developer merges only on its turn | Instructions only |

- **After a rebase, the review and the turn still count if the patch is the same.** The script uses `git patch-id --verbatim`, because [the default ignores whitespace](https://git-scm.com/docs/git-patch-id). CI runs again on the new commit.
- **The script stops when it cannot read an answer from GitHub.**
- **The guard rule closes a real gap.** Today `no-main-push` allows `gh pr merge`, a REST merge, and GitHub and Linear MCP merges.
- **Repos outside the owner's account keep today's rules** for `gh` commands.

## Three conflicts

### 1. Who merges

Today's rules say the tech lead merges, and a developer never merges its own code.

| Option | Trade-off |
|---|---|
| A. The tech lead always merges | Keeps duties apart, but adds waiting and CI output to the busiest session |
| B. The developer merges on instructions alone | Simplest, but nothing stops a merge before its review |
| **C. The developer merges through `merge-pr` (recommended)** | Meets the request and blocks an early merge, but not a forged record |

**The risk to accept: a mistaken or misled developer could write a false review and merge unreviewed code.**

Every agent uses one login, so neither GitHub nor the script can tell. The reviewer's direct report helps the tech lead notice. It does not stop a deliberate bypass.

### 2. One login for every agent

Confirmed: one GitHub App login both opens and merges the agents' pull requests. GitHub says authors [cannot approve their own pull requests](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/reviewing-changes-in-pull-requests/approving-a-pull-request-with-required-reviews). This App therefore cannot give a required approval on them.

| Option | Trade-off |
|---|---|
| **A. One login, with a record that names the commit (recommended)** | No new key or setting, but the record can be forged |
| B. A second App that posts a required `review` check | GitHub holds the merge. Its key sits on the same machine, so it proves only that some agent ran a script |
| C. A reviewer in CI, with its key out of agents' reach | The only option that proves a separate reviewer. It repeats the workflow removed in issue 239 of this repo |

C is the next step if A fails. A repo that requires the owner's approval keeps it, and `merge-pr` adds to it.

### 3. Decisions that stay with the owner

| Decision | Recommendation | Evidence or reason |
|---|---|---|
| Revert a merge that broke `main` | **Move to the tech lead** | The files equal `main` just before the broken merge. The revert applies no infrastructure and changes no file that needs two rounds |
| Change a script the owner runs | Keep | It runs with the owner's rights, and its dry run comes from the same change |
| Merge infrastructure whose plan is empty | Keep | The pull request's own code produces the plan |
| Apply, release, tag, settings, spending, secrets, data deletion, more agent access, weaker guards, unsettled security findings | Keep | Hard to undo, or they change who holds power |

The pause issue has a fixed title and names the broken pull request. `merge-pr` reads it, compares the files and lets that one revert through without a review. Every other revert goes to the owner, and only the owner lifts the pause.

## When the owner is pinged

Issue 251 of this repo adds the first and last rule to `conventions`.

- **At the start:** one message with every foreseeable question and every folder the work needs.
- **During the work:** only when everything left is blocked on the owner.
- **At the end:** one message with each owner step as one command. It checks sign-in and permissions first, then prints one result to paste.

## Many pull requests and repos at once

- **Claim:** the session that opens an issue owns it. To take over another session's issue or pull request, comment `**Tech lead:** taking this over` with the session's name. The oldest claim wins.
- **Renovate:** its pull requests belong only to the scheduled Renovate session. It acts as tech lead, starts a fresh reviewer, answers the findings and merges. It cannot settle a dispute over its own answer, so that goes to the owner. Patch and minor updates arrive as one monthly group.
- **Worktrees:** each agent runs `git fetch`, then `git worktree add` in the target repo. Developers start from `origin/main`, reviewers from the pull request's head.
- **Order:** one merge turn per repo at a time. `main` needs an up-to-date branch, and GitHub's [merge queue announcement](https://github.blog/changelog/2023-07-12-pull-request-merge-queue-is-now-generally-available/) lists no personal repos.
- **Turn:** the developer updates the branch and waits for CI. Renovate updates its own branches. If the patch changes, it returns to the reviewer and the next pull request gets the turn.
- **Stalled agent:** the tech lead checks its agents each time it gives a turn. It resumes a silent one, or starts a new developer on the same branch. If no developer is left, the tech lead merges.
- **Lost tech lead:** the owner names a new session. `merge-pr --check` and the comments show where each pull request stands.
- **Cleanup:** after the merge, the tech lead removes the worktree and branch, unless the worktree holds unpushed work.

## One home for each rule

Copied rules have already drifted between repos, so each rule gets one home:

| Existing instruction | What happens to it |
|---|---|
| PR flow in `conventions` | Rewritten. It is the only home of the steps |
| The owner's global agent instructions | Keep who may merge, drop the steps, and add the line below |
| Kit docs and decisions that describe the flow | Updated in the pull request that changes it |
| Each repo's `AGENTS.md` | Loses its own flow steps and its copy of the guard list. Keeps a pointer to `conventions`, the code review rules and what is specific to the repo |
| The scheduled Renovate prompt | Points to `conventions` |
| Finished plans | Deleted, because agents read them |
| Plugin skills with their own flow | Left alone. The line below overrides them |

The line for the global instructions:

```text
For pull requests, follow the conventions skill. If another doc or skill disagrees, ignore it, unless the repo's AGENTS.md is stricter.
```

No repo rule may be looser. A repo whose merge applies infrastructure keeps the owner's merge, because this plan leaves that decision with the owner.

## One change, every repo

- **Shared:** the skill, the scripts, the guard and the reviewer agent come from the kit on the machine. `harness/update <tag>` changes them for every repo at once.
- **CI checks:** each repo pins a kit version. Renovate opens one pull request per repo to move it.
- **All repos at once:** one owner script runs `doctor --repo` on each repo named and lists the ones that differ. With `--apply`, it sets the standard ruleset and leaves stricter ones alone.
- **Limit:** a cloud session or another computer has no guard or `merge-pr` unless the kit is installed there. Only GitHub's rules hold in those places.
- **Stricter repo:** it adds a required approval in its ruleset, `two_round_paths` in its config, or a rule in its `AGENTS.md`. The strictest rule wins.
- **Order matters once:** an older kit rejects an unknown config key. A repo bumps its kit pin before it sets `two_round_paths`.

## Claude Code and Codex

| | Claude Code | Codex |
|---|---|---|
| Fresh reviewer | A named subagent, which [starts without the parent's history](https://code.claude.com/docs/en/sub-agents). Never a fork | A subagent started with no inherited turns, because current source [inherits them by default](https://github.com/openai/codex/blob/cfbdbdcc4a6308425c91e70d30fca332f1bdd530/codex-rs/core/src/tools/handlers/multi_agents_spec.rs) |
| Worktree | The Git commands above. `isolation: worktree` covers only the session's own repo | The same Git commands. Users report that [subagents share the parent's folder](https://github.com/openai/codex/issues/31572) |
| Model per role | Set when the subagent starts | Set in [`.codex/agents/`](https://learn.chatgpt.com/docs/agent-configuration/subagents.md) |
| Permission to merge | Auto mode [blocks merging a pull request no human approved](https://code.claude.com/docs/en/permission-modes). It [may not count an instruction file as approval](https://code.claude.com/docs/en/auto-mode-config) | The owner's rule |
| Guard timeout | Blocks the call | [Lets the call through](../machine-safeguards.md#guard-timeouts) |

Agent teams are not used: they are [experimental and off by default](https://code.claude.com/docs/en/agent-teams).

## Problems seen in use

Agents merged 117 of the recent pull requests sampled in six repos, up to 30 from each. A review comment came before the merge in 110. Only 45 had one naming the merged commit.

| Problem | What prevents it |
|---|---|
| A merge landed before its review was recorded | `merge-pr` reads the record first |
| Reviews did not show who reviewed | The reviewer posts its own record, and the turn links it |
| Two sessions covered the same Renovate pull requests | They belong to the scheduled session only |
| Old Renovate pull requests had no stability check | In the repo checked, they were opened before the 14-day wait was added. By default, Renovate [opens none until the wait has passed](https://docs.renovatebot.com/key-concepts/minimum-release-age/). The scheduled session checks the old ones' release dates |
| Main checkouts were stale or held other work | No agent works in them. Cleaning up the existing ones is separate |
| Folder trust needs one click at a time | Subagents open no session, and the tech lead asks for folders once. The pilot tests this |
| A new reviewer session may not start | Reviewers are subagents |
| `no-main-push` blocked a chapter marker | Not this plan. The guard has no reader for that tool and needs its own small fix |

## Three cases

- **Docs only.** `README.md` changes and `review-depth` prints 0 rounds. The turn carries that line, `merge-pr` confirms it from the changed files, and the developer merges.
- **Code with one disputed finding.** The developer fixes one blocking finding and rejects another, and the reviewer stands by it. The tech lead runs the failing input, records the output and merges. Had the reviewer accepted the reason, the developer would have merged.
- **Renovate changes a workflow file.** The files need two rounds, but a clean first review ends it, because there are no fixes to read. The scheduled session posts the turn and merges. Renovate [stops updating a branch someone else pushed to](https://docs.renovatebot.com/updating-rebasing/), so a needed code change goes in a separate pull request. Once that merges and Renovate updates its branch, the reviewer reads the result and closes the finding.

An agent's own workflow change has one extra step. The agents' App cannot push workflow files, so the owner pushes each update with one command. That pull request goes first in the queue, to avoid repeat updates.

## Rollout

Each step lands separately, and the flow works after every step. Steps 3 and 4 take effect together, because the new guard blocks the old way to merge.

1. **Flow text:** rewrite the PR flow in `conventions` with the records, claims and worktrees, after issue 251 lands its owner messages there. The tech lead still merges.
2. **Depth:** add `two_round_paths`, and score plans at 1.
3. **Merge script:** add `merge-pr`, the guard rule and the reviewer agent. Tests cover a pass, each refusal, an unreadable answer and the guard cases.
4. **Owner's rule:** the owner approves the new global agent instructions and this repo's release permission. They name the developer, `merge-pr` and the exact revert. Only then does the kit release with step 3 reach the machine. The old merge rule holds until then.
5. **Pilot:** first remove the old flow rules from `trailblzrs`. Then run ten pull requests there, with one dispute and one Renovate change. First test that auto mode lets a resumed developer merge. If it refuses, the tech lead runs `merge-pr` until the owner decides.
6. **The rest:** the owner runs the script for every repo, because three have no required check today. Then each repo gets one pull request that removes its old rules.

**Success in the pilot:**

- 10 of 10 merges have an earlier reviewer record naming the merged patch. The baseline is 45 of 117 naming the commit.
- Every merge has a tech lead turn, and no two sessions work on the same pull request.
- The owner gets at most two messages per batch of work, apart from real blockers.
- No `AGENTS.md` in the pilot repo states a flow step of its own.

**Way back:** run `harness/update` with the previous tag and revert the owner's rule. The tech lead then merges as today.

## Dissent that remains

Five reviewers challenged two drafts: a tech lead, a developer, a reviewer, a security architect and a maintainer. All five accepted the main choices, most with changes. The security architect and the tech lead had wanted only the tech lead to merge. The maintainer had wanted no script. Three points stay open:

- **How much the record proves.** The security architect calls it a mistake catcher, never a security boundary. This plan agrees.
- **Who updates the branch.** The tech lead would do it before giving the turn. Here the developer does it, which keeps CI waiting out of the busiest session.
- **Who merges after a dispute.** The developer would merge there too. Here the tech lead merges, as the owner asked.

## Not verified

- Whether auto mode lets a resumed developer subagent merge.
- Whether the agents' App can rebase a pull request that changes workflow files.
- Whether a worktree made by a subagent avoids every folder prompt.
- Whether `harness/update` moves a machine back to an older tag cleanly.
