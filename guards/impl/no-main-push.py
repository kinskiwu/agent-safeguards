"""Block default-branch pushes, direct merges and protection changes."""

import os
import re
import shlex
import subprocess
import sys
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))

from agentic import agent_app, defaults, graphqlscan, guard, scripts, shellscan
from agentic.hookinput import HookInput, Kind

HEADS_PREFIX = "refs/heads/"
# git matches the destination heads/main to refs/heads/main.
SHORT_HEADS_PREFIX = "heads/"
# Unquoted braces with a comma or `..` expand to several words.
BRACE_EXPANSION = re.compile(r"\{[^{}]*(?:,|\.\.)[^{}]*\}")
SHELL_BUILT_MARKERS = ("$", "`")
UNKNOWN_TARGET_REASON = (
    "blocked a push whose destination the shell builds: name the branch, or push HEAD"
)
PUSH_COMMANDS = frozenset({"push", "send-pack"})
SWITCH_COMMANDS = frozenset({"checkout", "switch"})
# -b and -B for checkout, -c and -C for switch.
CREATE_LETTERS = frozenset("bBcC")
CREATE_OPTIONS = ("--orphan", "--create", "--force-create")
# A commit or a remote branch: the guard reads no local name.
UNNAMED_TARGET_LETTERS = frozenset("dt")
UNNAMED_TARGET_OPTIONS = ("--detach", "--track")
SWITCH_OPTIONS_WITH_VALUE = ("--conflict", "--pathspec-from-file")
OTHER_REPO_OPTIONS = ("--git-dir", "--work-tree", "GIT_DIR=", "GIT_WORK_TREE=")
# Only `&&` runs a command once the one before it succeeded.
ORDER_BREAKS = re.compile(r"[;|&()`!\n]")
# Redirects such as `2>&1` and `&>file`, which do not break the order.
AMPERSAND_FORMS = re.compile(r"&&|[<>]&|&>")
QUOTED_TEXT = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
# `-` and `@{-1}` name an earlier branch the guard does not know.
EARLIER_BRANCH_MARKS = ("-", "@{")
# `git checkout -p` picks hunks and never changes branch.
PATCH_LETTER = "p"
PATCH_OPTION = ("--patch",)
ALIAS_SECTION = "alias"
# git runs an alias that starts with `!` as a shell command.
SHELL_ALIAS_MARK = "!"
ALIAS_DEPTH = 10
UNREAD_ALIAS = "a git alias that nests too deep or does not parse"
# git appends a call's arguments to a `!` alias, which may read them.
ALIAS_ARGUMENTS = re.compile(r"\$\{?[@*0-9]")
CONFIG_COUNT_VARIABLE = "GIT_CONFIG_COUNT"
CONFIG_VARIABLE_PREFIX = "GIT_CONFIG"
ENV_CONFIG_VARIABLE = re.compile(r"GIT_CONFIG_(?:COUNT|KEY_[0-9]+|VALUE_[0-9]+)")
PUSH_CONFIG_SECTIONS = ("remote.", "push.", "branch.")
# An included file can set any key.
INCLUDE_SECTIONS = ("include.", "includeif.")
# A `git config` write to these keys changes what a later push reads.
# Config sections a push reads. Written in the line, alias and include
# sections let a later git call run any command.
PUSH_SECTIONS = frozenset({"remote", "push", "branch"})
COMMAND_SECTIONS = frozenset({"alias", "include", "includeif"})
UNREAD_CONFIG = "a git alias, include or unreadable key written in a line with another git call"
UNREAD_ALIAS_CONFIG = "a git alias that writes push config"
CONFIG_READ_SUBCOMMANDS = frozenset({"get", "list"})
CONFIG_WRITE_SUBCOMMANDS = frozenset({"set", "unset", "rename-section", "remove-section"})
CONFIG_SUBCOMMANDS = CONFIG_READ_SUBCOMMANDS | CONFIG_WRITE_SUBCOMMANDS | {"edit"}
# The exact options whose calls the guard reads word by word. Any other,
# such as an abbreviation or an attached value, may move the key.
CONFIG_READ_OPTIONS = frozenset(
    {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "--list", "-l"}
)
CONFIG_WRITE_OPTIONS = frozenset({"--add", "--replace-all", "--unset", "--unset-all"})
CONFIG_PLAIN_OPTIONS = frozenset(
    {"--global", "--local", "--system", "--worktree", "--includes", "--no-includes"}
    | {"--show-origin", "--show-scope", "--name-only", "--null", "-z"}
)
CONFIG_EDIT = "--edit"
# -f takes the rest of its word, or the next word, as its value.
CONFIG_SHORT_WITH_VALUE = "f"
GLOB_MARKS = frozenset("*?[")
MAX_ENV_CONFIG = 100
MCP_BLOCKED_MARKERS = ("branch_protection", "ruleset")
MCP_BRANCH_TOOLS = frozenset({"push_files", "create_or_update_file", "delete_file"})
GRAPHQL_PROTECTION = ("branchprotection", "ruleset")
# mergeBranch writes a branch without a PR, and the ref mutations take
# ref ids, which do not name the branch.
GRAPHQL_BRANCH_WRITES = ("mergebranch", "updateref", "deleteref")
GRAPHQL_COMMIT = "createCommitOnBranch"
GRAPHQL_AUTO_MERGE = "enablePullRequestAutoMerge"
GRAPHQL_REVIEWS = frozenset({"addPullRequestReview", "submitPullRequestReview"})
REVIEWS_PATH = re.compile(r"/pulls/[^/]+/reviews")
MCP_REVIEW_MARKER = "review"
APPROVE_EVENT = "APPROVE"
APPROVE_OPTIONS = frozenset({"--approve", "-a"})
MERGE_ONCE_ALLOWED = (
    "the kit's checks/merge-pr <PR> (gh pr merge --rebase in another owner's repo),"
    " after the owner approves the PR or under a standing permission the owner wrote"
)
APPROVAL_REASON = (
    "blocked a PR approval: an agent reviews with a comment, never an approval,"
    f" and merges with {MERGE_ONCE_ALLOWED}"
)
AUTO_MERGE_REASON = (
    f"blocked arming auto-merge: an agent does not use --auto; it merges with {MERGE_ONCE_ALLOWED}"
)
MERGE_REASON = (
    "blocked a direct merge in the owner's repos: run the kit's checks/merge-pr <PR>,"
    " which needs the review records; for another owner's repo, name it with -R OWNER/REPO"
)
# Names such as merge_pull_request, never get_pull_request_merge_status.
MCP_MERGE_TOOL = re.compile(
    r"(?:github|squash)?(?:merge|enqueue)(?:github)?(?:pr|pullrequest)s?|(?:pr|pullrequest)merge"
)
# gh does not merge with these flags, each in its bare form only.
MERGES_NOTHING = (("--disable-auto",), ("--help", "-h"))
GRAPHQL_MERGES = frozenset({"mergePullRequest", "enqueuePullRequest"})
MERGE_PATH = re.compile(r"(?:repos/[^/]+/[^/]+|repositories/[^/]+)/pulls/[^/]+/merge")
# gh fills these from the current repo.
OWNER_PLACEHOLDERS = frozenset({"{owner}", ":owner"})
MERGE_SHORT_WITH_VALUE = frozenset("RbFtA")
MERGE_LONG_WITH_VALUE = frozenset(
    {"--repo", "--body", "--body-file", "--subject", "--author-email", "--match-head-commit"}
)
GH_REPO_VARIABLE = "GH_REPO"
FOLDER_CHANGES = frozenset({"cd", "pushd", "popd"})
RULESETS_SCRIPT = "rulesets.py"
RULESETS_MODULES = frozenset({"harness.rulesets", "rulesets"})
# A word that names the script or its module, as `-mharness.rulesets`.
RULESETS_WORD = re.compile(r"(?:-[A-Za-z]*m)?(?:harness\.)?rulesets")
RULESETS_REASON = (
    "blocked rulesets.py --apply, which changes repository settings: the owner runs it"
)
RULESETS_UNREAD_REASON = (
    "blocked rulesets.py run with a word the guard cannot read, which may be --apply:"
    " spell out each word"
)
PYTHON = re.compile(r"(?:python|pypy)[0-9.]*")
# Python options that take a value, attached or as the next word.
PYTHON_LETTERS_WITH_VALUE = frozenset("mcWX")
# These modules run the script named after them.
PYTHON_SCRIPT_RUNNERS = frozenset({"pdb", "cProfile", "profile", "trace"})
# These run the command their later words name.
TOOL_RUNNERS = frozenset({"uv", "uvx", "mise", "poetry", "pdm", "pipx", "hatch", "op"})
TOOL_RUNNER_VERBS = frozenset({"run", "exec", "x", "tool"})
TOOL_RUNNER_OPTIONS_WITH_VALUE = frozenset(
    {"-p", "--python", "--with", "--with-editable", "--with-requirements", "--extra"}
    | {"--group", "--env-file", "--project", "--directory", "--package", "-w", "-C", "--cd"}
)
GRAPHQL_CREATE_REF = "createRef"
TAG_WRITE_REASON = "blocked a tag or release write: the owner tags and releases"
TAG_PUSH_OPTIONS = ("--tags", "--follow-tags")
NO_FOLLOW_TAGS = "--no-follow-tags"
FOLLOW_TAGS_KEY = "push.followtags"
# git reads `tags/v1` as refs/tags/v1, and `tag v1` as that refspec.
TAG_REF_PREFIXES = ("refs/tags/", "tags/")
TAG_KEYWORD = "tag"
HIDDEN_TAG_CONFIG_REASON = (
    "blocked a push under git config the guard cannot read, which may push tags:"
    " add --no-follow-tags"
)
FOLLOW_TAGS_REASON = (
    "blocked a push under push.followTags, which pushes tags: add --no-follow-tags"
)
RELEASE_READS = frozenset({"list", "ls", "view", "download", "verify", "verify-asset"})
TAG_WRITING_COMMANDS = frozenset({"tag", "update-ref"})
DELETE_OPTION = ("--delete",)
FORCE_OPTIONS = ("--force", "--force-with-lease")
REMOTE_TAG_REASON = (
    "blocked a delete or forced push whose destination may be a tag on the remote:"
    " name the branch as refs/heads/<name>"
)
TAG_REFS_PATH = "/git/refs/tags"
REFS_PATH = re.compile(r"repos/[^/]+/[^/]+/git/refs")
RELEASES_PATH = re.compile(r"repos/[^/]+/[^/]+/releases(?:/.*)?")
# generate-notes is a POST that only reads.
RELEASE_NOTES_SUFFIX = "/generate-notes"
GRAPHQL_REPO_SETTINGS = (
    "archiverepository",
    "unarchiverepository",
    "updaterepository",
    "updateteamsrepository",
    "updatetopics",
    "setrepositoryinteractionlimit",
    "removeoutsidecollaborator",
)
GRAPHQL_ENVIRONMENT = "environment"
SETTINGS_WRITE_REASON = (
    "blocked a repository-settings, collaborator or secret write: the owner changes them"
)
# gh subcommands that only read; every other one writes.
GH_SETTING_READS = {
    "secret": frozenset({"list", "ls"}),
    "variable": frozenset({"list", "ls", "get"}),
}
GH_REPO_SETTING_WRITES = frozenset({"delete", "archive", "unarchive", "edit", "rename"})
DEPLOY_KEY_READS = frozenset({"list", "ls"})
BUILT_PATH_REASON = (
    "blocked an API write to a repo or path the shell builds:"
    " write it out literally, or use gh issue comment / gh pr comment"
)
# Path segments whose writes change access, secrets or the owner.
REPO_PATH_ROOTS = frozenset({"repos", "repositories"})
SETTINGS_SEGMENTS = frozenset(
    {"collaborators", "invitations", "secrets", "variables", "transfer", "topics", "environments"}
)
# Matched only right below the repo, which may itself be named pages.
REPO_SETTINGS_SEGMENTS = frozenset({"hooks", "keys", "pages", "autolinks"})
ACTIONS_PERMISSIONS = ["actions", "permissions"]
# A team's access to a repo: orgs/{o}/teams/{t}/repos/{o}/{r}.
TEAM_REPO_SEGMENTS = frozenset({"teams", "repos"})
GRAPHQL_ENDPOINT = "graphql"  # gh moves fields into variables for this exact path
GHES_GRAPHQL_PATH = f"api/{GRAPHQL_ENDPOINT}"
GRAPHQL_TOP_LEVEL = frozenset({"query", "operationName"})
# gh's own pattern for the values that -F fills from the current repo.
GH_PLACEHOLDER = re.compile(r"\{(?:owner|repo|branch)\}|:(?:owner|repo|branch)\b", re.ASCII)
# A key gh reads, such as `input[branch][name]` or `labels[]`. Any other
# key may be built: a substitution cut it off, or $, braces or a glob.
GH_FIELD_KEY = re.compile(r"[^][{}$`*?]+(?:\[[^][{}$`*?]*\])*")
REST_BLOCKED = ("/protection", "/rulesets")
# gh's REST prefixes: https://<host>/api/v3/ on GHES, else https://api.<host>/.
GHES_REST_PREFIX = "api/v3/"
REST_HOST_PREFIX = "api."
# gh serves github.com, github.localhost, their subdomains and ghe.com's
# subdomains (tenancies) from api.<host>; garage.github.com, a bare
# ghe.com and every other host use the GHES prefix.
API_HOST_SUFFIXES = (".github.com", ".github.localhost")
TENANCY_SUFFIX = ".ghe.com"
GARAGE_HOST = "garage.github.com"
# gh sends a relative path to --hostname, else GH_HOST, else its default
# host: the one host in its config, else github.com; a host's api_host
# config key can redirect it. The guard reads neither the session's
# environment nor gh's config, so it assumes github.com.
GH_HOST_VARIABLE = "GH_HOST"
DEFAULT_GH_HOST = "github.com"
GH_OPTIONS_WITH_VALUE = frozenset({"-R", "--repo"})
API_FIELD_OPTIONS = frozenset({"-f", "-F", "--field", "--raw-field"})
TYPED_FIELD_OPTIONS = frozenset({"-F", "--field"})
TYPED_CONSTANTS: dict[str, bool | None] = {"true": True, "false": False, "null": None}
API_SHORT_WITH_VALUE = frozenset({"-X", "-f", "-F", "-H", "-q", "-t", "-p"})
API_OPTIONS_WITH_VALUE = frozenset(
    {
        "-H",
        "--header",
        "-q",
        "--jq",
        "-t",
        "--template",
        "-p",
        "--preview",
        "--cache",
    }
)
PUSH_OPTIONS_WITH_VALUE = frozenset({"-o", "--push-option", "--repo", "--receive-pack", "--exec"})
PUSH_EVERYTHING = ("--all", "--branches", "--mirror")
DEFAULT_REMOTE = "origin"
# Blocked where the guard cannot tie a write to origin's default.
WELL_KNOWN_DEFAULTS = ("main", "master", "develop", "trunk")
DEFAULT_PUSH_MODE = "simple"  # git's push.default when the config sets none
# push.default values that push to the branch's own name or upstream.
OWN_NAME_MODES = frozenset({DEFAULT_PUSH_MODE, "current"})
UPSTREAM_MODES = frozenset({"upstream", "tracking"})
NOTHING_MODE = "nothing"
# git reads other boolean config values as true or rejects them.
FALSE_VALUES = frozenset({"false", "no", "off", "0"})


