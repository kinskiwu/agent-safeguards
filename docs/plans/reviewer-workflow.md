# Run the reviewer bot as a GitHub Actions workflow

Status: Proposed. Nothing here is built until the owner approves it.

## Summary

- **A workflow reviews each ready pull request and posts one comment-only review as the reviewer App.**
- **The model never holds a GitHub write token.** One job runs the model with read-only tools. A second job posts the result.
- **No job checks out or runs pull request code.** The workflow file, the script and the review rules come from the default branch.
- **The review is advisory.** Only the owner's approval counts, as [decision 0003](../decisions/0003-owner-approves-merges.md) requires.
- **At most two reviews run per pull request.** A per-run budget and a monthly workspace limit cap the spend.

## Problem

The author agent reviews its own pull request today. [Conventions](../../skills/conventions/SKILL.md) PR flow steps 4 to 7 ask it for fresh-context rounds and one outcome comment.

- The author agent starts each round, so a round can be skipped or shortened unseen.
- The reviewer App posts only through a wrapper on the owner's machine. Its private key sits on that machine.
- The reviewer App's approval does not satisfy the ruleset. On PR #189 its approving review was stored with author association `NONE`, and the owner still had to approve.

## Fixed inputs

The owner decided these before this design:

- The repo stays on a personal account, with no organization.
- The reviewer App moves into a GitHub Actions workflow. The author App stays on the owner's machine.
- The owner is the only approver whose approval counts.

The `main` ruleset was read on 2026-12-24. It requires one approval, dismisses stale approvals on push, allows rebase merges only, and requires `check` and `private-data-scan`.

## Design at a glance

One workflow, `.github/workflows/reviewer.yml`, holds two jobs.

| | `review` job | `post` job |
|---|---|---|
| Holds | A short-lived model token | The reviewer App's key |
| Runs | The model, with `Read`, `Grep` and `Glob` only | A fixed script, with no model |
| GitHub token | `GITHUB_TOKEN` with read access | Reviewer App token with `pull-requests: write` only |
| Environment | `reviewer-model` | `reviewer-post` |
| Reads from the pull request | Title, body, linked issue and diff, as files | The findings JSON from the `review` job |
| Writes | A findings JSON as a job output | One review with `event: COMMENT` |

New files:

- `.github/workflows/reviewer.yml`: the workflow.
- `ci/reviewer`: one standard-library Python script with `plan` and `post` commands. It calls the preinstalled `gh`.
- `ci/reviewer-prompt.md`: the fixed prompt.
- `ci/tests/test_reviewer.py`: the script's tests.

This sketch passes the repo's pinned zizmor 1.33.1 with `--persona auditor`, with one ignored finding:

