"""Block reads, sends and saves of secret files and credential dirs."""

import os
import posixpath
import re
import shlex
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
ENVIRONMENT_DUMP_REASON = (
    "blocked an environment dump, which prints every variable and token:"
    " print one named variable you need instead"
)
# `command -v env` names a command without running it.
LOOKUP_OPTIONS = frozenset({"-v", "-V"})
# `dotenv run -- env`, `kubectl exec pod -- env` and many more runners
# take their command after `--`; these commands take paths there.
RUN_SEPARATOR = "--"
PATH_SEPARATOR_COMMANDS = frozenset(
    {"git", "pytest", "ls", "cat", "rm", "cp", "mv", "grep", "rg", "touch", "mkdir", "diff"}
)
ENV_SPLIT_OPTIONS = frozenset({"-S", "--split-string"})
USAGE_OPTIONS = frozenset({"--help", "--version"})
# `declare -f` lists shell functions; zsh reads `-F` as float variables.
FUNCTION_LISTING = "-f"
AT_FILE_MARK = "@"
# Unquoted braces with a comma expand to one word per part.
BRACE_GROUP = re.compile(r"\{([^{}]*,[^{}]*)\}")
GLOB_CHARACTERS = frozenset("*?[")
MAX_NAMES = 1000
INTERPRETER = re.compile(r"(?:python|node|ruby|perl|php|deno|bun)[0-9.]*")
# perl opens `<.env` to read `.env`.
OPEN_MODES = "<>+|& "
DIRECTORY_CHANGERS = frozenset({"cd", "pushd"})
LONG_CHDIR = "--chdir"
# The short letter, and the shortest `--chdir` prefix each accepts.
CHDIR_OPTIONS = {"env": ("C", "--c"), "sudo": ("D", "--chd")}
CDPATH = "CDPATH="
MAX_PREFIXES = 200
MANY_FOLDER_CHANGES = "a command that changes folder more than 100 times"
HOME = "~"
PREVIOUS_DIRECTORY = "-"
# Listing more names than this to expand one glob costs too much time.
MAX_LISTED = 10_000
WIDE_GLOB = f"a glob that lists more than {MAX_LISTED} files"
STRING_LITERAL = re.compile(r"""(['"])(.*?)\1""")
# A command whose first heredoc is, to every shell, the program Python
# runs. A character with any other shell meaning fails the match.
PYTHON_HEREDOC = re.compile(
    r"""
    (?:[\w./:=@%+, \t\n;&|-]*[;&|\n])?              # commands before it
    [ \t]*(?:\w+=[\w./:-]*[ \t]+)*                  # assignments
    (?:[\w./-]*/)?python[0-9.]*
    (?:[ \t]+-[BEIOPSqsu]+)*                        # options with no value
    (?:[ \t]+-(?:[ \t]+[\w./:=,-]+)*)?              # stdin and its arguments
    [ \t]+<<[ \t]*(?P<quote>['"])(?P<end>\w+)(?P=quote)
    (?:[ \t]+(?:2>&1|[12]?>>?[ \t]*[\w./-]+))*
    (?:[ \t]*[;&|][\w./:=@%+, \t;&|-]*)?            # commands after it
    \n(?P<body>(?:.*\n)*?)(?P=end)(?:\n|\Z)
    """,
    re.ASCII | re.VERBOSE,
)
PYTHON_SET_CALL = re.compile(r"\bset(?=\()")
PYTHON_SET_NAME = "set_type"


def decide(hook: HookInput, repo: Path) -> str | None:
    rules = defaults.load().no_secret_read

    # make and just may run each line of a recipe in its own shell, so
    # only the text the tool was given is sure to hold a whole heredoc.
    typed = hook.command == hook.tool_input.get("command")
    command = rename_python_sets(hook.command) if typed else hook.command
    if any(map(dumps_environment, shellscan.shell_commands(command))):
        return ENVIRONMENT_DUMP_REASON

    roots = glob_roots(hook.command, repo)
    prefixes = cd_prefixes(hook.command)
    names = [name for candidate in candidates(hook) for name in expanded_names(candidate, roots)]
    for path in judged_paths(names, prefixes):
        if is_secret(path, rules):
            return f"blocked {shown_name(path, rules)}: {WHY}"
    return None


