# Take the gate's base from the merge commit (#133)

## Problem

The kit's `check` job checks out `base` at the payload's `pull_request.base.sha` and runs the action from `./base`. The action, which adopting repos run too, checks out the PR's merge commit (`GITHUB_SHA`, on `refs/pull/N/merge`) into `head`, checks out `base` again at `pull_request.base.sha`, and passes that SHA to both `ci/gate` phases as `AGENTIC_BASE_REF`. The `portability` job checks out `base` at the same SHA.

`pull_request.base.sha` can lag the merge commit's first parent after the base branch moves. `gitrange.base_commit` then returns the old base, and `gate-change` and `commit-trailers` judge the base branch's newer commits as part of the PR, against an older config.

## Measurements

The `ci` run logs record both values: the `base` checkout's `ref:` input is `pull_request.base.sha`, and the `head` checkout prints `HEAD is now at … Merge <head> into <first parent>`. Of the 320 runs from 2026-10-27 to 2026-11-14 whose logs show both, 24 differ.

In 23 of them `pull_request.base.sha` is an ancestor of the first parent on `main`, on both `synchronize` and `edited` events:

| Run | PR | Event | `pull_request.base.sha` | First parent | Result |
|---|---|---|---|---|---|
| 43511325382 | #354 | `synchronize` | `2c1bb18` | `a269ecb` | success |
| 43512864071 | #354 | `synchronize` | `2c1bb18` | `da7aa11` | failure |
| 43514457471 | #364 | `synchronize` | `a269ecb` | `da7aa11` | failure |
| 43492377362 | #320 | `synchronize` | `cb5065b` | `df34e76` | failure |
| 43338030027 | #187 | `edited` | `2c84166` | `fe1215f` | failure |
| 43463425997 | #286 | `edited` | `3c37c76` | `75f7204` | failure |
| 43472182189 | #301 | `synchronize` or `edited` | `ff2ab6b` | `3cbf7d1` | failure |

A `synchronize` row is the only run for a new head SHA, with no edit, rename or assignment on the PR in the 90 seconds before it. An `edited` row has the same head SHA as an earlier run and follows a PR body edit by 5 seconds. On #301, `ff2ab6b..3cbf7d1` holds the 0.8.0 version bump, and `gate-change` failed on exactly its files. Other runs after the base moved show both values equal, so `pull_request.base.sha` follows the base branch on some events and not others.

The 24th, run 43514786511 on #353, is the reverse. It started 3 seconds after GitHub retargeted #353 from `feat/gate-phases` to `main`, when #351 merged. `pull_request.base.sha` was `f9dab89`, #351's merge commit on `main`, but the merge commit was `Merge c0a41af into 8eb064a`, and `8eb064a` is the tip of `feat/gate-phases`, not on `main`. The first parent can therefore lag a base change, so the gate cannot take it unchecked.

## Change

One gate-only PR changing `.github/workflows/ci.yml` and `action.yml`. Every job that checks out `base` first checks out `head` with `fetch-depth: 0`, then runs a step with `id: base` in `head` that:

1. fails unless `HEAD^2` exists, so the checkout is a merge commit;
2. logs `pull_request.base.ref`, `pull_request.base.sha` and `HEAD^1`;
3. fails unless `pull_request.base.sha` is a commit in the checkout (`git cat-file -e`);
4. fails unless `refs/remotes/origin/<base.ref>` is a commit in the checkout;
5. fails unless `pull_request.base.sha` is an ancestor of `HEAD^1` (`git merge-base --is-ancestor`);
6. fails unless `HEAD^1` is an ancestor of `refs/remotes/origin/<base.ref>`, so the first parent is on the base branch;
7. writes `sha=$(git rev-parse HEAD^1)` to `$GITHUB_OUTPUT`.

`pull_request.base.ref` and `pull_request.base.sha` reach the step through `env`.

`base` is then checked out at `${{ steps.base.outputs.sha }}`, and `AGENTIC_BASE_REF` takes the same output.

The jobs this covers:

- **The action:** it already checks out `head` first with the full history. The step goes between the two checkouts, and both `ci/gate` phases take its output.
- **The `check` job:** it adds the `head` checkout and the step before the `base` checkout it loads the action from, so the base branch's action at the first parent judges the PR. The action then checks out `head` and `base` again into the same directories, at the same SHAs, because `GITHUB_SHA` is fixed for the run.
- **The `portability` job:** `head` moves before `base`, and the step goes between them.

A failed step needs a new event on the PR, such as a push, because a re-run keeps the same merge commit.

`ci/gate` and `lib/agentic/gitrange.py` need no change: the base is still the base branch's commit.

## Verification

- `mise exec -- just check` passes, `zizmor` included.
- The PR's own CI passes, and each `base` step log shows the base ref and both SHAs.

## PR sequence

1. This plan, in a docs PR.
2. The gate-only fix, which may hold only gate files.
3. The next PR after the fix deletes this plan.
