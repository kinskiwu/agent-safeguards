"""Read the shell scripts and make or just recipes a command runs."""

import os
import re
import stat
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path, PurePath
from typing import NamedTuple

from agentic import shellscan
from agentic.shellscan import UnreadableCommandError

# Each guard reads about 30 microseconds a byte, so this keeps a call
# inside the 10-second hook timeout.
MAX_BYTES = 32 * 1024
MAX_DEPTH = 4
HEAD_BYTES = 1024
SHEBANG = b"#!"

SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh"})
SOURCES = frozenset({"source", "."})
MAKES = frozenset({"make", "gmake"})
JUST = "just"
# Commands that run a later word as the command.
RUNNERS = frozenset({"sudo", "doas", "env", "exec", "command", "nice", "nohup", "timeout"})
SHELL_SUFFIXES = (".sh", ".bash", ".zsh", ".ksh")
# A word with these the shell expands, so its file is unknown.
BUILT = frozenset("$`*?[{")
OUTPUT_REDIRECTS = frozenset({">", ">>", ">|", "&>", "&>>", "<>"})
INPUT_REDIRECT = "<"
WRITERS = frozenset({"tee"})

SHELL_OPTIONS_WITH_VALUE = frozenset({"--rcfile", "--init-file"})
# `-c` runs a string the reader already follows; `-s` reads stdin.
SHELL_STRING = "c"
SHELL_STDIN = "s"
SHELL_OPTION_VALUE_LETTERS = ("o", "O")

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
JUST_IMPORT = re.compile(r"import\??\s+(['\"])(.*)\1")
JUST_MODULE = re.compile(r"mod\??\s")
JUST_NAME = re.compile(r"[A-Za-z_][\w-]*")
JUST_DEFAULT_ATTRIBUTE = re.compile(r"\[(?:.*[\s,])?default[\s,\]]")

TOO_LONG = f"scripts longer than {MAX_BYTES} bytes in all"
TOO_DEEP = f"scripts nested more than {MAX_DEPTH} deep"
WRITTEN = "a script the same command writes"
BUILT_PATH = "a script path the shell builds"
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


class Rule(NamedTuple):
    dependencies: list[str]
    lines: list[str]


