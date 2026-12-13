import json
import os
from pathlib import Path

import pytest
from support import KIT_ROOT, load_script, run_script

CHECK = KIT_ROOT / "checks/pr-evidence/check"
TEMPLATE = (KIT_ROOT / ".github/pull_request_template.md").read_text()
DROP = object()
UNTICKED = "the template's 3 checkboxes are not all present and ticked"
BODY = """**What:** Adds a retry limit to the client.
**Why:** Unbounded retries kept failing jobs running for hours.

- [x] This PR makes one core change
- [X] The description explains why
- [x] Closes #12
"""


def pull_request(**change: object) -> dict[str, object]:
    pull = {
        "title": "Feat: Cap retries (#12)",
        "body": BODY,
        "user": {"login": "owner"},
        "assignees": [{"login": "owner"}],
    }
    return {key: value for key, value in (pull | change).items() if value is not DROP}


def event_file(tmp_path: Path, event: dict[str, object]) -> Path:
    path = tmp_path / "event.json"
    path.write_text(json.dumps(event))
    return path


def test_filled_pr_passes(tmp_path: Path) -> None:
    event = event_file(tmp_path, {"pull_request": pull_request()})

    result = run_script(
        CHECK, cwd=tmp_path, env={"PATH": os.environ["PATH"], "GITHUB_EVENT_PATH": str(event)}
    )

    assert result.returncode == 0, result.stdout
    assert result.stdout.startswith("pr-evidence PASS ")


@pytest.mark.parametrize(
    ("event", "reason"),
    [
        pytest.param(None, "not a pull_request event", id="no-event"),
        pytest.param({"ref": "refs/heads/main"}, "not a pull_request event", id="push"),
        *(
            pytest.param(
                {
                    "pull_request": pull_request(
                        title="Bump ruff from 0.15.0 to 0.15.1",
                        body="Bumps ruff.",
                        user={"login": bot},
                        assignees=[],
                    )
                },
                f"{bot} is exempt",
                id=bot.removesuffix("[bot]"),
            )
            for bot in ["dependabot[bot]", "renovate[bot]"]
        ),
    ],
)
def test_skips_events_it_does_not_judge(
    tmp_path: Path, event: dict[str, object] | None, reason: str
) -> None:
    env = {"PATH": os.environ["PATH"]}
    if event is not None:
        env["GITHUB_EVENT_PATH"] = str(event_file(tmp_path, event))

    result = run_script(CHECK, cwd=tmp_path, env=env)

    assert result.returncode == 0, result.stdout
    assert result.stdout.rstrip().endswith(f"skipped: {reason}")


def findings(tmp_path: Path, pull: dict[str, object]) -> list[str]:
    event = event_file(tmp_path, {"pull_request": pull})
    return list(load_script(CHECK).findings(str(event)))


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        *(
            pytest.param({"title": title}, ["the title does not end in (#<issue>)"], id=case)
            for case, title in [
                ("no-issue", "Feat: Cap retries"),
                ("unclosed-issue", "Feat: Cap retries (#12"),
                ("empty-issue", "Feat: Cap retries (#)"),
            ]
        ),
        *(
            pytest.param(
                {"body": BODY.replace(f"**{label}:** ", f"**{label}:** {'word ' * 20}")},
                [f"**{label}:** must be 1-20 words, not {words}"],
                id=f"long-{label.lower()}",
            )
            for label, words in [("What", 27), ("Why", 28)]
        ),
        pytest.param(
            {"body": TEMPLATE},
            [
                "**What:** must be 1-20 words, not 0",
                "**Why:** must be 1-20 words, not 0",
                UNTICKED,
                "the last checkbox is not Closes #12",
            ],
            id="empty-template",
        ),
        pytest.param(
            {"body": None},
            [
                "**What:** must be 1-20 words, not 0",
                "**Why:** must be 1-20 words, not 0",
                UNTICKED,
                "the last checkbox is not Closes #12",
            ],
            id="null-body",
        ),
        pytest.param(
            {"body": DROP},
            [
                "**What:** must be 1-20 words, not 0",
                "**Why:** must be 1-20 words, not 0",
                UNTICKED,
                "the last checkbox is not Closes #12",
            ],
            id="no-body-key",
        ),
        pytest.param(
            {"body": BODY.replace("- [X] The description", "- [ ] The description")},
            [UNTICKED],
            id="unticked-box",
        ),
        pytest.param(
            {"body": BODY.split("- [x] This PR")[0] + "- [x] Closes #12\n"},
            [UNTICKED],
            id="boxes-deleted",
        ),
        pytest.param(
            {"body": BODY + "\nSee:\n- [RFC](https://example.com)\n"},
            [],
            id="link-list-item",
        ),
        pytest.param(
            {"body": BODY.replace("**Why:**", "Template:\n```\n- [ ] Closes #\n```\n**Why:**")},
            [],
            id="quoted-box-above",
        ),
        pytest.param(
            {"body": BODY.replace("Closes #12", "Closes #12 ")}, [], id="closes-trailing-space"
        ),
        pytest.param(
            {"body": BODY + "- [x] Follow-up\n"},
            ["the last checkbox is not Closes #12"],
            id="box-after-closes",
        ),
        *(
            pytest.param(
                {"body": BODY.replace("Closes #12", closes)},
                ["the last checkbox is not Closes #12"],
                id=case,
            )
            for case, closes in [
                ("closes-blank", "Closes #"),
                ("closes-other-issue", "Closes #13"),
            ]
        ),
        *(
            pytest.param(
                {"assignees": assignees}, ["the assignees are not exactly the author"], id=case
            )
            for case, assignees in [
                ("no-assignee", []),
                ("someone-else", [{"login": "reviewer"}]),
            ]
        ),
        pytest.param(
            {"user": {"login": "claude[bot]"}},
            ["the assignees are not exactly the author"],
            id="other-bot-judged",
        ),
    ],
)
def test_findings(tmp_path: Path, change: dict[str, object], expected: list[str]) -> None:
    assert findings(tmp_path, pull_request(**change)) == expected