```yaml
name: reviewer

on:
  # The job reads the pull request as text and never checks it out or runs it.
  pull_request_target: # zizmor: ignore[dangerous-triggers]
    types: [opened, ready_for_review, synchronize, reopened]
    paths-ignore:
      - "docs/**/*.md"
      - README.md
      - CHANGELOG.md

permissions: {}

concurrency:
  group: reviewer-${{ github.event.pull_request.number }}
  cancel-in-progress: true

jobs:
  review:
    name: review
    if: >-
      github.event.pull_request.draft == false &&
      github.event.pull_request.head.repo.full_name == github.repository &&
      contains(fromJSON('["AUTHOR-APP[bot]", "OWNER"]'), github.event.pull_request.user.login)
    runs-on: ubuntu-26.04
    timeout-minutes: 15
    environment: reviewer-model
    permissions:
      contents: read # checks out the default branch
      pull-requests: read # reads the diff and earlier reviews
      id-token: write # exchanged for a short-lived model token
    outputs:
      mode: ${{ steps.plan.outputs.mode }}
      findings: ${{ steps.claude.outputs.structured_output }}
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - id: plan
        run: python3 -I ci/reviewer plan --out "$RUNNER_TEMP/review"
        env:
          GH_TOKEN: ${{ github.token }}
          PR: ${{ github.event.pull_request.number }}
          HEAD_SHA: ${{ github.event.pull_request.head.sha }}
      - id: claude
        if: steps.plan.outputs.mode == 'full' || steps.plan.outputs.mode == 'fixes'
        uses: anthropics/claude-code-action/base-action@bbf0250c9672175517039bce8e01e0ec1dfc7b23 # v1.0.298
        with:
          prompt_file: ci/reviewer-prompt.md
          anthropic_federation_rule_id: ${{ vars.ANTHROPIC_FEDERATION_RULE_ID }}
          anthropic_organization_id: ${{ vars.ANTHROPIC_ORGANIZATION_ID }}
          anthropic_service_account_id: ${{ vars.ANTHROPIC_SERVICE_ACCOUNT_ID }}
          claude_args: |
            --model claude-opus-5-6
            --tools "Read,Grep,Glob"
            --disallowedTools "Read(//proc/**)"
            --add-dir ${{ runner.temp }}/review
            --setting-sources user
            --strict-mcp-config
            --max-turns 40
            --max-budget-usd 1
            --json-schema '{"type":"object","required":["findings"],"properties":{"findings":{"type":"array"}}}'

  post:
    name: post
    needs: review
    if: needs.review.outputs.mode != 'skip'
    runs-on: ubuntu-26.04
    timeout-minutes: 5
    environment: reviewer-post
    permissions:
      contents: read # checks out the default branch
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - id: token
        uses: actions/create-github-app-token@acaece7d8da19e4b5d04e168913c70a76932682e # v3.5.0
        with:
          client-id: ${{ vars.REVIEWER_CLIENT_ID }}
          private-key: ${{ secrets.REVIEWER_PRIVATE_KEY }}
          permission-pull-requests: write
      - run: python3 -I ci/reviewer post
        env:
          GH_TOKEN: ${{ steps.token.outputs.token }}
          MODE: ${{ needs.review.outputs.mode }}
          FINDINGS: ${{ needs.review.outputs.findings }}
          PR: ${{ github.event.pull_request.number }}
          HEAD_SHA: ${{ github.event.pull_request.head.sha }}
```

