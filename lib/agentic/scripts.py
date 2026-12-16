"""Read the shell scripts and make or just recipes a command runs."""

import errno
import os
import re
import stat
from collections.abc import Iterable, Iterator
from itertools import pairwise
from pathlib import Path, PurePath
from typing import NamedTuple

from agentic import shellscan
from agentic.shellscan import UnreadableCommandError

# Each guard reads about 30 microseconds a byte, and judges the text
# twice, so this keeps a call inside the 10-second hook timeout.
MAX_BYTES = 16 * 1024
MAX_DEPTH = 4
MAX_FOLDERS = 16
HEAD_BYTES = 1024
SHEBANG = b"#!"
# A missing file runs nothing; any other stat error is unknown.
MISSING = frozenset({errno.ENOENT, errno.ENOTDIR})

SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh"})
SOURCES = frozenset({"source", "."})
MAKES = frozenset({"make", "gmake"})
JUST = "just"
# Commands that run a later word as the command.
RUNNERS = frozenset(
    {"sudo", "doas", "env", "exec", "command", "builtin", "nice", "nohup", "timeout"}
    | {"stdbuf", "setsid", "caffeinate", "chrt", "ionice", "taskset", "flock", "xargs"}
    | {"nocorrect", "noglob", "unbuffer"}
)
DIRECTORY_CHANGERS = frozenset({"cd", "pushd"})
HOME = "~"
PREVIOUS_DIRECTORY = "-"
SHELL_SUFFIXES = (".sh", ".bash", ".zsh", ".ksh")
# A word with these the shell expands, so its file is unknown.
BUILT = frozenset("$`*?[{")
INPUT_REDIRECT = "<"
WRITERS = frozenset({"tee"})

SHELL_OPTIONS_WITH_VALUE = frozenset({"--rcfile", "--init-file"})
# `-c` runs a string the reader already follows; `-s` reads stdin.
SHELL_STRING = "c"
SHELL_STDIN = "s"
SHELL_OPTION_VALUE_LETTERS = ("o", "O")
ENV_OPTIONS_WITH_VALUE = frozenset({"-u", "--unset", "-C", "--chdir"})

MAKEFILES = ("GNUmakefile", "makefile", "Makefile")
MAKE_FILE_OPTIONS = frozenset({"-f", "--file", "--makefile"})
MAKE_DIRECTORY_OPTIONS = frozenset({"-C", "--directory"})
MAKE_PATH_OPTIONS = MAKE_FILE_OPTIONS | MAKE_DIRECTORY_OPTIONS
MAKE_OPTIONS_WITH_VALUE = frozenset(
    {"-I", "--include-dir", "-o", "--old-file", "--assume-old", "-W", "--what-if"}
    | {"--new-file", "--assume-new", "--eval"}
)
MAKE_SELF = ("$(MAKE)", "${MAKE}")
MAKE_INCLUDES = frozenset({"include", "-include", "sinclude"})
MAKE_CONDITIONALS = frozenset({"ifeq", "ifneq", "ifdef", "ifndef", "else", "endif"})
MAKE_DEFINE = re.compile(r"(?:(?:override|export|private)\s+)*define\b")
MAKE_DEFAULT_GOAL = re.compile(r"\.DEFAULT_GOAL\s*:?:?=\s*(\S*)")
MAKE_PATTERN = "%"
RECIPE_PREFIX = "\t"
RECIPE_MARKS = "@-+ \t"
ESCAPED_DOLLAR = "\0"

