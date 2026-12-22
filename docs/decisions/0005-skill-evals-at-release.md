# 0005: Run skill evals at release, with cached baselines

Status: Accepted.

## Context

`skills-lint` used to fail any PR whose skill or suite no longer matched its committed eval result. Every skill edit then needed a fresh eval run on the author's machine. A `conventions` run cost several dollars, and half of it re-ran the without-skill arms, which the skill text never reaches.

## Options

- **Fresh eval per skill PR, as before.** Each result matches its skill, at a cost on every edit.
- **Fresh eval per skill PR, with cached without-skill arms.** About half the cost, still paid on every edit.
- **Fresh eval only at release.** Skill PRs cost nothing, and a result can lag the skill until the release.

## Decision

**Cache the without-skill arms, and require a fresh eval only at release.**

- `checks/skills-lint/check` only warns on a missing or stale result. With `--release` it fails.
- `evals/run.py` reuses the last result's without-skill arms while `baseline_key` matches. The key covers the suite hash, the runner files, the promptfoo and SDK versions, the models and the effort.
- [CONTRIBUTING.md](../../CONTRIBUTING.md#skill-evals) runs `skills-lint --release` and the evals before each release PR.
- `SKILL_BUDGET_USD` in `evals/run.py` caps a run at $50 for `conventions` and $5 for every other skill.

## Consequences

- **Gained.** A skill PR needs no eval run and no model spend.
- **Gained.** A release run costs about half as much while the suite and runner stay unchanged.
- **Cost.** A skill can regress between releases, and the release run is the first to show it.
- **Cost.** A grader and the skill it grades must not change in one PR, so new eval cases land first.

## What would change the decision

- Releases grow far apart, so a regression hides for too long.
- Eval runs become cheap enough to run on every skill PR.
