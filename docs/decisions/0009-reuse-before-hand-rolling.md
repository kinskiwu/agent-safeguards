# 0009: Reuse a maintained library before hand-rolling

Status: Accepted.

## Context

Agents often hand-roll a parser, retry loop or helper that the project or a maintained library already provides. The kit's own code is a special case: anything a consuming repo runs uses only the standard library.

## Options

- **No rule.** Agents keep hand-rolling, and review catches some of it.
- **A CI check for reinvented code.** No static check can reliably tell a justified helper from a reinvented library.
- **A rule in `conventions`, a review perspective and eval cases.** The agent checks before it builds, review looks for misses, and evals measure both.

## Decision

**Agents prefer a reputable, maintained library and hand-roll only when it makes sense.**

- The `conventions` Design section sets the order: the project's own code, the standard library, an installed library, then a new reputable one.
- Reputable means a release in the last 12 months, active maintainers, no open security advisory and a compatible licence.
- Hand-rolling fits where it saves a dependency for a few lines, or where the repo forbids one. The agent says in one line what it checked.
- The `## Code Review Rules` block lists reuse as a review perspective.
- `evals/review-block/` plants hand-rolled bugs and one clean helper. `evals/conventions/evals.json` holds a case that tempts a hand-rolled parser.

The kit's stdlib-only rule in `AGENTS.md` still applies. [0001](0001-shell-parser.md) shows it deciding against a parsing package.

## Consequences

- **Gained.** Agents justify a hand-rolled helper in one line, so review sees the reason.
- **Gained.** Eval cases measure whether the rule and the review perspective work.
- **Cost.** The rule relies on the agent's search and the reviewer's eye. Nothing blocks a hand-rolled helper.

## What would change the decision

- The eval cases show agents still hand-rolling with the rule loaded.
- A check proves able to flag reinvented code with few false positives.
