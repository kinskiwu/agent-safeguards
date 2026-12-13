# gh cheatsheet

GitHub CLI commands used to set up and run the kit and the repos that adopt it. Every command runs as the account `gh auth status` shows. Set the target repo once:

```bash
R=OWNER/agent-safeguards
```

## Auth

```bash
gh auth login                 # browser login, stored in the macOS keyring
gh auth status                # which account, which protocol
gh auth setup-git             # lets git, pre-commit and Claude Code use gh for HTTPS clones
ssh -T -l git github.com      # confirms the SSH key reaches GitHub
```

## Repo settings

Read any setting:

```bash
gh api repos/$R --jq '{private, default_branch, allow_squash_merge, allow_merge_commit, allow_rebase_merge, delete_branch_on_merge}'
```

Rebase merges only:

```bash
gh repo edit $R --enable-rebase-merge --enable-squash-merge=false --enable-merge-commit=false
```

Delete the branch when its PR merges:

```bash
gh api -X PATCH repos/$R -F delete_branch_on_merge=true
```

## Branch protection

Read it (a 404 means `main` is unprotected):

```bash
gh api repos/$R/branches/main/protection
```

Set it. `PUT` replaces the whole rule, so send every field. `enforce_admins` makes it bind your own account, which agents push with; zero approvals because GitHub never lets an author approve their own PR:

```bash
gh api -X PUT repos/$R/branches/main/protection --input - <<'EOF'
{"required_pull_request_reviews":{"required_approving_review_count":0},
 "required_status_checks":{"strict":true,"contexts":["lint","test"]},
 "enforce_admins":true,"restrictions":null,
 "allow_force_pushes":false,"allow_deletions":false}
EOF
```

Change only the required checks once protection exists:

```bash
gh api -X PATCH repos/$R/branches/main/protection/required_status_checks -F strict=true -f 'contexts[]=lint' -f 'contexts[]=test'
```

## Issues

```bash
gh issue create -R $R --title "Set up Python project tooling" --assignee @me --body "Why it is needed."
gh issue edit 2 -R $R --title "New outcome-named title"
gh issue view 2 -R $R --json state --jq .state
```

## Pull requests

Open a draft from the current branch, assigned to yourself, body from a file or heredoc:

```bash
gh pr create --draft --base main --assignee @me --title "Build: Set up Python project tooling (#2)" --body-file - <<'EOF'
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
gh pr checks 8 --watch --interval 10              # follow CI until it finishes
gh pr view 1 --json closingIssuesReferences --jq '[.closingIssuesReferences[].number]'   # which issues it closes
gh pr merge 8 --rebase                            # rebase the branch commits onto main
```

## Labels

```bash
gh label list -R $R
gh label create "class:full" -R $R --color fbca04 --description "Full review" --force   # --force updates if it exists
gh label delete "class:full" -R $R --yes
gh pr edit 4 --add-label class:full    # or --remove-label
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