JUSTFILES = ("justfile", ".justfile", "Justfile", "JUSTFILE")
JUST_FILE_OPTIONS = frozenset({"-f", "--justfile"})
JUST_DIRECTORY_OPTIONS = frozenset({"-d", "--working-directory"})
JUST_OPTIONS_WITH_VALUE = frozenset(
    {"--shell", "--shell-arg", "--dotenv-filename", "--dotenv-path", "-E", "--color"}
    | {"--command-color", "--list-heading", "--list-prefix", "--chooser"}
)
JUST_SET = "--set"
# These list or show recipes and run none.
JUST_NO_RUN = frozenset(
    {"-l", "--list", "--summary", "-s", "--show", "--dump", "--evaluate", "--fmt"}
    | {"-h", "--help", "-V", "--version", "--variables", "--groups", "--init"}
    | {"-e", "--edit", "--completions", "--changelog"}
)
JUST_RECIPE = re.compile(r"""@?([A-Za-z_][\w-]*)(?:'[^']*'|"[^"]*"|[^:'"])*:(?!=)(.*)""")
JUST_ALIAS = re.compile(r"alias\s+([A-Za-z_][\w-]*)\s*:=\s*([A-Za-z_][\w-]*)")
JUST_TEXT = re.compile(
    r"""(?:export\s+)?([A-Za-z_][\w-]*)\s*:=\s*(?:'([^'{]*)'|"([^"\\{]*)")\s*"""
)
JUST_IMPORT = re.compile(r"import\??\s+(['\"])(.*)\1")
JUST_MODULE = re.compile(r"mod\??\s")
JUST_NAME = re.compile(r"[A-Za-z_][\w-]*")
JUST_EXPRESSION = re.compile(r"\{\{(.*?)\}\}")
# An expression the reader cannot evaluate reads as an unknown word.
UNKNOWN_EXPRESSION = "$JUST_EXPRESSION"
JUST_DEFAULT_ATTRIBUTE = re.compile(r"\[(?:.*[\s,])?default[\s,\]]")

TOO_LONG = f"scripts longer than {MAX_BYTES} bytes in all"
TOO_DEEP = f"scripts nested more than {MAX_DEPTH} deep"
WRITTEN = "a script the same command writes"
BUILT_PATH = "a script path the shell builds"
UNKNOWN_FOLDER = "a script after a cd to a folder the shell builds"
NOT_TEXT = "a script that is not UTF-8 text"
NOT_OPENED = "a script the guard cannot open"
RECIPE_PREFIX_SET = "a Makefile that sets .RECIPEPREFIX"
BUILT_INCLUDE = "a make include the guard cannot name"
UNREAD_MODULE = "a just recipe in a module the guard does not read"


class Script(NamedTuple):
    """Text a command runs as shell, and the file it came from."""

    source: str
    text: str


class Found(NamedTuple):
    script: Script
    # The folders a relative script path inside it may start from.
    folders: tuple[Path, ...]


class Folders(NamedTuple):
    """Where a relative path in a command may point."""

    known: tuple[Path, ...]
    # A cd to a folder the shell builds makes any relative path unknown.
    unknown: bool = False


class Rule(NamedTuple):
    dependencies: list[str]
    # The targets of one rule line share its recipe list.
    recipes: list[list[str]]


class Recipes(NamedTuple):
    rules: dict[str, Rule]
    default: str | None
    # A goal the file does not name may come from a module not read.
    unread: bool = False
    # A dependency with no rule may come from a pattern rule.
    patterned: bool = False
    # Lines every goal judges.
    always: tuple[str, ...] = ()

    def text(self, goals: list[str]) -> str:
        reached = self.reached(goals or ([self.default] if self.default else []))
        if reached is None and self.unread:
            raise UnreadableCommandError(UNREAD_MODULE)

        # A goal the reader cannot follow may run any recipe.
        rules = self.rules.values() if reached is None else [self.rules[t] for t in reached]
        recipes = {id(recipe): recipe for rule in rules for recipe in rule.recipes}
        return "\n".join([*(line for recipe in recipes.values() for line in recipe), *self.always])

    def reached(self, goals: list[str]) -> list[str] | None:
        """Return the targets `goals` run, or None if one is unknown."""
        reached: list[str] = []
        pending = list(reversed(goals))
        while pending:
            target = pending.pop()
            if target in reached:
                continue
            if target not in self.rules:
                if target in goals or self.patterned or BUILT & set(target):
                    return None
                continue
            reached.append(target)
            pending.extend(reversed(self.rules[target].dependencies))
        return reached


def scripts_run_by(command: str, repo: Path) -> Iterator[Script]:
    """Yield each script and recipe `command` runs, nested ones too.

    Raises `UnreadableCommandError` when a script is too long, nested
    too deep, written by the same command, or cannot be read.
    """
    for found in ScriptReader().scripts(command, (repo,), 1):
        yield found.script


