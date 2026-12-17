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
MAX_BYTES = 64 * 1024
# A Makefile read once may be judged for many goals.
MAX_JUDGED_BYTES = 2 * MAX_BYTES
MAX_DEPTH = 4
MAX_FOLDERS = 16
HEAD_BYTES = 1024
SHEBANG = b"#!"
# A missing file runs nothing; any other stat error is unknown.
MISSING = frozenset({errno.ENOENT, errno.ENOTDIR, errno.ENAMETOOLONG})

SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh"})
SOURCES = frozenset({"source", "."})
MAKES = frozenset({"make", "gmake"})
JUST = "just"
# Commands that run a later word as the command.
RUNNERS = frozenset(
    {"sudo", "doas", "env", "exec", "command", "builtin", "nice", "nohup", "timeout"}
    | {"stdbuf", "setsid", "caffeinate", "chrt", "ionice", "taskset", "flock", "xargs"}
    | {"nocorrect", "noglob", "unbuffer", "coproc"}
)
DIRECTORY_CHANGERS = frozenset({"cd", "pushd"})
BUILTIN_PREFIXES = frozenset({"builtin", "command"})
# Words a script uses for its own folder.
SCRIPT_FOLDER_WORDS = (
    '$(dirname "$0")',
    "$(dirname $0)",
    '$(dirname "${BASH_SOURCE[0]}")',
    "$(dirname ${BASH_SOURCE[0]})",
    '$(dirname "$BASH_SOURCE")',
    "${0%/*}",
)
MODE_CHANGER = "chmod"
# Words the shell turns into a folder the guard knows.
PWD_WORDS = ("$PWD", "${PWD}", "$(pwd)")
HOME_WORDS = ("$HOME", "${HOME}")
# A command that sets these changes what the words above name.
FOLDER_NAMES_SET = re.compile(r"\b(?:HOME|PWD)\s*=|\bpwd\s*(?:\(|=)|\bfunction\s+pwd\b")
# Make expands these in a recipe to a value the guard does not know.
MAKE_VALUE = "${MAKE_VALUE}"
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
ENV_OPTIONS_WITH_VALUE = frozenset({"-u", "--unset", "-C", "--chdir", "-P"})
# bash reads a file with no `#!` as binary when a NUL comes before the
# first newline in its first 80 bytes.
BINARY_SAMPLE_BYTES = 80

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
# An old-style suffix rule such as `.c.o:` builds any matching file.
SUFFIX_RULE = re.compile(r"\.[a-z0-9_]+(?:\.[a-z0-9_]+)?")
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
# just picks a recipe at run time, so the goal is unknown.
JUST_CHOOSE = "--choose"
JUST_WORKING_DIRECTORY = re.compile(
    r"""(?:set\s+working-directory\s*:=|working-directory\s*[:(])\s*(['"])([^'"]*)\1\s*(?:[\])]|$)"""
)
JUST_NO_CD = "no-cd"
# These list or show recipes and run none.
JUST_NO_RUN = frozenset(
    {"-l", "--list", "--summary", "-s", "--show", "--dump", "--evaluate", "--fmt"}
    | {"-h", "--help", "-V", "--version", "--variables", "--groups", "--init"}
    | {"-e", "--edit", "--completions", "--changelog"}
)
JUST_RECIPE = re.compile(r"""@?([A-Za-z_][\w-]*)((?:'[^']*'|"[^"]*"|[^:'"])*):(?!=)(.*)""")
JUST_QUOTED = re.compile(r"""'[^']*'|"[^"]*\"""")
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
TOO_MUCH = f"script text longer than {MAX_JUDGED_BYTES} bytes to judge"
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
    # The folder of a shell script, for `$(dirname "$0")`.
    script_folder: Path | None = None


class Folders(NamedTuple):
    """Where a relative path in a command may point."""

    known: tuple[Path, ...]
    # A cd to a folder the shell builds makes any relative path unknown.
    unknown: bool = False


class Changes(NamedTuple):
    """What a command does to files before a script in it runs."""

    written: set[str]
    inputs: set[str]
    folder_names_set: bool


class Rule(NamedTuple):
    dependencies: list[str]
    # The targets of one rule line share its recipe list.
    recipes: list[list[str]]


