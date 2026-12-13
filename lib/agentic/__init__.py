"""Shared library for the kit's checks and guards."""

import sys

MINIMUM_PYTHON = (3, 14)

if sys.version_info < MINIMUM_PYTHON:
    version = f"{sys.version_info[0]}.{sys.version_info[1]}"
    sys.exit(f"agent-safeguards needs Python 3.14 or newer, but {sys.executable} is {version}")
