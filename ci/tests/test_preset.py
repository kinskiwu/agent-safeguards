import json

from support import KIT_ROOT

PRESET = KIT_ROOT / "renovate/default.json"
MARKETPLACE_REF = {
    "customType": "jsonata",
    "fileFormat": "json",
    "managerFilePatterns": ["/^\\.claude/settings\\.json$/"],
    "matchStrings": [
        'extraKnownMarketplaces.`agent-safeguards`.source.{"depName": repo, "currentValue": ref}'
    ],
    "datasourceTemplate": "github-tags",
}


def test_preset_groups_the_kit_pins() -> None:
    preset = json.loads(PRESET.read_text())

    assert {"helpers:pinGitHubActionDigests", ":enablePreCommit"} <= set(preset.get("extends", []))
    assert preset.get("customManagers") == [MARKETPLACE_REF]

    [group] = [rule for rule in preset.get("packageRules", []) if "groupName" in rule]
    assert group["matchDepNames"] == ["*/agent-safeguards"]
    assert set(group["matchManagers"]) == {
        "github-actions",
        "pre-commit",
        "custom.jsonata",
        "renovate-config",
    }