def cd_prefixes(command: str) -> list[str]:
    """Return each folder a cd may move to, as the command names it."""
    current: str | None = None
    prefixes: list[str] = []
    cdpath: list[str] = []
    for argv in shellscan.shell_commands(command):
        cdpath += [
            entry
            for word in argv
            if word.startswith(CDPATH)
            for entry in word[len(CDPATH) :].split(":")
        ]
        for target in directory_changes(argv):
            if shell_builds(target) or BRACE_GROUP.search(target):
                continue
            # shortcut: every cd is taken to carry over, so a cd run
            # only in a subshell can hide a later relative cd; track
            # subshells if a miss shows one.
            rooted = current is None or is_rooted(target)
            current = posixpath.normpath(target if rooted else posixpath.join(current, target))
            searched = (
                [] if is_rooted(target) else [posixpath.join(entry, target) for entry in cdpath]
            )
            prefixes += [posixpath.normpath(path) for path in (current, target, *searched)]
            if len(prefixes) > MAX_PREFIXES:
                raise shellscan.UnreadableCommandError(MANY_FOLDER_CHANGES)
    return list(dict.fromkeys(prefixes))


def directory_changes(argv: tuple[str, ...]) -> list[str]:
    """Return the folders `argv` moves to, as in `builtin cd x`."""
    targets: list[str] = []
    while (at := shellscan.command_index(argv)) is not None:
        name, rest = shellscan.command_name(argv[at]), argv[at + 1 :]
        if name in DIRECTORY_CHANGERS:
            words = [arg for arg in rest if not arg.startswith("-")]
            return [*targets, words[0] if words else HOME]
        if name not in shellscan.RUNNERS:
            break

        argv = shellscan.wrapped_command(name, rest)
        if name in CHDIR_OPTIONS:
            targets += chdir_values(rest, len(rest) - len(argv), *CHDIR_OPTIONS[name])
    return targets


def chdir_values(args: tuple[str, ...], options: int, letter: str, shortest: str) -> list[str]:
    """Return the folders `-C x`, `-iCx` or `--ch=x` move to."""
    values = []
    for at, option in enumerate(args[:options]):
        following = args[at + 1] if at + 1 < len(args) else ""
        name, equals, attached = option.partition("=")
        if option.startswith("--"):
            if name.startswith(shortest) and LONG_CHDIR.startswith(name):
                values.append(attached if equals else following)
        elif option.startswith("-") and letter in option[1:]:
            values.append(option[option.index(letter, 1) + 1 :] or following)
    return values


def judged_paths(names: list[str], prefixes: list[str]) -> list[str]:
    """Return `names` as written, then joined under cd targets."""
    written = [path for name in names for path in (name, posixpath.normpath(name))]
    joined = [
        posixpath.normpath(posixpath.join(prefix, name))
        for name in names
        if not is_rooted(name)
        for prefix in prefixes
    ]
    return list(dict.fromkeys([*written, *joined]))


def is_rooted(path: str) -> bool:
    return path.startswith(("/", HOME))


def glob_roots(command: str, repo: Path) -> list[Path]:
    """Return the folders a relative glob may list."""
    roots = [repo]
    for argv in shellscan.shell_commands(command):
        at = shellscan.command_index(argv)
        if at is None or shellscan.command_name(argv[at]) not in DIRECTORY_CHANGERS:
            continue

        args = argv[at + 1 :]
        targets = [arg for arg in args if not arg.startswith("-")]
        target = targets[0] if targets else HOME
        # An accepted limit: see docs/threat-model.md.
        if PREVIOUS_DIRECTORY in args or shell_builds(target):
            continue
        # A subshell's `cd` may not carry over, so keep every folder.
        roots += [roots[-1] / os.path.expanduser(target), repo / os.path.expanduser(target)]
    return roots


def shell_builds(word: str) -> bool:
    return any(marker in word for marker in ("$", "`")) or bool(GLOB_CHARACTERS & set(word))


def rename_python_sets(command: str) -> str:
    """Rename Python's `set(` calls, so none reads as the shell's."""
    heredoc = PYTHON_HEREDOC.match(command)
    if heredoc is None:
        return command

    start, end = heredoc.span("body")
    body = PYTHON_SET_CALL.sub(PYTHON_SET_NAME, heredoc["body"])
    return command[:start] + body + command[end:]


