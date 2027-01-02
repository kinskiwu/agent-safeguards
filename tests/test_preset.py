import json

from support import KIT_ROOT

PRESET = KIT_ROOT / "renovate/default.json"


def test_preset_groups_the_kit_pins() -> None:
    preset = json.loads(PRESET.read_text())

    assert {"helpers:pinGitHubActionDigests", ":enablePreCommit"} <= set(preset.get("extends", []))
    assert "customManagers" not in preset

    rules = preset["packageRules"]
    [group] = [rule for rule in rules if rule["groupName"] == "agent-safeguards"]
    assert group["matchDepNames"] == ["*/agent-safeguards"]
    assert set(group["matchManagers"]) == {
        "github-actions",
        "pre-commit",
        "renovate-config",
    }
    assert "schedule" not in group


def test_preset_groups_minor_and_patch_updates_monthly() -> None:
    preset = json.loads(PRESET.read_text())

    [monthly] = [rule for rule in preset["packageRules"] if "matchUpdateTypes" in rule]
    assert set(monthly["matchUpdateTypes"]) == {"minor", "patch", "digest"}
    assert monthly["groupName"] != "agent-safeguards"
    # A cron schedule for the first day of every month.
    [schedule] = monthly["schedule"]
    assert schedule.split()[2:] == ["1", "*", "*"]

    # Kit and security updates must not wait for the month.
    assert monthly["matchDepNames"] == ["!*/agent-safeguards"]
    assert "schedule" not in preset
    assert "matchManagers" not in monthly
    assert "vulnerabilityAlerts" not in preset
    # The group keeps the 14-day wait.
    assert all("minimumReleaseAge" not in rule for rule in preset["packageRules"])


def test_preset_waits_as_long_as_the_kit_does() -> None:
    preset = json.loads(PRESET.read_text())
    kit = json.loads((KIT_ROOT / "renovate.json").read_text())

    assert preset.get("minimumReleaseAge") == kit["minimumReleaseAge"]
