set shell := ["bash", "-euo", "pipefail", "-c"]

lint:
    uv run --locked ruff check
    uv run --locked ruff format --check
    git ls-files -z '*.sh' guards/tests/fixture/hooks/fixture-guard ci/gate | xargs -0 -r uv run --locked shellcheck

fmt:
    uv run --locked ruff format

test:
    uv run --locked pytest -n auto -m "not timing"
    uv run --locked pytest -m timing

check:
    uv run --locked python checks/run full

check-fast:
    uv run --locked python checks/run fast
