import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from pathlib import Path
from types import MappingProxyType

DEFAULTS_PATH = Path(__file__).with_name("defaults.toml")
TOOL_CLASS_KEYS = frozenset({"names", "prefix"})


class DefaultsError(Exception):
    pass


class Harness(StrEnum):
    CLAUDE = "claude"
    CODEX = "codex"


@dataclass(frozen=True)
class CheckDefaults:
    timeout_seconds: int
    failure_output_lines: int
    mandatory: tuple[str, ...]


@dataclass(frozen=True)
class CommitRangeDefaults:
    default_branch: str


@dataclass(frozen=True)
class NoIacMutationDefaults:
    blocked_subcommands: frozenset[str]
    blocked_pairs: frozenset[str]
    blocked_flags: frozenset[str]


@dataclass(frozen=True)
class NoSecretReadDefaults:
    secret_names: tuple[str, ...]
    allowed_names: tuple[str, ...]
    secret_folders: tuple[str, ...]


@dataclass(frozen=True)
class VersionsDefaults:
    state_dir: str
    version_timeout_seconds: float


@dataclass(frozen=True)
class GuardDefaults:
    git_timeout_seconds: float


@dataclass(frozen=True)
class InstructionsLintDefaults:
    line_budget: int


@dataclass(frozen=True)
class ToolClass:
    names: Mapping[str, tuple[str, ...]]
    prefix: str | None


@dataclass(frozen=True)
class WiringDefaults:
    guard_timeout_seconds: int
    session_start_timeout_seconds: int
    guards: Mapping[str, tuple[ToolClass, ...]]


@dataclass(frozen=True)
class GateChangeDefaults:
    always_protected: tuple[str, ...]
    any_case_protected: frozenset[str]
    protected_names: frozenset[str]
    docs_with_gate: tuple[str, ...]


@dataclass(frozen=True)
class PrEvidenceDefaults:
    exempt_authors: frozenset[str]


@dataclass(frozen=True)
class PrivateDataScanDefaults:
    home_prefixes: tuple[str, ...]
    allowed_home_names: frozenset[str]
    allowed_email_domains: tuple[str, ...]
    tenant_suffixes: tuple[str, ...]
    public_hosts: frozenset[str]
    placeholder_labels: frozenset[str]


@dataclass(frozen=True)
class Defaults:
    checks: CheckDefaults
    instructions_lint: InstructionsLintDefaults
    private_data_scan: PrivateDataScanDefaults
    pr_evidence: PrEvidenceDefaults
    gate_change: GateChangeDefaults
    wiring: WiringDefaults
    versions: VersionsDefaults
    commit_range: CommitRangeDefaults
    guards: GuardDefaults
    no_secret_read: NoSecretReadDefaults
    no_iac_mutation: NoIacMutationDefaults


