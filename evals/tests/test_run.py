import json
import os
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from support import KIT_ROOT, GitRepoFactory, load_script, run_script

RUNNER = KIT_ROOT / "evals/run.py"
RUN = load_script(RUNNER)
SUITE = {
    "skill_name": "tidy",
    "evals": [
        {
            "id": 7,
            "prompt": "Write a commit message to `msg.txt`.",
            "expected_output": "A lowercase subject.",
            "files": ["files/diff.txt"],
            "expectations": ["The subject is lowercase", "There is no attribution line"],
        }
    ],
}
LABELS = [
    "claude-with-skill/7",
    "claude-without-skill/7",
    "codex-with-skill/7",
    "codex-without-skill/7",
]
GRADER_TOKENS = {"prompt": 1000, "completion": 100}


def test_an_eval_runs_on_four_isolated_arms(tmp_path: Path) -> None:
    kit = tmp_path / "kit"
    (kit / "skills/tidy").mkdir(parents=True)
    (kit / "skills/tidy/SKILL.md").write_text("---\nname: tidy\n---\n")
    (kit / "evals/tidy/files").mkdir(parents=True)
    (kit / "evals/tidy/files/diff.txt").write_text("+ fix\n")
    workspace = RUN.Workspace(tmp_path / "run")

    RUN.prepare(kit, "tidy", SUITE["evals"], RUN.ARMS, workspace)
    config = RUN.build_config("tidy", SUITE["evals"], RUN.ARMS, workspace)

    providers = {provider["label"]: provider for provider in config["providers"]}
    assert list(providers) == LABELS
    [test] = config["tests"]
    assert test["providers"] == LABELS
    assert test["vars"] == {"prompt": "Write a commit message to `msg.txt`."}
    assert [assertion["type"] for assertion in test["assert"]] == ["llm-rubric", "llm-rubric"]
    assert "The subject is lowercase" in test["assert"][0]["value"]
    assert "A lowercase subject." in test["assert"][0]["value"]

    claude_with = providers["claude-with-skill/7"]["config"]
    claude_without = providers["claude-without-skill/7"]["config"]
    assert claude_with["setting_sources"] == claude_without["setting_sources"] == ["project"]
    assert (claude_with["skills"], claude_without["skills"]) == (["tidy"], [])
    # promptfoo adds the Skill tool only without an explicit tool list.
    assert not {"tools", "custom_allowed_tools"} & (claude_with.keys() | claude_without.keys())
    codex_with = providers["codex-with-skill/7"]["config"]
    assert codex_with["cli_env"]["CODEX_HOME"] != str(Path.home() / ".codex")
    assert codex_with["cli_env"]["HOME"] != str(Path.home())

    skill_paths = {
        "claude-with-skill/7": ".claude/skills/tidy/SKILL.md",
        "codex-with-skill/7": ".agents/skills/tidy/SKILL.md",
    }
    for label, provider in providers.items():
        work = Path(provider["config"]["working_dir"])
        assert (work / "files/diff.txt").read_text() == "+ fix\n"
        skills = sorted(str(path.relative_to(work)) for path in work.rglob("SKILL.md"))
        assert skills == ([skill_paths[label]] if label in skill_paths else [])


def row(label: str, passes: list[bool], cost: float | None, skill_used: bool) -> dict[str, Any]:
    graded = {
        "provider": {"label": label},
        "testCase": {"assert": [{"type": "llm-rubric"}] * len(passes)},
        "gradingResult": {
            "componentResults": [{"pass": passed} for passed in passes],
            "tokensUsed": GRADER_TOKENS,
        },
        "response": {"metadata": {"skillCalls": [{"name": "tidy"}] if skill_used else []}},
        "cost": cost,
        "failureReason": 0,
    }
    if not all(passes):
        # promptfoo puts a failed rubric's reason in error, as ASSERT.
        graded |= {"error": "The subject is not lowercase.", "failureReason": 1}
    return graded