@dataclass(frozen=True)
class ApiField:
    key: str
    value: str
    typed: bool  # -F or --field, whose value gh converts or reads from a file


@dataclass(frozen=True)
class ApiCall:
    endpoint: str
    method: str
    fields: tuple[ApiField, ...]
    reads_input: bool
    hostname: str  # the --hostname value, else ""


class LineState(NamedTuple):
    """What earlier commands in the line leave for a push."""

    branch: str | None  # None: the repo's current branch
    hidden_config: bool  # another command sets git config variables
    created_tag: bool  # a command creates a tag the repo does not hold yet


class GhLine(NamedTuple):
    """What the whole line may change for a gh call."""

    hosts: list[str | None]  # assigned GH_HOST values, None where unread
    repos: list[str | None]  # assigned GH_REPO values, None where unread
    moved: bool  # a command may change folder


class MergeCall(NamedTuple):
    targets: list[str | None]  # named repos and PR URLs
    switches: set[str]  # words gh reads as options, not as values


class Unread:
    """A request value the guard cannot read, such as a file."""


UNREAD = Unread()


def decide(hook: HookInput, repo: Path) -> str | None:
    if hook.kind is Kind.MCP:
        return mcp_reason(hook.tool_name, hook.tool_input, repo)

    commands = [found for found in shellscan.simple_commands(hook.command) if found.argv]
    # A GH_HOST or GH_REPO set in one command may reach gh in another.
    gh_line = GhLine(
        hosts=[value for found in commands for value in gh_host_values(found.argv)],
        repos=[
            value
            for found in commands
            for value in assigned_values(found.argv, GH_REPO_VARIABLE, "")
        ],
        moved=any(changes_folder(found.argv) for found in commands),
    )
    in_order = runs_in_order(hook.command)
    # A checkout that may not run before a push leaves either branch.
    branches: list[str | None] = [None]
    if not in_order:
        branches += [target for found in commands for target, _ in switches(found, repo)]
    written = [config_writes(found, repo) for found in commands]
    git_call_count = sum(1 for found in commands for _ in shellscan.git_calls(found))
    if git_call_count > 1 and any(
        not key or key.lower().partition(".")[0] in COMMAND_SECTIONS
        for keys in written
        for key in keys
    ):
        raise shellscan.UnreadableCommandError(UNREAD_CONFIG)
    config_set = [
        any(map(sets_git_config, found.argv)) or bool(keys)
        for found, keys in zip(commands, written, strict=True)
    ]
    created_tag = any(creates_tag(found, repo) for found in commands)
    for index, found in enumerate(commands):
        hidden = any(config_set[:index]) or any(config_set[index + 1 :])
        lines = (LineState(branch, hidden, created_tag) for branch in dict.fromkeys(branches))
        reasons = (push_reason(found, repo, line) for line in lines)
        reason = (
            rulesets_reason(found.argv)
            or gh_reason(found.argv, gh_line, repo)
            or next(filter(None, reasons), None)
        )
        if reason is not None:
            return reason
        if in_order:
            for target, in_repo in switches(found, repo):
                branches = [target] if in_repo else [*branches, target]
    return None


