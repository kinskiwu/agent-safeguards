"""Block reads, sends and saves of secret files and credential dirs."""

import glob
import os
import re
import sys
from fnmatch import fnmatchcase
from itertools import chain, islice
from pathlib import Path, PurePath

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))

from agentic import defaults, guard, shellscan
from agentic.defaults import NoSecretReadDefaults
from agentic.hookinput import HookInput

# Grep's regex pattern searches content, so only its glob and path
# name files. A Grep with neither stays allowed: ripgrep skips
# gitignored .env files.
SEARCH_FIELDS = {"Grep": "glob", "Glob": "pattern"}
WHY = (
    "secret files stay out of agent sessions;"
    " refer to the secret by name, or ask the owner for what you need"
)
# A word the shell passes on exactly as written: unquoted with nothing
# to expand, or single-quoted. zsh expands a leading `=`.
PLAIN_WORD = r"[\w.,/:@%+-][\w.,/:@%+=-]*|'[^']*'"
PLAIN_COMMAND = re.compile(rf"(?:{PLAIN_WORD})(?: +(?:{PLAIN_WORD}))*", re.ASCII)
WORD = re.compile(PLAIN_WORD, re.ASCII)
# jq options that read no file and take no value, per `jq --help` 1.8.1.
JQ_SWITCHES = frozenset(
    {"--null-input", "--raw-input", "--slurp", "--compact-output", "--raw-output"}
    | {"--raw-output0", "--join-output", "--ascii-output", "--sort-keys", "--color-output"}
    | {"--monochrome-output", "--tab", "--unbuffered", "--stream", "--stream-errors", "--seq"}
    | {"--exit-status"}
)
JQ_SHORT_SWITCHES = frozenset("nRscrjaSCMe")
# gh commands with `-q, --jq`, per `gh help reference` 2.88.1; extension
# and codespace pass words on to other programs.
GH_JQ_COMMANDS = frozenset(
    {"agent-task", "api", "attestation", "auth", "cache", "issue", "label", "pr", "project"}
    | {"release", "repo", "run", "search", "secret", "variable", "workflow"}
)
GH_JQ_FLAGS = frozenset({"--jq", "-q"})
GH_FILE_MARK = "@"
# `gh api` options that take no value, so a `-q` after one is a flag.
GH_API_SWITCHES = frozenset({"-i", "--include", "--paginate", "--silent", "--slurp", "--verbose"})
# A filter with these loads a module file.
JQ_MODULE_LOADERS = ("import", "include", "modulemeta")
AT_FILE_MARK = "@"
# Unquoted braces with a comma expand to one word per part.
BRACE_GROUP = re.compile(r"\{([^{}]*,[^{}]*)\}")
GLOB_CHARACTERS = frozenset("*?[")
MAX_NAMES = 1000
INTERPRETER = re.compile(r"(?:python|node|ruby|perl|php|deno|bun)[0-9.]*")
# perl opens `<.env` to read `.env`.
OPEN_MODES = "<>+|& "
DIRECTORY_CHANGERS = frozenset({"cd", "pushd"})
STRING_LITERAL = re.compile(r"""(['"])(.*?)\1""")


def decide(hook: HookInput, repo: Path) -> str | None:
    rules = defaults.load().no_secret_read

    # After a `cd` the guard cannot tell which folder a glob lists.
    glob_root = None if changes_directory(hook.command) else repo
    for candidate in candidates(hook):
        for name in expanded_names(candidate, glob_root, rules):
            if is_secret(name, rules):
                return f"blocked {shown_name(name, rules)}: {WHY}"
    return None


def changes_directory(command: str) -> bool:
    return any(
        shellscan.command_name(argv[at]) in DIRECTORY_CHANGERS
        for argv in shellscan.shell_commands(command)
        if (at := shellscan.command_index(argv)) is not None
    )


def expanded_names(
    candidate: str, glob_root: Path | None, rules: NoSecretReadDefaults
) -> list[str]:
    """Return `candidate` and the names the shell or a tool reads."""
    # curl and gh read the file named after `@`, as in `-d@./.env`.
    names = (
        [candidate, candidate.rpartition(AT_FILE_MARK)[2]]
        if AT_FILE_MARK in candidate
        else [candidate]
    )
    variants = [variant for name in names for variant in brace_variants(name)]
    globbed = (found for variant in variants for found in glob_matches(variant, glob_root, rules))
    return [*variants, *globbed]


def brace_variants(word: str) -> list[str]:
    group = BRACE_GROUP.search(word)
    if group is None:
        return [word]

    head, tail = word[: group.start()], word[group.end() :]
    variants = (brace_variants(head + part + tail) for part in group[1].split(","))
    return list(islice(chain.from_iterable(variants), MAX_NAMES))


