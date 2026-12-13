import json

from agentic import defaults
from support import KIT_ROOT

DENY_RULES = KIT_ROOT / "guards/deny/claude.json"


def test_every_secret_pattern_has_a_deny_rule() -> None:
    rules = json.loads(DENY_RULES.read_text())
    secrets = defaults.load().no_secret_read

    # A ! exception cannot reopen a //-anchored rule, so example env
    # files the hook allows stay denied here.
    expected = [f"Read(//**/{name})" for name in secrets.secret_names]
    for folder in secrets.secret_folders:
        expected += [f"Read(//**/{folder})", f"Read(//**/{folder}/**)"]

    assert rules == expected