def runs_in_order(command: str) -> bool:
    """Return whether each command runs only once the last succeeded."""
    unquoted = QUOTED_TEXT.sub("", command)
    return ORDER_BREAKS.search(AMPERSAND_FORMS.sub("", unquoted)) is None


def creates_tag(command: shellscan.SimpleCommand, repo: Path) -> bool:
    """Return whether `command` may create a tag."""
    for call in shellscan.git_calls(command):
        if call.at is None or call.name is None:
            continue
        args = list(command.argv[call.at + 1 :])
        alias = git_alias(command, Subcommand(call.start, call.at, call.name), repo)
        if alias is None:
            words = [call.name, *args]
        elif alias.startswith(SHELL_ALIAS_MARK):
            words = alias.removeprefix(SHELL_ALIAS_MARK).split()
            if TAG_WRITING_COMMANDS & set(words):
                return True
            continue
        else:
            try:
                words = [*shlex.split(alias), *args]
            except ValueError:
                return True
        if writes_tag_ref(words):
            return True
    return False


def writes_tag_ref(words: list[str]) -> bool:
    name, *args = words
    # Option values count as names, which fails closed.
    named = [arg for arg in args if not arg.startswith("-")]
    match name:
        case "tag":
            return bool(named)
        case "update-ref":
            return "--stdin" in args or any(not ref.startswith(HEADS_PREFIX) for ref in named[:1])
    return False


def short_letters(arg: str) -> str:
    return arg[1:] if arg.startswith("-") and not arg.startswith("--") else ""


def sets_git_config(word: str) -> bool:
    # `export NAME` and `${NAME:=value}` set it with no `NAME=` word.
    return CONFIG_VARIABLE_PREFIX in word


def config_writes(
    command: shellscan.SimpleCommand, repo: Path, depth: int = ALIAS_DEPTH
) -> list[str]:
    """Return push-read keys `command` writes; "" is unreadable."""
    written: list[str] = []
    for call in shellscan.git_calls(command):
        if call.at is None or call.name is None:
            continue
        if call.name == "config":
            written += written_keys(command.argv[call.at + 1 :])
            continue
        subcommand = Subcommand(call.start, call.at, call.name)
        for found in alias_commands(command, subcommand, repo, depth):
            if config_writes(found, repo, depth - 1):
                raise shellscan.UnreadableCommandError(UNREAD_ALIAS_CONFIG)
    return written


def written_keys(args: tuple[str, ...]) -> list[str]:
    """Return push-read keys that `git config <args>` writes."""
    options = [arg for arg in args if arg.startswith("-")]
    if any(map(config_edits, options)):
        return [""]
    if not set(options) <= CONFIG_READ_OPTIONS | CONFIG_WRITE_OPTIONS | CONFIG_PLAIN_OPTIONS:
        return [unread_or_key(arg) for arg in args if reads_push(arg)]

    words = [arg for arg in args if not arg.startswith("-")]
    subcommand = words[0] if words[:1] and words[0] in CONFIG_SUBCOMMANDS else None
    names = words[1:] if subcommand else words
    if subcommand == "edit":
        return [""]
    writes = subcommand in CONFIG_WRITE_SUBCOMMANDS or CONFIG_WRITE_OPTIONS.intersection(options)
    # `git config <key>` with one word reads the key.
    reads = (
        subcommand in CONFIG_READ_SUBCOMMANDS
        or CONFIG_READ_OPTIONS.intersection(options)
        or (subcommand is None and len(names) == 1)
    )
    if reads and not writes:
        return []

    keys = names[:2] if subcommand == "rename-section" else names[:1]
    return [unread_or_key(key) for key in keys if reads_push(key)]


def config_edits(option: str) -> bool:
    if option.startswith("--"):
        return long_option(option.partition("=")[0], [CONFIG_EDIT])
    for letter in option[1:]:
        if letter in CONFIG_SHORT_WITH_VALUE:
            return False
        if letter == "e":
            return True
    return False


def reads_push(key: str) -> bool:
    section = key.lower().partition(".")[0]
    return unreadable_key(key) or section in PUSH_SECTIONS | COMMAND_SECTIONS


def unread_or_key(key: str) -> str:
    return "" if unreadable_key(key) else key


def unreadable_key(key: str) -> bool:
    return shell_builds(key) or bool(GLOB_MARKS.intersection(key))


def mcp_reason(tool_name: str, tool_input: Mapping[str, object], repo: Path) -> str | None:
    if any(marker in tool_name for marker in MCP_BLOCKED_MARKERS):
        return f"blocked {tool_name}: the owner sets branch protection"
    if MCP_REVIEW_MARKER in tool_name.lower() and approves_input(tool_input):
        return APPROVAL_REASON
    merge_reason = mcp_merge_reason(tool_name, tool_input)
    if merge_reason:
        return merge_reason
    if tool_name.rpartition("__")[2] not in MCP_BRANCH_TOOLS:
        return None

    branch = tool_input.get("branch")
    owner, name = tool_input.get("owner"), tool_input.get("repo")
    slug = f"{owner}/{name}" if isinstance(owner, str) and isinstance(name, str) else ""
    if not isinstance(branch, str) or branch.removeprefix(HEADS_PREFIX) in (
        "",
        *protected_branches(repo, slug_remote(slug, repo)),
    ):
        return f"blocked {tool_name} without a feature branch"
    return None


def approves_input(tool_input: Mapping[str, object]) -> bool:
    # GitHub's tools send event=APPROVE, Linear's decision=approved.
    decision = str(tool_input.get("decision", "")).lower()
    return is_approve(str(tool_input.get("event", ""))) or decision.startswith("approve")


def mcp_merge_reason(tool_name: str, tool_input: Mapping[str, object]) -> str | None:
    # An MCP tool may name no repo, so every owner's repo is blocked.
    tool = tool_name.rpartition("__")[2].lower().replace("_", "").replace("-", "")
    if "automerge" in tool:
        disarms = "disable" in tool or tool_input.get("enabled") is False
        return None if disarms else AUTO_MERGE_REASON
    if MCP_MERGE_TOOL.fullmatch(tool):
        return f"blocked {tool_name}: merge from the shell with {MERGE_ONCE_ALLOWED}"
    return None


def names_rulesets(word: str) -> bool:
    return Path(word).name.lower() == RULESETS_SCRIPT or bool(RULESETS_WORD.fullmatch(word))


def rulesets_reason(argv: tuple[str, ...]) -> str | None:
    named = next((at for at, word in enumerate(argv) if names_rulesets(word)), None)
    if named is None:
        return None
    # Any launcher may run it; argparse takes any prefix of --apply.
    if any(long_option(arg, ("--apply",)) for arg in argv[named + 1 :]):
        return RULESETS_REASON

    # An unread word blocks only where the script is known to run.
    args = rulesets_args(argv)
    if args is None:
        return None
    # xargs adds words the guard never sees.
    adds_words = "xargs" in map(shellscan.command_name, argv)
    return RULESETS_UNREAD_REASON if adds_words or any(map(shell_builds, args)) else None


