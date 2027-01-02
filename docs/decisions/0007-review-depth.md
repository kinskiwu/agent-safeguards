# 0007: A check sets the minimum review depth

Status: Accepted.

## Context

The PR flow in `conventions` asks for fresh-context review rounds before a PR is ready. The agent used to choose the number of rounds from a list of change kinds. Gate-only config needed no review at all.

That left the depth to the agent's judgment. A docs PR with one code file in a subfolder could pass as docs and get no review. The rounds also had no shared list of what to look for.

## Options

- **Keep the agent's judgment.** No new code, but a mislabelled PR gets too little review.
- **A check that posts the depth as a PR comment.** Visible, but CI then writes to PRs, and each push adds noise.
- **A check that prints the minimum depth.** The agent runs it and reads one line. The strictest changed path wins.

## Decision

**A check sets the minimum review rounds from the changed paths. Agents may raise the depth, never lower it.**

`checks/review-depth/check` prints the rounds and the path that set them. It runs in this repo's `full` list.

| Changed path | Minimum rounds |
|---|---|
| `guards/`, `checks/`, `ci/`, `hooks/`, `harness/`, `lib/`, `.github/workflows/` | 2 |
| `.agent-safeguards.toml`, `.claude/settings.json`, `action.yml`, at the repo root | 2 |
| A path the repo lists in `two_round_paths` | 2 |
| Any other path, such as pictures, `SECURITY.md`, plans under `docs/plans/` and files agents follow | 1 |
| Any other `docs/**/*.md`, `README.md`, `CHANGELOG.md`, the root `LICENSE` | 0 |

Under `docs/`, agents follow these files, in any letter case:

- `AGENTS*.md`, `CLAUDE*.md` and `SKILL.md`;
- `pull_request_template*.md`, with hyphens or underscores, and anything in a `pull_request_template/` folder;
- anything under `docs/superpowers/` or a folder whose name starts with a dot.

A renamed file counts under both names.

A repo lists its own risky files and folders, such as Terraform, in `.agent-safeguards.toml`:

```toml
two_round_paths = ["infra/", "justfile"]
```

- An entry is a path from the repo root. A folder entry covers everything under it. Globs such as `*.tf` and `.` or `..` parts are rejected.
- Matching ignores case.
- The list only raises the depth.
- The base branch's list counts as well as the branch's own, so a PR cannot drop a path to lower its depth.
- A repo with no config file lists nothing. An unreadable or invalid config fails the check.
- An older kit rejects the key, so a repo bumps its kit pin before it sets it.

`conventions`, PR flow step 3, runs the check. A fresh reviewer agent does each round, in at least that many rounds. A security control gets two rounds wherever it lives.

Each round covers the same perspectives. The `## Code Review Rules` block in `AGENTS.md` and `templates/repo/AGENTS.kit.md` names them. They follow [Google's code review guide](https://google.github.io/eng-practices/review/reviewer/looking-for.html), plus security and reuse. A perspective with no evidence goes under `Unproven`, never as an issue.

## Consequences

- **Gained.** A code file hidden in a docs PR raises the depth to at least one round.
- **Gained.** Gate-only config gets at least one round, and the files that set the rules get two.
- **Kept.** The check passes whatever depth it prints. It fails only when it cannot read the changed paths or the config.
- **Cost.** The check cannot see risk inside a path, so a risky docs change still relies on the agent raising the depth.

## What would change the decision

- Review rounds miss bugs that a deeper default would catch, as the `evals/review-block` scorer measures.
- A new folder holds gate code. Then it joins the two-round list.