class ScriptReader:
    def __init__(self) -> None:
        self.budget = MAX_BYTES
        self.seen: set[Path] = set()

    def scripts(self, text: str, start: tuple[Path, ...], depth: int) -> Iterator[Found]:
        commands = list(shellscan.simple_commands(text))
        folders = folders_after_cd(commands, start)
        written = written_paths(text, commands, folders.known)
        inputs = input_paths(text)
        for command in commands:
            for found in self.command_scripts(command, folders, written, inputs, depth):
                yield found
                yield from self.scripts(found.script.text, found.folders, depth + 1)

    def command_scripts(
        self,
        command: shellscan.SimpleCommand,
        folders: Folders,
        written: set[str],
        inputs: set[str],
        depth: int,
    ) -> Iterator[Found]:
        argv = command.argv
        for at in command_words(argv):
            name = shellscan.command_name(argv[at])
            args = argv[at + 1 :]
            if name in SHELLS:
                for word in shell_operands(args, command.targets, inputs):
                    yield from self.shell_file(word, folders, written, depth, any_text=True)
            elif name in SOURCES:
                for word in args[args[:1] == ("--",) :][:1]:
                    yield from self.shell_file(word, folders, written, depth, any_text=True)
            elif name in MAKES:
                yield from self.make(args, known_folders(folders), depth)
            elif name == JUST:
                yield from self.just(args, known_folders(folders), depth)
            elif "/" in argv[at]:
                yield from self.shell_file(argv[at], folders, written, depth, any_text=False)

    def shell_file(
        self,
        word: str,
        folders: Folders,
        written: set[str],
        depth: int,
        *,
        any_text: bool,
    ) -> Iterator[Found]:
        if BUILT & set(word.removeprefix("~/")):
            if any_text or word.endswith(SHELL_SUFFIXES):
                raise UnreadableCommandError(f"{BUILT_PATH}: {word}")
            return
        if written & {path_key(folder, word) for folder in folders.known}:
            raise UnreadableCommandError(f"{WRITTEN}: {word}")
        if not is_absolute(word) and folders.unknown:
            raise UnreadableCommandError(UNKNOWN_FOLDER)

        for folder in folders.known:
            path = folder / Path(word).expanduser()
            text = self.read(path, word, depth, any_text=any_text, once=True)
            if text is not None:
                # A script runs in its caller's folder, and often names
                # a file beside itself.
                inner = tuple(dict.fromkeys((folders.known[0], path.parent)))
                yield Found(Script(word, text), inner)
                return

    def make(
        self, args: tuple[str, ...], folders: tuple[Path, ...], depth: int
    ) -> Iterator[Found]:
        files, directory, goals = make_arguments(args)
        for start in folders:
            folder = start / named(directory) if directory else start
            names = [named(file) for file in files] or makefile_names(folder)
            texts = [text for name in names if (text := self.read(folder / name, name, depth))]
            if texts:
                recipes = self.makefile_recipes("\n".join(texts), folder, depth)
                yield Found(Script(names[0], recipes.text(goals)), (folder,))

    def just(
        self, args: tuple[str, ...], folders: tuple[Path, ...], depth: int
    ) -> Iterator[Found]:
        arguments = just_arguments(args)
        if arguments is None:
            return

        file, directory, words = arguments
        for start in folders:
            folder = start / named(directory) if directory else start
            path = folder / named(file) if file else find_justfile(folder)
            text = self.read(path, file or path.name, depth) if path else None
            if path is None or text is None:
                continue

            recipes = self.justfile_recipes(text, path.parent, depth)
            known = [word for word in words if word in recipes.rules]
            goals = words[:1] if words and words[0] not in recipes.rules else known
            yield Found(Script(file or path.name, recipes.text(goals)), (path.parent,))

    def read(
        self, path: Path, word: str, depth: int, *, any_text: bool = True, once: bool = False
    ) -> str | None:
        """Return the file's text if it runs as shell, else None.

        With `once`, a file read before returns None, so a script that
        runs itself ends.
        """
        try:
            mode = path.stat().st_mode
        except OSError as error:
            if error.errno in MISSING:
                return None
            raise UnreadableCommandError(f"{NOT_OPENED}: {word}") from error
        if stat.S_ISDIR(mode):
            return None
        if not stat.S_ISREG(mode):
            raise UnreadableCommandError(f"{NOT_OPENED}: {word}")
        # The kernel runs only a file it may execute.
        if not any_text and not os.access(path, os.X_OK):
            return None

        resolved = path.resolve()
        if once and resolved in self.seen:
            return None
        try:
            with path.open("rb") as file:
                head = file.read(HEAD_BYTES)
                if not any_text and not runs_as_shell(head):
                    return None
                if depth > MAX_DEPTH:
                    raise UnreadableCommandError(TOO_DEEP)
                data = head + file.read(self.budget + 1 - len(head))
        except OSError as error:
            raise UnreadableCommandError(f"{NOT_OPENED}: {word}") from error

        self.budget -= len(data)
        if self.budget < 0:
            raise UnreadableCommandError(TOO_LONG)
        self.seen.add(resolved)
        try:
            return data.decode()
        except UnicodeDecodeError as error:
            raise UnreadableCommandError(f"{NOT_TEXT}: {word}") from error

    def makefile_recipes(self, text: str, folder: Path, depth: int) -> Recipes:
        rules: dict[str, Rule] = {}
        default: str | None = None
        patterned = False
        recipe: list[str] | None = None
        lines = iter(text.split("\n"))
        for raw in lines:
            if raw.startswith(RECIPE_PREFIX) and recipe is not None:
                line = recipe_line(raw[1:].lstrip(RECIPE_MARKS))
                # Make passes a continued line to the shell whole.
                while raw.endswith("\\"):
                    raw = next(lines, "")
                    line += "\n" + recipe_line(raw.removeprefix(RECIPE_PREFIX))
                recipe.append(line)
                continue

            logical = raw
            while logical.endswith("\\"):
                logical = logical[:-1] + " " + next(lines, "")
            line = logical.split("#", 1)[0].strip()
            if not line or line.split()[0] in MAKE_CONDITIONALS:
                continue

            recipe = None
            words = line.split()
            goal = MAKE_DEFAULT_GOAL.match(line)
            rule = make_rule(line)
            if ".RECIPEPREFIX" in line:
                raise UnreadableCommandError(RECIPE_PREFIX_SET)
            if MAKE_DEFINE.match(line):
                skip_define(lines)
            elif words[0] in MAKE_INCLUDES:
                for name in words[1:]:
                    included = self.make_include(name, folder, depth)
                    inner = self.makefile_recipes(included, folder, depth + 1)
                    rules.update(inner.rules)
                    default = default or inner.default
                    patterned = patterned or inner.patterned
            elif goal:
                default = goal.group(1) or None
            elif rule:
                targets, dependencies, inline = rule
                recipe = [recipe_line(inline)] if inline else []
                for target in targets:
                    found = rules.setdefault(target, Rule([], []))
                    found.dependencies.extend(dependencies)
                    found.recipes.append(recipe)
                patterned = patterned or any(MAKE_PATTERN in target for target in targets)
                default = default or next((t for t in targets if is_goal(t)), None)
        return Recipes(rules, default, patterned=patterned)

    def make_include(self, name: str, folder: Path, depth: int) -> str:
        if BUILT & set(name) or "(" in name:
            raise UnreadableCommandError(f"{BUILT_INCLUDE}: {name}")
        return self.read(folder / name, name, depth + 1) or ""

    def justfile_recipes(self, text: str, folder: Path, depth: int) -> Recipes:
        rules: dict[str, Rule] = {}
        aliases: dict[str, str] = {}
        values: dict[str, str] = {}
        default: str | None = None
        first: str | None = None
        marked_default = False
        modules = False
        current: list[str] | None = None
        unattached: list[str] = []
        for raw in text.split("\n"):
            if raw[:1] in (" ", "\t"):
                # An indented line outside a recipe may be one the
                # reader misread, so every goal judges it.
                body = current if current is not None else unattached
                body.extend([raw.strip().lstrip("@-")] if raw.strip() else [])
                continue
            line = raw.strip()
            if not line or line.startswith("#"):
                continue

            current = None
            alias = JUST_ALIAS.match(line)
            value = JUST_TEXT.fullmatch(line)
            imported = JUST_IMPORT.match(line)
            recipe = JUST_RECIPE.match(line)
            if line.startswith("["):
                marked_default = marked_default or bool(JUST_DEFAULT_ATTRIBUTE.match(line))
            elif alias:
                aliases[alias.group(1)] = alias.group(2)
            elif value:
                values[value.group(1)] = value.group(2) or value.group(3) or ""
            elif imported:
                path = folder / named(imported.group(2))
                included = self.read(path, imported.group(2), depth + 1) or ""
                inner = self.justfile_recipes(included, path.parent, depth + 1)
                rules.update(inner.rules)
                unattached.extend(inner.always)
                modules = modules or inner.unread
            elif JUST_MODULE.match(line):
                modules = True
            elif recipe:
                name = recipe.group(1)
                dependencies = JUST_NAME.findall(recipe.group(2).split("#", 1)[0])
                current = []
                rules[name] = Rule(dependencies, [current])
                first = first or name
                if marked_default:
                    default, marked_default = name, False

        for alias, target in aliases.items():
            if target in rules:
                rules.setdefault(alias, Rule([target], []))
        for rule in rules.values():
            for body in rule.recipes:
                body[:] = [expanded(line, values) for line in shell_body(body)]
        always = tuple(expanded(line, values) for line in unattached)
        return Recipes(rules, default or first, unread=modules, always=always)