def test_a_result_scores_each_arm_and_prices_the_graders() -> None:
    output = {
        "results": {
            "results": [
                row("claude-with-skill/7", [True, True], 0.10, skill_used=True),
                row("claude-without-skill/7", [True, False], 0.08, skill_used=False),
                row("codex-with-skill/7", [True, True, False], 0.05, skill_used=False),
                row("codex-without-skill/7", [True, False, False], None, skill_used=False),
            ]
        }
    }

    summary = RUN.summarize(output)
    outcome = RUN.result("tidy", "abc", {}, summary, date(2026, 11, 13))

    # Agents $0.23, plus four graders at 1000 * $4/M + 100 * $10/M.
    assert (summary.cost_usd, summary.unpriced) == (0.25, 1)
    assert outcome["hash"] == "abc"
    assert outcome["date"] == "2026-11-13"
    assert outcome["cost_usd"] == 0.25
    # Rounded only after subtracting: 2/3 - 1/3, not 0.667 - 0.333.
    assert outcome["delta"] == {"claude": 0.5, "codex": 0.333}
    assert outcome["arms"]["claude-with-skill"] == {
        "pass_rate": 1.0,
        "skill_used": 1.0,
        "runs": 1,
        "errors": 0,
        "failed": [],
    }
    assert outcome["arms"]["codex-without-skill"] == {
        "pass_rate": 0.333,
        "skill_used": 0.0,
        "runs": 1,
        "errors": 0,
        "failed": ["7.2", "7.3"],
    }


def errored(label: str) -> dict[str, Any]:
    # promptfoo skips grading a failed call and marks the row ERROR.
    message = "Claude Agent SDK call failed: rate limited"
    return {
        "provider": {"label": label},
        "testCase": {"assert": [{"type": "llm-rubric"}] * 2},
        "error": message,
        "failureReason": 2,
        "gradingResult": {"pass": False, "reason": message},
        "response": {"metadata": {}},
        "cost": 0.1,
    }


def grader_failed(label: str) -> dict[str, Any]:
    # A grader that errs fails its rubric as ASSERT, tagged graderError.
    failed = row(label, [False, False], 0.1, skill_used=False)
    message = "Error calling Claude Agent SDK: hit your limit"
    for component in failed["gradingResult"]["componentResults"]:
        component |= {"reason": message, "metadata": {"graderError": True}}
    return failed


type Broken = tuple[str, Callable[[str], dict[str, Any]]]

CASES = [{**SUITE["evals"][0], "id": number, "files": []} for number in range(4)]
CASES[1] |= {"files": ["files/diff.txt"]}


def suite(cases: list[dict[str, Any]]) -> str:
    return json.dumps({"skill_name": "tidy", "evals": cases})


KIT = {
    "skills/tidy/SKILL.md": "---\nname: tidy\n---\n",
    "evals/tidy/evals.json": suite(CASES),
    "evals/tidy/files/diff.txt": "+ fix\n",
}
TODAY = date(2026, 11, 13)

type Price = Callable[[RUN.Unit], float | None]


def stub(price: Price, broken: Broken | None = None) -> tuple[Any, list[float]]:
    # Skill arms pass every expectation, the others only the first.
    spent: list[float] = []

    def evaluate(unit: RUN.Unit, workspace: object) -> object:
        label = unit.arm.label(unit.case["id"])
        cost = price(unit)
        spent.append(cost or 0.0)
        if broken is not None and unit.arm.name.startswith(broken[0]):
            return RUN.summarize({"results": {"results": [broken[1](label)]}})
        passes = [True] + [unit.arm.with_skill] * (len(unit.case["expectations"]) - 1)
        rows = [row(label, passes, cost, skill_used=unit.arm.with_skill)]
        return RUN.summarize({"results": {"results": rows}})

    return evaluate, spent


