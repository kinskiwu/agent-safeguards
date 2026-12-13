import ast
import subprocess
from pathlib import Path

import pytest
from agentic import defaults
from support import KIT_ROOT, run_script

SYSTEM_PYTHON = Path("/usr/bin/python3")


def test_committed_defaults_load_into_typed_values() -> None:
    loaded = defaults.load()

    assert loaded.checks.timeout_seconds > 0
    assert loaded.checks.failure_output_lines > 0
    assert isinstance(loaded.checks.mandatory, tuple)
    assert all(isinstance(name, str) for name in loaded.checks.mandatory)
    assert loaded.guards.git_timeout_seconds > 0
    assert loaded.instructions_lint.line_budget > 0
    assert ".okta.com" in loaded.private_data_scan.tenant_suffixes
    assert "dependabot[bot]" in loaded.pr_evidence.exempt_authors
    assert ".github/workflows/" in loaded.gate_change.always_protected
    assert loaded.wiring.guards["no-main-push"]
    assert loaded.versions.state_dir == ".local/state/agent-safeguards"
    assert loaded.versions.version_timeout_seconds > 0
    assert loaded.commit_range.default_branch == "main"
    assert ".env*" in loaded.no_secret_read.secret_names


VALID_TOOL_CLASSES = """
[wiring.tool_classes.shell.names]
claude = ["Bash"]
codex = ["Bash"]

[wiring.tool_classes.mcp]
prefix = "mcp__"
"""


@pytest.mark.parametrize(
    ("routing", "message"),
    [
        (
            "no-main-push = []\n" + VALID_TOOL_CLASSES,
            "wiring.guards.no-main-push must list at least one tool class",
        ),
        (
            'no-main-push = ["shel"]\n' + VALID_TOOL_CLASSES,
            "wiring.guards.no-main-push: unknown tool class shel",
        ),
        (
            'no-main-push = ["file"]\n[wiring.tool_classes.file.names]\nclaude = ["Read"]\n',
            "wiring.tool_classes.file.names must list tools for codex",
        ),
        (
            'no-main-push = ["file"]\n[wiring.tool_classes.file.names]\n'
            'claude = ["Read"]\ncodex = ["apply_patch"]\ncodx = ["apply_patch"]\n',
            "wiring.tool_classes.file.names: unknown harness codx",
        ),
        (
            'no-main-push = ["file"]\n[wiring.tool_classes.file.names]\n'
            'claude = ["Read"]\ncodex = []\n',
            "wiring.tool_classes.file.names must list tools for codex",
        ),
        (
            'no-main-push = ["mcp"]\n[wiring.tool_classes.mcp]\nprefx = "mcp__"\n',
            "wiring.tool_classes.mcp: unknown key prefx",
        ),
        (
            'no-main-push = ["mcp"]\n[wiring.tool_classes.mcp]\nprefix = ""\n',
            "wiring.tool_classes.mcp: prefix must not be empty",
        ),
        (
            'no-main-push = ["mcp"]\n[wiring.tool_classes.mcp]\nprefix = "mcp__"\n'
            '[wiring.tool_classes.mcp.names]\nclaude = ["Bash"]\ncodex = ["Bash"]\n',
            "wiring.tool_classes.mcp must set names or a prefix, not both or neither",
        ),
    ],
    ids=[
        "no-classes",
        "unknown-class",
        "missing-harness",
        "unknown-harness",
        "empty-names",
        "unknown-key",
        "empty-prefix",
        "names-and-prefix",
    ],
)
def test_malformed_guard_routing_fails_at_load(tmp_path: Path, routing: str, message: str) -> None:
    committed = defaults.DEFAULTS_PATH.read_text()
    head, _, rest = committed.partition("[wiring.guards]\n")
    _, _, tail = rest.partition("[versions]\n")
    scratch = tmp_path / "defaults.toml"
    scratch.write_text(f"{head}[wiring.guards]\n{routing}\n[versions]\n{tail}")

    with pytest.raises(defaults.DefaultsError) as raised:
        defaults.load(scratch)

    assert str(raised.value) == f"{scratch}: {message}"


@pytest.mark.parametrize(
    ("arguments", "env"),
    [
        (("-c", "import agentic"), {"PYTHONPATH": str(KIT_ROOT / "lib")}),
        ((str(KIT_ROOT / "checks/run"), "fast"), {}),
    ],
    ids=["library", "runner"],
)
def test_older_python_exits_with_the_version_message(
    tmp_path: Path, arguments: tuple[str, ...], env: dict[str, str]
) -> None:
    if not SYSTEM_PYTHON.exists():
        pytest.skip("no system python")

    probe = "import sys; print(sys.executable); print('%d.%d' % sys.version_info[:2])"
    executable, version = subprocess.run(
        [str(SYSTEM_PYTHON), "-c", probe], capture_output=True, text=True, check=True
    ).stdout.split()
    if tuple(map(int, version.split("."))) >= (3, 14):
        pytest.skip(f"system python is {version}")

    result = run_script(
        SYSTEM_PYTHON,
        *arguments,
        cwd=tmp_path,
        env=env,
    )

    assert result.returncode == 1
    assert result.stderr.strip() == (
        f"agent-safeguards needs Python 3.14 or newer, but {executable} is {version}"
    )


def test_runner_parses_on_macos_system_python() -> None:
    # pre-commit runs it on the system python3; it must reach the gate.
    ast.parse((KIT_ROOT / "checks/run").read_text(), feature_version=(3, 9))
