import re
from pathlib import Path

import pytest
from agentic import config, defaults

CHECKS_TABLE = """[checks]
fast = ["lint"]
full = ["lint", "instructions-lint", "gate-change", "pr-evidence"]
"""
COMMANDS_TABLE = '[commands]\nlint = "just lint"\n'
REPO_TABLE = "[repo]\nlight_class_cap = 10\n"
TWO_ROUND = '["app/[id]/"]'
VALID = f"""work_types = ["python"]
protected_paths = ["justfile"]
two_round_paths = {TWO_ROUND}

{CHECKS_TABLE}
{COMMANDS_TABLE}
{REPO_TABLE}"""
PREFIX = f"{config.CONFIG_FILE}: "
HINT = "top-level keys go before the first [table]"
ANY = "<any>"


def edit(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise ValueError(f"test input must contain {old!r} exactly once")
    return text.replace(old, new)


def with_top_level(line: str, text: str = VALID) -> str:
    return f"{line}\n{text}"


def write_config(root: Path, text: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / config.CONFIG_FILE).write_text(text)
    return root


def full_match(expected: str, message: str, root: Path) -> bool:
    pattern = re.escape(expected.replace("{root}", str(root))).replace(re.escape(ANY), ".+")
    return re.fullmatch(pattern, message, re.DOTALL) is not None


def test_valid_config_loads_with_defaults_filled(tmp_path: Path) -> None:
    loaded = config.load(write_config(tmp_path, VALID), defaults.load())

    assert loaded == config.Config(
        work_types=("python",),
        fast=("lint",),
        full=("lint", "instructions-lint", "gate-change", "pr-evidence"),
        commands={"lint": "just lint"},
        protected_paths=("justfile",),
        two_round_paths=("app/[id]/",),
        timeout_seconds=defaults.load().checks.timeout_seconds,
    )
    with pytest.raises(TypeError):
        loaded.commands["lint"] = "true"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(None, "no .agent-safeguards.toml in {root}", id="no-file"),
        pytest.param("work_types = [", PREFIX + f"invalid TOML: {ANY}", id="invalid-toml"),
        pytest.param(
            VALID + "\n[extras]\nx = 1\n", PREFIX + "unknown key extras", id="unknown-key"
        ),
        pytest.param(
            VALID + '\n[guards.no-main-push]\ndefault_branch = "trunk"\n',
            PREFIX + "unknown key guards.no-main-push.default_branch; the commit-range base "
            "branch is commit_range.default_branch, a kit default, not repo config: "
            "set origin/HEAD "
            "(git remote set-head origin --auto) or $AGENTIC_BASE_REF",
            id="guard-default-branch",
        ),
        pytest.param(
            edit(VALID, COMMANDS_TABLE, COMMANDS_TABLE + "timeout_seconds = 5\n"),
            PREFIX + f"commands.timeout_seconds must be a string; {HINT}",
            id="top-level-key-in-commands",
        ),
        pytest.param(
            edit(VALID, COMMANDS_TABLE, COMMANDS_TABLE + '"commands.lint" = "true"\n'),
            PREFIX + 'commands.commands.lint must not start with "commands.", '
            "the name a run gives a command that shares a kit check's name",
            id="command-name-with-the-clash-prefix",
        ),
        pytest.param(
            edit(VALID, "[checks]\n", "[checks]\nprotected_paths = []\n"),
            PREFIX + f"checks.protected_paths is a top-level key; {HINT}",
            id="top-level-key-in-checks",
        ),
        pytest.param(
            VALID + "timeout_seconds = 60\n",
            PREFIX + f"repo.timeout_seconds is a top-level key; {HINT}",
            id="top-level-key-in-repo",
        ),
        pytest.param(
            with_top_level("checks = 1", edit(VALID, CHECKS_TABLE, "")),
            PREFIX + "checks must be a [table]",
            id="checks-not-a-table",
        ),
        pytest.param(
            with_top_level("commands = 1", edit(VALID, COMMANDS_TABLE, "")),
            PREFIX + "commands must be a [table]",
            id="commands-not-a-table",
        ),
        pytest.param(
            with_top_level("repo = 5", edit(VALID, REPO_TABLE, "")),
            PREFIX + "repo must be a [table]",
            id="repo-not-a-table",
        ),
        pytest.param(
            edit(VALID, 'lint = "just lint"', 'lint = " "'),
            PREFIX + "commands.lint must not be empty",
            id="empty-command",
        ),
        pytest.param(
            edit(VALID, '["python"]', '["rust"]'),
            PREFIX
            + "work_types must be a non-empty list of: dbt, docs, fullstack, iac, kit, python",
            id="unknown-work-type",
        ),
        pytest.param(
            edit(VALID, '["python"]', "[]"),
            PREFIX
            + "work_types must be a non-empty list of: dbt, docs, fullstack, iac, kit, python",
            id="no-work-types",
        ),
        pytest.param(
            edit(VALID, 'fast = ["lint"]', "fast = []"),
            PREFIX + "checks.fast must be a non-empty list of check names",
            id="empty-fast",
        ),
        pytest.param(
            edit(VALID, 'fast = ["lint"]', "fast = [1]"),
            PREFIX + "checks.fast must be a non-empty list of check names",
            id="non-string-check-name",
        ),
        pytest.param(
            edit(VALID, '["justfile"]', '"justfile"'),
            PREFIX + "protected_paths must be a list of non-empty strings",
            id="protected-paths-not-a-list",
        ),
        pytest.param(
            edit(VALID, '["justfile"]', '[""]'),
            PREFIX + "protected_paths must be a list of non-empty strings",
            id="empty-protected-path",
        ),
        pytest.param(
            edit(VALID, TWO_ROUND, '"infra/"'),
            PREFIX + "two_round_paths must be a list of non-empty strings",
            id="two-round-paths-not-a-list",
        ),
        *(
            pytest.param(
                edit(VALID, TWO_ROUND, f'["{entry}"]'),
                PREFIX + f"two_round_paths entry {entry} matches nothing: use a file or folder "
                "path from the repo root, with no *, ?, empty, . or .. part",
                id=f"two-round-entry-{entry}",
            )
            for entry in (
                "**/*.tf",
                "infra/?.tf",
                "./infra",
                "/infra",
                "infra/./",
                "infra/../infra",
                "infra//modules",
                ".",
            )
        ),
        pytest.param(
            with_top_level("timeout_seconds = 0"),
            PREFIX + "timeout_seconds must be a positive integer",
            id="zero-timeout",
        ),
        pytest.param(
            with_top_level("timeout_seconds = true"),
            PREFIX + "timeout_seconds must be a positive integer",
            id="boolean-timeout",
        ),
    ],
)
def test_invalid_config_is_rejected(tmp_path: Path, text: str | None, expected: str) -> None:
    if text is not None:
        write_config(tmp_path, text)

    with pytest.raises(config.ConfigError) as raised:
        config.load(tmp_path, defaults.load())

    assert full_match(expected, str(raised.value), tmp_path), str(raised.value)


def test_timeout_overrides_the_default(tmp_path: Path) -> None:
    write_config(tmp_path, with_top_level("timeout_seconds = 60"))

    assert config.load(tmp_path, defaults.load()).timeout_seconds == 60


def test_load_for_check_prefers_the_config_root_variable(tmp_path: Path) -> None:
    base = write_config(tmp_path / "base", edit(VALID, '["python"]', '["docs"]'))
    checkout = write_config(tmp_path / "checkout", VALID)

    from_base = config.load_for_check(checkout, {config.CONFIG_ROOT_VARIABLE: str(base)})
    from_checkout = config.load_for_check(checkout, {})
    from_empty_variable = config.load_for_check(checkout, {config.CONFIG_ROOT_VARIABLE: ""})

    assert [from_base.work_types, from_checkout.work_types, from_empty_variable.work_types] == [
        ("docs",),
        ("python",),
        ("python",),
    ]
