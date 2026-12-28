"""Split shell commands into simple commands and tokens for guards."""

import re
import shlex
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from itertools import takewhile
from pathlib import PurePath
from typing import NamedTuple

SEPARATORS = "();<>|&`\n"
# Operators whose next word names a file, a descriptor, a heredoc's
# delimiter or a here-string, not an argument.
HERE_STRING = "<<<"
REDIRECTS = frozenset({"<", ">", ">>", ">|", "<>", "<&", ">&", "&>", "&>>", "<<", HERE_STRING})
# The descriptor a redirect starts with, as in `2>/dev/null`; after a
# `>&` or `<&` the number is the redirect's word.
FD_NUMBER = re.compile(r"[0-9]+(?=[<>])")
DUPLICATIONS = (">&", "<&")
BACKTICK = "`"
PAREN = "("
PROCESS_SUBSTITUTIONS = frozenset({"<(", ">("})
SUBSTITUTIONS = ("$(", BACKTICK)
BUILT_COMMAND_MARKERS = ("$", BACKTICK)
# The command word a substitution in command position writes.
WRITTEN_WORD = "$()"
# What the shell expands into a word the guard cannot read.
EXPANSIONS = frozenset("${}`")
UNREAD_SUBCOMMAND = "a git subcommand hidden by $, braces or a backtick"
UNREAD_XARGS = "git run by xargs, which adds words to it"
# Reserved words that may come before the command a line runs.
COMMAND_PREFIXES = frozenset(
    {"!", "{", "do", "elif", "else", "if", "then", "time", "until", "while"}
)
TIME_OPTIONS = frozenset({"-p", "--"})
# GNU and BSD xargs options that take the next word as their value,
# and the short ones that take only the rest of their own word.
XARGS_OPTIONS_WITH_VALUE = frozenset(
    {"-a", "-d", "-E", "-I", "-J", "-L", "-n", "-P", "-R", "-S", "-s"}
    | {"--arg-file", "--delimiter", "--max-args", "--max-chars", "--max-procs"}
    | {"--process-slot-var"}
)
XARGS_ATTACHED_VALUE = frozenset("eil")
SHELLS = frozenset({"bash", "sh", "zsh"})
# Builtins that run the builtin after them, as in `command eval`.
EVAL_PREFIXES = frozenset({"builtin", "command"})
# Commands that run the command after them, as `sudo env` does: the
# options that take the next word as their value, and how many plain
# words come before the command (`timeout 5 env`).
RUNNERS: dict[str, tuple[frozenset[str], int]] = {
    "sudo": (
        frozenset({"-u", "-g", "-h", "-p", "-C", "-D", "-R", "-T", "-U", "-r", "-t"})
        | {"--user", "--group", "--host", "--prompt", "--chdir", "--chroot", "--role", "--type"}
        | {"--other-user", "--close-from", "--command-timeout"},
        0,
    ),
    "doas": (frozenset({"-u", "-C", "-a"}), 0),
    "env": (
        frozenset({"-u", "--unset", "-C", "--chdir", "-S", "--split-string", "-P", "-a"})
        | {"--argv0"},
        0,
    ),
    "exec": (frozenset({"-a"}), 0),
    "nohup": (frozenset(), 0),
    "nice": (frozenset({"-n", "--adjustment"}), 0),
    "timeout": (frozenset({"-s", "-k", "--signal", "--kill-after"}), 1),
    "gtimeout": (frozenset({"-s", "-k", "--signal", "--kill-after"}), 1),
    "stdbuf": (frozenset({"-i", "-o", "-e", "--input", "--output", "--error"}), 0),
    "setsid": (frozenset(), 0),
    "command": (frozenset(), 0),
    "builtin": (frozenset(), 0),
}
# Commands that run the command a later word names.
WRAPPERS = frozenset({*RUNNERS, "xargs"})
SCRIPT_BUILTINS = frozenset({"eval", "trap"})
# Commands that may read their input as a script, and every command
# whose script a substitution may write.
STDIN_SHELLS = SHELLS | {"source", "."}
PRINT_RUNNERS = STDIN_SHELLS | SCRIPT_BUILTINS
PIPES = frozenset({"|", "|&"})
# What printf converts, and the escapes echo and printf decode.
PRINTF_CONVERSION = re.compile(r"%[-+ #0-9.]*[a-zA-Z%]")
PRINTED_ESCAPES = {"\\n": "\n", "\\t": "\t"}
GIT_OPTIONS_WITH_VALUE = frozenset(
    {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--attr-source"}
)
# A shell variable assignment, such as a `FOO=1` or `FOO+=1` prefix.
ASSIGNMENT = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\+?=(.*)", re.DOTALL)
# After a `<<` heredoc operator: an optional `-`, then the delimiter.
HEREDOC_WORD = re.compile(r"""(-?)[ \t]*((?:'[^'\n]*'|"[^"\n]*"|\\.|[^\s;&|()<>'"\\])+)""")
QUOTES = "'\""
# Commands that only write a heredoc out, and what may chain them.
TEXT_WRITERS = frozenset({"cat", "tee"})
# A `$(cat <<` or `$(tee <<`, whose output is its heredoc's text.
TEXT_SUBSTITUTION = re.compile(r"\$\([ \t\n]*(?:cat|tee)[ \t]*(?=<<)")
HEREDOC_LINE_END = re.compile(r"[ \t]*\n")
SUBSTITUTION_END = re.compile(r"[ \t\n]*\)")
# `gh pr` and `gh issue` read stdin only as body text (`--body-file -`).
GH_TEXT_READERS = frozenset({"pr", "issue"})
# A heredoc whose end the reader and every shell agree on.
PLAIN_HEREDOC = re.compile(r"""<<-?[ \t]*(?:'\w+'|"\w+")(?=[\s;&|<>])""", re.ASCII)
NESTING_MARKS = frozenset("(){}[]`")
PYTHON = re.compile(r"python[0-9.]*")
# Python's call of its set type, and a name that no shell builtin has.
PYTHON_SET_CALL = re.compile(r"\bset(?=\()")
PYTHON_SET_NAME = "set_type"
CHAIN_OPERATORS = frozenset({"&&", "||", ";", "\n"})
# Characters that could route a heredoc's text into a command, in an
# operator token: one that is all separators.
ROUTING = frozenset("|&()`")
# Pipes and redirections, which act only within their own command; a
# bare `&` runs a background job beside the next one.
STREAM_OPERATORS = frozenset("|&<>")
BACKGROUND = "&"
# Its redirections last for the rest of the script.
EXEC = "exec"
# Words that open a group, loop or branch, which may hold a later line.
COMPOUND_OPENERS = frozenset({"{", "do", "then", "else", "elif", "in"})
# What an unquoted heredoc body expands into commands with.
BODY_EXPANSIONS = ("$(", "${", "`")
HEREDOC_MARK = "\0heredoc"
# Ends a command whose next one is a substitution inside it.
OPENS = "\0opens"
# shlex's errors, as the construct the agent wrote.
LEXER_ERRORS = {
    "No closing quotation": "an unclosed quote",
    "No escaped character": "a backslash at the end of the command",
}
# A `$'` that can decode an escape: a backslash before its first `'`,
# or a backslash before the `$` that a later parse may strip.
ANSI_C_ESCAPE = re.compile(r"\$'[^']*\\|\\\$'")
UNREAD_ANSI_C = "$'...' quoting with backslash escapes"
UNREAD_NESTED_QUOTE = (
    "$'...' or $\"...\" quoting after a backtick, ${...}, (( or a quoted substitution"
)
UNREAD_COMMENT = "a quote or ${ after a # that may or may not start a comment"
# What a backslash escapes inside double quotes or an unquoted heredoc,
# where shlex keeps the backslash before `$` and a backtick.
SHELL_ESCAPE = re.compile(r"\\([$`\\])")
UNREAD_PATTERN = "a [[ or pattern that does not close"
UNREAD_NESTED_HEREDOC = "a heredoc inside an unquoted heredoc that a shell reads"
# `$'...'` (ANSI-C) and `$"..."` (locale) quotes.
DOLLAR_QUOTES = ("$'", '$"')
COMMENT_QUOTES = frozenset("'\"`\\")
# What ends a word, so that a `#` after it starts a comment. A `)` that
# closes `$(` does not end the word, so it is not here.
WORD_BREAKS = frozenset(" \t\n;&|(<>`")
WHITESPACE = frozenset(" \t\n")
# What opens an extglob pattern such as `@(...)` before its `(`.
EXTGLOB_OPENERS = ("@", "!", "*", "+", "?")
# A `[[` that starts a conditional, as a word of its own.
CONDITIONAL_OPENERS = ("[[ ", "[[\t", "[[\n", "[[(")
# What may end a word before code that a scan of nested quotes reads.
CODE_BREAKS = WORD_BREAKS | {")"}
CASE = ("case ", "case\t", "case\n")
# What splits words where a scan of nested quotes looks for a command.
SCRIPT_BREAKS = CODE_BREAKS | {"{", "}"}
# A substitution or parameter in double quotes that holds no quote,
# escape, comment or nesting, so bash reads it as the flat text does.
# A `(` in `${` opens nothing, as in zsh's `${(%):-%x}`.
PLAIN_EXPANSION = re.compile(
    r"""\$\((?:[^'"`\\$()#<]|<(?!<)|\$[\w@*#?!$-])*\)"""
    r"""|\$\{(?:[^'"`\\${}]|\$[\w@*#?!$-])*\}"""
)


class UnreadableCommandError(ValueError):
    """A command the reader cannot split; the message names why."""


class WordStarts:
    """Where bash may start a word, and where it surely does.

    A `#` that starts a word starts a comment. A `[[ ]]` regex or
    pattern word holds `(`, `|` and spaces, and an extglob such as
    `@(...)` holds any text. From a `[[` to its `]]` the reader takes
    each paren as such a pattern, and only a space outside one as a
    word break. A `[[` or pattern left open fails closed.
    """

    def __init__(self) -> None:
        self.may_start = True
        self.starts = True
        self.conditional = False
        self.patterns = 0

    def inside_word(self) -> None:
        self.may_start = self.starts = False

    def read(self, command: str, index: int) -> None:
        """Move past the unquoted character at `index`."""
        char = command[index]
        if self.starts and self.conditional:
            self.conditional = not ends_conditional(command, index)
        elif self.starts:
            self.conditional = command.startswith(CONDITIONAL_OPENERS, index)
        if char == "(" and (
            self.conditional or self.patterns or command.endswith(EXTGLOB_OPENERS, 0, index)
        ):
            self.patterns += 1
        elif char == ")" and self.patterns:
            self.patterns -= 1

        self.may_start = char in WORD_BREAKS
        breaks = WHITESPACE if self.conditional else WORD_BREAKS
        self.starts = char in breaks and not self.patterns

    def check_closed(self) -> None:
        if self.conditional or self.patterns:
            raise UnreadableCommandError(UNREAD_PATTERN)


def ends_conditional(command: str, index: int) -> bool:
    # A `]]` ends the conditional only as a word of its own.
    after = command[index + 2 : index + 3]
    return command.startswith("]]", index) and (not after or after in CODE_BREAKS)


class Joined(str):
    """An operator token with no space before it, after a word."""

    __slots__ = ()


class Quoted(str):
    """A word made by quotes or a backslash, such as `"&&"` or `''`."""

    __slots__ = ()


class Script(Quoted):
    """A word whose script differs from the word shlex reads.

    `code` is the word as bash passes it on, which keeps no backslash
    before `$` or a backtick inside double quotes.
    """

    code: str


class Lexer(shlex.shlex):
    def __init__(self, source: str, **options: object) -> None:
        super().__init__(source, **options)
        self.text = source
        # A token whose source holds one of these is a word.
        self.word_marks = frozenset(self.quotes + self.escape)

    def read_token(self) -> str | None:
        # shlex holds back the operator character that ended a word.
        held = self._pushback_chars[-1] if self._pushback_chars else ""
        start = self.read_offset()
        try:
            token = super().read_token()
        except ValueError as error:
            construct = LEXER_ERRORS.get(str(error), str(error))
            raise UnreadableCommandError(construct) from error

        end = self.read_offset()
        source = self.text[start:end]
        if token is None:
            return None
        script = self.script(token, source)
        if script is not None:
            return script
        if self.word_marks.intersection(source):
            return Quoted(token)
        joined = held and held in self.punctuation_chars
        return Joined(token) if joined else token

    def script(self, token: str, source: str) -> Script | None:
        if '"' not in self.quotes or '"' not in source:
            return None
        code = shell_word(source)
        if code == token:
            return None
        script = Script(token)
        script.code = code
        return script

    def read_offset(self) -> int:
        return self.instream.tell() - len(self._pushback_chars)


def shell_word(source: str) -> str:
    """Return the word `source` makes, as bash passes it on.

    Inside double quotes bash drops the backslash before `$` and a
    backtick, which shlex keeps.
    """
    kept: list[str] = []
    quote = ""
    index = 0
    while index < len(source):
        char = source[index]
        if char == "\\" and quote != "'":
            pair = source[index : index + 2]
            kept.append(pair[1:] if quote == '"' and pair in ("\\$", "\\`") else pair)
            index += 2
            continue

        kept.append(char)
        if quote:
            quote = "" if char == quote else quote
        elif char in QUOTES:
            quote = char
        index += 1
    return shlex.split("".join(kept))[0]


def script_code(word: str) -> str:
    return word.code if isinstance(word, Script) else word


class SimpleCommand(NamedTuple):
    """A command's words, and the words its redirects name.

    `cut` is the first `argv` index that an opening backtick may hide:
    the reader splits a command there, so its later words are lost.
    """

    argv: tuple[str, ...]
    targets: tuple[str, ...]
    cut: int | None = None


def shell_tokens(command: str) -> tuple[str, ...]:
    commands = simple_commands(command)
    words = (word for found in commands for word in (*found.argv, *found.targets))
    return tuple(part for word in words for part in word.replace(":", "=").split("="))


def shell_commands(command: str) -> Iterator[tuple[str, ...]]:
    for found in simple_commands(command):
        if found.argv:
            yield found.argv


def simple_commands(command: str) -> Iterator[SimpleCommand]:
    script, bodies = split_heredocs(command)
    yield from script_commands(script)

    # A heredoc fed to a shell runs its body, so judge it as a script.
    for body in bodies:
        yield from simple_commands(body)


def script_commands(script: str) -> Iterator[SimpleCommand]:
    text = read_quotes(script)
    seen: dict[SimpleCommand, None] = {}
    for found in lexed_commands(nest_quotes(text)):
        seen[found] = None
        yield found

    # One scan yields the scripts at every depth, so each is read once.
    for body in substitutions(text):
        for found in simple_commands(body):
            if found not in seen:
                seen[found] = None
                yield found


def lexed_commands(text: str) -> Iterator[SimpleCommand]:
    budget = PrintBudget(len(text))
    piped: SimpleCommand | None = None
    for found, end, here_strings, output_runs in split_ends(lexer(text)):
        yield found

        # What echo or printf writes reaches a shell through a pipe, a
        # runner through a substitution it reads, and bash itself
        # where the substitution is the command word.
        if output_runs:
            yield from budget.read(found)
        if piped and names(found, STDIN_SHELLS):
            yield from budget.read(piped)
        piped = found if end in PIPES else None

        # A here-string is judged as a script: what `cat` writes out of
        # it can still reach a shell through a substitution or `>(`.
        if not reads_body(found):
            for word in here_strings:
                yield from simple_commands(script_code(word))
                yield from substituted_prints(script_code(word), budget)

        script_at = script_index(found.argv)
        for index, word in enumerate((*found.argv, *found.targets)):
            if index == script_at:
                yield from simple_commands(script_code(word))
                yield from substituted_prints(script_code(word), budget)
            elif any(marker in word for marker in SUBSTITUTIONS):
                yield from split_commands(lex_unquoted(word.replace("$(", "(")))

        evaluated = eval_script(found.argv)
        if evaluated:
            yield from simple_commands(evaluated)
            yield from substituted_prints(evaluated, budget)


class PrintBudget:
    """How much printed text one script may still have read.

    No more than the script itself, so the reading stays linear, and
    each read is shorter than the script, so it ends. Text the reader
    cannot split is skipped: bash rejects most of it too.
    """

    def __init__(self, size: int) -> None:
        self.left = size

    def read(self, command: SimpleCommand) -> list[SimpleCommand]:
        text = printed(command.argv, self.left)
        if text is None:
            return []
        self.left -= len(text)
        try:
            return list(simple_commands(text))
        except UnreadableCommandError:
            return []


def reads_body(command: SimpleCommand) -> bool:
    # `gh pr` and `gh issue` read a here-string as body text and do
    # not write it out, so no pipe can take it on to a shell.
    argv = command.argv
    return len(argv) > 1 and command_name(argv[0]) == "gh" and argv[1] in GH_TEXT_READERS


def substituted_prints(script: str, budget: PrintBudget) -> Iterator[SimpleCommand]:
    # A substitution in a script that a shell, eval or trap runs
    # writes part of that script.
    for body in substitutions(read_quotes(script), quoted_only=False):
        for found in simple_commands(body):
            yield from budget.read(found)


def names(command: SimpleCommand, commands: frozenset[str]) -> bool:
    # Any word counts, as in `sudo bash` or `xargs sh -c`.
    return any(command_name(word) in commands for word in command.argv)


def eval_script(argv: tuple[str, ...]) -> str | None:
    # eval joins its words with spaces and runs them as a script; trap
    # runs its first word when a signal comes.
    at = builtin_index(argv)
    if at is None:
        return None
    name = command_name(argv[at])
    if name not in SCRIPT_BUILTINS:
        return None

    codes = [script_code(word) for word in argv[at + 1 :]]
    return " ".join(codes) if name == "eval" else trap_action(codes)


def builtin_index(argv: tuple[str, ...]) -> int | None:
    # The word a command runs, past `builtin` and `command`.
    at = command_index(argv)
    if at is None:
        return None
    while at + 1 < len(argv) and command_name(argv[at]) in EVAL_PREFIXES:
        at += 1
        while at + 1 < len(argv) and argv[at].startswith("-"):
            at += 1
    return at


def trap_action(words: list[str]) -> str | None:
    # A word alone names a signal to reset.
    if words[:1] == ["--"]:
        words = words[1:]
    return words[0] if len(words) > 1 else None


def printed(argv: tuple[str, ...], limit: int) -> str | None:
    """Return what an `echo` or `printf` of these words writes.

    None for any other command, or for printf text of `limit` or more.
    echo writes less than its command; printf may repeat its format.
    """
    at = builtin_index(argv)
    if at is None:
        return None
    name = command_name(argv[at])
    words = [script_code(word) for word in argv[at + 1 :]]
    if name == "echo":
        text = " ".join(words)
    elif name == "printf" and words[:1] != ["-v"]:
        if words[:1] == ["--"]:
            words.pop(0)
        text = formatted(words[0], words[1:], limit) if words else None
    else:
        return None
    if text is None:
        return None
    for escape, char in PRINTED_ESCAPES.items():
        text = text.replace(escape, char)
    return text


def formatted(form: str, args: list[str], limit: int) -> str | None:
    # printf reuses its format until the arguments run out.
    conversions = [found for found in PRINTF_CONVERSION.findall(form) if found != "%%"]
    rounds = max(1, -(-len(args) // len(conversions))) if conversions else 1
    if rounds * len(form) + sum(map(len, args)) >= limit:
        return None
    values = iter(args)

    def fill(match: re.Match[str]) -> str:
        return "%" if match.group() == "%%" else next(values, "")

    return "".join(PRINTF_CONVERSION.sub(fill, form) for _ in range(rounds))


class Heredoc(NamedTuple):
    """A heredoc whose body starts on the next line."""

    delimiter: str
    strips_tabs: bool
    quoted: bool
    start: int
    end: int


def split_heredocs(command: str) -> tuple[str, list[str]]:
    """Split a command into its script and the heredoc bodies to judge.

    A body that only `cat` or `tee` writes out, or a quoted one that
    `gh pr` or `gh issue` reads, is text and is left out. A
    `$(cat <<'EOF' ...)` becomes the quoted words it expands to. A body
    that `python` runs has its `set(` calls renamed, so they do not read
    as the shell's `set`.
    """
    script: list[str] = []
    length = 0
    line_start = 0
    bodies: list[str] = []
    pending: list[Heredoc] = []
    heredocs = 0
    quote = ""
    trusted = True
    words = WordStarts()
    braces = 0
    index = 0
    while index < len(command):
        char = command[index]
        if char == "\\" and quote != "'":
            # Bash drops a line continuation before it reads the line.
            if command.startswith("\\\n", index):
                index += 2
                continue
            script.append(command[index : index + 2])
            length += len(script[-1])
            index += 2
            words.inside_word()
            continue

        # A comment's quotes and `<<` do nothing; `lex` judges its text.
        if not quote and words.starts and not braces and char == "#":
            end = line_end(command, index)
            script.append(command[index:end])
            length += len(script[-1])
            index = end
            words.inside_word()
            continue

        readable = trusted and quote != "'"
        text = text_substitution(command, index, quote) if readable else None
        if text:
            script.append(text[0])
            length += len(text[0])
            index = text[1]
            words.inside_word()
            continue
        # Past a nesting the flat quote state may be wrong, and with it
        # whether bash splits a substitution's text into words.
        plain = expands(command, index, quote) and PLAIN_EXPANSION.match(command, index)
        trusted = trusted and (bool(plain) or not nests(command, index, quote))

        word = None if quote else heredoc_word(command, index)
        if word:
            delimiter = unquote(word.group(2))
            start = length - line_start
            script.append(command[index : word.end()])
            length += len(script[-1])
            pending.append(
                Heredoc(
                    delimiter,
                    word.group(1) == "-",
                    delimiter != word.group(2),
                    start,
                    length - line_start,
                )
            )
            index = word.end()
            words.inside_word()
            continue

        script.append(char)
        length += 1
        braces = braces if quote else brace_depth(command, index, braces)
        if quote:
            words.inside_word()
        else:
            words.read(command, index)
        index += 1
        if quote:
            quote = "" if char == quote else quote
        elif char in QUOTES:
            quote = char
        elif char == "\n":
            so_far = "".join(script) if pending else ""
            line = so_far[line_start:]
            opened = bool(pending) and opens_compound(so_far)
            heredocs += len(pending)
            exact = bool(pending) and agrees_with_shell(so_far, heredocs)
            for heredoc in pending:
                body, index, closed = read_body(command, index, heredoc)
                if closed and exact and runs_as_python(line, heredoc):
                    body = PYTHON_SET_CALL.sub(PYTHON_SET_NAME, body)
                if not (closed and writes_text(line, heredoc, body, opened=opened)):
                    bodies.append(body)
                # A shell reads an unquoted body without its escapes.
                unescaped = SHELL_ESCAPE.sub(r"\1", body)
                if not heredoc.quoted and unescaped != body and feeds_shell(line, heredoc):
                    # Each level would read its bodies twice over.
                    if split_heredocs(unescaped)[1]:
                        raise UnreadableCommandError(UNREAD_NESTED_HEREDOC)
                    bodies.append(unescaped)
            pending = []
            line_start = length

    words.check_closed()
    return "".join(script), bodies


def text_substitution(command: str, index: int, quote: str) -> tuple[str, int] | None:
    """Return the words a `$(cat <<'EOF' ...)` at `index` expands to.

    Only a quoted heredoc that is all of `cat` or `tee`'s input counts.
    Bash drops the trailing newlines, and outside double quotes splits
    the text into words; each word is quoted, as its quotes are text.
    Also returns the index after the substitution.
    """
    name = TEXT_SUBSTITUTION.match(command, index)
    word = name and heredoc_word(command, name.end())
    line_end = word and HEREDOC_LINE_END.match(command, word.end())
    if not (word and line_end):
        return None

    delimiter = unquote(word.group(2))
    strips_tabs = word.group(1) == "-"
    heredoc = Heredoc(delimiter, strips_tabs, delimiter != word.group(2), 0, 0)
    body, after, closed = read_body(command, line_end.end(), heredoc)
    close = SUBSTITUTION_END.match(command, after)
    if not (heredoc.quoted and closed and close):
        return None

    lines = body.split("\n")
    text = "\n".join(line.lstrip("\t") for line in lines) if strips_tabs else body
    text = text.rstrip("\n")
    if quote:
        return f'"{shlex.quote(text)}"', close.end()
    return " ".join(shlex.quote(part) for part in text.split()), close.end()


def writes_text(line: str, heredoc: Heredoc, body: str, *, opened: bool) -> bool:
    """Whether the heredoc only feeds a command that reads it as text.

    That is `cat` or `tee` writing it out, or `gh pr` or `gh issue`
    reading a quoted body. The body must not expand to commands, and
    nothing on its line may pipe it on or run a substitution. A pipe or
    redirection in a command chained before the heredoc's ends there,
    unless the command so far `opened` a group, loop or branch.
    """
    if not heredoc.quoted and any(marker in body for marker in BODY_EXPANSIONS):
        return False

    tokens = line_tokens(line, heredoc)
    start = 0 if opened else segment_start(tokens)
    if EXEC in tokens[:start] or any(routes_before(token) for token in tokens[:start]):
        return False
    if any(not chains(token) and routes(token) for token in tokens[start:]):
        return False
    segment = reader_segment(tokens)
    if HEREDOC_MARK not in segment:
        return False

    name = command_name(segment[0])
    if name == "gh" and heredoc.quoted:
        return len(segment) > 1 and segment[1] in GH_TEXT_READERS
    return name in TEXT_WRITERS


def feeds_shell(line: str, heredoc: Heredoc) -> bool:
    # A shell may read the body through a pipe, or `source /dev/stdin`.
    segment = reader_segment(line_tokens(line, heredoc))
    return any(command_name(token) in STDIN_SHELLS for token in segment)


def agrees_with_shell(script: str, heredocs: int) -> bool:
    """Whether the shell surely sees the `heredocs` read in `script`.

    Nesting or an odd delimiter can end a body before the reader does,
    and a group or substitution can hand it to another command.
    """
    plain = len(PLAIN_HEREDOC.findall(script))
    return not NESTING_MARKS & set(script) and plain == script.count("<<") == heredocs


def runs_as_python(line: str, heredoc: Heredoc) -> bool:
    """Whether the heredoc is the program that `python` runs."""
    segment = reader_segment(line_tokens(line, heredoc))
    words = list(takewhile(lambda token: not is_operator(token), segment))
    run_at = command_index(tuple(words))
    if HEREDOC_MARK not in words or run_at is None:
        return False
    if not PYTHON.fullmatch(command_name(words[run_at])):
        return False

    args = [word for word in words[run_at + 1 :] if word != HEREDOC_MARK]
    program = next((arg for arg in args if arg == "-" or not arg.startswith("-")), "-")
    return program == "-"


def line_tokens(line: str, heredoc: Heredoc) -> list[str]:
    # The heredoc's line with a mark where its `<<` word was; no tokens
    # when the reader cannot split it, as the script then fails closed.
    marked = f"{line[: heredoc.start]} {HEREDOC_MARK} {line[heredoc.end :]}"
    try:
        return lex(marked)
    except ValueError:
        return []


def reader_segment(tokens: list[str]) -> list[str]:
    # The chained command holding the heredoc mark, else the last.
    segment: list[str] = []
    for token in tokens:
        if chains(token):
            if HEREDOC_MARK in segment:
                break
            segment = []
        else:
            segment.append(token)
    return segment


def segment_start(tokens: list[str]) -> int:
    # Where the chained command holding the heredoc mark starts.
    mark = tokens.index(HEREDOC_MARK) if HEREDOC_MARK in tokens else 0
    return max((index + 1 for index in range(mark) if chains(tokens[index])), default=0)


def routes_before(token: str) -> bool:
    # A group or substitution opened before may still hold the heredoc.
    if chains(token) or not routes(token):
        return False
    return token == BACKGROUND or not set(token) <= STREAM_OPERATORS


def opens_compound(script: str) -> bool:
    # Unlexable text counts as open, so the heredoc check fails closed.
    try:
        tokens = lex(script)
    except ValueError:
        return True
    return any(token in COMPOUND_OPENERS or "(" in token for token in tokens)


def chains(token: str) -> bool:
    return token in CHAIN_OPERATORS and not isinstance(token, Quoted)


def routes(token: str) -> bool:
    # A quoted `(` is text, but a quoted substitution still runs, and in
    # a redirect it reads the heredoc.
    if any(marker in token for marker in SUBSTITUTIONS):
        return True
    return is_operator(token) and bool(set(token) & ROUTING)


def heredoc_word(command: str, index: int) -> re.Match[str] | None:
    # `<<<` is a here-string, not a heredoc.
    if not command.startswith("<<", index) or command.startswith("<<<", index):
        return None
    if index and command[index - 1] == "<":
        return None
    return HEREDOC_WORD.match(command, index + 2)


def unquote(word: str) -> str:
    return "".join(char for char in word if char not in QUOTES and char != "\\")


def read_body(command: str, start: int, heredoc: Heredoc) -> tuple[str, int, bool]:
    """Return the body at `start`, the index after it, and if it closed.

    A body with no delimiter line runs to the end, as in the shell.
    """
    lines: list[str] = []
    index = start
    while index < len(command):
        end = command.find("\n", index)
        end = len(command) if end == -1 else end
        line = command[index:end]
        index = end + 1
        if (line.lstrip("\t") if heredoc.strips_tabs else line) == heredoc.delimiter:
            return "\n".join(lines), min(index, len(command)), True
        lines.append(line)

    return "\n".join(lines), len(command), False


class GitCall(NamedTuple):
    """Where a git command starts and where its subcommand sits."""

    start: int
    at: int | None
    name: str | None


def git_calls(command: SimpleCommand) -> list[GitCall]:
    """Return every word that may run git, with its subcommand.

    Text cannot tell which `git` word runs (`sudo -u git … git`), so
    each is judged; only values of an earlier git's own options, such
    as `-C ../git`, are skipped. When git is the command the line or
    its xargs runs, a subcommand that the shell or xargs may build
    raises `UnreadableCommandError`. A command word that a variable or
    substitution builds may be git, so a push after it is judged too.
    """
    argv = command.argv
    run_at = command_index(argv)
    xargs_runs = xargs_command_index(argv, run_at)
    calls: list[GitCall] = []
    skip_until = -1
    for start, word in enumerate(argv):
        written = start == run_at and any(marker in word for marker in BUILT_COMMAND_MARKERS)
        if start <= skip_until or not (runs_git(word) or written):
            continue
        at = subcommand_index(argv, start)
        if start == xargs_runs:
            raise UnreadableCommandError(UNREAD_XARGS)
        if start == run_at and not written and hides_subcommand(command, at):
            raise UnreadableCommandError(UNREAD_SUBCOMMAND)

        skip_until = (len(argv) if at is None else at) - 1
        calls.append(GitCall(start, at, None if at is None else argv[at]))
    return calls


def hides_subcommand(command: SimpleCommand, at: int | None) -> bool:
    # A substitution that cuts the command off may hold the subcommand.
    if command.cut is not None and (at is None or at >= command.cut):
        return True
    if at is None:
        return command.argv[-1].endswith("$")
    return bool(EXPANSIONS & set(command.argv[at]))


def command_index(argv: tuple[str, ...]) -> int | None:
    """Return the index of the word that `argv` runs."""
    timing = False
    for index, word in enumerate(argv):
        if timing and word in TIME_OPTIONS:
            continue
        timing = word == "time"
        if word not in COMMAND_PREFIXES and not ASSIGNMENT.fullmatch(word):
            return index
    return None


def xargs_command_index(argv: tuple[str, ...], run_at: int | None) -> int | None:
    """Return the index of the command that xargs runs, if it runs."""
    if run_at is None or command_name(argv[run_at]) != "xargs":
        return None

    args = enumerate(argv[run_at + 1 :], run_at + 1)
    for index, arg in args:
        if arg == "--":
            return next(args, (None,))[0]
        if value_follows(arg, XARGS_OPTIONS_WITH_VALUE, XARGS_ATTACHED_VALUE):
            next(args, None)
        elif not arg.startswith("-"):
            return index
    return None


def wrapped_command(runner: str, args: tuple[str, ...]) -> tuple[str, ...]:
    """Return the command a runner runs: `ls` for `sudo -u root ls`."""
    options_with_value, plain_words = RUNNERS[runner]
    at = 0
    while at < len(args) and (args[at].startswith("-") or ASSIGNMENT.fullmatch(args[at])):
        if args[at] == "--":
            at += 1
            break
        at += 2 if value_follows(args[at], options_with_value) else 1
    return args[at + plain_words :]


def value_follows(
    arg: str, options_with_value: frozenset[str], attached_only: frozenset[str] = frozenset()
) -> bool:
    """Return whether the word after option `arg` is its value."""
    if arg.startswith("--") or not arg.startswith("-"):
        return arg in options_with_value

    for end, letter in enumerate(arg[1:], start=2):
        if letter in attached_only:
            return False
        if f"-{letter}" in options_with_value:
            return end == len(arg)
    return False


def runs_git(word: str) -> bool:
    # `FOO=/tmp/git` assigns a variable; it does not run git.
    return command_name(word) == "git" and not ASSIGNMENT.fullmatch(word)


def subcommand_index(argv: tuple[str, ...], start: int) -> int | None:
    args = enumerate(argv[start + 1 :], start + 1)
    for index, arg in args:
        if arg in GIT_OPTIONS_WITH_VALUE:
            next(args, None)
        elif not arg.startswith("-"):
            return index
    return None


def lex(command: str) -> list[str]:
    return list(lexer(read_quotes(command)))


def read_quotes(command: str) -> str:
    """Return the command as shlex should read it, without its comments.

    shlex has no `$'...'` or `$"..."` quoting; read as `'...'` or
    `"..."` the word stays whole. A `$` inside single quotes is literal.
    Quotes and comments nest inside backticks, `${...}`, `((` and a
    quoted substitution, so past one the quote state is not trusted:
    the reader then refuses those quotes and a comment holding a quote,
    and keeps the comments. A `#` after a `)` starts a comment only
    after a subshell, and one in a pattern may be text, so the reader
    keeps such a `#` and refuses a quote or `${` after it.
    """
    # The command without its comments, and the part of it outside
    # plain double quotes, where a `$'` is a quote.
    code: list[str] = []
    unquoted: list[str] = []
    text: list[str] = []
    quote = ""
    trusted = True
    words = WordStarts()
    braces = 0
    index = 0

    def keep(chunk: str) -> None:
        code.append(chunk)
        if quote != '"' or not trusted:
            unquoted.append(chunk)

    while index < len(command):
        char = command[index]
        plain = trusted and expands(command, index, quote)
        plain = plain and PLAIN_EXPANSION.match(command, index)
        if plain:
            keep(plain.group())
            text.append(plain.group())
            index = plain.end()
            words.inside_word()
            continue

        if trusted and nests(command, index, quote):
            refuse_dollar_quotes(command, index, quote)
            trusted = False

        descriptor = None if quote or not words.starts else FD_NUMBER.match(command, index)
        if descriptor and not command.endswith(DUPLICATIONS, 0, index):
            keep(descriptor.group())
            index = descriptor.end()
            continue

        if char == "\\" and quote != "'":
            keep(command[index : index + 2])
            text.append(code[-1])
            index += 2
            words.inside_word()
            continue

        if not quote and not braces and char == "#":
            comment = command[index : line_end(command, index)]
            if trusted and words.starts:
                index += len(comment)
                continue
            may_comment = words.may_start or command.endswith(")", 0, index)
            if may_comment and (COMMENT_QUOTES & set(comment) or "${" in comment):
                raise UnreadableCommandError(UNREAD_COMMENT)

        if trusted and not quote and command.startswith(DOLLAR_QUOTES, index):
            quote = command[index + 1]
            keep(command[index : index + 2])
            text.append(quote)
            index += 2
            words.inside_word()
            continue

        keep(char)
        text.append(char)
        # Bash reads such a `((` as `( (`; the space keeps them apart.
        if opens_subshell(command, index, "".join(code[-2:]), quote):
            text.append(" ")
        braces = braces if quote else brace_depth(command, index, braces)
        if quote:
            words.inside_word()
        else:
            words.read(command, index)
        index += 1
        if quote:
            quote = "" if char == quote else quote
        elif char in QUOTES:
            quote = char

    words.check_closed()
    # Backticks, heredocs, `bash -c` and `eval` strip backslashes and
    # parse again, so with a shell or `eval` in the command no quote
    # state makes such a `$'` safe to read.
    judged = code if runs_script(command) else unquoted
    if ANSI_C_ESCAPE.search("".join(judged)):
        raise UnreadableCommandError(UNREAD_ANSI_C)
    return "".join(text)


def expands(command: str, index: int, quote: str) -> bool:
    return quote == '"' or (not quote and command.startswith("${", index))


def nests(command: str, index: int, quote: str) -> bool:
    """Whether quotes past `index` may nest where the text hides it."""
    if quote == '"':
        return command.startswith(BODY_EXPANSIONS, index)
    if quote:
        return False

    # `$((` is arithmetic that bash reads like `$(`, `<((` and `>((`
    # hold a subshell, and `((` is a command.
    opened = command.endswith(("$", "<", ">"), 0, index)
    arithmetic = command.startswith("((", index) and not opened
    return arithmetic or command.startswith(("`", "${"), index)


def opens_subshell(command: str, index: int, opener: str, quote: str) -> bool:
    """Whether the `((` at `index` opens a substitution and a subshell.

    `opener` is what the reader read last, ending with that first `(`.
    Bash reads `<((` and `>((` as a subshell, and `$((` as arithmetic
    only when its second `(` closes right before the first closes.
    """
    if not command.startswith("((", index):
        return False
    if not quote and opener in PROCESS_SUBSTITUTIONS:
        return True
    return quote != "'" and opener == "$(" and closes_apart(command, index + 2)


def closes_apart(command: str, start: int) -> bool:
    """Whether the `(` before `start` closes anywhere but before `)`.

    Where the scan cannot follow bash, take the subshell: the reader
    then reads its commands.
    """
    stack = [Nesting.PAREN]
    at = start
    while stack and at < len(command):
        # Bash's `$((` check, unlike its parser, ends the paren at an
        # unquoted backtick's `)`; taking the subshell is the safe read.
        if stack[-1] is Nesting.BACKTICK and command.startswith(")", at):
            return True
        after = scan_nested(command, at, stack)
        if after is None:
            return True
        at = after
    return not command.startswith(")", at)


def refuse_dollar_quotes(command: str, index: int, quote: str) -> None:
    """Refuse a `$'` or `$"` quote past the nesting at `index`.

    A shell or `eval` parses a quoted script again, so with one in
    the command every such quote past `index` counts.
    """
    rest = command[index:]
    found = every_dollar_quote(rest) if runs_script(command) else dollar_quotes(rest, quote)
    if "$'" in found and "\\" in rest:
        raise UnreadableCommandError(UNREAD_ANSI_C)
    if found:
        raise UnreadableCommandError(UNREAD_NESTED_QUOTE)


class Nesting(StrEnum):
    """What a scan of nested quotes is inside."""

    PAREN = "("
    ARITHMETIC = "(("
    BRACE = "${"
    QUOTED_BRACE = '"${'
    BACKTICK = "`"
    DOUBLE = '"'
    SINGLE = "'"


def dollar_quotes(rest: str, quote: str) -> set[str]:
    """Return the `$'` and `$"` quotes that may open in `rest`.

    `rest` starts where `quote` is open. A `$` inside single quotes or
    plain double quotes is literal. From the first real `$'` or `$"`,
    or where the scan cannot follow bash, every one left counts.
    """
    stack = [Nesting.DOUBLE] if quote == '"' else []
    index = 0
    while index < len(rest):
        literal = bool(stack) and stack[-1] in (Nesting.DOUBLE, Nesting.SINGLE)
        opens = not literal and rest.startswith(DOLLAR_QUOTES, index)
        after = None if opens else scan_nested(rest, index, stack)
        if after is None:
            return every_dollar_quote(rest[index:])
        index = after
    return set()


class OpenSubstitution(NamedTuple):
    """A quoted substitution the scan is inside."""

    depth: int
    start: int
    inner: list[tuple[int, int]]


def substitutions(text: str, *, quoted_only: bool = True) -> Iterator[str]:
    """Yield the script of every substitution opened inside `"..."`.

    The lex reads such a word whole, so the quotes and backslashes in
    its script are gone by the time the word is read again. Bash reads
    that script as a script of its own. Each script comes with the
    quoted substitutions inside it emptied, since they come on their
    own. The scan stops where it cannot follow bash; the lex still
    reads what follows. Unless `quoted_only`, it yields every one.
    """
    stack: list[Nesting] = []
    # Whether a `$(` at each depth of the stack opens inside quotes.
    quoted: list[bool] = []
    opened: list[OpenSubstitution] = []
    index = 0
    word_start = True
    while index < len(text):
        skipped = read_past(text, index, stack, word_start)
        if skipped is not None:
            index = skipped
            word_start = True
            continue

        depth = len(stack)
        inside = not quoted_only or (bool(quoted) and quoted[-1])
        opens = text.startswith(SUBSTITUTIONS, index) and inside
        after = scan_nested(text, index, stack)
        if after is None:
            return
        follow_quotes(stack, quoted)
        # A break that a backslash escapes is part of a word.
        word_start = after == index + 1 and text[index] in CODE_BREAKS
        if opens and not text.startswith("$((", index):
            opened.append(OpenSubstitution(depth, after, []))
        elif opened and len(stack) == opened[-1].depth:
            found = opened.pop()
            yield emptied(text, found, index)
            if opened:
                opened[-1].inner.append((found.start, index))
        index = after


def nest_quotes(text: str) -> str:
    """Return the text with each quoted substitution escaped for shlex.

    shlex reads quotes flat, so a `"` inside `"$(...)"` would end the
    outer quote. Escaping each quote and backslash inside keeps the
    word whole and its text as bash reads it. Where the scan cannot
    follow bash, the rest comes back as it is, from the start of the
    quoted substitution it is inside.
    """
    stack: list[Nesting] = []
    quoted: list[bool] = []
    opened: list[int] = []
    parts: list[str] = []
    # Where the outermost open quoted substitution starts, in `parts`
    # and in `text`.
    held = (0, 0)
    index = 0
    word_start = True
    while index < len(text):
        skipped = read_past(text, index, stack, word_start)
        if skipped is not None:
            parts.append(text[index:skipped])
            index = skipped
            word_start = True
            continue

        depth = len(stack)
        opens = text.startswith(SUBSTITUTIONS, index) and bool(quoted) and quoted[-1]
        after = scan_nested(text, index, stack)
        if after is None:
            cut, start = held if opened else (len(parts), index)
            return "".join(parts[:cut]) + text[start:]
        follow_quotes(stack, quoted)
        word_start = after == index + 1 and text[index] in CODE_BREAKS
        span = text[index:after]
        if opened and span != "\\\n":
            span = "".join("\\" + char if char in '"\\' else char for char in span)
        parts.append(span)
        if opens and not text.startswith("$((", index):
            if not opened:
                held = (len(parts) - 1, index)
            opened.append(depth)
        elif opened and len(stack) == opened[-1]:
            opened.pop()
        index = after
    return "".join(parts)


def read_past(text: str, index: int, stack: list[Nesting], word_start: bool) -> int | None:
    """Return where the scan goes on past text an earlier read handled.

    A here-string has no body. Outside any nesting, `split_heredocs`
    has taken out each heredoc body, and a comment runs to its line end.
    """
    if text.startswith("<<<", index):
        return index + 3
    if stack:
        return None
    if text.startswith("<<", index):
        return index + 2
    if text[index] == "#":
        return line_end(text, index) if word_start else index + 1
    return None


def follow_quotes(stack: list[Nesting], quoted: list[bool]) -> None:
    # A step pushes or pops at most one nesting. A `$((` reads a `$(`
    # inside it the way the quotes around it do.
    del quoted[len(stack) :]
    if len(quoted) < len(stack):
        top = stack[-1]
        inherits = top is Nesting.ARITHMETIC and bool(quoted) and quoted[-1]
        quoted.append(inherits or top in (Nesting.DOUBLE, Nesting.QUOTED_BRACE))


def emptied(text: str, found: OpenSubstitution, end: int) -> str:
    parts = []
    at = found.start
    for start, stop in found.inner:
        parts.append(text[at:start])
        at = stop
    parts.append(text[at:end])
    return "".join(parts)


def every_dollar_quote(text: str) -> set[str]:
    return {marker for marker in DOLLAR_QUOTES if marker in text}


def runs_script(text: str) -> bool:
    # Bash drops quotes and backslashes from a word such as `b""ash`.
    spaced = "".join(" " if char in SCRIPT_BREAKS else char for char in unquote(text))
    return any(command_name(word) in PRINT_RUNNERS for word in spaced.split())


def scan_nested(rest: str, index: int, stack: list[Nesting]) -> int | None:
    """Move past the construct at `index`; None if bash may differ."""
    top = stack[-1] if stack else None
    char = rest[index]
    if top is Nesting.SINGLE:
        if char == "'":
            stack.pop()
        return index + 1

    if char == "\\":
        return None if Nesting.BACKTICK in stack else index + 2

    if rest.startswith(BODY_EXPANSIONS, index):
        return open_expansion(rest, index, stack)

    if top is Nesting.DOUBLE:
        if char == '"':
            stack.pop()
        return index + 1

    if top is Nesting.QUOTED_BRACE:
        return close_brace(rest, index, stack, Nesting.QUOTED_BRACE)

    return scan_code(rest, index, stack)


def open_expansion(rest: str, index: int, stack: list[Nesting]) -> int | None:
    top = stack[-1] if stack else None
    if rest.startswith("$((", index):
        stack.append(Nesting.ARITHMETIC)
        return index + 3
    if rest.startswith("$(", index):
        stack.append(Nesting.PAREN)
        return index + 2
    if rest.startswith("${", index):
        quoted = top in (Nesting.DOUBLE, Nesting.QUOTED_BRACE)
        stack.append(Nesting.QUOTED_BRACE if quoted else Nesting.BRACE)
        return index + 2

    # Bash ends a backtick at the next one, whatever nests between.
    if top is Nesting.BACKTICK:
        stack.pop()
        return index + 1
    if Nesting.BACKTICK in stack:
        return None
    stack.append(Nesting.BACKTICK)
    return index + 1


def close_brace(rest: str, index: int, stack: list[Nesting], brace: Nesting) -> int | None:
    char = rest[index]
    if char in QUOTES and brace is Nesting.QUOTED_BRACE:
        return None
    if char == "{":
        stack.append(brace)
    elif char == "}":
        stack.pop()
    return index + 1


def scan_code(rest: str, index: int, stack: list[Nesting]) -> int | None:
    """Move past code at `index`: unquoted, or in `$(`, `((` or `${`."""
    top = stack[-1] if stack else None
    char = rest[index]
    if unfollowed(rest, index, stack):
        return None

    if char in QUOTES:
        stack.append(Nesting(char))
        return index + 1
    if rest.startswith("((", index):
        stack.append(Nesting.ARITHMETIC)
        return index + 2
    if char == "(":
        stack.append(Nesting.PAREN)
        return index + 1
    if char == ")":
        return close_paren(rest, index, stack)
    if top is Nesting.BRACE:
        return close_brace(rest, index, stack, Nesting.BRACE)
    return index + 1


def unfollowed(rest: str, index: int, stack: list[Nesting]) -> bool:
    """Whether bash may read the code at `index` unlike the scan.

    A comment or a heredoc body holds any quote, a `case` pattern's
    `)` closes nothing, and arithmetic and backticks read quotes their
    own way. A `<<` counts at any depth: the heredoc it opens may be
    one the flat quote state missed.
    """
    top = stack[-1] if stack else None
    char = rest[index]
    word_start = index == 0 or rest[index - 1] in CODE_BREAKS
    if word_start and char == "#":
        return True
    if rest.startswith("<<", index) or (stack and word_start and rest.startswith(CASE, index)):
        return True
    return char in QUOTES and (top is Nesting.ARITHMETIC or Nesting.BACKTICK in stack)


def close_paren(rest: str, index: int, stack: list[Nesting]) -> int | None:
    top = stack[-1] if stack else None
    if top is Nesting.PAREN:
        stack.pop()
        return index + 1
    if top is Nesting.ARITHMETIC and rest.startswith("))", index):
        stack.pop()
        return index + 2
    # Bash's parser ends a backtick at the next one, past any `)`.
    if top in (None, Nesting.BRACE, Nesting.BACKTICK):
        return index + 1
    return None


def brace_depth(command: str, index: int, depth: int) -> int:
    # A `#` inside an unquoted `${...}` is text, not a comment.
    if command.startswith("${", index):
        return depth + 1
    if command[index] == "}" and depth:
        return depth - 1
    return depth


def line_end(command: str, index: int) -> int:
    end = command.find("\n", index)
    return len(command) if end == -1 else end


def lex_unquoted(text: str) -> list[str]:
    # The outer lex already removed this text's quotes; an apostrophe
    # left in a heredoc body must not open a new one. It turned `\\`
    # into `\`, so a backslash cannot mark an escaped operator here.
    words = lexer(text)
    words.quotes = ""
    words.word_marks = frozenset()
    tokens = list(words)
    return [token for index, token in enumerate(tokens) if not is_descriptor(tokens, index)]


def is_descriptor(tokens: list[str], index: int) -> bool:
    # A number that a redirect touches, as in `2>&1`, names a
    # descriptor; after a `>&` or `<&` it is the redirect's word.
    token = tokens[index]
    after = tokens[index + 1] if index + 1 < len(tokens) else ""
    before = tokens[index - 1] if index else ""
    touches_redirect = isinstance(after, Joined) and after.startswith(("<", ">"))
    number = token.isascii() and token.isdigit()
    return number and touches_redirect and not before.endswith(DUPLICATIONS)


def lexer(command: str) -> shlex.shlex:
    words = Lexer(command.replace("\\\n", ""), posix=True, punctuation_chars=SEPARATORS)
    words.whitespace = words.whitespace.replace("\n", "")
    words.whitespace_split = True
    words.commenters = ""
    return words


def is_operator(token: str) -> bool:
    return not token.strip(SEPARATORS) and not isinstance(token, Quoted)


def split_commands(tokens: Iterable[str]) -> Iterator[SimpleCommand]:
    for split in split_ends(tokens):
        if split.command.argv or split.command.targets:
            yield split.command


class Split(NamedTuple):
    command: SimpleCommand
    end: str
    here_strings: tuple[str, ...]
    # Whether bash or a runner runs what the command writes.
    output_runs: bool = False


@dataclass
class Level:
    """The top of a script, or a substitution or subshell inside it."""

    # Whether the command a substitution interrupts had its command
    # word, so the words after the substitution do too.
    follows_command: bool = False
    output_runs: bool = False
    # Whether bash runs what this substitution writes as a command word,
    # with the words after it as that command's arguments.
    writes_command: bool = False
    # Cases open at this level: until `esac`, its `)` closes a pattern.
    cases: int = 0
    # Whether the last word was a case's subject or the `in` after it.
    after_subject: bool = False
    after_in: bool = False
    # Whether a backtick opened this level: only a backtick closes it.
    backtick: bool = False


def split_ends(tokens: Iterable[str]) -> Iterator[Split]:
    """Split tokens into commands, each with the operator that ends it.

    A backtick that opens a substitution sets the command's `cut`: the
    last word when the backtick touches it, else the next word. A
    `$(`, `<(`, `>(` or backtick that opens a substitution ends the
    command with `OPENS`, as the next command's output becomes part of
    it.
    """
    argv: list[str] = []
    targets: list[str] = []
    here_strings: list[str] = []
    redirect = ""
    last_is_argv = False
    last_word = ""
    backticks = 0
    carried = False
    after_written_command = False
    alternative = False
    levels = [Level()]
    for token in tokens:
        if not is_operator(token):
            follow_case(levels[-1], argv, token, alternative, carried)
            (targets if redirect else argv).append(token)
            if redirect == HERE_STRING:
                here_strings.append(token)
            last_is_argv = not redirect
            last_word = token
            redirect = ""
            continue
        last_was_argv, last_is_argv = last_is_argv, False
        alternative = token in PIPES
        if token in REDIRECTS:
            redirect = token
            continue

        in_backticks = backticks % 2 == 1
        opens = token.count(BACKTICK) > backticks % 2
        starts_word = not (isinstance(token, Joined) and last_was_argv)
        joins = token.startswith(BACKTICK) and not starts_word
        cut = len(argv) - joins if opens and argv else None
        backticks += token.count(BACKTICK)
        # The lexer joins operators and newlines into one token.
        opener = token.split("\n")[0]
        dollar = opener[:1] == PAREN and opener[1:2] in ("", BACKTICK) and last_word.endswith("$")
        substitutes = dollar or opener in PROCESS_SUBSTITUTIONS
        end = OPENS if opens or substitutes else token
        command = SimpleCommand(tuple(argv), tuple(targets), cut)
        # Bash runs what a substitution in command position writes.
        awaiting = not carried and awaits_command(argv[:-1] if dollar else argv)
        runs_output = awaiting and (argv[-1:] == ["$"] if dollar else opens and not joins)
        reads = runs_output or (end == OPENS and names(command, PRINT_RUNNERS))
        output_runs = levels[-1].output_runs
        # A substitution may write nothing, so it never counts as the
        # command word: one in command position leaves the next there.
        substitution = substitutes or last_word.endswith("$")
        # A substitution that starts a word is a part of it, as `$` is.
        if starts_word and (opens or substitutes):
            follow_case(levels[-1], argv, opener, alternative, carried)
        opened = Level(not awaiting, reads, writes_command=runs_output)
        closed = follow_nesting(token, levels, in_backticks, opened, substitution)
        redirect = ""
        if argv or targets:
            yield Split(command, end, tuple(here_strings), output_runs)
        if after_written_command and argv:
            yield Split(written_command(command), end, ())
        carried = closed is not None and closed.follows_command
        after_written_command = closed is not None and closed.writes_command
        argv, targets, here_strings = [], [], []

    command = SimpleCommand(tuple(argv), tuple(targets))
    if argv or targets:
        yield Split(command, "", tuple(here_strings))
    if after_written_command and argv:
        yield Split(written_command(command), "", ())


def written_command(command: SimpleCommand) -> SimpleCommand:
    # The words after a substitution in command position, behind the
    # command word it writes.
    cut = None if command.cut is None else command.cut + 1
    return SimpleCommand((WRITTEN_WORD, *command.argv), command.targets, cut)


def follow_case(
    level: Level, argv: list[str], word: str, alternative: bool, resumed: bool
) -> None:
    # `case WORD in` opens a case, with newlines allowed before `in`.
    # `esac` closes it where a command or pattern starts, but not after
    # the `|` that starts another pattern. A word that `resumed` the
    # command after a substitution in WORD is still part of WORD, and a
    # `case` that resumed one is an argument.
    at = command_index(tuple(argv))
    opens = word == "in" and level.after_subject
    starts = not argv or level.after_in
    if opens:
        level.cases += 1
    elif word == "esac" and level.cases and starts and not alternative:
        level.cases -= 1
    in_subject = resumed and not argv and level.after_subject and not opens
    opens_subject = not resumed and at is not None and argv[at:] == ["case"]
    level.after_subject = in_subject or opens_subject
    level.after_in = opens


def follow_nesting(
    token: str, levels: list[Level], in_backticks: bool, opened: Level, substitution: bool
) -> Level | None:
    """Return the level whose command the words after `token` resume.

    Each `(` or backtick pushes a level like `opened`, whose output
    runs inside one that runs. Only a substitution keeps whether the
    command it interrupts had its word: closing one returns there,
    and any other operator starts a new command. A case pattern's `)`
    closes nothing. The characters apply in order.
    """
    closed = None
    for char in token:
        top = levels[-1]
        opens = char == "(" or (char == BACKTICK and not in_backticks)
        closed = None
        if opens:
            follows = opened.follows_command and (substitution or char == BACKTICK)
            output_runs = top.output_runs or opened.output_runs
            writes = opened.writes_command
            levels.append(
                Level(follows, output_runs, writes_command=writes, backtick=char == BACKTICK)
            )
        elif char == BACKTICK or (char == ")" and not top.cases and not top.backtick):
            closed = levels.pop() if len(levels) > 1 else None
        in_backticks ^= char == BACKTICK
    return closed


def awaits_command(argv: list[str]) -> bool:
    # No word yet that the command runs, past `command` or `builtin` and
    # their options; `command -v` or `-V` only names the word after it.
    # A wrapper's options may take values, so any later word may be the
    # one it runs.
    at = command_index(tuple(argv))
    while at is not None and at < len(argv) and command_name(argv[at]) in EVAL_PREFIXES:
        at += 1
        while at < len(argv) and argv[at].startswith("-"):
            if set(argv[at]) & {"v", "V"}:
                return False
            at += 1
    if at is None or at == len(argv):
        return True
    return command_name(argv[at]) in WRAPPERS


def script_index(argv: tuple[str, ...]) -> int | None:
    names = [command_name(word) for word in argv]
    shell_at = next((index for index, name in enumerate(names) if name in SHELLS), None)
    if shell_at is None:
        return None

    reads_script = False
    for index, word in enumerate(argv[shell_at + 1 :], start=shell_at + 1):
        if not word.startswith("-"):
            return index if reads_script else None
        reads_script = reads_script or (not word.startswith("--") and "c" in word)
    return None


def command_name(word: str) -> str:
    # macOS file systems ignore case, so GIT runs git. `.` has no name.
    return PurePath(word).name.lower() or word