def test_a_clean_run_records_its_result(git_repo: GitRepoFactory) -> None:
    kit = git_repo(KIT).path
    evaluate, spent = stub(lambda unit: 0.05)

    outcome = RUN.record(kit, "tidy", kit / "run", evaluate, TODAY)

    assert json.loads((kit / "evals/tidy/result.json").read_text()) == outcome
    assert len(spent) == 16
    # Each call's graders add 1000 * $4/M + 100 * $10/M.
    assert outcome["cost_usd"] == pytest.approx(0.88)
    assert outcome["delta"] == {"claude": 0.5, "codex": 0.5}
    assert outcome["arms"]["codex-without-skill"]["runs"] == 4
    assert outcome["arms"]["codex-without-skill"]["failed"] == ["0.2", "1.2", "2.2", "3.2"]


@pytest.mark.parametrize(
    ("price", "broken", "link", "error"),
    [
        pytest.param(
            lambda unit: 0.05,
            ("", errored),
            None,
            "provider error",
            id="provider-error",
        ),
        pytest.param(
            lambda unit: 0.05,
            ("", grader_failed),
            None,
            "provider error",
            id="grader-error",
        ),
        # Eval 1 costs $0.25 on four arms, the others $3.00 each.
        pytest.param(
            lambda unit: 0.0625 if unit.case["id"] == 0 else 0.75,
            None,
            None,
            "too little for",
            id="later-evals-cost-more",
        ),
        pytest.param(lambda unit: 1.2, None, None, r"over \$1\.15", id="call-over-its-bound"),
        pytest.param(lambda unit: None, None, None, "no cost", id="unpriced-call"),
        # The hash skips a linked folder that the run would copy.
        pytest.param(lambda unit: 0.05, None, "skills/tidy/shared", "symlink", id="symlink"),
    ],
)
def test_a_run_that_breaks_the_budget_or_errs_records_nothing(
    git_repo: GitRepoFactory, price: Price, broken: Broken | None, link: str | None, error: str
) -> None:
    kit = git_repo(KIT).path
    if link is not None:
        (kit / "shared").mkdir()
        (kit / link).symlink_to(kit / "shared")
    evaluate, spent = stub(price, broken)

    with pytest.raises(RUN.RunError, match=error):
        RUN.record(kit, "tidy", kit / "run", evaluate, TODAY)

    assert not (kit / "evals/tidy/result.json").exists()
    assert sum(spent) <= RUN.BUDGET_USD
    if broken is not None:
        assert len(spent) <= RUN.CONCURRENCY


CHANGED_SKILL = {"skills/tidy/SKILL.md": "---\nname: tidy\ndescription: Tidy.\n---\n"}
THREE = {**CASES[2], "expectations": [*CASES[2]["expectations"], "There is a body"]}
CHANGED_CASE = {"evals/tidy/evals.json": suite([*CASES[:2], THREE, CASES[3]])}
CHANGED_FILE = {"evals/tidy/files/diff.txt": "+ feature\n"}
EVERY_CASE = [0, 1, 2, 3]


def old_result(result: dict[str, Any]) -> None:
    del result["case_keys"]


def no_failed_list(result: dict[str, Any]) -> None:
    del result["arms"]["codex-without-skill"]["failed"]


def failed_entry(entry: object) -> Callable[[dict[str, Any]], None]:
    def forget(result: dict[str, Any]) -> None:
        result["arms"]["codex-without-skill"]["failed"] = [entry]

    return forget