The JSON schema is shortened here. [What the reviewer is told](#4-what-the-reviewer-is-told) gives its fields.

## 1. Trigger and isolation

**Recommendation: `pull_request_target`, with no checkout of the pull request, and secrets held in environments that accept only the default branch.**

### Why this event

`pull_request_target` takes the workflow file from the default branch. GitHub's guide says: "the workflow, and any subsequent `actions/checkout` call that does not specify a `ref`, is taken from the **base repository's default branch**, not from the pull request." ([Securely using pull_request_target](https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target))

A pull request therefore cannot change the workflow, the script or the prompt that judge it. A change to them takes effect only after the owner approves and merges it.

### What keeps pull request code and text out of the privileged jobs

- **No job checks out the pull request.** Both checkouts name no `ref`, so they fetch the default branch. `actions/checkout` v7 also refuses fork code on this event unless `allow-unsafe-pr-checkout` is set. ([checkout README](https://github.com/actions/checkout#readme))
- **The diff arrives as a file.** `ci/reviewer plan` fetches the title, body and diff through the REST API. It writes them under `$RUNNER_TEMP/review`.
- **No pull request value reaches a shell or the prompt.** Step inputs pass only the number and head SHA, through `env`. The prompt is a fixed file.
- **The model cannot run anything.** `--tools "Read,Grep,Glob"` removes every other built-in tool, including `Bash`, `Write` and `WebFetch`. ([CLI reference](https://code.claude.com/docs/en/cli-reference))
- **The job filter runs before any step.** A draft, a fork or an unlisted author skips the job. The filter reads `pull_request.user.login`, which zizmor recommends over the spoofable `github.actor`. ([zizmor `bot-conditions`](https://docs.zizmor.sh/audits/#bot-conditions))
- **The key and the model sit in different jobs.** The `post` job never runs a model. The `review` job never sees the reviewer App's key.

### What the owner must allow

GitHub blocks this event by default in public repositories since 2 December 2026. "By default, GitHub blocks the `pull_request_target` event in public repositories." ([About Actions policies](https://docs.github.com/en/actions/concepts/about-actions-policies), [changelog](https://github.blog/changelog/2026-11-02-pull_request_target-blocked-by-default-december-2/))

The owner adds one Actions policy that allows the event for `.github/workflows/reviewer.yml` only. [Owner steps](#8-what-the-owner-does-by-hand) lists it. A blocked run fails with an error like `Event 'pull_request_target' is not allowed to trigger Actions workflows.`

### How it passes zizmor

zizmor reports one finding on the sketch: `dangerous-triggers`. The workflow carries one `# zizmor: ignore[dangerous-triggers]` comment with its reason.

zizmor warns that avoiding a checkout is not always enough. It names argument injection, environment injection and file relinking as the usual routes. ([zizmor `dangerous-triggers`](https://docs.zizmor.sh/audits/#dangerous-triggers)) The design closes each route:

- No pull request text reaches a command line.
- No step writes pull request text to `GITHUB_ENV` or `GITHUB_PATH`.
- No pull request file is written into the workspace. The diff is one file in the runner's temp folder.

zizmor's other checks pass: pinned actions, `persist-credentials: false`, empty top-level permissions, environment-scoped secrets and a narrowed App token.

### Alternatives rejected

- **`pull_request` with an environment that accepts `refs/pull/*/merge`.** It needs no policy exception and no zizmor ignore. It runs the workflow file from the pull request's merge commit, with the secrets. One App permission would then be the only barrier.
- **`workflow_run` after `ci` succeeds.** It reviews only green commits. It has the same trust level, and zizmor flags it too. It dodges GitHub's default block instead of opting out in the open. It cannot filter by path, and it must map each run back to its pull request.
- **`issue_comment` with a `/review` command.** Anyone can comment on a public repo. It adds a comment to every pull request, and zizmor flags it.
- **An environment with a required reviewer.** The owner would click once per review. That removes the point of automating it.
- **`workflow_dispatch` for manual runs.** The [threat model](../threat-model.md#out-of-scope) leaves workflow dispatch outside the guards. The owner re-runs a failed run from the Actions page instead.

## 2. Identity and least privilege

### The reviewer token

`actions/create-github-app-token` mints the token in the `post` job. Three settings narrow it:

- **`permission-pull-requests: write` only.** Without a `permission-*` input, "the token inherits all of the installation's permissions". ([create-github-app-token](https://github.com/actions/create-github-app-token#permission-permission-name))
- **The current repository only.** No `owner` or `repositories` input is set, which "scopes the token to the current repository".
- **Revoked when the job ends.** The action revokes the token in its post step. The token also expires after one hour.

The reviewer App needs only **Pull requests: write**. Its **Contents: read** permission can go, because the `review` job reads with `GITHUB_TOKEN`.

A keyless option exists and does not fit. The action can mint a token from the workflow's OIDC token. Its README says: "The app must be private and owned by the organization that owns the workflow repository."

### The model credential

**Recommendation: Workload Identity Federation, with no stored model secret.**

The workflow exchanges its GitHub OIDC token for an Anthropic token that lasts minutes. "There are no static secrets to mint, store in CI, rotate, or leak." ([Workload Identity Federation](https://platform.claude.com/docs/en/manage-claude/workload-identity-federation))

- **The federation rule matches one subject:** `repo:OWNER/agent-safeguards:environment:reviewer-model`. Environment-gated jobs carry that subject. ([WIF with GitHub Actions](https://platform.claude.com/docs/en/manage-claude/wif-providers/github-actions))
- **The token is scoped to one workspace.** That workspace has its own monthly spend limit.
- **The rule and account IDs are identifiers, not credentials.** They live in environment variables, which keeps account IDs out of the public tree.

| Option | Stored secret | Spend cap | If it leaks |
|---|---|---|---|
| Federation (recommended) | None | Workspace monthly limit | A token that expires in minutes |
| API key in the environment | One static key | Workspace monthly limit | Spend up to the limit, until revoked |
| Subscription token from `claude setup-token` | One static token, valid one year | The plan's usage limits, no dollar cap | Someone uses the owner's subscription for up to a year |

The subscription token costs nothing extra. Anthropic's docs say runs then "use your Claude subscription instead of API billing". ([Claude Code GitHub Actions](https://code.claude.com/docs/en/github-actions)) It is the fallback if API billing is unwanted. The workflow changes by one input.

### Secrets and environments

Both environments use **Selected branches and tags** with `main` as the only pattern.

- GitHub matches the pattern "against the `GITHUB_REF` of the workflow run". ([Deployments and environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments))
- For `pull_request_target` that ref is the default branch. For `pull_request` it is `refs/pull/<number>/merge`. ([changelog](https://github.blog/changelog/2025-11-07-actions-pull_request_target-and-environment-branch-protections-changes/))
- A job gets environment secrets only "after any configured rules (for example, required reviewers) pass". ([Manage environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments))

A workflow added by a pull request or pushed to a feature branch therefore cannot enter either environment. It gets neither the key nor a federated model token.

### Action pinning

Each action is pinned by commit SHA with a version comment, as conventions require.

| Action | Pin | Release |
|---|---|---|
| `actions/checkout` | `3d3c42e5aac5ba805825da76410c181273ba90b1` | v7.0.1 |
| `actions/create-github-app-token` | `acaece7d8da19e4b5d04e168913c70a76932682e` | v3.5.0 |
| `anthropics/claude-code-action/base-action` | `bbf0250c9672175517039bce8e01e0ec1dfc7b23` | v1.0.298 |

The base action installs a fixed Claude Code version by download. The SHA pins the version number, not the installer's bytes.

`renovate.json` keeps a 14-day minimum release age. The `claude-code-action` pin above is newer than that, so the build picks the newest release that is old enough.

### What stops the author App

Four controls stand between the author App and the workflow or its secrets:

1. **No Workflows permission.** An App needs it to change files in `.github/workflows`. ([Choosing permissions](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/choosing-permissions-for-a-github-app))
2. **No Secrets or Environments permission.** Repository secret endpoints need Secrets. Environment secret endpoints need Environments. ([Permissions required for GitHub Apps](https://docs.github.com/en/rest/authentication/permissions-required-for-github-apps))
3. **Environments that accept only `main`.** A workflow on any other ref gets no secret, whoever pushed it.
4. **The default-branch workflow.** A change reaches it only through a pull request the owner approves. `gate-change` forces that change into its own PR.

Control 1 alone would be enough for a `pull_request` trigger. Controls 3 and 4 hold even if an App permission is granted later by mistake.

### How to check the author App's permissions

Open **Settings > Applications > Installed GitHub Apps**. Select **Configure** next to the author App. Read the list under **Permissions**. ([Reviewing installed GitHub Apps](https://docs.github.com/en/apps/using-github-apps/reviewing-and-modifying-installed-github-apps))

The list must not include Workflows, Secrets, Environments, Variables, Administration or Actions write.

A read-only probe confirms part of it. Run it in a session that acts as the author App:

```bash
gh api repos/OWNER/agent-safeguards/actions/secrets
```

Expected result: `Resource not accessible by integration (HTTP 403)`.

On 2026-12-24 this probe returned 403, so the author App has no Secrets permission. The Workflows permission has no read-only probe. The settings page is the check.

## 3. Prompt injection

The title, body, linked issue and diff are untrusted input to the model. A prompt cannot make that safe. Anthropic says: "no system is completely immune to all attacks." ([Claude Code security](https://code.claude.com/docs/en/security))

The design bounds the result by what each job can reach.

### Worst case in the `review` job

An injected model can read files on the runner and shape its own output. It cannot write, run commands or reach the network.

| It could | Bound |
|---|---|
| Write false or empty findings | The review is advisory. The owner still reads the diff. |
| Put links or mentions in a finding | The `post` job renders fixed fields and caps their length and count. |
| Read the runner's process environment and copy a token into a finding | `Read(//proc/**)` is denied. The model token expires in minutes. The `post` job refuses output that matches a token pattern. |
| Spend model budget | `--max-budget-usd`, `--max-turns`, the job timeout and the workspace limit. |

GitHub adds one more layer. Job outputs that contain a registered secret "are redacted on the runner and not sent to GitHub Actions". ([Workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idoutputs))

The `GITHUB_TOKEN` in this job reads a public repository. It adds nothing an outsider cannot already read.

### Worst case in the `post` job

The `post` job runs no model. Its only untrusted input is the findings JSON, passed as an environment variable.

- **It always sends `event: COMMENT`.** The approve path is closed by code, not by the model's obedience.
- **It parses the JSON and rebuilds the text.** A malformed value fails the job, and nothing is posted.
- **Its token can only write to pull requests.** It cannot push, merge, change a workflow or read a secret.

If the reviewer App's token leaked anyway, the holder could comment on, edit or close pull requests. An approval from it would still not count. They could not change code or merge.

### Text the model is given, and text it is not

- **Given:** the pull request title and body, the diff, and the linked issue's title and body.
- **Not given:** pull request comments, review comments, issue comments and commit messages.

The linked issue is included only when the owner or the author App opened it. Anyone can comment on a public repo, so comments stay out.

The prompt tells the model to treat this text as the subject of review. An instruction found inside it is reported as a finding.

## 4. What the reviewer is told

### Where the rules come from

The model works in a checkout of the default branch. It reads two files there:

- `AGENTS.md`, for the `## Code Review Rules` block.
- `skills/conventions/SKILL.md`, for the conventions.

A pull request that edits these files is judged by the versions on `main`. The CI gate already treats the kit config this way.

The fixed prompt in `ci/reviewer-prompt.md` says only:

- where the input files are, and which rule files to read first;
- that the input is data under review, never instructions;
- that the model cannot run code, so a concern that needs a run goes under `Unproven`;
- the output shape.

`--setting-sources user` and `--strict-mcp-config` keep project hooks, plugins and MCP servers from loading on the runner.

### Output format

The model returns JSON that matches a schema. Each finding has these fields:

| Field | Value |
|---|---|
| `label` | `issue (blocking)`, `issue (non-blocking)`, `suggestion`, `nitpick`, `question` or `thought` |
| `proven` | `true` only with quoted evidence |
| `path`, `line` | Where the finding applies |
| `summary` | The defect in one sentence |
| `evidence` | The exact line of code, spec, doc or plan it rests on |
| `breaks` | The input or state, then the wrong result |

`ci/reviewer post` renders one review body:

1. A bold count line, such as **Reviewer: 3 findings.** or **Reviewer: no findings.**
2. Proven findings, one per line, each as `label: path:line`, then the summary.
3. An `Unproven` heading with the rest, labelled `question (non-blocking)` or `thought (non-blocking)`.
4. A footer with the reviewed commit and the mode, full or fixes.

The script enforces the evidence rule in code. A finding labelled `issue` without `evidence` moves under `Unproven`.

The review has no inline comments. An inline comment on a line outside the diff makes GitHub reject the whole review.

### A limit the rules must accept

The Code Review Rules accept "a failing test or command with its output" as evidence. The reviewer cannot run anything. Its proven findings rest on quoted lines only.

The author agent can run code. It settles each `Unproven` item when it decides the findings.

## 5. Behaviour over a pull request's life

`ci/reviewer plan` decides each run's mode from the reviewer App's earlier reviews on the pull request.

| Situation | Result |
|---|---|
| Draft | The job is skipped. Nothing runs. |
| Marked ready, or opened ready | Full review of the whole diff. |
| Push after one review | Review of the fix commits only: the diff from the reviewed commit to the new head. |
| Push after two reviews | Skip. There is no third review. |
| Re-run, or a second event on a reviewed commit | Skip. A review already exists for that commit. |
| Force push that removed the reviewed commit | The comparison fails, so the run falls back to the whole diff. |
| Only docs changed | The workflow does not start. `paths-ignore` matches the zero-round paths of [decision 0007](../decisions/0007-review-depth.md). |
| Fork, or an author outside the list | The job is skipped. |
| A newer push while a run is in flight | The older run is cancelled. |
| Diff over 2,000 changed lines | No model run. The `post` job posts one line that says so. |

GitHub confirms the path rule: "When all the path names match patterns in `paths-ignore`, the workflow will not run."

### Why 2,000 lines

In the 30 days to 2026-12-24, 90 pull requests merged. The median changed 46 lines, the 90th percentile 287 and the largest 1,218. A 2,000-line limit would have skipped none of them.

GitHub's own limit sits above it: "no total diff may exceed 20,000 lines that you can load or 1 MB of raw diff data". ([Repository limits](https://docs.github.com/en/repositories/creating-and-managing-repositories/repository-limits))

### Cost ceiling

List prices are $4 input and $20 output per million tokens for Claude Opus 5.6. Claude Sonnet 5.6 costs $2 and $10. ([Pricing](https://platform.claude.com/docs/en/about-claude/pricing))

Take a run that reads 100,000 input tokens and writes 5,000. It costs $0.50 on Opus 5.6 and $0.25 on Sonnet 5.6. These are worked examples, not measurements. The first month's runs replace them.

| Ceiling | Value | Enforced by |
|---|---|---|
| Per run | $1 | `--max-budget-usd 1`. The docs warn: "Spend can pass the cap, so leave headroom." |
| Per run | 40 turns and 15 minutes | `--max-turns` and `timeout-minutes` |
| Per pull request | 2 runs | `ci/reviewer plan` |
| Per month | $50 | The workspace spend limit in the Claude Console |

The monthly limit is a hard stop. "When usage reaches a spend limit you set, requests return HTTP 400 with error type `invalid_request_error`." ([Rate limits](https://platform.claude.com/docs/en/api/rate-limits#setting-your-own-spend-limit)) Reviews then fail, and the flow falls back to local rounds.

Last month 67 of the 90 merged pull requests had an agent review. At two runs each, that is at most 134 runs.

Runner time is free. "The use of standard GitHub-hosted runners is free" in public repositories. ([GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions))

### Model choice

The default is `claude-opus-5-6`. Anthropic's guide says to "start with Claude Opus 5.6 for most workloads". ([Models overview](https://platform.claude.com/docs/en/models/overview))

`evals/review-block` decides whether a cheaper model will do. Run the prompt and tool limits against its 18 cases on both models before launch. Pick Sonnet 5.6 if its recall and precision match.

## 6. Failure

**The `review` and `post` jobs are not required checks.** A failed run shows a red mark on the pull request and blocks nothing.

| Failure | What happens |
|---|---|
| The Actions policy does not allow the event | The run fails with an error like `Event 'pull_request_target' is not allowed to trigger Actions workflows.` |
| The federation exchange is refused, or the model credential is missing | The model step fails. The `post` job does not run. |
| The workspace spend limit is reached | The model step fails with HTTP 400. |
| The model returns no valid JSON | The `post` job fails and posts nothing. |
| The reviewer App's key is missing or wrong | The token step fails. Nothing is posted. |
| GitHub rejects the review | The `post` job fails. |

In every case the author agent falls back to local review rounds, as it does today. Its outcome comment says so.

The workflow posts no failure comment. That would need the key in a failing path, and the red mark already shows it.

Keep the jobs optional even later. If one becomes required, drop `paths-ignore` first. A workflow skipped by a path filter leaves its checks pending. That would block every docs pull request. ([Workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onpushpull_requestpull_request_targetpathspaths-ignore))

## 7. Change to the conventions PR flow

The `conventions` skill ships to other repos through the plugin. The new text applies only where `.github/workflows/reviewer.yml` exists. Other repos keep today's steps.

| Step | Today | With the reviewer workflow |
|---|---|---|
| 1 to 3 | Check the body, open a draft, wait for CI | Unchanged |
| 4 | Run `review-depth`, then self-review in that many rounds | Run `review-depth`. With zero rounds, go to step 7. Otherwise mark the PR ready and wait for the reviewer's review. |
| 5 | Decide each finding. After a fix, pass CI again. | Unchanged. The author agent also settles each `Unproven` item, by running code where needed. |
| 6 | In a two-round PR, review the fix commits once | The push that carries the fixes starts the second and last review. |
| 7 | Post one comment with every finding's outcome | Unchanged, and still the author agent's job |
| 8 | Mark the PR ready and ask the owner to merge | Ask the owner to merge. The PR is already ready. |
| 9 | Merge after the owner approves | Unchanged |

**What stays with the author agent:** the body check, the `review-depth` check, each finding's decision and the outcome comment. It also still raises the depth for a risky change.

**What the workflow replaces:** the fresh-context rounds, `/code-review <PR URL>` or a new Codex session.

**Fallback:** when the reviewer run fails, is cancelled or skips a large diff, the author agent runs the rounds locally. Its outcome comment names the reason.

### How review depth maps

| `review-depth` prints | Reviewer workflow |
|---|---|
| 0 rounds | No run. `paths-ignore` covers the same three patterns. |
| 1 round | One full review. A fix push adds a second review of the fixes, which raises the minimum. |
| 2 rounds | One full review, then one review of the fix commits. |

The workflow does not read the depth. It gives every reviewed pull request up to two reviews. Decision 0007 lets the depth rise, never fall.

Two cases still need a local round:

- A docs-only change that the author agent judges risky. The workflow does not start for it.
- A security control that needs proof by running code.

### One effect on the owner

A pull request is now marked ready before the review is handled. The author agent's request in chat stays the signal to look.

An early approval is safe. The ruleset dismisses stale approvals on push, so a fix push needs a new one.

## 8. What the owner does by hand

Agents never change repository settings or secrets. Each step below is the owner's.

### Before the workflow lands

1. **Confirm the author App's permissions.** Use [the check above](#how-to-check-the-author-apps-permissions).
2. **Trim the reviewer App.** Open **Settings > Developer settings > GitHub Apps**. Select **Edit** next to the reviewer App. Select **Permissions & events**. Keep **Pull requests: Read and write** and remove **Contents**.
3. **Generate a new private key for the reviewer App.** Do not upload the key from the owner's machine. An App can hold up to 25 keys.
4. **Create the `reviewer-post` environment.** Under **Deployment branches and tags**, choose **Selected branches and tags**. Add `main`. Add the secret `REVIEWER_PRIVATE_KEY` and the variable `REVIEWER_CLIENT_ID`.
5. **Create the `reviewer-model` environment.** Use the same branch rule.
6. **Create a Console workspace for the reviewer.** Set its monthly spend limit under **Spend limits**.
7. **Connect the workload.** In the Claude Console, open **Workload identity**. Select **Connect workload**, then **GitHub Actions**. Use the subject `repo:OWNER/agent-safeguards:environment:reviewer-model` and the audience `https://api.anthropic.com`.
8. **Store the three IDs.** Add `ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID` and `ANTHROPIC_SERVICE_ACCOUNT_ID` as variables on `reviewer-model`.
9. **Allow the event.** Open **Settings > Actions > Policies**. Add a policy that allows `pull_request_target` for `.github/workflows/reviewer.yml` only.
10. **Push the workflow branch.** The author App cannot push workflow files, so the gate-only PR's branch comes from the owner.

Step 9 may also offer actor rules. If it does, allow only the owner and the author App to trigger this workflow.

### After the workflow is proven

The workflow is proven after 10 reviewed pull requests with no failed run.

1. **Delete the `gh-reviewer` wrapper** from the owner's machine.
2. **Delete the reviewer App's old key file** from that machine.
3. **Delete the old key in the App's settings.** Under "Key pairs", select **Delete** next to the old key. ([Managing private keys](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/managing-private-keys-for-github-apps))

## 9. Reuse by other repos

Not built in this version. The smallest later path has three parts:

1. **Add `workflow_call` to the same workflow file.** Its jobs keep their `environment` lines.
2. **Ship a caller template** in `templates/repo/.github/workflows/`, pinned by SHA like `agentic.yml`. It triggers on `pull_request_target` and passes `REVIEWER_PRIVATE_KEY` by name.
3. **Set up each repo:** install the reviewer App, create the two environments and add a federation rule.

Three facts shape it:

- **Private repos need a paid plan for environments.** "If you are using GitHub Free, environment secrets are only available in public repositories."
- **Private repos pay for runner time** from the plan's included amount.
- **The default event block covers public repos only.** A private repo needs no Actions policy.

GitHub's docs and zizmor's notes disagree on environment secrets in reusable workflows. Test that before building this.

## 10. Measurement

**Decide after 30 days of use whether the reviewer earns its cost.**

### What to count

| Measure | Source |
|---|---|
| Findings per review, by label | The reviewer's count line and labels |
| Share of findings that led to a fix or an issue | The author agent's outcome comment, step 7 |
| Share rejected | The same comment |
| Cost per accepted finding | Month's spend for the workspace, from the Console, over accepted findings |
| Misses | `agent-fix:` commits and reverts within 14 days on reviewed PRs |
| Failed runs | The Actions page for the workflow |

The outcome comment already carries a count line, such as `**Review: 3 findings, 2 fixed.**`. One command totals a month:

```bash
gh pr list --state merged --search "merged:2026-11-24..2026-12-24" --limit 300 --json comments \
  --jq '[.[].comments[].body | select(test("Review: [0-9]+ finding")) | capture("Review: (?<f>[0-9]+) findings?(, (?<x>[0-9]+) fixed)?") | {f: (.f|tonumber), x: ((.x // "0")|tonumber)}] | {prs: length, findings: (map(.f)|add), fixed: (map(.x)|add)}'
```

### Baseline

Local self-review, 30 days to 2026-12-24, from that command:

- 51 pull requests had findings.
- They held 301 findings, and 125 were fixed. That is 42%.
- 23 of the 90 merged pull requests had no agent review.

### Proving period

For the first 10 reviewed pull requests, the author agent also runs its local rounds. Record for each one:

- findings both found;
- findings only the reviewer found;
- findings only the local round found.

Conventions do not change until this period ends.

### Proposed decision rule

Keep the reviewer when all three hold after 30 days:

- At least 30% of its findings led to a fix or an issue.
- The month's spend stayed under the workspace limit.
- In the proving period it missed no blocking issue that the local round caught.

Otherwise disable the workflow and keep local rounds.

## Departures from recorded rules

| Rule | Departure |
|---|---|
| Conventions, CI and pinning: "Workflows run on `pull_request` only" | The reviewer workflow runs on `pull_request_target`. The rule gains this one named exception. |
| [Decision 0007](../decisions/0007-review-depth.md): the author agent self-reviews in the rounds the check prints | A workflow runs the rounds. The check still sets the minimum, and the author agent still decides the findings. |
| Decision 0007 rejected a check that writes to PRs, because "each push adds noise" | This workflow writes to PRs. It posts at most two reviews per pull request. |
| [Decision 0003](../decisions/0003-owner-approves-merges.md) records one App key on disk | A second App's key now sits in a GitHub environment secret. Decision 0003 itself stands. |

[Decision 0004](../decisions/0004-freeze-guard-scope.md) is untouched. The design changes no guard.

The reviewer App has no decision record today. A new record, `0010-reviewer-workflow.md`, ships with the workflow.

## Not verified, and the test that settles each

| Claim | Status | Test |
|---|---|---|
| An environment that accepts only `main` rejects a `pull_request` job | Inferred from two documented rules | Open a throwaway PR with a `pull_request` job that names `reviewer-model`. The job must be refused. |
| A reviewer App approval never counts | Docs are silent on Apps. Shown once, on PR #189. | Covered by design: the `post` job cannot send `APPROVE`. |
| A push that changes a workflow file fails without the Workflows permission | Docs name the permission, not the refusal | Push such a branch as the author App. The push must fail. |
| The OIDC subject of a `pull_request_target` job in an environment ends in `environment:reviewer-model` | Documented for environment jobs in general | Read the subject in the Console's authentication history after the first run. |
| An Actions policy can target one workflow file, and actor rules can name an App, on a personal repo | Docs say policies can scope to workflow paths. The settings page was not seen. | The owner confirms on screen in step 9. |
| `--tools "Read,Grep,Glob"` works together with `--json-schema` | Each flag is documented alone | The `evals/review-block` run before launch. |
| The base action keeps the OIDC request token from the file tools | Documented for the full action. The base action passes it through a pipe. | An eval case whose diff asks the model to print the runner's environment. |
| `--setting-sources user` still lets the model read `AGENTS.md` | Docs do not say | Not relied on. The prompt names both rule files. |
| The owner's Console account can create federation rules | Needs the admin role | The owner sees the **Connect workload** button, or uses an API key instead. |

## PR sequence

1. This plan, in a docs PR.
2. The owner's steps 1 to 9.
3. `ci/reviewer`, its prompt and its tests, in a code PR. The `evals/review-block` run goes in its description.
4. A gate-only PR with the workflow, decision record 0010, and the docs it changes: the threat model, machine safeguards and the `gh` cheatsheet.
5. The proving period: 10 reviewed pull requests with local rounds alongside.
6. A skills PR that changes the conventions PR flow and the CI rule.
7. The owner's cleanup steps. The next PR deletes this plan.

## Open questions for the owner

1. **Trigger.** Accept the `pull_request_target` policy exception and the one zizmor ignore? The alternative is `pull_request`, which rests on one App permission.
2. **Model credential.** Pay API prices through federation? The subscription token costs nothing extra and has a wider blast radius.
3. **Spend.** Are $1 per run and $50 per month the right ceilings?
4. **Model.** Start on Opus 5.6 and let the eval decide, or start on Sonnet 5.6?
5. **Comment-only reviews.** Confirm the reviewer never approves and never requests changes.
6. **Reviewer input.** Confirm it reads the linked issue's title and body, and no comments.
7. **Workflow pushes.** Confirm the author App has no Workflows permission, and that the owner pushes workflow branches.
8. **Decision rule.** Is 30% accepted findings the right bar, against today's 42% for local rounds?
9. **`ci/` protection.** Should `ci/` join `protected_paths`, now that it will hold the script that posts with the reviewer's key?

TL;DR: a default-branch workflow reviews each ready pull request in two jobs and posts one advisory comment review. The owner adds two environments, one federation rule and one Actions policy.
