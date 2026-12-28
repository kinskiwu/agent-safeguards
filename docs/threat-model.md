# Threat model

What the guards defend against, what they leave to other controls, and the bypasses no pre-exec hook can close.

## What the guards are

Each guard is a hook that reads a tool call's text before it runs. It exits 0 to allow the call and 2 to block it. A guard never sees what the call does at run time.

| Guard | Stops |
|---|---|
| `no-main-push` | Pushes and API writes that can reach the default branch, merges that skip review, and protection changes. |
| `no-secret-read` | Reads, sends and saves of secret files and credential folders. |
| `no-iac-mutation` | `tofu`, `terraform` and `terragrunt` commands that change state. |

## Defends against

- **An agent's mistake.** It types the wrong branch, runs `terraform apply` from habit, or `cat`s `.env` while debugging.
- **A prompt-injected agent.** Text in a page, file or tool result asks the agent for an ordinary-looking harmful command.

## Does not defend against

- **A determined local attacker**, or an agent built to evade the guards. Any program that builds its command at run time defeats a check of the command text.
- **Harm the guards do not name.** Other deploy tools, other cloud APIs, and `curl` to an arbitrary service are out of scope.
- **Tools that bypass the hooks.** `Monitor`, `PowerShell`, `LSP` and MCP servers that read local files pass no guard. [Machine safeguards](machine-safeguards.md#what-each-guard-sees) lists them.

## Controls the guards do not replace

- **Branch protection or a ruleset** on the default branch stops pushes on the server. The guard stops the mistake earlier and explains it.
- **A separate agent identity.** Agents act as a GitHub App with no admin and no status writes. A ruleset can require the owner's approval of every PR, given in the browser. [Machine safeguards](machine-safeguards.md#agent-identity) shows the setup.
- **A read-only cloud identity** for agents stops infrastructure changes.
- **Secrets kept outside the working directory** stop secret reads that no name matches.
- **The owner's approval or standing permission for each merge.** `no-main-push` allows a plain `gh pr merge` and blocks `--admin` and `--auto`. Only the agent's instructions and the permission prompt tell an allowed merge from another. When agents act as the GitHub App, a ruleset requiring an approval stops a merge the owner has not approved. Without one, GitHub still holds a merge for the required checks.

## Rules the guards keep

- **Fail closed.** A command the guard cannot read blocks, and so does a guard that errors. A timeout blocks in Claude Code, but [not in Codex](machine-safeguards.md#guard-timeouts). The message names the next step.
- **Block when unsure.** A guard may block a safe command that looks unsafe. It never allows an unsafe command because its text looks safe.
- **A built name is unknown.** A name that a variable, a substitution or braces build is unknown. The guard blocks where that name decides the outcome, as in `git push origin "$BRANCH"`.

## Accepted limits

A pre-exec hook cannot close these. Each was reproduced against the guards.

| Limit | Example | Why the guard cannot see it | Other control |
|---|---|---|---|
| Interpreters run what they build | `python3 -c "import subprocess; subprocess.run(['git','push','origin','main'])"` | The command exists only inside the program. The guard reads string literals in `-c` and `-e` code for secret names only. | Branch protection |
| Code split across strings | `python3 -c "open('.'+'env')"`, `os.environ` | The name exists only at run time. | Secrets outside the repo |
| A script changed in the same call | `cp other.sh x.sh; sh x.sh`, `git pull && ./push.sh` | The guard reads the file before the command changes it. It blocks a write by a redirect or `tee`. | Branch protection |
| Other task runners | `npm run apply`, `cat x.sh \| sh`, `find . -exec ./x.sh \;` | The guard reads only shell scripts, and `make` and `just` recipes, that a command names. | Read-only cloud identity |
| Commands in make or just variables | `X := $(shell git push origin main)`, a `define` body | The guard reads recipe lines, not the values a file sets. | Branch protection |
| Recursive searches | `grep -r password .`, `rg -uu token` | A search reads files no name in the command matches. | Secrets outside the repo |
| Credentials printed by a tool | `gh auth token`, `aws configure get`, `echo $TOKEN` | No file name marks them. | Short-lived tokens |
| External git subcommands | `git push-to-main` | git runs a program named `git-push-to-main` that the guard cannot read. | Branch protection |
| A cd to a folder the shell builds | `cd "$HOME/.config" && cat gcloud/credentials.db`, `cd "$DIR" && ./push.sh` | The guard does not know the folder, so it reads the names, globs and scripts after it from the folder before the cd. Blocking every relative name after it would stop most scripts. | Secrets outside the repo, branch protection, read-only cloud identity |
| Shell aliases | `alias tf=terraform; tf apply`, or an alias `tf` from the user's rc | The guard does not expand shell aliases. Git aliases it does expand. | Read-only cloud identity |

## Out of scope

These are not limits of the method. The guards do not cover them today.

- `pulumi`, `cdk`, `kubectl`, `helm`, `ansible`, CloudFormation and workflow dispatch.
- Repository settings and secret writes through MCP tools, and organization settings under `orgs/` other than secrets and variables.

## The reviewer workflow

[`reviewer.yml`](../.github/workflows/reviewer.yml) gives a model untrusted text: the pull request's title, body, diff and linked issue. A prompt cannot make that safe, so each job's reach bounds the harm. [Decision 0010](decisions/0010-reviewer-workflow.md) records the design.

It runs only for same-repository pull requests from the owner or the author App. No job checks out or runs pull request code.

| An injected model could | Bound |
|---|---|
| Write false or empty findings | The review is advisory, and the owner reads the diff of each PR they approve. |
| Put a link or a mention in a finding | `ci/reviewer post` renders model text as code and caps each field. |
| Copy a token into a finding | `Read(//proc/**)` is denied, and `post` refuses token patterns. It would not catch an encoded, split or spaced token. |
| Use up the plan's usage limits | A $1 estimated budget per run and a job timeout. The workflow caps no total across runs. |

The model token is the owner's subscription token, static and valid for one year. Its environment must accept only `main`. A leaked one lets its holder use the owner's plan until it is revoked.

The `review` job cannot run commands, reach the network through a tool or write to GitHub. The `post` job runs no model and always sends `event: COMMENT`. Its token can write only to pull requests. A leaked one could comment on, edit or close them, but not push or merge.

## Reporting a miss or a false block

A guard that allows a harmful command, or blocks a safe one, needs a regression case in `guards/tests/cases.py`. Add the case first so `just test` fails, then fix the guard.

New guard behavior needs a learned case from a real session. A bypass reproduced only on a fixture is not enough when this page lists it as an accepted limit or out of scope. `harness/mine-sessions` proposes cases from past sessions, and the owner runs `guards/learn-case` for each one worth keeping, as [machine safeguards](machine-safeguards.md#learn-from-a-guard-miss-or-false-block) shows.