def rulesets_args(argv: tuple[str, ...]) -> tuple[str, ...] | None:
    """Return the words a run of rulesets.py gets, or None."""
    for at in scripts.command_words(argv):
        name = shellscan.command_name(argv[at])
        args = None
        if name == RULESETS_SCRIPT:
            args = argv[at + 1 :]
        # A built command word, such as "$PY", may name Python.
        elif PYTHON.fullmatch(name) or shell_builds(argv[at]):
            args = python_rulesets_args(argv[at + 1 :])
        elif name in TOOL_RUNNERS:
            args = rulesets_args(tool_command(argv[at + 1 :]))
        if args is not None:
            return args
    return None


def python_rulesets_args(words: tuple[str, ...]) -> tuple[str, ...] | None:
    remaining = enumerate(words)
    for at, word in remaining:
        if not word.startswith("-"):
            if Path(word).name.lower() == RULESETS_SCRIPT:
                return words[at + 1 :]
            # A built word, such as $OPTS, may hold options only.
            if shell_builds(word):
                continue
            return None
        if word.startswith("--"):
            continue
        for index, letter in enumerate(word[1:], start=2):
            if letter in PYTHON_LETTERS_WITH_VALUE:
                value = word[index:]
                if not value:
                    at, value = next(remaining, (at, ""))
                if letter == "m" and value not in PYTHON_SCRIPT_RUNNERS:
                    return words[at + 1 :] if value in RULESETS_MODULES else None
                if letter == "c":
                    return None
                break
    return None


def tool_command(words: tuple[str, ...]) -> tuple[str, ...]:
    """Return the command `uv run` and the like run from `words`."""
    if "--" in words:
        end = words.index("--")
        if not any(map(names_rulesets, words[:end])):
            return words[end + 1 :]

    remaining = enumerate(words)
    for at, word in remaining:
        if word in ("-m", "--module"):
            return ("python", "-m", *words[at + 1 :])
        if word in TOOL_RUNNER_OPTIONS_WITH_VALUE:
            next(remaining, None)
        # A word with @ names a tool version, as `mise exec` takes it.
        elif not (word.startswith("-") or "@" in word or word in TOOL_RUNNER_VERBS):
            return words[at:]
    return ()


def changes_folder(argv: tuple[str, ...]) -> bool:
    names = {shellscan.command_name(word) for word in argv}
    env_moves = "env" in names and any(word.startswith(("-C", "--chdir")) for word in argv)
    return bool(FOLDER_CHANGES & names) or env_moves


def parse_merge(args: Iterable[str]) -> MergeCall:
    """Return the repos and switches a `gh pr merge` names."""
    call = MergeCall([], set())
    remaining = iter(args)
    for arg in remaining:
        if arg.startswith("--"):
            name, equals, value = arg.partition("=")
            if name not in MERGE_LONG_WITH_VALUE:
                call.switches.add(arg)
                continue
            value = value if equals else next(remaining, "")
            call.targets.extend([value] if name == "--repo" else [])
        elif arg.startswith("-"):
            for index, letter in enumerate(arg[1:], start=2):
                if letter in MERGE_SHORT_WITH_VALUE:
                    value = arg[index:].removeprefix("=") or next(remaining, "")
                    call.targets.extend([value] if letter == "R" else [])
                    break
                if arg[index:].startswith("="):
                    call.switches.add(f"-{letter}{arg[index:]}")
                    break
                call.switches.add(f"-{letter}")
        elif "://" in arg:
            call.targets.append(arg)
    return call


def merges_nothing(switches: set[str]) -> bool:
    for forms in MERGES_NOTHING:
        valued = tuple(f"{flag}=" for flag in forms)
        if not switches.isdisjoint(forms) and not any(s.startswith(valued) for s in switches):
            return True
    return False


def merges_for_owner(args: Iterable[str], line: GhLine, repo: Path) -> bool:
    call = parse_merge(args)
    return not merges_nothing(call.switches) and reaches_owner(call.targets, line, repo)


def reaches_owner(targets: list[str | None], line: GhLine, repo: Path) -> bool:
    """Return whether gh may act on a repo of the owner's.

    With no named target, gh picks the current repo or GH_REPO.
    """
    app = agent_app.load(os.environ)
    if app is None:
        return False

    if not targets:
        named = os.environ.get(GH_REPO_VARIABLE)
        targets = [*line.repos, *([named] if named else []), *remote_urls(repo)]
        if line.moved or not targets:
            return True
    owners = {repo_owner(target) for target in targets}
    # An owner the guard cannot read may be the owner.
    return None in owners or app.owner.lower() in owners


def repo_owner(location: str | None) -> str | None:
    """Return the owner in a URL or [HOST/]OWNER/REPO, else None."""
    if location is None or shell_builds(location):
        return None

    is_url = "://" in location
    path = urlsplit(location).path if is_url else location.rpartition(":")[2]
    parts = path.strip("/").removesuffix(".git").split("/")
    if len(parts) < 2:
        return None
    return parts[0 if is_url else -2].lower()


def remote_urls(repo: Path) -> list[str]:
    listed = git_output(repo, "remote", "-v").splitlines()
    return [line.split()[1] for line in listed if len(line.split()) > 1]


def merge_path_targets(path: str) -> list[str | None]:
    parts = path.split("/")
    if parts[0] != "repos":
        return [None]
    return [] if parts[1] in OWNER_PLACEHOLDERS else [f"{parts[1]}/{parts[2]}"]


def gh_reason(argv: tuple[str, ...], line: GhLine, repo: Path) -> str | None:
    names = [shellscan.command_name(word) for word in argv]
    if "gh" not in names:
        return None

    at = names.index("gh")
    args = argv[at + 1 :]
    words = positional(args, GH_OPTIONS_WITH_VALUE)
    match words[:2]:
        case ["pr", "merge"] if any(arg.partition("=")[0] == "--admin" for arg in args):
            return "blocked gh pr merge --admin, which skips branch protection"
        case ["pr", "merge"] if any("--auto" in option_names(arg) for arg in args):
            return AUTO_MERGE_REASON
        case ["pr", "merge"] if merges_for_owner(args, line, repo):
            return MERGE_REASON
        case ["pr", "review"] if any(APPROVE_OPTIONS & set(option_names(arg)) for arg in args):
            return APPROVAL_REASON
        case ["release", subcommand] if subcommand not in RELEASE_READS:
            return TAG_WRITE_REASON
        case ["secret" | "variable" as group, subcommand] if (
            subcommand not in GH_SETTING_READS[group]
        ):
            return SETTINGS_WRITE_REASON
        case ["alias", "set" | "import"]:
            return "blocked a gh alias, which can hide a command this guard blocks"
        case ["repo", "edit"] if any(option_names(arg) == ["--default-branch"] for arg in args):
            return "blocked a default-branch change: the owner sets it"
        case ["repo", subcommand] if subcommand in GH_REPO_SETTING_WRITES:
            return SETTINGS_WRITE_REASON
        case ["repo", "deploy-key"] if not DEPLOY_KEY_READS.issuperset(words[2:3]):
            return SETTINGS_WRITE_REASON
        case ["api", *_]:
            call = parse_api(args[args.index("api") + 1 :])
            return api_reason(call, request_hosts(call, argv[:at], line.hosts), line, repo)
    return None


def gh_host_values(words: Iterable[str]) -> list[str | None]:
    # gh reads an empty GH_HOST as unset.
    return assigned_values(words, GH_HOST_VARIABLE, DEFAULT_GH_HOST)


def assigned_values(words: Iterable[str], variable: str, empty: str) -> list[str | None]:
    """Return each value `words` assign to `variable`, None if unread.

    `empty` stands in for an empty value; "" leaves it out.
    """
    values: list[str | None] = []
    for word in words:
        name, equals, value = word.partition("=")
        if name == f"{variable}+":
            values.append(None)
        elif name == variable and equals:
            unread = any(marker in value for marker in SHELL_BUILT_MARKERS)
            if unread or value or empty:
                values.append(None if unread else value or empty)
    return values


def request_hosts(
    call: ApiCall, prefix: Iterable[str], assigned: Iterable[str | None]
) -> frozenset[str | None]:
    """Return every host gh may send a relative-path `call` to."""
    if call.hostname:
        return frozenset({call.hostname})

    named = gh_host_values(prefix)
    if named:
        return frozenset({named[-1]})
    # An assignment elsewhere in the command may or may not reach gh.
    return frozenset({DEFAULT_GH_HOST, *assigned})


