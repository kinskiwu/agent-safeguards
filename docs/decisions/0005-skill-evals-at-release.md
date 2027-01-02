# 0005: Run skill evals at release, with cached baselines

Status: Accepted.

## Context

`skills-lint` used to fail any PR whose skill or suite no longer matched its committed eval result. Every skill edit then needed a fresh eval run on the author's machine.

Half of a run's calls are without-skill calls, which the skill text never reaches. One key for the whole suite reran all of them when any case changed.

The release gate compares totals only, so one broken rule can pass unseen.

## Options

- **Fresh eval per skill PR.** Each result matches its skill, at a cost on every edit.
- **Fresh eval only at release, with one baseline key per suite.** Any case edit pays for every without-skill call again.
- **Fresh eval only at release, with one baseline key per case.** Only a changed case pays for its without-skill calls.
- **Run only the cases an edit affects.** Rejected: the whole skill file loads in every case, so any edit can affect any case.

## Decision

**Run evals at release, cache without-skill results per case, and recheck each failure.**

- `checks/skills-lint/check` only warns on a missing or stale result. With `--release` it fails.
- `evals/run.py` runs every case with the skill.
- It reuses a case's without-skill results while that case's key matches. The key covers the case, its files, the runner, the versions, the models and the effort.
- It prints each failed with-skill expectation with the grader's reason. `--case` rechecks one case.
- A model or effort change reruns all three skills. `skills-lint --release` does not detect it.
- Every with-skill failure is rechecked, unless the owner accepted it in an earlier result PR.
- A failure blocks a release if it fails both of two rechecks, until fixed or accepted by the owner.
- The second recheck runs only if the first fails too. A pass records the failure as flaky.
- `--case` runs both harnesses, so only the harness that failed is judged.
- `evals/review-block` is not a release gate.
- [CONTRIBUTING.md](../../CONTRIBUTING.md#release) gives the steps.
- `SKILL_BUDGET_USD` in `evals/run.py` caps a run at $50 for `conventions` and $5 for every other skill.

Anthropic's guide for enterprise skills says [the full suite must pass](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/enterprise) before a new version is promoted. Its evals article advises [several trials and reading transcripts](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents) on failure. One run plus rechecks is a cost compromise against several trials.

## Consequences

- **Gained.** A skill PR needs no eval run and no model spend.
- **Gained.** A release run pays for without-skill calls only for changed cases.
- **Gained.** Each broken rule gets a reason, a recheck and a decision.
- **Cost.** A without-skill result for an unchanged case can come from an earlier run.
- **Cost.** A failure that passes either recheck does not block, so a rule that fails sometimes can ship.
- **Cost.** A skill can regress between releases, and the release run is the first to show it.
- **Cost.** A grader and the skill it grades must not change in one PR, so new eval cases land first.

## What would change the decision

- Releases grow far apart, so a regression hides for too long.
- Eval runs become cheap enough to run on every skill PR, or several times per release.
- A rule that fails sometimes reaches users after passing its rechecks.