class Recipes(NamedTuple):
    rules: dict[str, Rule]
    default: str | None
    # A goal the file does not name may come from a module not read.
    unread: bool = False

    def text(self, goals: list[str]) -> str:
        goals = goals or ([self.default] if self.default else [])
        unknown = any(goal not in self.rules for goal in goals)
        if unknown and self.unread:
            raise UnreadableCommandError(UNREAD_MODULE)
        # An unknown goal may match a pattern rule: judge every recipe.
        if unknown:
            return "\n".join(line for rule in self.rules.values() for line in rule.lines)

        lines: list[str] = []
        seen: set[str] = set()
        pending = list(reversed(goals))
        while pending:
            goal = pending.pop()
            if goal in seen or goal not in self.rules:
                continue
            seen.add(goal)
            pending.extend(reversed(self.rules[goal].dependencies))
            lines.extend(self.rules[goal].lines)
        return "\n".join(lines)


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

    def scripts(self, text: str, folders: tuple[Path, ...], depth: int) -> Iterator[Found]:
        written, inputs = redirected_paths(text)
        for command in shellscan.simple_commands(text):
            for found in self.command_scripts(command, folders, written, inputs, depth):
                yield found
                yield from self.scripts(found.script.text, found.folders, depth + 1)

    def command_scripts(
        self,
        command: shellscan.SimpleCommand,
        folders: tuple[Path, ...],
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
            elif name in SOURCES and args:
                yield from self.shell_file(args[0], folders, written, depth, any_text=True)
            elif name in MAKES:
                yield from self.make(args, folders[0], depth)
            elif name == JUST:
                yield from self.just(args, folders[0], depth)
            elif "/" in argv[at]:
                yield from self.shell_file(argv[at], folders, written, depth, any_text=False)

    def shell_file(
        self,
        word: str,
        folders: tuple[Path, ...],
        written: set[str],
        depth: int,
        *,
        any_text: bool,
    ) -> Iterator[Found]:
        if BUILT & set(word.removeprefix("~/")):
            if any_text or word.endswith(SHELL_SUFFIXES):
                raise UnreadableCommandError(f"{BUILT_PATH}: {word}")
            return
        if os.path.normpath(word) in written:
            raise UnreadableCommandError(f"{WRITTEN}: {word}")

        for folder in folders:
            path = folder / Path(word).expanduser()
            text = self.read(path, word, depth, any_text=any_text, once=True)
            if text is not None:
                # A script runs in its caller's folder, and often names
                # a file beside itself.
                yield Found(Script(word, text), tuple(dict.fromkeys((folders[0], path.parent))))
                return

    def make(self, args: tuple[str, ...], folder: Path, depth: int) -> Iterator[Found]:
        files, directory, goals = make_arguments(args)
        folder = folder / named(directory) if directory else folder
        names = [named(file) for file in files] or [
            name for name in MAKEFILES if (folder / name).is_file()
        ][:1]
        texts = [text for name in names if (text := self.read(folder / name, name, depth))]
        if not texts:
            return

        recipes = self.makefile_recipes("\n".join(texts), folder, depth)
        yield Found(Script(names[0], recipes.text(goals)), (folder,))

    def just(self, args: tuple[str, ...], folder: Path, depth: int) -> Iterator[Found]:
        arguments = just_arguments(args)
        if arguments is None:
            return

        file, directory, words = arguments
        folder = folder / named(directory) if directory else folder
        path = folder / named(file) if file else find_justfile(folder)
        text = self.read(path, file or path.name, depth) if path else None
        if path is None or text is None:
            return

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
        except OSError:
            return None
        if stat.S_ISDIR(mode):
            return None
        if not stat.S_ISREG(mode):
            raise UnreadableCommandError(f"{NOT_OPENED}: {word}")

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
        targets: list[str] = []
        lines = iter(text.split("\n"))
        for raw in lines:
            if raw.startswith(RECIPE_PREFIX) and targets:
                line = recipe_line(raw[1:].lstrip(RECIPE_MARKS))
                # Make passes a continued line to the shell whole.
                while raw.endswith("\\"):
                    raw = next(lines, "")
                    line += "\n" + recipe_line(raw.removeprefix(RECIPE_PREFIX))
                for target in targets:
                    rules[target].lines.append(line)
                continue

            logical = raw
            while logical.endswith("\\"):
                logical = logical[:-1] + " " + next(lines, "")
            line = logical.split("#", 1)[0].strip()
            if not line or line.split()[0] in MAKE_CONDITIONALS:
                continue

            targets = []
            words = line.split()
            goal = MAKE_DEFAULT_GOAL.match(line)
            rule = make_rule(line)
            if ".RECIPEPREFIX" in line:
                raise UnreadableCommandError(RECIPE_PREFIX_SET)
            if MAKE_DEFINE.match(line):
                skip_define(lines)
            elif words[0] in MAKE_INCLUDES:
                for name in words[1:]:
                    inner = self.makefile_recipes(
                        self.make_include(name, folder, depth), folder, depth
                    )
                    rules.update(inner.rules)
                    default = default or inner.default
            elif goal:
                default = goal.group(1) or None
            elif rule:
                targets, dependencies, inline = rule
                for target in targets:
                    found = rules.setdefault(target, Rule([], []))
                    found.dependencies.extend(dependencies)
                    found.lines.extend([recipe_line(inline)] if inline else [])
                default = default or next((t for t in targets if is_goal(t)), None)
        return Recipes(rules, default)

    def make_include(self, name: str, folder: Path, depth: int) -> str:
        if BUILT & set(name) or "(" in name:
            raise UnreadableCommandError(f"{BUILT_INCLUDE}: {name}")
        return self.read(folder / name, name, depth + 1) or ""

    def justfile_recipes(self, text: str, folder: Path, depth: int) -> Recipes:
        rules: dict[str, Rule] = {}
        aliases: dict[str, str] = {}
        default: str | None = None
        first: str | None = None
        marked_default = False
        modules = False
        current: Rule | None = None
        unattached: list[str] = []
        for raw in text.split("\n"):
            if raw[:1] in (" ", "\t"):
                # An indented line outside a recipe may be one the
                # reader misread, so every goal judges it.
                body = current.lines if current is not None else unattached
                body.extend([raw.strip().lstrip("@-")] if raw.strip() else [])
                continue
            line = raw.strip()
            if not line or line.startswith("#"):
                continue

            current = None
            alias = JUST_ALIAS.match(line)
            imported = JUST_IMPORT.match(line)
            recipe = JUST_RECIPE.match(line)
            if line.startswith("["):
                marked_default = marked_default or bool(JUST_DEFAULT_ATTRIBUTE.match(line))
            elif alias:
                aliases[alias.group(1)] = alias.group(2)
            elif imported:
                path = folder / named(imported.group(2))
                inner = self.justfile_recipes(
                    self.read(path, imported.group(2), depth + 1) or "", path.parent, depth
                )
                rules.update(inner.rules)
                modules = modules or inner.unread
            elif JUST_MODULE.match(line):
                modules = True
            elif recipe:
                name = recipe.group(1)
                dependencies = JUST_NAME.findall(recipe.group(2).split("#", 1)[0])
                current = rules.setdefault(name, Rule(dependencies, []))
                first = first or name
                if marked_default:
                    default, marked_default = name, False

        for alias, target in aliases.items():
            if target in rules:
                rules.setdefault(alias, Rule([target], []))
        for rule in rules.values():
            drop_foreign_shebang(rule)
            rule.lines.extend(unattached)
        return Recipes(rules, default or first, unread=modules)


def named(word: str) -> str:
    if BUILT & set(word):
        raise UnreadableCommandError(f"{BUILT_PATH}: {word}")
    return word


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


def redirected_paths(text: str) -> tuple[set[str], set[str]]:
    """Return the paths `text` writes, and those it feeds as input."""
    script, _ = shellscan.split_heredocs(text)
    tokens = shellscan.lex(script)
    written: set[str] = set()
    inputs: set[str] = set()
    for token, target in pairwise(tokens):
        if token in OUTPUT_REDIRECTS:
            written.add(os.path.normpath(target))
        elif token == INPUT_REDIRECT:
            inputs.add(target)

    for argv in shellscan.shell_commands(text):
        at = shellscan.command_index(argv)
        if at is not None and shellscan.command_name(argv[at]) in WRITERS:
            written.update(os.path.normpath(arg) for arg in argv[at + 1 :] if arg[:1] != "-")
    return written, inputs


def runs_as_shell(head: bytes) -> bool:
    """Say whether a file the kernel executes runs as a shell script."""
    if not head.startswith(SHEBANG):
        # A shell runs a text file with no `#!` itself.
        return b"\0" not in head

    words = head[2:].split(b"\n", 1)[0].decode(errors="replace").split()
    if words and PurePath(words[0]).name == "env":
        words = [word for word in words[1:] if not word.startswith("-") and "=" not in word]
    return bool(words) and PurePath(words[0]).name in SHELLS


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
    return not target.startswith(".") and "%" not in target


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


def drop_foreign_shebang(rule: Rule) -> None:
    # A recipe with a `#!` line runs that program; only shell is read.
    if rule.lines and rule.lines[0].startswith("#!") and not runs_as_shell(rule.lines[0].encode()):
        rule.lines.clear()
