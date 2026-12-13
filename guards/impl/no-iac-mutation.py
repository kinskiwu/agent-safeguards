"""Block tofu, terraform and terragrunt commands that change state."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))

from agentic import defaults, guard, shellscan
from agentic.defaults import NoIacMutationDefaults
from agentic.hookinput import HookInput

IAC_TOOLS = frozenset({"tofu", "terraform", "terragrunt"})
# Terraform and OpenTofu insert these variables' words into the command.
CLI_ARGS_VARIABLE = "TF_CLI_ARGS"
WHY = "agents prepare IaC changes as plans; the owner applies them"


def decide(hook: HookInput, repo: Path) -> str | None:
    rules = defaults.load().no_iac_mutation

    for argv in shellscan.shell_commands(hook.command):
        injected = cli_args_reason(argv, rules)
        if injected is not None:
            return f"blocked {injected}: {WHY}"
        for start, word in enumerate(argv):
            if runs_iac(word):
                reason = mutation(shellscan.command_name(word), argv[start + 1 :], rules)
                if reason is not None:
                    return f"blocked {reason}: {WHY}"
    return None


def runs_iac(word: str) -> bool:
    name = shellscan.command_name(word)
    return name in IAC_TOOLS and not shellscan.ASSIGNMENT.fullmatch(word)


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
