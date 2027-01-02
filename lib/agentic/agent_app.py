"""The agents' GitHub App, as this machine is set up for it."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

# Tests and the guard contract point this at a config of their own.
APP_CONFIG_VARIABLE = "AGENTIC_APP_CONFIG"
# harness/app-token writes the same file.
APP_CONFIG_FILE = "agent-safeguards/app-token.json"


class AgentAppError(Exception):
    pass


@dataclass(frozen=True)
class AgentApp:
    client_id: str
    owner: str


def load(environ: Mapping[str, str]) -> AgentApp | None:
    """Return the App and the owner it acts for, or None if unset."""
    path = config_path(environ)
    try:
        data = json.loads(path.read_text())
        app = AgentApp(data["client_id"], data["owner"])
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise AgentAppError(f"cannot read {path}: {error!r}") from None

    if not all(isinstance(value, str) and value for value in (app.client_id, app.owner)):
        raise AgentAppError(f"{path}: client_id and owner must be non-empty strings")
    return app


def config_path(environ: Mapping[str, str]) -> Path:
    named = environ.get(APP_CONFIG_VARIABLE)
    if named:
        return Path(named)

    home = Path(environ.get("HOME") or Path.home())
    return Path(environ.get("XDG_CONFIG_HOME") or home / ".config") / APP_CONFIG_FILE