class Recipes(NamedTuple):
    rules: dict[str, Rule]
    default: str | None
    # A goal the file does not name may come from a module not read.
    unread: bool = False
    # Lines every goal judges.
    always: tuple[str, ...] = ()
    # Folders a recipe runs in, besides the file's own.
    folders: tuple[str, ...] = ()
    # A recipe runs in the folder just was called from.
    no_cd: bool = False
    # Makefiles make remakes before any goal.
    remade: tuple[str, ...] = ()

    def text(self, goals: list[str]) -> str:
        reached = self.reached(goals or ([self.default] if self.default else []), self.remade)
        if reached is None and self.unread:
            raise UnreadableCommandError(UNREAD_MODULE)

        # A goal the reader cannot follow may run any recipe.
        rules = self.rules.values() if reached is None else [self.rules[t] for t in reached]
        recipes = {id(recipe): recipe for rule in rules for recipe in rule.recipes}
        return "\n".join([*(line for recipe in recipes.values() for line in recipe), *self.always])

    def reached(self, goals: list[str], remade: tuple[str, ...] = ()) -> list[str] | None:
        """Return the targets `goals` run, or None if one is unknown."""
        reached: list[str] = []
        pending = [*remade, *reversed(goals)]
        patterns_added = False
        while pending:
            target = pending.pop()
            if target in reached:
                continue
            if target in self.rules:
                reached.append(target)
                pending.extend(reversed(self.rules[target].dependencies))
            elif target in goals or BUILT & set(target):
                return None
            elif target in remade:
                pending.extend(t for t in self.rules if builds(t, target))
            elif not patterns_added:
                # A pattern or suffix rule may build a dependency with
                # no rule of its own.
                patterns_added = True
                pending.extend(t for t in self.rules if is_pattern(t))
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
        self.judged = MAX_JUDGED_BYTES
        self.mode_changed = False
        self.seen: set[Path] = set()
        self.texts: dict[Path, str] = {}
        self.recipes: dict[tuple[object, ...], Recipes] = {}
        self.found: set[tuple[str, tuple[Path, ...]]] = set()

    def scripts(
        self,
        text: str,
        start: tuple[Path, ...],
        depth: int,
        script_folder: Path | None = None,
        source: str = "",
    ) -> Iterator[Found]:
        try:
            commands = list(shellscan.simple_commands(text))
            inputs = input_paths(text)
        except UnreadableCommandError as error:
            raise UnreadableCommandError(
                f"{error} in {source}" if source else str(error)
            ) from error

        everywhere = Folders(start)
        for command in commands:
            everywhere = after_cd(command, everywhere, script_folder)
        changes = Changes(
            written_paths(text, commands, everywhere.known),
            inputs,
            bool(FOLDER_NAMES_SET.search(text)),
        )
        self.mode_changed = self.mode_changed or changes_mode(commands)

        folders = Folders(start)
        for command in commands:
            folders = after_cd(command, folders, script_folder)
            for found in self.command_scripts(command, folders, changes, depth, script_folder):
                key = (found.script.text, found.folders)
                if key in self.found:
                    continue
                self.found.add(key)
                self.judged -= len(found.script.text)
                if self.judged < 0:
                    raise UnreadableCommandError(TOO_MUCH)

                yield found
                yield from self.scripts(
                    found.script.text,
                    found.folders,
                    depth + 1,
                    found.script_folder,
                    found.script.source,
                )

    def command_scripts(
        self,
        command: shellscan.SimpleCommand,
        folders: Folders,
        changes: Changes,
        depth: int,
        script_folder: Path | None,
    ) -> Iterator[Found]:
        argv = command.argv
        for at in command_words(argv):
            name = shellscan.command_name(argv[at])
            args = argv[at + 1 :]
            if name in SHELLS:
                for word in shell_operands(args, command.targets, changes.inputs):
                    yield from self.shell_file(
                        word, folders, changes, depth, script_folder, any_text=True
                    )
            elif name in SOURCES:
                for word in args[args[:1] == ("--",) :][:1]:
                    yield from self.shell_file(
                        word, folders, changes, depth, script_folder, any_text=True
                    )
            elif name in MAKES:
                yield from self.make(args, known_folders(folders), depth)
            elif name == JUST:
                yield from self.just(args, known_folders(folders), depth)
            elif "/" in argv[at]:
                yield from self.shell_file(
                    argv[at], folders, changes, depth, script_folder, any_text=False
                )

    def shell_file(
        self,
        word: str,
        folders: Folders,
        changes: Changes,
        depth: int,
        script_folder: Path | None,
        *,
        any_text: bool,
    ) -> Iterator[Found]:
        names = folders if not changes.folder_names_set else Folders((), unknown=True)
        for known in known_words(word, names, script_folder, home=not changes.folder_names_set):
            yield from self.script_file(known, folders, changes, depth, any_text=any_text)

    def script_file(
        self, word: str, folders: Folders, changes: Changes, depth: int, *, any_text: bool
    ) -> Iterator[Found]:
        # shortcut: a built path not named as a shell script is not
        # read; block it too if agents run scripts that way.
        if BUILT & set(word.removeprefix("~/")):
            if any_text or word.endswith(SHELL_SUFFIXES):
                raise UnreadableCommandError(f"{BUILT_PATH}: {word}")
            return
        keys = {path_key(folder, word) for folder in folders.known}
        if changes.written & keys:
            raise UnreadableCommandError(f"{WRITTEN}: {word}")
        if not is_absolute(word) and folders.unknown:
            raise UnreadableCommandError(UNKNOWN_FOLDER)

        # The command may have changed folder, so judge each match.
        executable = any_text or self.mode_changed
        for folder in folders.known:
            path = folder / Path(word).expanduser()
            if is_venv_activate(path):
                continue
            text = self.read(
                path, word, depth, any_text=any_text, executable=executable, once=True
            )
            if text is not None:
                # A script runs in its caller's folder, and often names
                # a file beside itself.
                inner = tuple(dict.fromkeys((folders.known[0], path.parent)))
                yield Found(Script(word, text), inner, path.parent)

    def make(
        self, args: tuple[str, ...], folders: tuple[Path, ...], depth: int
    ) -> Iterator[Found]:
        files, directory, goals = make_arguments(args)
        for start in folders:
            folder = start / named(directory) if directory else start
            names = [named(file) for file in files] or makefile_names(folder)
            texts = [text for name in names if (text := self.read(folder / name, name, depth))]
            if texts:
                key = ("make", folder, *names)
                if key not in self.recipes:
                    parsed = self.makefile_recipes("\n".join(texts), folder, depth)
                    remade = (*names, *parsed.remade)
                    self.recipes[key] = parsed._replace(remade=remade)
                yield Found(Script(names[0], self.recipes[key].text(goals)), (folder,))

    def just(
        self, args: tuple[str, ...], folders: tuple[Path, ...], depth: int
    ) -> Iterator[Found]:
        arguments = just_arguments(args)
        if arguments is None:
            return

        file, directory, words, overrides = arguments
        for start in folders:
            folder = start / named(directory) if directory else start
            path = folder / named(file) if file else find_justfile(folder)
            text = self.read(path, file or path.name, depth) if path else None
            if path is None or text is None:
                continue

            key = ("just", path, overrides)
            if key not in self.recipes:
                self.recipes[key] = self.justfile_recipes(text, path.parent, depth, overrides)
            recipes = self.recipes[key]
            known = [word for word in words if word in recipes.rules]
            goals = words[:1] if words and words[0] not in recipes.rules else known
            runs_in = (
                path.parent,
                *(path.parent / named(folder) for folder in recipes.folders),
                *((start,) if recipes.no_cd else ()),
            )
            yield Found(Script(file or path.name, recipes.text(goals)), runs_in)

    def read(
        self,
        path: Path,
        word: str,
        depth: int,
        *,
        any_text: bool = True,
        executable: bool = True,
        once: bool = False,
    ) -> str | None:
        """Return the file's text if it runs as shell, else None.

        With `once`, a file read before returns None, so a script that
        runs itself ends. Without it, a file read before costs nothing.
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
        if not executable and not os.access(path, os.X_OK):
            return None

        resolved = path.resolve()
        if not once and resolved in self.texts:
            if depth > MAX_DEPTH:
                raise UnreadableCommandError(TOO_DEEP)
            return self.texts[resolved]
        if resolved in self.seen:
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
            text = data.decode()
        except UnicodeDecodeError as error:
            raise UnreadableCommandError(f"{NOT_TEXT}: {word}") from error
        if not once:
            self.texts[resolved] = text
        return text

    def makefile_recipes(self, text: str, folder: Path, depth: int) -> Recipes:
        rules: dict[str, Rule] = {}
        default: str | None = None
        recipe: list[str] | None = None
        included_names: list[str] = []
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
                    included_names.extend((os.path.normpath(name), *inner.remade))
            elif goal:
                default = goal.group(1) or None
            elif rule:
                targets, dependencies, inline = rule
                recipe = [recipe_line(inline)] if inline else []
                for target in targets:
                    found = rules.setdefault(target, Rule([], []))
                    found.dependencies.extend(dependencies)
                    found.recipes.append(recipe)
                default = default or next((t for t in targets if is_goal(t)), None)

        return Recipes(rules, default, remade=tuple(included_names))

    def make_include(self, name: str, folder: Path, depth: int) -> str:
        if BUILT & set(name) or "(" in name:
            raise UnreadableCommandError(f"{BUILT_INCLUDE}: {name}; name the include")
        return self.read(folder / name, name, depth + 1) or ""

    def justfile_recipes(
        self, text: str, folder: Path, depth: int, overrides: frozenset[str] = frozenset()
    ) -> Recipes:
        rules: dict[str, Rule] = {}
        parameters: dict[str, set[str]] = {}
        aliases: dict[str, str] = {}
        values: dict[str, str] = {}
        default: str | None = None
        first: str | None = None
        marked_default = False
        modules = False
        current: list[str] | None = None
        unattached: list[str] = []
        folders: list[str] = []
        no_cd = False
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
            if "working-directory" in line:
                working = JUST_WORKING_DIRECTORY.search(line)
                if working is None:
                    raise UnreadableCommandError(UNKNOWN_FOLDER)
                folders.append(working.group(2))
            no_cd = no_cd or (line.startswith("[") and JUST_NO_CD in line)
            if line.startswith("["):
                marked_default = marked_default or bool(JUST_DEFAULT_ATTRIBUTE.match(line))
            elif alias:
                aliases[alias.group(1)] = alias.group(2)
            elif value:
                values[value.group(1)] = value.group(2) or value.group(3) or ""
            elif imported:
                path = folder / named(imported.group(2))
                included = self.read(path, imported.group(2), depth + 1) or ""
                inner = self.justfile_recipes(included, path.parent, depth + 1, overrides)
                rules.update(inner.rules)
                unattached.extend(inner.always)
                folders.extend(inner.folders)
                no_cd = no_cd or inner.no_cd
                modules = modules or inner.unread
            elif JUST_MODULE.match(line):
                modules = True
            elif recipe:
                name = recipe.group(1)
                dependencies = JUST_NAME.findall(recipe.group(3).split("#", 1)[0])
                parameters[name] = set(JUST_NAME.findall(JUST_QUOTED.sub(" ", recipe.group(2))))
                current = []
                rules[name] = Rule(dependencies, [current])
                first = first or name
                if marked_default:
                    default, marked_default = name, False

        for alias, target in aliases.items():
            if target in rules:
                rules.setdefault(alias, Rule([target], []))
        # A value the command line sets or a parameter names is unknown.
        fixed = {name: value for name, value in values.items() if name not in overrides}
        for name, rule in rules.items():
            known = {k: v for k, v in fixed.items() if k not in parameters.get(name, set())}
            for body in rule.recipes:
                body[:] = [expanded(line, known) for line in shell_body(body)]
        always = tuple(expanded(line, fixed) for line in unattached)
        if any("{{" in folder for folder in folders):
            raise UnreadableCommandError(UNKNOWN_FOLDER)
        return Recipes(
            rules,
            default or first,
            unread=modules,
            always=always,
            folders=tuple(folders),
            no_cd=no_cd,
        )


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


def after_cd(
    command: shellscan.SimpleCommand, folders: Folders, script_folder: Path | None
) -> Folders:
    """Return where a relative path may start from after `command`."""
    argv = command.argv
    at = shellscan.command_index(argv)
    while at is not None and at + 1 < len(argv) and argv[at] in BUILTIN_PREFIXES:
        at += 1
    if at is None or shellscan.command_name(argv[at]) not in DIRECTORY_CHANGERS:
        return folders
    if folders.unknown:
        return folders

    operands = [arg for arg in argv[at + 1 :] if not arg.startswith("-") or arg == "-"]
    target = in_script_folder(operands[0], script_folder) if operands else HOME
    if target == PREVIOUS_DIRECTORY or BUILT & set(target.removeprefix("~/")):
        return Folders(folders.known, unknown=True)

    # A cd in a subshell leaves its caller where it was: keep both.
    moved = (Path(os.path.normpath(f / Path(target).expanduser())) for f in folders.known)
    known = tuple(dict.fromkeys((*folders.known, *moved)))
    return Folders(known, unknown=len(known) > MAX_FOLDERS)


def known_words(
    word: str, folders: Folders, script_folder: Path | None, *, home: bool = True
) -> list[str]:
    """Return the paths `word` names when a known folder starts it."""
    for prefixes, bases in (
        (PWD_WORDS, () if folders.unknown else folders.known),
        (HOME_WORDS, (Path.home(),) if home else ()),
    ):
        for prefix in prefixes:
            rest = word.removeprefix(prefix)
            if bases and rest != word and rest[:1] in ("", "/"):
                return [str(base) + rest for base in bases]
    return [in_script_folder(word, script_folder)]


def in_script_folder(word: str, script_folder: Path | None) -> str:
    for prefix in SCRIPT_FOLDER_WORDS:
        if script_folder is not None and word.startswith(prefix):
            return str(script_folder) + word.removeprefix(prefix)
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


def changes_mode(commands: Iterable[shellscan.SimpleCommand]) -> bool:
    """Say whether a `chmod` anywhere may make a script executable."""
    return any(
        shellscan.command_name(word) == MODE_CHANGER
        for command in commands
        for word in command.argv
    )


def runs_as_shell(head: bytes) -> bool:
    """Say whether a file the kernel executes runs as a shell script."""
    if not head.startswith(SHEBANG):
        # A shell runs a file with no `#!` itself, unless it reads as
        # binary.
        return b"\0" not in head[:BINARY_SAMPLE_BYTES].split(b"\n", 1)[0]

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


def just_arguments(
    args: tuple[str, ...],
) -> tuple[str | None, str | None, list[str], frozenset[str]] | None:
    """Return a just call's file, folder, words and set variables."""
    file: str | None = None
    directory: str | None = None
    words: list[str] = []
    overrides: set[str] = set()
    items = iter(args)
    for arg in items:
        option, equals, value = arg.partition("=")
        if option in JUST_NO_RUN:
            return None
        if option == JUST_CHOOSE:
            words.insert(0, JUST_CHOOSE)
        elif option in JUST_FILE_OPTIONS:
            file = value if equals else next(items, "")
        elif option in JUST_DIRECTORY_OPTIONS:
            directory = value if equals else next(items, "")
        elif arg == JUST_SET:
            overrides.add(next(items, ""))
            next(items, None)
        elif arg in JUST_OPTIONS_WITH_VALUE:
            next(items, None)
        elif not arg.startswith("-") and "=" in arg:
            overrides.add(option)
        elif not arg.startswith("-"):
            words.append(arg)
    return file, directory, words, frozenset(overrides)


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