def dumps_environment(argv: tuple[str, ...]) -> bool:
    """Return whether `argv` prints every environment variable."""
    run_at = shellscan.command_index(argv)
    if run_at is None:
        return False

    rest = argv[run_at + 1 :]
    names = [word for word in rest if not word.startswith("-")]
    match shellscan.command_name(argv[run_at]):
        case _ if USAGE_OPTIONS.intersection(rest[:1]):
            return False
        case "env":
            return env_dumps(rest)
        case "printenv":
            return not names
        case "export" | "declare" | "typeset":
            return not names and rest != (FUNCTION_LISTING,)
        case "set":
            return not rest
        case "command" | "builtin" if LOOKUP_OPTIONS.intersection(rest):
            return False
        case "xargs":
            run = shellscan.xargs_command_index(argv, run_at)
            return run is not None and dumps_environment(argv[run:])
        case name if name in shellscan.RUNNERS:
            return dumps_environment(shellscan.wrapped_command(name, rest))
        case name if name not in PATH_SEPARATOR_COMMANDS and RUN_SEPARATOR in rest:
            return dumps_environment(rest[rest.index(RUN_SEPARATOR) + 1 :])
    return False


def env_dumps(args: tuple[str, ...]) -> bool:
    """Return whether `env` with `args` prints the environment."""
    at = 0
    while at < len(args):
        word = args[at]
        if word in ENV_SPLIT_OPTIONS:
            return at + 1 == len(args) or split_command_dumps(args[at + 1])
        if word == RUN_SEPARATOR:
            at += 1
            break
        if word in shellscan.RUNNERS["env"][0]:
            at += 2
        elif word.startswith("-") or shellscan.ASSIGNMENT.fullmatch(word):
            at += 1
        else:
            break
    return at >= len(args) or dumps_environment(args[at:])


def split_command_dumps(command: str) -> bool:
    try:
        return dumps_environment(tuple(shlex.split(command)))
    except ValueError:
        return True


def expanded_names(candidate: str, roots: list[Path]) -> list[str]:
    """Return `candidate` and the names the shell or a tool reads."""
    # curl and gh read the file named after `@`, as in `-d@./.env`.
    names = (
        [candidate, candidate.rpartition(AT_FILE_MARK)[2]]
        if AT_FILE_MARK in candidate
        else [candidate]
    )
    variants = [variant for name in names for variant in brace_variants(name)]
    globbed = (found for variant in variants for found in glob_matches(variant, roots))
    return [*variants, *globbed]


def brace_variants(word: str) -> list[str]:
    group = BRACE_GROUP.search(word)
    if group is None:
        return [word]

    head, tail = word[: group.start()], word[group.end() :]
    variants = (brace_variants(head + part + tail) for part in group[1].split(","))
    return list(islice(chain.from_iterable(variants), MAX_NAMES))


def glob_matches(pattern: str, roots: list[Path]) -> list[str]:
    # The shell passes a glob that matches nothing on unchanged.
    if not GLOB_CHARACTERS & set(pattern):
        return []

    expanded = PurePath(os.path.expanduser(pattern))
    if expanded.is_absolute():
        return [str(found) for found in listed_matches(Path(expanded.anchor), expanded.parts[1:])]
    return [
        str(found.relative_to(root))
        for root in roots
        for found in listed_matches(root, expanded.parts)
    ]


def listed_matches(base: Path, parts: tuple[str, ...]) -> list[Path]:
    """Return the paths under `base` that glob `parts` match."""
    current = [base]
    listed = 0
    for part in parts:
        if not GLOB_CHARACTERS & set(part):
            current = [folder / part for folder in current]
            continue

        found = []
        for folder in current:
            for name in folder_names(folder):
                listed += 1
                if listed > MAX_LISTED:
                    raise shellscan.UnreadableCommandError(WIDE_GLOB)
                # The shell's `*` and `?` do not match a leading dot.
                if fnmatchcase(name, part) and (part.startswith(".") or not name.startswith(".")):
                    found.append(folder / name)
        current = found
    return current


def folder_names(folder: Path) -> list[str]:
    try:
        return os.listdir(folder)
    except OSError:
        return []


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