def named(word: str) -> str:
    if BUILT & set(word):
        raise UnreadableCommandError(f"{BUILT_PATH}: {word}")
    return word


def is_absolute(word: str) -> bool:
    return word.startswith(("/", HOME))


def path_key(folder: Path, word: str) -> str:
    # macOS file names ignore case, so X.SH and x.sh are one file.
    return os.path.normpath(folder / Path(word).expanduser()).casefold()


def known_folders(folders: Folders) -> tuple[Path, ...]:
    if folders.unknown:
        raise UnreadableCommandError(UNKNOWN_FOLDER)
    return folders.known


def folders_after_cd(commands: list[shellscan.SimpleCommand], start: tuple[Path, ...]) -> Folders:
    """Return each folder a relative path may start from after a cd."""
    known = list(start)
    for command in commands:
        at = shellscan.command_index(command.argv)
        if at is None or shellscan.command_name(command.argv[at]) not in DIRECTORY_CHANGERS:
            continue

        operands = [arg for arg in command.argv[at + 1 :] if not arg.startswith("-") or arg == "-"]
        target = operands[0] if operands else HOME
        if target == PREVIOUS_DIRECTORY or BUILT & set(target.removeprefix("~/")):
            return Folders(tuple(known), unknown=True)
        known.extend(folder / Path(target).expanduser() for folder in list(known))
        known = list(dict.fromkeys(known))
        if len(known) > MAX_FOLDERS:
            return Folders(tuple(known), unknown=True)
    return Folders(tuple(known))


