# gh cheatsheet

GitHub CLI commands used to set up and run the kit and the repos that adopt it. Every command runs as the account `gh auth status` shows. In a repo that [`app-token`](machine-safeguards.md#agent-identity) covers, the `gh` shim runs it as the agents' GitHub App instead. The App has no Administration access. Run the settings and ruleset commands with the real `gh` that the shim wraps.

Set the target repo once:

```bash
R=OWNER/REPO
```

## Auth

```bash
gh auth login                 # browser login
gh auth status                # which account, which protocol
gh auth setup-git             # lets git, pre-commit and Claude Code use gh for HTTPS clones
ssh -T -l git github.com      # confirms the SSH key reaches GitHub
```

## Repo settings

Read any setting:

```bash
gh api repos/$R --jq '{private, default_branch, allow_squash_merge, allow_merge_commit, allow_rebase_merge, delete_branch_on_merge}'
```

To set rebase-only merges and delete branches after merge, use the command in [repository adoption](adoption.md#set-the-repository-policy).

## Ruleset

List the rules that protect `main`. An empty list means no ruleset protects it:

```bash
gh api repos/$R/rules/branches/main
```

[`harness/rulesets.py`](machine-safeguards.md#standard-ruleset) sets the standard ruleset. Run it from a kit clone, with your own `gh` login. `--gh` names the real `gh`, so the shim does not use the App:

```bash
python3 harness/rulesets.py $R --check check --gh /opt/homebrew/bin/gh
```

The command lists what differs and changes nothing. Add `--apply` to set the standard. Add `--approvals 1` where you approve the agents' PRs. Where a standing permission lets agents merge, leave it out.

`python3 harness/doctor --repo` checks the pull request rule, the required checks and their sources, and the bypass actors with the agent's token. [Machine safeguards](machine-safeguards.md#agent-identity) lists what it fails.

## Issues

```bash
gh issue create -R $R --title "Set up Python project tooling" --body "Why it is needed."
gh issue edit 2 -R $R --title "New outcome-named title"
gh issue view 2 -R $R --json state --jq .state
```

## Pull requests

Open a draft from the current branch, body from a file or heredoc:

```bash
gh pr create --draft --base main --title "Build: Set up Python project tooling (#2)" --body-file - <<'EOF'
**What:** ...
**Why:** ...

- [x] This PR makes one core change
- [x] The description explains why
- [x] Closes #2
EOF
```

```bash
gh pr edit 1 --title "..." --body-file body.md   # retitle or rewrite the body
gh pr ready 1                                     # draft -> ready for review
gh pr checks 1 --watch --interval 10              # follow CI until it finishes
gh pr view 1 --json closingIssuesReferences --jq '[.closingIssuesReferences[].number]'   # which issues it closes
gh pr merge 1 --rebase --match-head-commit <tested-sha> # another owner's repo; in your own, agents run checks/merge-pr
```

## Pinning actions by SHA

Latest release tag, then the commit it points to (`^{}` peels annotated tags):

```bash
gh api repos/actions/checkout/releases/latest --jq .tag_name
git ls-remote https://github.com/actions/checkout 'refs/tags/v7.0.1^{}' refs/tags/v7.0.1 | sort -k2 | tail -1 | cut -f1
```

Use it as `uses: actions/checkout@<sha> # v7.0.1`.

## Git companions

```bash
git remote set-head origin --auto     # sets origin/HEAD, which the guards read
git fetch --prune                     # drop remote branches deleted after merge
git push --force-with-lease           # rewrite your own feature branch safely after an amend
```
