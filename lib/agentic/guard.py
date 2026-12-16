"""Run a guard: read hook JSON, decide, exit 0 to allow, 2 to block."""

import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import NoReturn, TextIO

from agentic import hookinput, scripts
from agentic.hookinput import HookInput, HookInputError, Kind
from agentic.shellscan import UnreadableCommandError

ALLOW = 0
BLOCK = 2
FAILURE_PREFIX = "blocked because the guard failed"
UNREADABLE_NEXT_STEP = "run a simpler form of it that the guard can check"

type Decide = Callable[[HookInput, Path], str | None]


def main(decide: Decide) -> NoReturn:
    guard_name = Path(sys.argv[0]).stem
    reason = blocking_reason(decide, sys.stdin, Path.cwd())
    if reason is None:
        sys.exit(ALLOW)

    print(f"{guard_name}: {' '.join(reason.splitlines())}", file=sys.stderr)
    sys.exit(BLOCK)


def blocking_reason(decide: Decide, stdin: TextIO, repo: Path) -> str | None:
    try:
        hook = hookinput.parse(stdin.read())
        return decide(hook, repo) or script_reason(decide, hook, repo)
    except HookInputError as error:
        return f"blocked because {error}"
    except UnreadableCommandError as error:
        return f"blocked a command the guard cannot read ({error}): {UNREADABLE_NEXT_STEP}"
    except BaseException as error:
        # A sys.exit(0) inside decide would otherwise exit 0 and allow.
        return f"{FAILURE_PREFIX}: {error!r}"


def script_reason(decide: Decide, hook: HookInput, repo: Path) -> str | None:
    """Judge each script and recipe the command runs as if typed."""
    if hook.kind is not Kind.SHELL:
        return None

    for script in scripts.scripts_run_by(hook.command, repo):
        try:
            reason = decide(replace(hook, command=script.text), repo)
        except UnreadableCommandError as error:
            raise UnreadableCommandError(f"{error} in {script.source}") from error
        if reason is not None:
            return f"{reason} (in {script.source})"
    return None
