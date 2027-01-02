import json

from agentic import defaults
from support import KIT_ROOT

DENY_RULES = KIT_ROOT / "guards/deny/claude.json"
TEMPLATE_SETTINGS = KIT_ROOT / "templates/repo/.claude/settings.json"


def test_every_secret_pattern_has_a_deny_rule() -> None:
    rules = json.loads(DENY_RULES.read_text())
    secrets = defaults.load().no_secret_read

    # A ! exception cannot reopen a //-anchored rule, so example env
    # files the hook allows stay denied here.
    expected = [f"Read(//**/{name})" for name in secrets.secret_names]
    for folder in secrets.secret_folders:
        expected += [f"Read(//**/{folder})", f"Read(//**/{folder}/**)"]

    assert rules == expected


def test_the_template_settings_match_the_kit() -> None:
    settings = json.loads(TEMPLATE_SETTINGS.read_text())

    assert settings == {
        "attribution": {"commit": "", "pr": "", "sessionUrl": False},
        "permissions": {"deny": json.loads(DENY_RULES.read_text())},
        "plansDirectory": "./docs/plans",
    }