def api_reason(
    call: ApiCall, hosts: frozenset[str | None], line: GhLine, repo: Path
) -> str | None:
    endpoint = api_path(call.endpoint)
    # A built field name may be event, default_branch or a variable.
    if (call.method != "GET" or is_graphql(endpoint)) and not all(
        GH_FIELD_KEY.fullmatch(field.key) for field in call.fields
    ):
        return "blocked an API write whose field name the shell builds: write the name out"
    if is_graphql(endpoint):
        return graphql_reason(call, reaches_origin_host(endpoint, hosts, repo), line, repo)
    if call.method == "GET":
        return None

    path = rest_path(endpoint)
    if path is None:
        return "blocked an API write to a URL with no GitHub REST prefix: pass the path alone"
    if path.endswith("/merges"):
        return "blocked a branch merge through the REST API: merge a PR instead"
    if MERGE_PATH.fullmatch(path) and reaches_owner(merge_path_targets(path), line, repo):
        return MERGE_REASON
    if REVIEWS_PATH.search(path) and (call.reads_input or any(map(approves_field, call.fields))):
        return APPROVAL_REASON
    if any(marker in path for marker in REST_BLOCKED):
        return "blocked a branch-protection or ruleset write: the owner sets them"
    if writes_tag(path, call):
        return TAG_WRITE_REASON
    if any(field.key == "default_branch" for field in call.fields) or (
        call.reads_input and is_repo_root(path)
    ):
        return "blocked a possible default-branch change: the owner sets it"
    if builds_repo_path(path):
        return BUILT_PATH_REASON
    if writes_settings(path):
        return SETTINGS_WRITE_REASON
    if writes_default_branch(path, call, repo, reaches_origin_host(endpoint, hosts, repo)):
        return "blocked a write to the default branch through the API: open a PR instead"
    return None


def api_path(endpoint: str) -> str:
    # Neither a query string nor a fragment, which gh drops, is
    # part of the path.
    return re.split(r"[?#]", endpoint.lower(), maxsplit=1)[0].strip("/")


def rest_path(endpoint: str) -> str | None:
    """Return the REST path gh's request reaches, else None."""
    if "://" not in endpoint:
        return endpoint

    # gh sends a full URL unchanged, whatever its host.
    url = urlsplit(endpoint)
    url_path = url.path.strip("/")
    if url_path.startswith(GHES_REST_PREFIX):
        return url_path.removeprefix(GHES_REST_PREFIX).strip("/")
    if (url.hostname or "").startswith(REST_HOST_PREFIX):
        return url_path
    return None


def reaches_origin_host(endpoint: str, hosts: frozenset[str | None], repo: Path) -> bool:
    """Return whether gh sends `endpoint` to origin's API host.

    `hosts` are the hosts gh may send a relative path to.
    """
    origin = origin_rest_prefix(repo)
    host, path_prefix = origin
    if not host:
        return False
    if "://" not in endpoint:
        return all(name is not None and rest_prefix(name) == origin for name in hosts)

    url = urlsplit(endpoint)
    url_path = url.path.strip("/")
    if is_graphql(endpoint):
        reaches_path = url_path == (GHES_GRAPHQL_PATH if path_prefix else GRAPHQL_ENDPOINT)
    else:
        reaches_path = f"{url_path}/".startswith(path_prefix)
    # A port, even 443, is not part of gh's prefix.
    return url.netloc.rpartition("@")[2] == host and reaches_path


def origin_rest_prefix(repo: Path) -> tuple[str, str]:
    """Return the host and path prefix of gh's REST URL for origin."""
    url = origin_url(repo)
    # A URL with a scheme, else git's [user@]host:path form.
    netloc = urlsplit(url).netloc if "://" in url else url.partition(":")[0]
    # gh drops a www. prefix from a remote's host.
    return rest_prefix(netloc.rpartition("@")[2].partition(":")[0].removeprefix("www."))


def rest_prefix(host: str) -> tuple[str, str]:
    """Return the host and path prefix of gh's REST URL for `host`."""
    host = host.lower()
    serves_api_host = host != GARAGE_HOST and (
        f".{host}".endswith(API_HOST_SUFFIXES) or host.endswith(TENANCY_SUFFIX)
    )
    if serves_api_host:
        return f"{REST_HOST_PREFIX}{host}", ""
    return host, GHES_REST_PREFIX


def is_graphql(path: str) -> bool:
    if "://" not in path:
        return path == GRAPHQL_ENDPOINT
    # gh's GraphQL paths on any host or port; GHES uses /api/graphql.
    url_path = urlsplit(path).path.strip("/")
    return url_path in {GRAPHQL_ENDPOINT, GHES_GRAPHQL_PATH}


def is_repo_root(path: str) -> bool:
    match path.split("/"):
        case ["repos", _, _] | ["repositories", _]:
            return True
    return False


def settings_parts(path: str) -> list[str]:
    parts = path.split("/")
    # Past a repo's contents or git segment, a path names a file or ref.
    match parts:
        case ["repos", _, _, "contents" | "git", *_]:
            return parts[:3]
        case ["repositories", _, "contents" | "git", *_]:
            return parts[:2]
    return parts


def builds_repo_path(path: str) -> bool:
    """Return whether the shell builds a repo or path segment."""
    parts = settings_parts(path)
    return parts[0] in REPO_PATH_ROOTS and any(map(shell_builds, parts))


def writes_settings(path: str) -> bool:
    parts = settings_parts(path)
    segments = set(parts)
    match parts:
        case ["repos", _, _, *below] | ["repositories", _, *below]:
            pass
        case _:
            below = []
    return (
        is_repo_root(path)
        or bool(SETTINGS_SEGMENTS & segments)
        or segments >= TEAM_REPO_SEGMENTS
        or bool(REPO_SETTINGS_SEGMENTS.intersection(below[:1]))
        or below[:2] == ACTIONS_PERMISSIONS
    )


def writes_tag(path: str, call: ApiCall) -> bool:
    if TAG_REFS_PATH in path:
        return True
    if RELEASES_PATH.fullmatch(path):
        return not path.endswith(RELEASE_NOTES_SUFFIX)
    if not REFS_PATH.fullmatch(path):
        return False

    refs = [field_value(field) for field in call.fields if field.key == "ref"]
    # With --input, gh sends fields as query parameters, not the body.
    if call.reads_input or not refs:
        return True
    return names_tag_ref(refs[-1])


def names_tag_ref(ref: object) -> bool:
    """Return whether `ref` names a tag, or the guard cannot read it."""
    return (
        not isinstance(ref, str) or shell_builds(ref) or ref.lower().startswith(TAG_REF_PREFIXES)
    )


def writes_default_branch(path: str, call: ApiCall, repo: Path, origin_host: bool) -> bool:
    parts = path.split("/")
    # On another host, owner/repo names another repo.
    slug = "/".join(parts[1:3]) if parts[0] == "repos" and origin_host else ""
    protected = [branch.lower() for branch in protected_branches(repo, slug_remote(slug, repo))]
    if any(path.endswith(f"/git/refs/heads/{branch}") for branch in protected):
        return True
    if "/contents/" not in path:
        return False

    branches = [field.value for field in call.fields if field.key == "branch"]
    # With --input, gh sends fields as query parameters, not the body.
    if call.reads_input or not branches:
        return True
    return branches[-1].removeprefix(HEADS_PREFIX).lower() in protected


def graphql_reason(call: ApiCall, origin_host: bool, line: GhLine, repo: Path) -> str | None:
    queries = [field for field in call.fields if field.key == "query"]
    if call.reads_input or any(field.typed and field.value.startswith("@") for field in queries):
        return "blocked a GraphQL call whose query is in a file the guard cannot read"

    body = request_body(call.fields)
    query = body.get("query", "")
    if not isinstance(query, str):
        return unread_query_reason("a typed -F value or gh placeholder")
    try:
        fields = graphqlscan.mutation_fields(query)
    except graphqlscan.UnreadableQueryError as error:
        return unread_query_reason(str(error))

    variables = graphql_variables(call.endpoint, body)
    for field in fields:
        # A mutation names the PR by id, so the current repo decides.
        if field.name in GRAPHQL_MERGES and reaches_owner([], line, repo):
            return MERGE_REASON
        reason = mutation_reason(field, variables, origin_host, repo)
        if reason is not None:
            return reason
    return None


def unread_query_reason(construct: str) -> str:
    return f"blocked a GraphQL query the guard cannot read ({construct}): pass the query with -f"