def is_pattern(target: str) -> bool:
    return (
        MAKE_PATTERN in target or bool(BUILT & set(target)) or bool(SUFFIX_RULE.fullmatch(target))
    )


def builds(target: str, name: str) -> bool:
    """Say whether pattern or suffix rule `target` may build `name`."""
    if MAKE_PATTERN in target:
        prefix, suffix = target.split(MAKE_PATTERN, 1)
        return (
            len(name) > len(prefix) + len(suffix) - 1
            and name.startswith(prefix)
            and name.endswith(suffix)
        )
    if SUFFIX_RULE.fullmatch(target):
        return name.endswith(target[target.rindex(".") :])
    # shortcut: a built target such as `$(BIN):` is taken not to remake
    # a makefile; match it too if one is found hiding a command so.
    return False


def is_venv_activate(path: Path) -> bool:
    # shortcut: a virtualenv's activate script is trusted unread, since
    # the reader refuses the one uv writes; read it if one hides a push.
    return (
        path.name.split(".")[0] == "activate"
        and path.parent.name == "bin"
        and (path.parent.parent / "pyvenv.cfg").is_file()
    )


def is_goal(target: str) -> bool:
    return not target.startswith(".") and MAKE_PATTERN not in target


def recipe_line(line: str) -> str:
    # Make turns `$$` into `$`, and `$(MAKE)` runs make itself.
    escaped = line.replace("$$", ESCAPED_DOLLAR)
    for variable in MAKE_SELF:
        escaped = escaped.replace(variable, "make")
    for word in (*PWD_WORDS, *HOME_WORDS):
        escaped = escaped.replace(word, MAKE_VALUE)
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
