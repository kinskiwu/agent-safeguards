"""Test-only guard: blocks, fails or exits on sentinel commands."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "lib"))

from agentic import guard, shellscan
from agentic.hookinput import HookInput

BLOCK_SENTINEL = "fixture-block"
FAIL_SENTINEL = "fixture-fail"
EXIT_SENTINEL = "fixture-exit"


def decide(hook: HookInput, repo: Path) -> str | None:
    tokens = shellscan.shell_tokens(hook.command)
    if FAIL_SENTINEL in tokens:
        raise RuntimeError("fixture failure")
    if EXIT_SENTINEL in tokens:
        sys.exit(0)
    if BLOCK_SENTINEL in tokens:
        return "blocked the fixture\nsentinel"
    return None


if __name__ == "__main__":
    guard.main(decide)