def mutation_reason(
    field: graphqlscan.Field, variables: Mapping[str, object], origin_host: bool, repo: Path
) -> str | None:
    name = field.name.lower()
    if any(marker in name for marker in GRAPHQL_PROTECTION):
        return f"blocked {field.name}: the owner sets branch protection and rulesets"
    if any(marker in name for marker in GRAPHQL_BRANCH_WRITES):
        return f"blocked {field.name}, which can change the default branch: open a PR instead"
    if field.name == GRAPHQL_AUTO_MERGE:
        return AUTO_MERGE_REASON
    if field.name in GRAPHQL_REVIEWS and approves(
        resolve(field.arguments.get("input"), variables)
    ):
        return APPROVAL_REASON
    if field.name == GRAPHQL_CREATE_REF:
        ref_input = resolve(field.arguments.get("input"), variables)
        name = ref_input.get("name") if isinstance(ref_input, dict) else None
        return TAG_WRITE_REASON if names_tag_ref(name) else None
    if name.startswith(GRAPHQL_REPO_SETTINGS) or GRAPHQL_ENVIRONMENT in name:
        return SETTINGS_WRITE_REASON
    if field.name == GRAPHQL_COMMIT:
        commit_input = resolve(field.arguments.get("input"), variables)
        return commit_reason(commit_input, origin_host, repo)
    return None


def approves(review_input: object) -> bool:
    """Return whether a review input approves, or may."""
    if not isinstance(review_input, dict):
        return True

    event = review_input.get("event")
    if isinstance(event, graphqlscan.Opaque):
        event = event.text
    return event is not None and (not isinstance(event, str) or is_approve(event))


def is_approve(event: str) -> bool:
    """Return whether `event` approves, or the guard cannot read it."""
    shell_built = "$" in event or "`" in event or event.startswith("@")
    return shell_built or event.strip().upper() == APPROVE_EVENT


def approves_field(field: ApiField) -> bool:
    return field.key == "event" and is_approve(field.value)


def commit_reason(commit_input: object, origin_host: bool, repo: Path) -> str | None:
    branch = commit_input.get("branch") if isinstance(commit_input, dict) else None
    if (
        not isinstance(branch, dict)
        or "id" in branch
        or not isinstance(branch.get("branchName"), str)
    ):
        return (
            f"blocked a {GRAPHQL_COMMIT} whose branch the guard cannot read:"
            " pass branchName and repositoryNameWithOwner with -f"
        )

    name = branch["branchName"].removeprefix(HEADS_PREFIX)
    slug = branch.get("repositoryNameWithOwner")
    # On another host, owner/repo names another repo.
    remote = slug_remote(slug, repo) if isinstance(slug, str) and origin_host else None
    if name.lower() in (default.lower() for default in protected_branches(repo, remote)):
        return f"blocked a {GRAPHQL_COMMIT} to the default branch {name}: open a PR instead"
    return None


def resolve(value: object, variables: Mapping[str, object]) -> object:
    """Return `value` with its variables replaced by what gh sends."""
    match value:
        case graphqlscan.Variable(name):
            return variables.get(name, UNREAD)
        case dict():
            return {key: resolve(item, variables) for key, item in value.items()}
        case list():
            return [resolve(item, variables) for item in value]
    return value


def graphql_variables(endpoint: str, body: Mapping[str, object]) -> Mapping[str, object]:
    if endpoint == GRAPHQL_ENDPOINT:
        return {key: value for key, value in body.items() if key not in GRAPHQL_TOP_LEVEL}

    # On any other path, gh sends the fields as the request body.
    variables = body.get("variables")
    return variables if isinstance(variables, dict) else {}


def request_body(fields: Iterable[ApiField]) -> dict[str, object]:
    """Return the JSON body gh builds from `fields`."""
    body: dict[str, object] = {}
    # gh adds every -f field before any -F field.
    for field in sorted(fields, key=lambda field: field.typed):
        path = key_path(field.key)
        if "" in path:  # an array, which the guard does not follow
            body[path[0]] = UNREAD
            continue

        target = body
        for key in path[:-1]:
            nested = target.setdefault(key, {})
            target = nested if isinstance(nested, dict) else {}
        target[path[-1]] = field_value(field)
    return body


def key_path(key: str) -> list[str]:
    """Split a key such as `input[branch][branchName]` as gh does."""
    path, start = [], 0
    for index, char in enumerate(key):
        match char:
            case "[":
                if start == 0:
                    path.append(key[:index])
                start = index + 1
            case "]":
                path.append(key[start:index])
    return path if start else [key]


def field_value(field: ApiField) -> object:
    """Return the value gh sends for `field`, or UNREAD."""
    if not field.typed:
        return field.value
    if field.value.startswith("@") or GH_PLACEHOLDER.search(field.value):
        return UNREAD
    if field.value in TYPED_CONSTANTS:
        return TYPED_CONSTANTS[field.value]
    try:
        return int(field.value)
    except ValueError:
        return field.value


def parse_api(args: tuple[str, ...]) -> ApiCall:
    endpoint, method, hostname, fields, reads_input = "", "", "", [], False

    remaining = iter(args)
    for arg in remaining:
        for name, value in options(arg):
            match name:
                case "-X" | "--method":
                    method = value if value is not None else next(remaining, "")
                case "--hostname":
                    hostname = value if value is not None else next(remaining, "")
                case _ if name in API_FIELD_OPTIONS:
                    field = value if value is not None else next(remaining, "")
                    key, _, raw = field.partition("=")
                    fields.append(ApiField(key, raw, name in TYPED_FIELD_OPTIONS))
                case "--input":
                    reads_input = True
                    if value is None:
                        next(remaining, None)
                case _ if name in API_OPTIONS_WITH_VALUE and value is None:
                    next(remaining, None)
                case _ if not name.startswith("-"):
                    endpoint = name

    # gh switches to POST when a request carries parameters or a body.
    implied = "POST" if fields or reads_input else "GET"
    # gh uppercases the method before it sends the request.
    return ApiCall(endpoint, (method or implied).upper(), tuple(fields), reads_input, hostname)


def options(arg: str) -> list[tuple[str, str | None]]:
    if arg.startswith("--"):
        name, equals, value = arg.partition("=")
        return [(name, value if equals else None)]
    if not arg.startswith("-") or len(arg) == 1:
        return [(arg, None)]

    found: list[tuple[str, str | None]] = []
    for index, letter in enumerate(arg[1:], start=2):
        name = f"-{letter}"
        if name in API_SHORT_WITH_VALUE:
            found.append((name, arg[index:].removeprefix("=") or None))
            break
        found.append((name, None))
    return found


def option_names(arg: str) -> list[str]:
    return [name for name, _ in options(arg)]


def push_reason(
    command: shellscan.SimpleCommand, repo: Path, line: LineState, depth: int = ALIAS_DEPTH
) -> str | None:
    for call in shellscan.git_calls(command):
        if call.at is not None and call.name is not None:
            reason = call_reason(
                command, Subcommand(call.start, call.at, call.name), repo, line, depth
            )
            if reason:
                return reason
    return None


class Subcommand(NamedTuple):
    """A git call whose subcommand the guard found."""

    start: int
    at: int
    name: str


def call_reason(
    command: shellscan.SimpleCommand,
    call: Subcommand,
    repo: Path,
    line: LineState,
    depth: int,
) -> str | None:
    if call.name in PUSH_COMMANDS:
        return one_push_reason(command, call.start, call.at, repo, line)

    found_commands = alias_commands(command, call, repo, depth)
    # A `!` alias may check out a branch before its own push.
    branches = [line.branch]
    branches += [target for found in found_commands for target, _ in switches(found, repo, depth)]
    reasons = (
        push_reason(found, repo, line._replace(branch=branch), depth - 1)
        for found in found_commands
        for branch in dict.fromkeys(branches)
    )
    return next(filter(None, reasons), None)


def alias_commands(
    command: shellscan.SimpleCommand, call: Subcommand, repo: Path, depth: int
) -> list[shellscan.SimpleCommand]:
    """Return the commands a git alias call runs, if it is one."""
    alias = git_alias(command, call, repo)
    if alias is None:
        return []
    if depth == 0:
        raise shellscan.UnreadableCommandError(UNREAD_ALIAS)
    argv = command.argv
    if alias.startswith(SHELL_ALIAS_MARK):
        if ALIAS_ARGUMENTS.search(alias):
            raise shellscan.UnreadableCommandError(UNREAD_ALIAS)
        script = f"{alias.removeprefix(SHELL_ALIAS_MARK)} {shlex.join(argv[call.at + 1 :])}"
        return [found for found in shellscan.simple_commands(script) if found.argv]

    try:
        words = shlex.split(alias)
    except ValueError as error:
        raise shellscan.UnreadableCommandError(UNREAD_ALIAS) from error
    return [command._replace(argv=(*argv[: call.at], *words, *argv[call.at + 1 :]))]


def git_alias(command: shellscan.SimpleCommand, call: Subcommand, repo: Path) -> str | None:
    target_repo = repo_of(command.argv[call.start :], repo)
    config = effective_config(command.argv, call.start, call.at, target_repo)
    values = config.get(f"{ALIAS_SECTION}.{call.name.lower()}")
    return values[-1] if values else None


