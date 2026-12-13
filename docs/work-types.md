# Work types

A repo names its work types in `.agent-safeguards.toml`; the kit checks the names and selects nothing from them. The repo lists its own checks in `fast` and `full`, and the sets below are where each kind of repo starts.

## How the lists run

- The kit's pre-commit hook runs `checks/run fast` before each commit.
- The kit's CI action runs `checks/run full` as the gate, with the base branch's config, so a PR that edits `full` is judged by the list it started from. Until the base branch holds a config, as in a repo's first adoption PR, the gate warns and uses the PR's own.
- `full` does not include `fast`: list every check the gate should run.
- Each list holds kit checks and the repo's own commands from `[commands]`, which run through `/bin/sh -c` at the repo root.
- A listed name that matches a kit check always runs the kit check, so a command can never stand in for one. A `[commands]` entry that shares a kit check's name, as when a kit release adds a check under a name the repo already uses, still runs when the config's own list names it, as `commands.<name>` after the kit checks, and the run prints a warning naming the clash. A mandatory check that `full` runs without listing it runs only the kit check. Rename the command in `[commands]` and the check lists to clear it. Running both keeps every kit check and every repo command running, so a new kit check never stops the gate at a config error and never silently drops the repo's own command. The loader rejects a `[commands]` key that starts with `commands.`, so a clash row never duplicates a command's own name.
- `full` always runs the three mandatory checks, `instructions-lint`, `gate-change` and `pr-evidence`, whether or not the list names them, so every repo's gate judges instructions, gate files and PR evidence. A kit release that adds a mandatory check runs it with no config change.

An example config that loads:

```toml
work_types = ["python"]

[checks]
fast = ["lint"]
full = ["lint", "tests"]

[commands]
lint = "uv run --locked ruff check && uv run --locked ruff format --check"
tests = "uv run --locked pytest"
```

## Gate files

`gate-change` fails a PR that changes a gate file together with any other file. A repo adds its own gate files in `protected_paths`, as paths from the repo root; an entry ending in `/` covers a folder. Every repo also gets these by default:

- The kit config, `.github/workflows/`, `.pre-commit-config.yaml`, `.claude/settings.json` and the Renovate config files (`renovate.json`, `renovate.jsonc`, `renovate.json5`, the same three in `.github/` and `.gitlab/`, `.renovaterc`, `.renovaterc.json`, `.renovaterc.jsonc` and `.renovaterc.json5`): they wire the gate or hold a kit pin.
- At the root, the justfiles (`justfile` and `.justfile` in any letter case, as `just` reads them), the mise files (`mise.toml`, `.mise.toml`, `mise.local.toml`, `.mise.local.toml`, `mise/`, `.mise/`, `.config/mise.toml`, `.config/mise.local.toml`, `.config/mise/`, `.miserc.toml`, `.miserc.local.toml`) and `uv.toml`. These change how the checks run without changing the code they judge, so a PR that edits code and these files at once could pass a check it should fail.
- In every folder, `conftest.py`, the pytest config files (`pytest.toml`, `.pytest.toml`, `pytest.ini`, `.pytest.ini`, `tox.ini`), `ruff.toml`, `.ruff.toml`, `.shellcheckrc` and `shellcheckrc`. pytest loads a `conftest.py` from the folders it collects tests in and reads its config from the folder its paths share, as `tests/pytest.ini` for `pytest tests/`, and ruff and ShellCheck read the config nearest each file, so a nested copy has the same effect as one at the root.

Dependency manifests and lock files, such as `pyproject.toml`, `setup.cfg`, `uv.lock`, `package.json` and its lock files, are not protected by default: they change with ordinary code, as when a PR adds a dependency. A repo that keeps tool settings in one, such as `[tool.pytest.ini_options]` in `pyproject.toml` or `[tool:pytest]` in `setup.cfg`, lists it in `protected_paths` and then changes it in its own PR.

## Starting sets

`work_types` takes one or more of the values in the first column. Planning weight is the plan an agent commits to `docs/plans/` before changing code; a short plan names the goal, the files and the checks that will prove it.

| `work_types` | `fast` | `full`, besides `fast` and the mandatory three | Planning weight |
|---|---|---|---|
| `iac` | Formatter, `validate`, linter | Tests with mock providers; a static check that rejects external data sources, local exec and unlisted providers | Additive change: none. Updates, schema or multi-stack: short plan |
| `python` | Linter, type check | Offline tests on synthetic fixtures, a data-file check | Short plan when logic reads or writes identity or HR data |
| `docs` | Content and sync checks | Link check | None |
| `fullstack` | Lint and type check | The repo's credential-free test lane | Short plan for cross-layer changes |
| `dbt` | Lint | The repo's credential-free checks | Short plan |
| `kit` | Lint, the parallel tests | The serial `timing` tests, `skills-lint`, `zizmor` | Any check or guard change: short plan |

Keep any step that needs a credential out of `checks/run`, which passes its whole environment to every repo command; the repo gives that step its own CI job. An IaC plan with a read-only identity belongs after the credential-free checks pass, and policy checks and change classification then read its plan JSON in a job without credentials; a dbt query dry run needs the same separation. The kit's own `private-data-scan` job is the one job holding the denylist, and it runs beside `check`.

## Effort

Agents run at effort `high` by default and `xhigh` for multi-file or unfamiliar work, never `max`: in trials, maximum effort cost more without better results. This is a convention, not a check; the harness's OpenTelemetry export records the level used.