def command_words(argv: tuple[str, ...]) -> range:
    """Return the indexes of the words `argv` may run as a command."""
    at = shellscan.command_index(argv)
    if at is None:
        return range(0)
    # shortcut: after a runner any later word may be the command, so a
    # script a runner only names is judged; parse each runner's options
    # if that blocks real use.
    if shellscan.command_name(argv[at]) in RUNNERS:
        return range(at, len(argv))
    return range(at, at + 1)


def shell_operands(args: tuple[str, ...], targets: tuple[str, ...], inputs: set[str]) -> list[str]:
    """Return the script files a shell with `args` reads."""
    words = iter(args)
    for arg in words:
        short = arg.startswith("-") and not arg.startswith("--")
        if arg == "--":
            operand = next(words, None)
            return [operand] if operand else stdin_scripts(targets, inputs)
        if arg in SHELL_OPTIONS_WITH_VALUE:
            next(words, None)
        elif not arg.startswith(("-", "+")):
            return [arg]
        elif short and SHELL_STRING in arg:
            return []
        elif short and SHELL_STDIN in arg:
            break
        elif not arg.startswith("--") and arg.endswith(SHELL_OPTION_VALUE_LETTERS):
            next(words, None)
    return stdin_scripts(targets, inputs)


def stdin_scripts(targets: tuple[str, ...], inputs: set[str]) -> list[str]:
    return [target for target in targets if target in inputs]


def input_paths(text: str) -> set[str]:
    """Return the paths `text` feeds as input with `<`."""
    script, _ = shellscan.split_heredocs(text)
    tokens = shellscan.lex(script)
    return {target for token, target in pairwise(tokens) if token == INPUT_REDIRECT}


def written_paths(
    text: str, commands: Iterable[shellscan.SimpleCommand], folders: tuple[Path, ...]
) -> set[str]:
    """Return the keys of the paths `text` may write."""
    inputs = input_paths(text)
    words: set[str] = set()
    for command in commands:
        words.update(target for target in command.targets if target not in inputs)
        at = shellscan.command_index(command.argv)
        if at is not None and shellscan.command_name(command.argv[at]) in WRITERS:
            words.update(arg for arg in command.argv[at + 1 :] if arg[:1] != "-")
    return {path_key(folder, word) for folder in folders for word in words}


