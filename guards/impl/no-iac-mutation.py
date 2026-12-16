"""Block tofu, terraform and terragrunt commands that change state."""

import shlex
import sys
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))

from agentic import defaults, guard, shellscan
from agentic.defaults import NoIacMutationDefaults
from agentic.hookinput import HookInput

IAC_TOOLS = frozenset({"tofu", "terraform", "terragrunt"})
TERRAGRUNT = "terragrunt"
# `tfenv exec apply` runs terraform apply.
VERSION_MANAGERS = {"tfenv": "terraform", "tofuenv": "tofu", "tgenv": "terragrunt"}
MANAGER_RUN = "exec"
# A command word the shell builds may be any tool; judge as terraform.
BUILT_TOOL = "terraform"
BUILT_MARKERS = ("$", "`")
# An image such as hashicorp/terraform:light runs the tool it names.
IMAGE_TAG = ":"
ALIAS_BUILTIN = "alias"
UNREAD_SUBCOMMAND = "an IaC subcommand hidden by $, braces or a backtick"
UNREAD_XARGS = "an IaC tool run by xargs, which adds words to it"
UNREAD_ALIAS = "an alias that does not parse"
# Terraform and OpenTofu insert these variables' words into the command.
CLI_ARGS_VARIABLE = "TF_CLI_ARGS"
WHY = "agents prepare IaC changes as plans; the owner applies them"


class Invocation(NamedTuple):
    """A tool a command runs, and where its arguments start."""

    tool: str
    args_at: int
    literal: bool


def decide(hook: HookInput, repo: Path) -> str | None:
    rules = defaults.load().no_iac_mutation

    aliases: dict[str, tuple[str, ...]] = {}
    for written in shellscan.shell_commands(hook.command):
        argv = with_alias(written, aliases)
        aliases.update(defined_aliases(argv))
        injected = cli_args_reason(argv, rules)
        if injected is not None:
            return f"blocked {injected}: {WHY}"
        reason = invocation_reason(argv, rules)
        if reason is not None:
            return f"blocked {reason}: {WHY}"
    return None


def invocation_reason(argv: tuple[str, ...], rules: NoIacMutationDefaults) -> str | None:
    run_at = shellscan.command_index(argv)
    xargs_at = shellscan.xargs_command_index(argv, run_at)
    for start in range(len(argv)):
        found = invocation(argv, start, run_at)
        if found is None:
            continue

        args = argv[found.args_at :]
        if found.literal:
            refuse_hidden_subcommand(found.tool, args, start == xargs_at)
        reason = mutation(found.tool, args, rules)
        if reason is not None:
            return reason
    return None


def invocation(argv: tuple[str, ...], start: int, run_at: int | None) -> Invocation | None:
    word = argv[start]
    name = shellscan.command_name(word).partition(IMAGE_TAG)[0]
    if shellscan.ASSIGNMENT.fullmatch(word):
        return None
    if name in IAC_TOOLS:
        return Invocation(name, start + 1, literal=True)
    if name in VERSION_MANAGERS and argv[start + 1 : start + 2] == (MANAGER_RUN,):
        return Invocation(VERSION_MANAGERS[name], start + 2, literal=True)
    if start == run_at and shell_builds(word):
        return Invocation(BUILT_TOOL, start + 1, literal=False)
    return None


def refuse_hidden_subcommand(tool: str, args: tuple[str, ...], run_by_xargs: bool) -> None:
    words = [arg for arg in args if not arg.startswith("-")]
    if words and shell_builds(words[0]):
        raise shellscan.UnreadableCommandError(UNREAD_SUBCOMMAND)
    # xargs adds words at the end, or in place of a replace string such
    # as `{}`; terragrunt reads its subcommand anywhere.
    if run_by_xargs and (tool == TERRAGRUNT or not words or "{" in words[0]):
        raise shellscan.UnreadableCommandError(UNREAD_XARGS)


def shell_builds(word: str) -> bool:
    braces = "{" in word and "," in word
    return braces or any(marker in word for marker in BUILT_MARKERS)


def defined_aliases(argv: tuple[str, ...]) -> dict[str, tuple[str, ...]]:
    if not argv or shellscan.command_name(argv[0]) != ALIAS_BUILTIN:
        return {}

    aliases = {}
    for word in argv[1:]:
        name, equals, value = word.partition("=")
        if not equals:
            continue
        try:
            aliases[name] = tuple(shlex.split(value))
        except ValueError as error:
            raise shellscan.UnreadableCommandError(UNREAD_ALIAS) from error
    return aliases


def with_alias(argv: tuple[str, ...], aliases: dict[str, tuple[str, ...]]) -> tuple[str, ...]:
    run_at = shellscan.command_index(argv)
    if run_at is None or argv[run_at] not in aliases:
        return argv
    return (*argv[:run_at], *aliases[argv[run_at]], *argv[run_at + 1 :])


def mutation(tool: str, args: tuple[str, ...], rules: NoIacMutationDefaults) -> str | None:
    flag = blocked_flag(args, rules)
    if flag is not None:
        return f"{tool} --{flag}"

    words = [arg for arg in args if not arg.startswith("-")]
    # tofu and terraform take only `-opt=value` before the subcommand,
    # so it is the first word. Terragrunt has many flags with a separate
    # value, so any word there may be its subcommand.
    starts = range(len(words)) if tool == "terragrunt" else range(min(1, len(words)))
    for index in starts:
        if words[index] in rules.blocked_subcommands:
            return f"{tool} {words[index]}"
        pair = " ".join(words[index : index + 2])
        if pair in rules.blocked_pairs:
            return f"{tool} {pair}"
    return None


def blocked_flag(args: tuple[str, ...], rules: NoIacMutationDefaults) -> str | None:
    for arg in args:
        if not arg.startswith("-"):
            continue
        name, _, value = arg.lstrip("-").partition("=")
        if name in rules.blocked_flags and value.lower() != "false":
            return name
    return None


def cli_args_reason(argv: tuple[str, ...], rules: NoIacMutationDefaults) -> str | None:
    """Judge `TF_CLI_ARGS` and `TF_CLI_ARGS_<name>` assignments."""
    for word in argv:
        match = shellscan.ASSIGNMENT.fullmatch(word)
        if match is None:
            continue
        name, value = match.groups()
        if name != CLI_ARGS_VARIABLE and not name.startswith(f"{CLI_ARGS_VARIABLE}_"):
            continue
        words = tuple(value.split())
        flag = blocked_flag(words, rules)
        if flag is not None:
            return f"{name} with --{flag}"
        if any(word in rules.blocked_subcommands for word in words):
            return f"{name} naming a blocked subcommand"
    return None


if __name__ == "__main__":
    guard.main(decide)