def switches(
    command: shellscan.SimpleCommand, repo: Path, depth: int = ALIAS_DEPTH
) -> Iterator[tuple[str, bool]]:
    """Yield each branch `command` checks out, and if surely in `repo`.

    The branch is "" when the guard cannot tell which it is.
    """
    for call in shellscan.git_calls(command):
        if call.at is None or call.name is None:
            continue
        if call.name not in SWITCH_COMMANDS:
            subcommand = Subcommand(call.start, call.at, call.name)
            # A `!` alias is a script whose checkouts may not all run.
            script = (git_alias(command, subcommand, repo) or "").startswith(SHELL_ALIAS_MARK)
            for found in alias_commands(command, subcommand, repo, depth):
                for target, in_repo in switches(found, repo, depth - 1):
                    yield target, in_repo and not script
            continue
        target = switch_target(call.name, command.argv[call.at + 1 :], repo)
        if target is not None:
            before = command.argv[: call.at]
            yield target, not any(w == "-C" or w.startswith(OTHER_REPO_OPTIONS) for w in before)


def switch_target(name: str, args: Iterable[str], repo: Path) -> str | None:
    """Return the branch a checkout or switch moves to, else None."""
    words: list[str] = []
    unnamed = False
    remaining = iter(args)
    for arg in remaining:
        if arg == "-" or not arg.startswith("-"):
            words.append(arg)
        elif arg == "--":
            # After `--`, checkout reads paths; switch reads its branch.
            if name == "checkout" and next(remaining, None) is not None:
                return None
        elif arg.startswith("--"):
            option, equals, value = arg.partition("=")
            if long_option(option, CREATE_OPTIONS):
                return branch_name(value if equals else next(remaining, ""))
            if name == "checkout" and long_option(option, PATCH_OPTION):
                return None
            if long_option(option, SWITCH_OPTIONS_WITH_VALUE) and not equals:
                next(remaining, None)
            unnamed = unnamed or long_option(option, UNNAMED_TARGET_OPTIONS)
        else:
            for index, letter in enumerate(arg[1:], start=2):
                if name == "checkout" and letter == PATCH_LETTER:
                    return None
                if letter in CREATE_LETTERS:
                    return branch_name(arg[index:] or next(remaining, ""))
                unnamed = unnamed or letter in UNNAMED_TARGET_LETTERS

    if unnamed:
        return ""
    if name == "switch":
        return branch_name(words[0]) if words else None
    # checkout restores paths, from a commit when it names one first.
    if len(words) != 1:
        return None
    if git_output(repo, "rev-parse", "--verify", "--quiet", f"{HEADS_PREFIX}{words[0]}"):
        return words[0]
    return None if (repo / words[0]).exists() else ""


def branch_name(word: str) -> str:
    return "" if shell_builds(word) or word.startswith(EARLIER_BRANCH_MARKS) else word


def long_option(arg: str, names: Iterable[str]) -> bool:
    # git accepts any unambiguous prefix of a long option.
    return len(arg) > 2 and arg.startswith("--") and any(name.startswith(arg) for name in names)


def effective_config(
    argv: tuple[str, ...], start: int, at: int, repo: Path
) -> dict[str, list[str]]:
    """Return the repo config plus `-c` and `GIT_CONFIG_*` settings."""
    config = git_config(repo)
    overrides = [*env_config(argv[:start]), *option_config(argv[start + 1 : at])]
    if not overrides:
        return config

    merged = {key: list(values) for key, values in config.items()}
    for key, value in overrides:
        merged.setdefault(config_key(key), []).append(value)
    return merged


def env_config(words: Iterable[str]) -> list[tuple[str, str]]:
    assigned = dict(
        match.groups() for match in map(shellscan.ASSIGNMENT.fullmatch, words) if match
    )
    count = assigned.get(CONFIG_COUNT_VARIABLE, "").strip()
    if not count.isdigit():
        return []

    pairs = range(min(int(count), MAX_ENV_CONFIG))
    return [
        (assigned.get(f"GIT_CONFIG_KEY_{at}", ""), assigned.get(f"GIT_CONFIG_VALUE_{at}", ""))
        for at in pairs
    ]


def option_config(words: Iterable[str]) -> list[tuple[str, str]]:
    pairs = []
    remaining = iter(words)
    for word in remaining:
        if word == "-c":
            key, equals, value = next(remaining, "").partition("=")
            # git reads `-c name` with no value as true.
            pairs.append((key, value if equals else "true"))
        elif word == "--config-env" or word.startswith("--config-env="):
            spec = next(remaining, "") if word == "--config-env" else word.partition("=")[2]
            key, _, variable = spec.rpartition("=")
            pairs.append((key, f"${variable}"))
        elif word in shellscan.GIT_OPTIONS_WITH_VALUE:
            next(remaining, None)
    return pairs


def config_key(key: str) -> str:
    # git ignores case in a key's section and name, not its subsection.
    section, _, rest = key.partition(".")
    subsection, dot, name = rest.rpartition(".")
    return f"{section.lower()}.{subsection}{dot}{name.lower()}" if rest else key.lower()


def hides_config(argv: tuple[str, ...], start: int, at: int) -> bool:
    """Return whether the push reads config the guard cannot read."""
    prefix = argv[:start]
    assigned = dict(
        match.groups() for match in map(shellscan.ASSIGNMENT.fullmatch, prefix) if match
    )
    if any(
        name.startswith(CONFIG_VARIABLE_PREFIX) and not ENV_CONFIG_VARIABLE.fullmatch(name)
        for name in assigned
    ):
        return True
    count = assigned.get(CONFIG_COUNT_VARIABLE)
    if count is not None and not count.strip().isdigit():
        return True

    overrides = [*env_config(prefix), *option_config(argv[start + 1 : at])]
    return any(
        config_key(key).startswith(INCLUDE_SECTIONS)
        or shell_builds(key)
        or (config_key(key).startswith(PUSH_CONFIG_SECTIONS) and shell_builds(value))
        for key, value in overrides
    )


def one_push_reason(
    command: shellscan.SimpleCommand, start: int, at: int, repo: Path, line: LineState
) -> str | None:
    argv = command.argv
    target_repo = repo_of(argv[start:], repo)
    args = argv[at + 1 :]
    words = positional(args, PUSH_OPTIONS_WITH_VALUE)
    config = effective_config(argv, start, at, target_repo)
    current = current_branch(target_repo) if line.branch is None else line.branch
    remote = push_remote(words[:1] or repo_options(args), config, current)
    mirrors = config.get(f"remote.{remote}.mirror", ["false"])[-1].lower() not in FALSE_VALUES
    if mirrors or any(pushes_every_branch(arg) for arg in args):
        return "blocked a push of every branch, which includes the default branch"

    protected = protected_branches(target_repo, remote)
    targets = push_targets(remote, words[1:], config, current)
    for target in targets:
        # An empty or glob destination can match the default branch.
        if target in ("", *protected) or "*" in target:
            default = target if target in protected else protected[0]
            return f"blocked a push that can reach the default branch {default}: open a PR instead"

    refspecs = [*words[1:], *config.get(f"remote.{remote}.push", ())]
    if line.created_tag or pushes_tags(args, refspecs, target_repo):
        return TAG_WRITE_REASON
    if follows_tags(config) and NO_FOLLOW_TAGS not in args:
        return FOLLOW_TAGS_REASON
    if may_rewrite_remote_tag(args, refspecs, remote, target_repo):
        return REMOTE_TAG_REASON
    if hides_destination(command, at, words, args):
        return UNKNOWN_TARGET_REASON
    if not (line.hidden_config or hides_config(argv, start, at)):
        return None
    # remote.<name>.push maps a push with no destination.
    if not words[1:] or any(":" not in refspec for refspec in words[1:]):
        return UNKNOWN_TARGET_REASON
    # push.followTags adds tags to any push.
    return None if NO_FOLLOW_TAGS in args else HIDDEN_TAG_CONFIG_REASON


def pushes_tags(args: Iterable[str], refspecs: Iterable[str], repo: Path) -> bool:
    if any(long_option(arg, TAG_PUSH_OPTIONS) for arg in args):
        return True
    return any(refspec == TAG_KEYWORD or names_tag(refspec, repo) for refspec in refspecs)


def follows_tags(config: Mapping[str, list[str]]) -> bool:
    return config.get(FOLLOW_TAGS_KEY, ["false"])[-1].lower() not in FALSE_VALUES


