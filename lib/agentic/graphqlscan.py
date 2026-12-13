"""Read the fields a GraphQL mutation calls, failing closed.

The reader follows the executable grammar of the GraphQL spec. It raises
UnreadableQueryError on any document it cannot follow, so a guard that
relies on it blocks what it cannot read.
"""

import string
from dataclasses import dataclass
from enum import Enum, auto

IGNORED = frozenset(" \t\n\r,﻿")
LINE_ENDS = frozenset("\n\r")
PUNCTUATORS = frozenset("!$&()=:@[]{}|")
SPREAD = "..."
NAME_START = frozenset(string.ascii_letters + "_")
NAME_CHARS = NAME_START | frozenset(string.digits)
NUMBER_START = frozenset(string.digits + "-")
NUMBER_CHARS = frozenset(string.digits + "+-.eE")
BLOCK_QUOTE = '"""'
ESCAPED_BLOCK_QUOTE = '\\"""'
UNICODE_ESCAPE_LENGTH = 4
ESCAPES = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}
OPERATION_TYPES = frozenset({"query", "mutation", "subscription"})
MUTATION = "mutation"
CONSTANTS: dict[str, bool | None] = {"true": True, "false": False, "null": None}


class UnreadableQueryError(ValueError):
    """A document the reader cannot follow; the message names why."""


class Kind(Enum):
    NAME = auto()
    PUNCTUATOR = auto()
    STRING = auto()
    OPAQUE = auto()  # a number or block string, which the reader does not decode


@dataclass(frozen=True)
class Token:
    kind: Kind
    text: str


@dataclass(frozen=True)
class Variable:
    name: str


@dataclass(frozen=True)
class Opaque:
    """A number, enum value or block string, which no guard reads."""

    text: str


type Value = str | bool | Variable | Opaque | list[Value] | dict[str, Value] | None


@dataclass(frozen=True)
class Field:
    name: str
    arguments: dict[str, Value]


def mutation_fields(document: str) -> tuple[Field, ...]:
    """Return every field the document names, or none for a read.

    Fields come from every operation and fragment, under their real
    names whatever their alias.
    """
    return Parser(lex(document)).document()


def lex(text: str) -> list[Token]:
    tokens = []
    index = 0
    while index < len(text):
        token, index = next_token(text, index)
        if token is not None:
            tokens.append(token)
    return tokens


def next_token(text: str, index: int) -> tuple[Token | None, int]:
    char = text[index]
    if char in IGNORED:
        return None, index + 1
    if char == "#":
        return None, comment_end(text, index)
    if text.startswith(BLOCK_QUOTE, index):
        end = block_string_end(text, index + len(BLOCK_QUOTE))
        return Token(Kind.OPAQUE, text[index:end]), end
    if char == '"':
        return read_string(text, index + 1)
    if text.startswith(SPREAD, index):
        return Token(Kind.PUNCTUATOR, SPREAD), index + len(SPREAD)
    if char in PUNCTUATORS:
        return Token(Kind.PUNCTUATOR, char), index + 1
    if char in NAME_START:
        end = run_end(text, index, NAME_CHARS)
        return Token(Kind.NAME, text[index:end]), end
    if char in NUMBER_START:
        end = run_end(text, index + 1, NUMBER_CHARS)
        return Token(Kind.OPAQUE, text[index:end]), end
    raise UnreadableQueryError(f"the character {char!r}")


def comment_end(text: str, index: int) -> int:
    return next((i for i in range(index, len(text)) if text[i] in LINE_ENDS), len(text))


def run_end(text: str, index: int, chars: frozenset[str]) -> int:
    return next((i for i in range(index, len(text)) if text[i] not in chars), len(text))


def block_string_end(text: str, index: int) -> int:
    while index < len(text):
        if text.startswith(ESCAPED_BLOCK_QUOTE, index):
            index += len(ESCAPED_BLOCK_QUOTE)
        elif text.startswith(BLOCK_QUOTE, index):
            return index + len(BLOCK_QUOTE)
        else:
            index += 1
    raise UnreadableQueryError("an unclosed block string")


def read_string(text: str, index: int) -> tuple[Token, int]:
    chars = []
    while index < len(text) and text[index] not in LINE_ENDS:
        char = text[index]
        if char == '"':
            return Token(Kind.STRING, "".join(chars)), index + 1
        if char != "\\":
            chars.append(char)
            index += 1
            continue

        escape = text[index + 1 : index + 2]
        if escape in ESCAPES:
            chars.append(ESCAPES[escape])
            index += 2
        elif escape == "u":
            chars.append(unicode_escape(text[index + 2 : index + 2 + UNICODE_ESCAPE_LENGTH]))
            index += 2 + UNICODE_ESCAPE_LENGTH
        else:
            raise UnreadableQueryError(f"the string escape \\{escape}")
    raise UnreadableQueryError("an unclosed string")


