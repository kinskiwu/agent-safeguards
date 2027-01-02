import json

from support import KIT_ROOT

PRESET = KIT_ROOT / "renovate/default.json"


def test_preset_groups_the_kit_pins() -> None:
    preset = json.loads(PRESET.read_text())

    assert {"helpers:pinGitHubActionDigests", ":enablePreCommit"} <= set(preset.get("extends", []))
    assert "customManagers" not in preset

    [group] = [rule for rule in preset.get("packageRules", []) if "groupName" in rule]
    assert group["matchDepNames"] == ["*/agent-safeguards"]
    assert set(group["matchManagers"]) == {
        "github-actions",
        "pre-commit",
        "renovate-config",
    }


def test_preset_waits_as_long_as_the_kit_does() -> None:
    preset = json.loads(PRESET.read_text())
    kit = json.loads((KIT_ROOT / "renovate.json").read_text())

    assert preset.get("minimumReleaseAge") == kit["minimumReleaseAge"]