@cache
def load(path: Path = DEFAULTS_PATH) -> Defaults:
    with path.open("rb") as file:
        data = tomllib.load(file)

    checks = data["checks"]
    private_data_scan = checks["private-data-scan"]
    gate_change = checks["gate-change"]
    no_secret_read = data["guards"]["no-secret-read"]
    no_iac_mutation = data["guards"]["no-iac-mutation"]
    wiring = data["wiring"]
    try:
        guard_routing = routing(wiring["guards"], wiring["tool_classes"])
    except DefaultsError as error:
        raise DefaultsError(f"{path}: {error}") from None
    return Defaults(
        checks=CheckDefaults(
            timeout_seconds=checks["timeout_seconds"],
            failure_output_lines=checks["failure_output_lines"],
            mandatory=tuple(checks["mandatory"]),
        ),
        instructions_lint=InstructionsLintDefaults(
            line_budget=checks["instructions-lint"]["line_budget"]
        ),
        private_data_scan=PrivateDataScanDefaults(
            home_prefixes=tuple(private_data_scan["home_prefixes"]),
            allowed_home_names=frozenset(private_data_scan["allowed_home_names"]),
            allowed_email_domains=tuple(private_data_scan["allowed_email_domains"]),
            tenant_suffixes=tuple(private_data_scan["tenant_suffixes"]),
            public_hosts=frozenset(private_data_scan["public_hosts"]),
            placeholder_labels=frozenset(private_data_scan["placeholder_labels"]),
        ),
        pr_evidence=PrEvidenceDefaults(
            exempt_authors=frozenset(checks["pr-evidence"]["exempt_authors"])
        ),
        gate_change=GateChangeDefaults(
            always_protected=tuple(gate_change["always_protected"]),
            any_case_protected=frozenset(
                entry.lower() for entry in gate_change["any_case_protected"]
            ),
            protected_names=frozenset(gate_change["protected_names"]),
            docs_with_gate=tuple(gate_change["docs_with_gate"]),
        ),
        wiring=WiringDefaults(
            guard_timeout_seconds=wiring["guard_timeout_seconds"],
            session_start_timeout_seconds=wiring["session_start_timeout_seconds"],
            guards=guard_routing,
        ),
        versions=VersionsDefaults(
            state_dir=data["versions"]["state_dir"],
            version_timeout_seconds=data["versions"]["version_timeout_seconds"],
        ),
        commit_range=CommitRangeDefaults(default_branch=data["commit_range"]["default_branch"]),
        guards=GuardDefaults(git_timeout_seconds=data["guards"]["git_timeout_seconds"]),
        no_secret_read=NoSecretReadDefaults(
            secret_names=tuple(no_secret_read["secret_names"]),
            allowed_names=tuple(no_secret_read["allowed_names"]),
            secret_folders=tuple(no_secret_read["secret_folders"]),
        ),
        no_iac_mutation=NoIacMutationDefaults(
            blocked_subcommands=frozenset(no_iac_mutation["blocked_subcommands"]),
            blocked_pairs=frozenset(no_iac_mutation["blocked_pairs"]),
            blocked_flags=frozenset(no_iac_mutation["blocked_flags"]),
        ),
    )


def routing(
    guards: dict[str, list[str]], specs: dict[str, dict[str, object]]
) -> Mapping[str, tuple[ToolClass, ...]]:
    # A gap leaves a tool unguarded or matches every tool.
    tool_classes = {name: tool_class(name, spec) for name, spec in specs.items()}
    routed = {}
    for guard, names in guards.items():
        if not names:
            raise DefaultsError(f"wiring.guards.{guard} must list at least one tool class")
        unknown = [name for name in names if name not in tool_classes]
        if unknown:
            raise DefaultsError(f"wiring.guards.{guard}: unknown tool class {unknown[0]}")
        routed[guard] = tuple(tool_classes[name] for name in names)
    return MappingProxyType(routed)


def tool_class(name: str, spec: dict[str, object]) -> ToolClass:
    table = f"wiring.tool_classes.{name}"
    unknown = sorted(spec.keys() - TOOL_CLASS_KEYS)
    if unknown:
        raise DefaultsError(f"{table}: unknown key {unknown[0]}")

    if len(spec) != 1:
        raise DefaultsError(f"{table} must set names or a prefix, not both or neither")
    match spec:
        case {"prefix": str(prefix)}:
            if not prefix:
                raise DefaultsError(f"{table}: prefix must not be empty")
            return ToolClass(names=MappingProxyType({}), prefix=prefix)
        case {"names": dict(names)}:
            return ToolClass(names=harness_names(f"{table}.names", names), prefix=None)
        case _:
            raise DefaultsError(f"{table}: names must be a table and prefix a string")


def harness_names(table: str, names: dict[str, object]) -> Mapping[str, tuple[str, ...]]:
    unknown = sorted(names.keys() - set(Harness))
    if unknown:
        raise DefaultsError(f"{table}: unknown harness {unknown[0]}")

    for harness in Harness:
        tools = names.get(harness)
        valid = isinstance(tools, list) and all(isinstance(tool, str) and tool for tool in tools)
        if not (valid and tools):
            raise DefaultsError(f"{table} must list tools for {harness}")
    return MappingProxyType({harness: tuple(names[harness]) for harness in Harness})