def glob_matches(pattern: str, glob_root: Path | None, rules: NoSecretReadDefaults) -> list[str]:
    # The shell passes a glob that matches nothing on unchanged.
    if not GLOB_CHARACTERS & set(pattern):
        return []
    # Listing one known folder is cheap; walking globbed folders or the
    # whole disk is not, so those are judged by name alone.
    folder, _, name = pattern.rpartition("/")
    if (
        glob_root is None
        or os.path.isabs(os.path.expanduser(pattern))
        or GLOB_CHARACTERS & set(folder)
    ):
        return secrets_named_by(name, rules)
    return list(islice(glob.iglob(pattern, root_dir=glob_root), MAX_NAMES))


def secrets_named_by(name_glob: str, rules: NoSecretReadDefaults) -> list[str]:
    """Return the secret names a file-name glob could match."""
    pattern = name_glob.lower()
    # A rule such as `.env*` stands for `.env` too, and the shell's `*`
    # and `?` do not match a leading dot.
    return [
        secret
        for secret in rules.secret_names
        if (fnmatchcase(secret, pattern) or fnmatchcase(secret.replace("*", ""), pattern))
        and (pattern.startswith(".") or not secret.startswith("."))
    ]


def shown_name(name: str, rules: NoSecretReadDefaults) -> str:
    """Return the word of `name` that matched."""
    return next((word for word in name.split() if is_secret(word, rules)), name.strip())


def candidates(hook: HookInput) -> list[str]:
    field = SEARCH_FIELDS.get(hook.tool_name)
    searched = hook.tool_input.get(field) if field else None
    patterns = [searched] if isinstance(searched, str) and searched else []
    return [*hook.paths, *patterns, *shell_candidates(hook.command)]


def shell_candidates(command: str) -> tuple[str, ...]:
    # A jq filter is an expression, not a file. Only a command the shell
    # cannot read differently from the guard drops it.
    words = plain_words(command)
    at = None if words is None else jq_filter_at(words)

    literals = interpreter_literals(command)
    if at is not None:
        command = " ".join(words[:at] + words[at + 1 :])
    return (*shellscan.shell_tokens(command), *literals)


def interpreter_literals(command: str) -> list[str]:
    """Return string literals in code that `python -c` and kin run."""
    literals = []
    for argv in shellscan.shell_commands(command):
        at = next((at for at, word in enumerate(argv) if is_interpreter(word)), None)
        for word in argv[at + 1 :] if at is not None else ():
            literals += [found[2].lstrip(OPEN_MODES) for found in STRING_LITERAL.finditer(word)]
    return literals


def is_interpreter(word: str) -> bool:
    return INTERPRETER.fullmatch(shellscan.command_name(word)) is not None


def plain_words(command: str) -> list[str] | None:
    if not command.isprintable() or not PLAIN_COMMAND.fullmatch(command):
        return None
    return WORD.findall(command)


def jq_filter_at(words: list[str]) -> int | None:
    values = [word.strip("'") if word.startswith("'") else word for word in words]

    match values[0]:
        case "jq":
            at = jq_program_at(values)
        case "gh":
            at = gh_jq_value_at(values)
        case _:
            return None

    if at is None or any(loader in values[at] for loader in JQ_MODULE_LOADERS):
        return None
    return at


def jq_program_at(values: list[str]) -> int | None:
    # jq reads options anywhere, and some make it read a file.
    options = [value for value in values[1:] if value.startswith("-")]
    if not all(map(is_jq_switch, options)):
        return None
    return next((at for at, value in enumerate(values) if at and not value.startswith("-")), None)


def is_jq_switch(option: str) -> bool:
    if option.startswith("--"):
        return option in JQ_SWITCHES
    return len(option) > 1 and set(option[1:]) <= JQ_SHORT_SWITCHES


def gh_jq_value_at(values: list[str]) -> int | None:
    if len(values) < 2 or values[1] not in GH_JQ_COMMANDS or "--" in values:
        return None

    flags = [at for at, value in enumerate(values) if value in GH_JQ_FLAGS]
    if len(flags) != 1 or flags[0] + 1 == len(values):
        return None

    others = values[: flags[0] + 1] + values[flags[0] + 2 :]
    if any(map(may_name_file_inside, others)):
        return None

    # After an option that takes a value, `-q` is that value.
    before = values[flags[0] - 1]
    switches = GH_API_SWITCHES if values[1] == "api" else frozenset()
    if before.startswith("-") and before not in switches:
        return None
    return flags[0] + 1


def may_name_file_inside(word: str) -> bool:
    # gh reads a file named inside a word, as in `-F f=@x` or `-bx`, and
    # the guard matches only whole names (#29).
    attached = word.startswith("-") and not word.startswith("--") and len(word) > 2
    return attached or GH_FILE_MARK in word


def is_secret(path: str, rules: NoSecretReadDefaults) -> bool:
    lowered = PurePath(path.lower())
    folders = f"/{lowered.as_posix().strip('/')}/"
    if any(f"/{folder}/" in folders for folder in rules.secret_folders):
        return True

    name = lowered.name
    if any(fnmatchcase(name, allowed) for allowed in rules.allowed_names):
        return False
    return any(fnmatchcase(name, secret) for secret in rules.secret_names)


if __name__ == "__main__":
    guard.main(decide)