@pytest.mark.parametrize(
    ("edits", "pins", "forget", "rerun"),
    [
        pytest.param(CHANGED_SKILL, {}, None, [], id="skill-edit-reuses"),
        pytest.param(CHANGED_CASE, {}, None, [2], id="case-edit"),
        pytest.param(CHANGED_FILE, {}, None, [1], id="case-file-edit"),
        *(
            pytest.param({}, {name: value}, None, EVERY_CASE, id=f"{name}-change")
            for name, value in (
                ("PROMPTFOO_VERSION", "0.0.0"),
                ("SDK_PACKAGES", ("sdk@0.0.0",)),
                ("CLAUDE_MODEL", "claude-other"),
                ("CODEX_MODEL", "codex-other"),
                ("GRADER_MODEL", "grader-other"),
                ("EFFORT", "low"),
            )
        ),
        pytest.param({"runner.py": "# edited\n"}, {}, None, EVERY_CASE, id="runner-edit"),
        pytest.param({}, {}, old_result, EVERY_CASE, id="old-format-result"),
        pytest.param({}, {}, no_failed_list, EVERY_CASE, id="no-failed-list"),
        *(
            pytest.param({}, {}, failed_entry(entry), EVERY_CASE, id=f"failed-{entry}")
            for entry in (0.2, None, "0.2.1", "2", "a.b")
        ),
    ],
)
def test_a_second_run_reuses_a_cases_baseline_only_while_its_inputs_hold(
    git_repo: GitRepoFactory,
    monkeypatch: pytest.MonkeyPatch,
    edits: dict[str, str],
    pins: dict[str, object],
    forget: Callable[[dict[str, Any]], None] | None,
    rerun: list[int],
) -> None:
    kit = git_repo({**KIT, "runner.py": "# runner\n"}).path
    monkeypatch.setattr(RUN, "RUNNER_FILES", (kit / "runner.py",))
    evaluate, _ = stub(lambda unit: 0.2)
    path = kit / "evals/tidy/result.json"
    RUN.record(kit, "tidy", kit / "first", evaluate, TODAY)
    for name, text in edits.items():
        (kit / name).write_text(text)
    for name, value in pins.items():
        monkeypatch.setattr(RUN, name, value)
    if forget is not None:
        previous = json.loads(path.read_text())
        forget(previous)
        path.write_text(json.dumps(previous))
    ran: list[RUN.Unit] = []

    def tracked(unit: RUN.Unit, workspace: object) -> object:
        ran.append(unit)
        return evaluate(unit, workspace)

    second = RUN.record(kit, "tidy", kit / "second", tracked, TODAY)

    assert sorted({unit.case["id"] for unit in ran if not unit.arm.with_skill}) == rerun
    assert len(ran) == 8 + 2 * len(rerun)
    assert second["cost_usd"] == pytest.approx(0.205 * len(ran))
    path.unlink()
    fresh = RUN.record(kit, "tidy", kit / "fresh", evaluate, TODAY)
    assert (second["arms"], second["delta"]) == (fresh["arms"], fresh["delta"])


def run_main(
    monkeypatch: pytest.MonkeyPatch, kit: Path, argv: list[str], broken: str | None = None
) -> tuple[int, list[str]]:
    ran: list[str] = []

    def evaluate(skill: str, unit: RUN.Unit, workspace: object, env: object) -> object:
        ran.append(unit.arm.name)
        label = unit.arm.label(unit.case["id"])
        if unit.arm.name == broken:
            return RUN.summarize({"results": {"results": [errored(label)]}})
        failed = row(label, [True, False], 0.05, skill_used=True)
        failed["gradingResult"]["componentResults"][1]["reason"] = "It ends with a trailer."
        return RUN.summarize({"results": {"results": [failed]}})

    monkeypatch.setattr(RUN, "KIT_DIR", kit)
    monkeypatch.setattr(RUN, "install", lambda root, env: None)
    monkeypatch.setattr(RUN, "promptfoo_eval", evaluate)
    return RUN.main(argv), sorted(ran)


@pytest.mark.parametrize(
    ("broken", "code"),
    [pytest.param(None, 0, id="graded"), pytest.param("codex-with-skill", 1, id="errored")],
)
def test_one_case_is_rechecked_with_the_skill_and_each_failure_is_named(
    git_repo: GitRepoFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    broken: str | None,
    code: int,
) -> None:
    kit = git_repo(KIT).path

    returned, ran = run_main(monkeypatch, kit, ["tidy", "--case", "2"], broken)

    assert (returned, ran) == (code, ["claude-with-skill", "codex-with-skill"])
    out = capsys.readouterr().out
    assert "claude-with-skill 2.2: There is no attribution line" in out
    assert "It ends with a trailer." in out
    assert not (kit / "evals/tidy/result.json").exists()


