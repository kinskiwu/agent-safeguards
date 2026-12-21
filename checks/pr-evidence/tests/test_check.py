import json
import os
from pathlib import Path

import pytest
from support import KIT_ROOT, load_script, run_script

CHECK = KIT_ROOT / "checks/pr-evidence/check"
TEMPLATE = (KIT_ROOT / ".github/pull_request_template.md").read_text()
DROP = object()
TITLE = "the title does not end in (#<issue>) or (<KEY-123>)"
EMPTY_WHAT = "**What:** is empty"
EMPTY_WHY = "**Why:** is empty"
NO_TICKET = "no Closes or Refs line names a ticket"
CLOSES_12 = "no Closes or Refs line names #12"
REFS = "no Closes or Refs line names ENG-123"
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


LINEAR_BODY = BODY.replace("Closes #12", "Refs ENG-123")
LONG_WHAT = BODY.replace("**What:** ", f"**What:** {'word ' * 30}")


@pytest.mark.parametrize(
    ("body", "verdict", "detail", "expected"),
    [
        pytest.param(BODY, "PASS", "", [], id="filled"),
        pytest.param(LINEAR_BODY, "PASS", "", [], id="linear-key"),
        pytest.param(LONG_WHAT, "PASS", "", [], id="long-what"),
        pytest.param(
            BODY.replace("Closes #12", "Closes #"),
            "FAIL",
            "1 finding",
            [NO_TICKET],
            id="closes-blank",
        ),
        pytest.param(None, "FAIL", "error: FileNotFoundError", [], id="missing-file"),
    ],
)
def test_body_file(
    tmp_path: Path, body: str | None, verdict: str, detail: str, expected: list[str]
) -> None:
    body_file = tmp_path / "body.md"
    if body is not None:
        body_file.write_text(body)
    # The flag judges the file, never the event's own body.
    event = event_file(tmp_path, {"pull_request": pull_request(body="")})

    result = run_script(
        CHECK,
        "--body-file",
        str(body_file),
        cwd=tmp_path,
        env={"PATH": os.environ["PATH"], "GITHUB_EVENT_PATH": str(event)},
    )

    first, *rest = result.stdout.splitlines()
    assert (result.returncode, first.split()[1]) == (verdict == "FAIL", verdict), result.stdout
    assert detail in first
    assert [line.strip() for line in rest] == expected


def findings(tmp_path: Path, pull: dict[str, object]) -> list[str]:
    event = event_file(tmp_path, {"pull_request": pull})
    return list(load_script(CHECK).findings(str(event)))


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        pytest.param({"body": LONG_WHAT}, [], id="long-what"),
        pytest.param(
            {"title": "Feat: Cap retries (ENG-123)", "body": LINEAR_BODY}, [], id="linear-key"
        ),
        *(
            pytest.param({"body": BODY.replace("- [x] Closes", closes)}, [], id=case)
            for case, closes in [("closes-without-box", "Closes"), ("closes-bullet", "- Closes")]
        ),
        pytest.param(
            {"body": BODY.replace("- [X] The description", "- [ ] The description")},
            [],
            id="unticked-box",
        ),
        pytest.param({"assignees": []}, [], id="no-assignee"),
        *(
            pytest.param({"title": title}, [TITLE], id=case)
            for case, title in [
                ("no-ticket", "Feat: Cap retries"),
                ("unclosed-ticket", "Feat: Cap retries (#12"),
                ("empty-ticket", "Feat: Cap retries (#)"),
                ("lowercase-key", "Feat: Cap retries (eng-123)"),
                ("key-without-number", "Feat: Cap retries (ENG-)"),
            ]
        ),
        *(
            pytest.param({"body": body}, [EMPTY_WHAT, EMPTY_WHY, CLOSES_12], id=case)
            for case, body in [
                ("empty-template", TEMPLATE),
                ("null-body", None),
                ("no-body-key", DROP),
            ]
        ),
        *(
            pytest.param({"title": "Feat: Cap retries (ENG-123)", "body": body}, [REFS], id=case)
            for case, body in [
                ("key-in-prose", BODY.replace("Closes #12", "See ENG-123 later")),
                ("key-after-closes-word", BODY.replace("Closes #12", "Closes this, see ENG-123")),
                ("other-key", LINEAR_BODY.replace("ENG-123", "ENG-124")),
            ]
        ),
        *(
            pytest.param({"body": BODY.replace("Closes #12", closes)}, [CLOSES_12], id=case)
            for case, closes in [
                ("closes-blank", "Closes #"),
                ("closes-other-issue", "Closes #13"),
                ("issue-in-prose", "Fixes the bug in #12"),
            ]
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
            {"title": "Feat: Cap retries", "user": {"login": "claude[bot]"}},
            [TITLE],
            id="other-bot-judged",
        ),
    ],
)
def test_findings(tmp_path: Path, change: dict[str, object], expected: list[str]) -> None:
    assert findings(tmp_path, pull_request(**change)) == expected
