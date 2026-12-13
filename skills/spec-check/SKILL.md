---
name: spec-check
description: Checks a planned task's plan section against the merged code and its history before work starts; fixes plan text that lags an approved change and stops for the owner on drift. Use before opening the issue for a task from a written plan, or when asked whether a plan still matches the code.
---

# Spec check

The repo's `AGENTS.md` or hand-off says where the plan, spec and decisions live, which files you may edit, and where PR and issue threads are. You edit plan text only; never code, and never a decision without the owner.

## Steps

1. **Refuse unreviewed ground.** If the plan, spec, decision or hand-off files have uncommitted changes, list them and ask the owner to commit or discard them; uncommitted text is never evidence. Done when those files are clean.
2. **Sweep a closed layer.** If the previous planned task was the last of its layer, run steps 3–6 on each of that layer's sections and merged PRs, inserted ones included, and on the items earlier runs in the layer noted for the sweep. Then search the rest of the plan and spec for every name and value the layer changed, and classify each hit. Nothing in a sweep is deferred.
3. **Read one hop.** Read the task's section, the earlier contract items it calls, and the spec sections and decisions those cite, at their latest amendment. Not what those cite in turn. Done when you can list every file, function, field, command, config key and stated value (a timeout, an exit code, a limit) they name.
4. **Compare.** Fetch, then search the remote default branch (the local one when there is no remote) for each name and value; steps 4 and 5 use the same branch. A name an unmerged task creates is expected to be missing; a merged task's missing name is a miss. Done when every other miss or changed value is listed.
5. **Find each mismatch's history.** `git log -G'<name>'` with regex characters escaped, or `git log -p -- <file>` for a changed value; then PR and issue titles, bodies and comments that mention it; then each hit's linked issue. Done when each mismatch has its evidence or "no record".
6. **Classify** each mismatch, below. Outside a sweep, one in an item the task does not use is noted for the layer sweep instead.

## Classify

**Approval** is only the owner's quoted words, a decision amendment, or a merged PR's title or body. Issues, review comments and agent notes are evidence, never approval.

- **Stale text:** an approval states the change, and the interface, values and bounds later sections rely on are unchanged. Edit the plan in place, copying the approved wording.
- **Drift:** everything else. A merged PR approves what its title and body say, not every difference in its diff, so a value changed inside a refactor is drift. When unsure, it is drift.

Where the plan is silent, there is no mismatch: leave the choice out of the task and note it in the PR.

## Report

- **Stale edits:** add to the issue body, after the acceptance criteria, `**Plan check:**` and one line per edit: `<file> <section>: <old> → <new> (<evidence>)`. Add `(not applied)` when the file was not writable. Nothing found: `**Plan check:** Aligned.` Under either, list the items noted for the sweep.
- **Drift:** stop before the issue opens. Your last message starts `spec-check STOP: <section>`, then the mismatch with evidence (file and line, PR, comment), two or three options, a recommendation, and any items noted for the sweep. After the owner decides, record an amendment quoting them (or give them its text where decisions are not yours to edit), edit the plan, and continue, carrying the noted items into the issue's **Plan check:** line.

Leave plan edits uncommitted unless the plan repo's own rules say otherwise.