def runs_as_shell(head: bytes) -> bool:
    """Say whether a file the kernel executes runs as a shell script."""
    if not head.startswith(SHEBANG):
        # A shell runs a file with no `#!` itself, unless a NUL comes
        # before its first newline.
        return b"\0" not in head.split(b"\n", 1)[0]

    words = head[2:].split(b"\n", 1)[0].decode(errors="replace").split()
    if words and PurePath(words[0]).name == "env":
        words = env_command(words[1:])
    return bool(words) and PurePath(words[0]).name in SHELLS


def env_command(words: list[str]) -> list[str]:
    """Return the words `env` runs, past its options and assignments."""
    items = iter(words)
    for word in items:
        if word in ENV_OPTIONS_WITH_VALUE:
            next(items, None)
        elif not word.startswith("-") and "=" not in word:
            return [word, *items]
    return []


def make_arguments(args: tuple[str, ...]) -> tuple[list[str], str | None, list[str]]:
    """Return a make call's makefiles, directory and goals."""
    files: list[str] = []
    directories: list[str] = []
    goals: list[str] = []
    words = iter(args)
    for arg in words:
        option, equals, value = arg.partition("=")
        if arg[:2] in MAKE_PATH_OPTIONS and len(arg) > 2:
            option, equals, value = arg[:2], "=", arg[2:]
        if option in MAKE_PATH_OPTIONS:
            value = value if equals else next(words, "")
            (files if option in MAKE_FILE_OPTIONS else directories).append(value)
        elif arg in MAKE_OPTIONS_WITH_VALUE:
            next(words, None)
        # `-j 4` takes an optional number, which is no goal.
        elif not arg.startswith("-") and "=" not in arg and not arg.isdigit():
            goals.append(arg)
    return files, os.path.join(*directories) if directories else None, goals


def makefile_names(folder: Path) -> list[str]:
    try:
        names = set(os.listdir(folder))
    except OSError:
        return []
    return [name for name in MAKEFILES if name in names][:1]


def just_arguments(args: tuple[str, ...]) -> tuple[str | None, str | None, list[str]] | None:
    """Return a just call's file, folder and words, if it runs any."""
    file: str | None = None
    directory: str | None = None
    words: list[str] = []
    items = iter(args)
    for arg in items:
        option, equals, value = arg.partition("=")
        if option in JUST_NO_RUN:
            return None
        if option in JUST_FILE_OPTIONS:
            file = value if equals else next(items, "")
        elif option in JUST_DIRECTORY_OPTIONS:
            directory = value if equals else next(items, "")
        elif arg == JUST_SET:
            next(items, None)
            next(items, None)
        elif arg in JUST_OPTIONS_WITH_VALUE:
            next(items, None)
        elif not arg.startswith("-") and "=" not in arg:
            words.append(arg)
    return file, directory, words


def find_justfile(folder: Path) -> Path | None:
    # just looks for its file in each parent folder in turn.
    for parent in (folder, *folder.parents):
        for name in JUSTFILES:
            if (parent / name).is_file():
                return parent / name
    return None


def make_rule(line: str) -> tuple[list[str], list[str], str] | None:
    """Return a rule line's targets, dependencies and inline recipe."""
    before, colon, after = line.partition(":")
    after = after.removeprefix(":")
    if not colon or "=" in before or after.startswith("="):
        return None

    dependencies, _, inline = after.partition(";")
    return before.split(), dependencies.split(), inline.strip()


def is_goal(target: str) -> bool:
    return not target.startswith(".") and MAKE_PATTERN not in target


def recipe_line(line: str) -> str:
    # Make turns `$$` into `$`, and `$(MAKE)` runs make itself.
    escaped = line.replace("$$", ESCAPED_DOLLAR)
    for variable in MAKE_SELF:
        escaped = escaped.replace(variable, "make")
    return escaped.replace(ESCAPED_DOLLAR, "$")


def skip_define(lines: Iterator[str]) -> None:
    # shortcut: a define body is a variable a recipe may run as $(name);
    # judge define bodies if a Makefile is found hiding a command so.
    for line in lines:
        if line.strip() == "endef":
            return


def shell_body(body: list[str]) -> list[str]:
    # A recipe with a `#!` line runs that program; only shell is read.
    if body and body[0].startswith("#!") and not runs_as_shell(body[0].encode()):
        return []
    return body


def expanded(line: str, values: dict[str, str]) -> str:
    """Put each plain text variable into its `{{...}}`."""

    def value(match: re.Match[str]) -> str:
        return values.get(match.group(1).strip(), UNKNOWN_EXPRESSION)

    return JUST_EXPRESSION.sub(value, line)
