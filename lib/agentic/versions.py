import json
import os
import shutil
import signal
import subprocess
from collections.abc import Mapping
from pathlib import Path

from agentic import defaults

STATE_DIR_VARIABLE = "AGENTIC_STATE_DIR"
STATE_FILE = "versions.json"


class VersionError(RuntimeError):
    pass


def installed(harness: str, environ: Mapping[str, str]) -> str | None:
    binary = shutil.which(harness, path=environ.get("PATH"))
    if binary is None:
        return None

    timeout = defaults.load().versions.version_timeout_seconds
    with subprocess.Popen(
        [binary, "--version"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    ) as process:
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            # A wrapper may not exec the harness: stop its whole group.
            os.killpg(process.pid, signal.SIGKILL)
            raise VersionError(f"{harness} --version timed out after {timeout} s") from None

    if process.returncode != 0:
        reason = next(iter(stderr.splitlines()), "")
        status = f"{harness} --version exited with status {process.returncode}"
        raise VersionError(f"{status}: {reason}" if reason else status)
    version = next(iter(stdout.splitlines()), "")
    if not version:
        raise VersionError(f"{harness} --version printed no version")
    return version


def tested(environ: Mapping[str, str]) -> dict[str, str]:
    try:
        record = json.loads(state_file(environ).read_text())
    except FileNotFoundError:
        return {}

    if not isinstance(record, dict):
        raise ValueError(f"{STATE_FILE} is not a JSON object")
    return record


def record(versions: Mapping[str, str], environ: Mapping[str, str]) -> None:
    try:
        kept = tested(environ)
    except ValueError:
        # A passing run replaces a corrupt record.
        kept = {}

    path = state_file(environ)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(kept | dict(versions), indent=2) + "\n")


def state_file(environ: Mapping[str, str]) -> Path:
    state_dir = environ.get(STATE_DIR_VARIABLE)
    if state_dir:
        return Path(state_dir) / STATE_FILE

    # An empty HOME would make the record relative to the repo.
    home = environ.get("HOME")
    if not home:
        raise VersionError("HOME is not set")
    return Path(home) / defaults.load().versions.state_dir / STATE_FILE
