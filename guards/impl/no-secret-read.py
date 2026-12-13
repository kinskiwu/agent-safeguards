"""Block reads, sends and saves of secret files and credential dirs."""

import sys
from fnmatch import fnmatchcase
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


def decide(hook: HookInput, repo: Path) -> str | None:
    rules = defaults.load().no_secret_read

    for candidate in candidates(hook):
        if is_secret(candidate, rules):
            return f"blocked {candidate}: {WHY}"
    return None


def candidates(hook: HookInput) -> list[str]:
    field = SEARCH_FIELDS.get(hook.tool_name)
    searched = hook.tool_input.get(field) if field else None
    patterns = [searched] if isinstance(searched, str) and searched else []
    return [*hook.paths, *patterns, *shellscan.shell_tokens(hook.command)]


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