def unicode_escape(digits: str) -> str:
    if len(digits) != UNICODE_ESCAPE_LENGTH or not set(digits) <= set(string.hexdigits):
        raise UnreadableQueryError(f"the string escape \\u{digits}")
    return chr(int(digits, 16))


class Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.index = 0
        self.fields: list[Field] = []

    def document(self) -> tuple[Field, ...]:
        mutates = False
        while self.index < len(self.tokens):
            mutates = self.definition() or mutates
        return tuple(self.fields) if mutates else ()

    def definition(self) -> bool:
        """Read one definition; return whether it is a mutation."""
        if self.at(Kind.PUNCTUATOR, "{"):
            self.selection_set()
            return False

        keyword = self.name()
        if keyword in OPERATION_TYPES:
            if self.at(Kind.NAME):
                self.name()
            if self.at(Kind.PUNCTUATOR, "("):
                self.variable_definitions()
        elif keyword == "fragment":
            self.name()
            self.expect_name("on")
            self.name()
        else:
            raise UnreadableQueryError(f"the definition {keyword}")

        self.directives()
        self.selection_set()
        return keyword == MUTATION

    def variable_definitions(self) -> None:
        self.expect("(")
        while not self.skip(")"):
            self.expect("$")
            self.name()
            self.expect(":")
            self.type_reference()
            if self.skip("="):
                self.value()
            self.directives()

    def type_reference(self) -> None:
        if self.skip("["):
            self.type_reference()
            self.expect("]")
        else:
            self.name()
        self.skip("!")

    def selection_set(self) -> None:
        self.expect("{")
        while not self.skip("}"):
            self.selection()

    def selection(self) -> None:
        if self.skip(SPREAD):
            self.fragment_selection()
            return

        name = self.name()
        if self.skip(":"):
            name = self.name()
        arguments = self.arguments() if self.at(Kind.PUNCTUATOR, "(") else {}
        self.fields.append(Field(name, arguments))
        self.directives()
        if self.at(Kind.PUNCTUATOR, "{"):
            self.selection_set()

    def fragment_selection(self) -> None:
        if self.at(Kind.NAME) and not self.at(Kind.NAME, "on"):
            self.name()
            self.directives()
            return

        if self.at(Kind.NAME, "on"):
            self.name()
            self.name()
        self.directives()
        self.selection_set()

    def arguments(self) -> dict[str, Value]:
        self.expect("(")
        found = {}
        while not self.skip(")"):
            name = self.name()
            self.expect(":")
            found[name] = self.value()
        return found

    def directives(self) -> None:
        while self.skip("@"):
            self.name()
            if self.at(Kind.PUNCTUATOR, "("):
                self.arguments()

    def value(self) -> Value:
        token = self.take()
        match token.kind, token.text:
            case Kind.STRING, text:
                return text
            case Kind.OPAQUE, text:
                return Opaque(text)
            case Kind.NAME, text:
                return CONSTANTS[text] if text in CONSTANTS else Opaque(text)
            case Kind.PUNCTUATOR, "$":
                return Variable(self.name())
            case Kind.PUNCTUATOR, "[":
                items = []
                while not self.skip("]"):
                    items.append(self.value())
                return items
            case Kind.PUNCTUATOR, "{":
                fields = {}
                while not self.skip("}"):
                    name = self.name()
                    self.expect(":")
                    fields[name] = self.value()
                return fields
        raise UnreadableQueryError(f"the value {token.text!r}")

    def at(self, kind: Kind, text: str | None = None) -> bool:
        if self.index >= len(self.tokens):
            return False
        token = self.tokens[self.index]
        return token.kind is kind and text in (None, token.text)

    def take(self) -> Token:
        if self.index >= len(self.tokens):
            raise UnreadableQueryError("a document that ends early")
        self.index += 1
        return self.tokens[self.index - 1]

    def skip(self, punctuator: str) -> bool:
        if not self.at(Kind.PUNCTUATOR, punctuator):
            return False
        self.index += 1
        return True

    def expect(self, punctuator: str) -> None:
        if not self.skip(punctuator):
            raise UnreadableQueryError(f"a missing {punctuator!r}")

    def name(self) -> str:
        if not self.at(Kind.NAME):
            raise UnreadableQueryError("a missing name")
        return self.take().text

    def expect_name(self, name: str) -> None:
        if not self.at(Kind.NAME, name):
            raise UnreadableQueryError(f"a missing {name!r}")
        self.index += 1