def may_rewrite_remote_tag(
    args: Iterable[str], refspecs: Iterable[str], remote: str, repo: Path
) -> bool:
    """Return whether a delete or forced push may hit a remote tag.

    git matches a short destination against the remote's refs, which
    the guard cannot list, so only a remote-tracking branch proves it.
    """
    args = list(args)
    names = [arg.partition("=")[0] for arg in args]
    deletes = any(long_option(name, DELETE_OPTION) or "d" in short_letters(name) for name in names)
    forced = any(long_option(name, FORCE_OPTIONS) or "f" in short_letters(name) for name in names)
    for refspec in refspecs:
        source, colon, target = refspec.removeprefix("+").rpartition(":")
        overwrites = colon and (not source or forced or refspec.startswith("+"))
        if not (deletes or overwrites) or target.startswith("refs/"):
            continue
        if not git_output(
            repo, "rev-parse", "--verify", "--quiet", f"refs/remotes/{remote}/{target}"
        ):
            return True
    return False


def names_tag(refspec: str, repo: Path) -> bool:
    """Return whether either side of `refspec` names a tag."""
    sides = [side for side in refspec.lstrip("+").split(":") if side]
    if any(side.lower().startswith(TAG_REF_PREFIXES) for side in sides):
        return True
    # git resolves a short name to a tag before a branch.
    return any(
        git_output(repo, "rev-parse", "--verify", "--quiet", f"refs/tags/{side}")
        for side in sides
        if side not in ("HEAD", "@")
    )


def hides_destination(
    command: shellscan.SimpleCommand, at: int, words: list[str], args: tuple[str, ...]
) -> bool:
    # A substitution that cuts the command off may hold the refspecs.
    if (command.cut is not None and command.cut > at) or command.argv[-1].endswith("$"):
        return True
    # A built option name may be --all, and a built remote may be a URL.
    option_names = [arg.partition("=")[0] for arg in args if arg.startswith("-")]
    return any(map(shell_builds, [*words, *option_names]))


def shell_builds(word: str) -> bool:
    if any(marker in word for marker in SHELL_BUILT_MARKERS):
        return True
    return BRACE_EXPANSION.search(word) is not None


def pushes_every_branch(arg: str) -> bool:
    return long_option(arg, PUSH_EVERYTHING)


def repo_of(argv: tuple[str, ...], repo: Path) -> Path:
    """Return the repo of the git command that `argv` starts with."""
    words = iter(argv[1:])
    for word in words:
        if word == "-C":
            repo = (repo / next(words, "")).resolve()
        elif word in shellscan.GIT_OPTIONS_WITH_VALUE:
            next(words, None)
        elif not word.startswith("-"):
            break
    return repo


def repo_options(args: Iterable[str]) -> list[str]:
    """Return the values of every --repo option in `args`."""
    values = []
    remaining = iter(args)
    for arg in remaining:
        if arg == "--repo":
            values.append(next(remaining, ""))
        elif arg.startswith("--repo="):
            values.append(arg.removeprefix("--repo="))
    return values


def push_targets(
    remote: str, refspecs: list[str], config: Mapping[str, list[str]], branch: str
) -> list[str]:
    """Return every branch the push can update, per the git config."""
    configured = config.get(f"remote.{remote}.push", ())
    if not refspecs:
        if configured:
            return [destination(refspec, branch) for refspec in configured]
        return default_targets(branch, config)

    return [
        target
        for refspec in refspecs
        for target in named_targets(refspec, configured, config, branch)
    ]


def push_remote(named: list[str], config: Mapping[str, list[str]], branch: str) -> str:
    """Return the remote named last, else the one the config picks."""
    if named:
        return named[-1]

    for key in (f"branch.{branch}.pushremote", "remote.pushdefault", f"branch.{branch}.remote"):
        if config.get(key):
            return config[key][-1]
    return DEFAULT_REMOTE


def default_targets(branch: str, config: Mapping[str, list[str]]) -> list[str]:
    mode = push_mode(config)
    if mode in OWN_NAME_MODES:
        return [branch]
    if mode in UPSTREAM_MODES:
        return upstreams(branch, config) or [branch]
    if mode == NOTHING_MODE:
        return []
    # matching can push the default branch; git rejects other values.
    return [""]


def named_targets(
    refspec: str, configured: Iterable[str], config: Mapping[str, list[str]], branch: str
) -> list[str]:
    target = destination(refspec, branch)
    # git matches no local branch to a "+" refspec, so it maps none.
    if ":" in refspec or refspec.startswith("+") or refspec in ("HEAD", "@"):
        return [target]

    # git maps a refspec with no destination through remote.<name>.push
    # and, under push.default=upstream, through the branch's upstream.
    mapped = [mapped_destination(HEADS_PREFIX + target, spec) for spec in configured]
    upstream = upstreams(target, config) if push_mode(config) in UPSTREAM_MODES else []
    return [target, *(name for name in mapped if name is not None), *upstream]


def mapped_destination(ref: str, refspec: str) -> str | None:
    source, colon, target = refspec.lstrip("+").partition(":")
    if not colon or source.startswith("^"):
        return None

    prefix, star, suffix = source.partition("*")
    if not star:
        return target.removeprefix(HEADS_PREFIX) if source == ref else None
    middle = ref[len(prefix) : len(ref) - len(suffix)]
    if f"{prefix}{middle}{suffix}" != ref:
        return None
    return target.replace("*", middle).removeprefix(HEADS_PREFIX)


def upstreams(branch: str, config: Mapping[str, list[str]]) -> list[str]:
    return [ref.removeprefix(HEADS_PREFIX) for ref in config.get(f"branch.{branch}.merge", ())]


def push_mode(config: Mapping[str, list[str]]) -> str:
    return config.get("push.default", [DEFAULT_PUSH_MODE])[-1]


def destination(refspec: str, branch: str) -> str:
    target = refspec.rpartition(":")[2].lstrip("+").removeprefix(HEADS_PREFIX)
    target = target.removeprefix(SHORT_HEADS_PREFIX)
    return branch if target in ("HEAD", "@") else target


def positional(args: Iterable[str], options_with_value: frozenset[str]) -> list[str]:
    words = []
    remaining = iter(args)
    for arg in remaining:
        if arg in options_with_value:
            next(remaining, None)
        elif not arg.startswith("-"):
            words.append(arg)
    return words


def protected_branches(repo: Path, remote: str | None) -> list[str]:
    """Return the branches a write to `remote` may not touch.

    Recorded defaults come first. `remote` is None when the write
    names a repo other than origin's.
    """
    session_default = recorded_default(repo, DEFAULT_REMOTE)
    if remote == DEFAULT_REMOTE and session_default:
        return [session_default]

    # With no network read, an unknown default may be any of these.
    recorded = [] if remote is None else [recorded_default(repo, remote)]
    found = (*recorded, session_default, *WELL_KNOWN_DEFAULTS)
    return list(dict.fromkeys(branch for branch in found if branch))


def slug_remote(slug: str, repo: Path) -> str | None:
    """Return origin when `slug` (owner/repo) names its repo."""
    return DEFAULT_REMOTE if slug and slug.lower() == url_slug(origin_url(repo)) else None


def url_slug(url: str) -> str:
    """Return the lowercased owner/repo a remote URL ends in."""
    path = url.rstrip("/").removesuffix(".git").replace(":", "/")
    return "/".join(path.split("/")[-2:]).lower()


@cache
def origin_url(repo: Path) -> str:
    """Return origin's URL with git's and gh's insteadOf rewrites."""
    return git_output(repo, "remote", "get-url", DEFAULT_REMOTE)


@cache  # one git call per repo and remote, however many segments a command has
def recorded_default(repo: Path, remote: str) -> str | None:
    remote_head = git_output(repo, "symbolic-ref", "-q", f"refs/remotes/{remote}/HEAD")
    branch = remote_head.removeprefix(f"refs/remotes/{remote}/")
    return branch if branch != remote_head else None


@cache
def current_branch(repo: Path) -> str:
    return git_output(repo, "symbolic-ref", "--short", "-q", "HEAD")


@cache
def git_config(repo: Path) -> dict[str, list[str]]:
    """Return each config key's values in the order git reads them."""
    values: dict[str, list[str]] = {}
    for entry in git_output(repo, "config", "--list", "-z").split("\0"):
        key, _, value = entry.partition("\n")
        if key:
            values.setdefault(key, []).append(value)
    return values


def git_output(repo: Path, *args: str) -> str:
    result = subprocess.run(  # noqa: S603 - a fixed git argument list, no shell
        ["git", "-C", str(repo), *args],  # noqa: S607 - git is found on PATH like every guard call
        capture_output=True,
        text=True,
        check=False,
        timeout=defaults.load().guards.git_timeout_seconds,
    )
    return result.stdout.strip()


if __name__ == "__main__":
    guard.main(decide)