@pytest.mark.parametrize(
    ("argv", "error"),
    [
        pytest.param(["tidy", "--case", "9"], "no case 9", id="unknown-case"),
        pytest.param(["tidy", "other", "--case", "2"], "one skill", id="two-skills"),
    ],
)
def test_a_recheck_of_no_single_case_runs_nothing(
    git_repo: GitRepoFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    error: str,
) -> None:
    kit = git_repo(KIT).path

    with pytest.raises(SystemExit) as stopped:
        run_main(monkeypatch, kit, argv)

    assert stopped.value.code == 2
    assert error in capsys.readouterr().err


# Codex has no per-call cap, so one Codex call can pass its $1.15 bound.
@pytest.mark.parametrize(
    ("codex", "error"),
    [
        pytest.param(2.5, r"stopped within \$5\.00: codex-\S+ cost", id="within-cap"),
        pytest.param(6.0, r"stopped after \$6\.\d\d, over the \$5\.00 cap", id="over-cap"),
    ],
)
def test_a_codex_call_over_its_bound_stops_the_run_alone(
    git_repo: GitRepoFactory, codex: float, error: str
) -> None:
    kit = git_repo(KIT).path
    evaluate, spent = stub(lambda unit: codex if unit.arm.harness is RUN.Harness.CODEX else 0.05)
    with pytest.raises(RUN.BudgetError, match=error):
        RUN.record(kit, "tidy", kit / "run", evaluate, TODAY)
    assert not (kit / "evals/tidy/result.json").exists()
    assert spent.count(codex) == 1
    assert sum(spent) <= RUN.BUDGET_USD + codex - 1.15


# 16 calls cost $4.88; only the conventions cap has room for them.
@pytest.mark.parametrize(("skill", "recorded"), [("conventions", True), ("tidy", False)])
def test_conventions_alone_has_a_higher_cap(
    git_repo: GitRepoFactory, skill: str, recorded: bool
) -> None:
    kit = git_repo({path.replace("tidy", skill): text for path, text in KIT.items()}).path
    evaluate, spent = stub(lambda unit: 0.3)

    if recorded:
        outcome = RUN.record(kit, skill, kit / "run", evaluate, TODAY)
        assert outcome["cost_usd"] == pytest.approx(4.88)
    else:
        with pytest.raises(RUN.BudgetError, match=r"stopped within \$5\.00"):
            RUN.record(kit, skill, kit / "run", evaluate, TODAY)

    assert (kit / f"evals/{skill}/result.json").exists() is recorded
    assert sum(spent) <= RUN.budget_usd(skill)


# Each Claude call reserves $0.75 plus twice each grader's cap.
@pytest.mark.parametrize(
    ("skill", "cap", "bound"), [("conventions", 0.25, 1.75), ("tidy", 0.1, 1.15)]
)
def test_conventions_alone_lets_a_grader_call_spend_up_to_25_cents(
    tmp_path: Path, skill: str, cap: float, bound: float
) -> None:
    config = RUN.build_config(skill, SUITE["evals"], RUN.ARMS, RUN.Workspace(tmp_path))
    unit = RUN.Unit(skill, SUITE["evals"][0], RUN.ARMS[0])

    assert config["defaultTest"]["options"]["provider"]["config"]["max_budget_usd"] == cap
    assert unit.bound_usd == pytest.approx(bound)


def test_no_skill_prints_usage(tmp_path: Path) -> None:
    result = run_script(RUNNER, cwd=tmp_path, env=dict(os.environ))

    assert result.returncode == 2
    assert "usage:" in result.stderr
