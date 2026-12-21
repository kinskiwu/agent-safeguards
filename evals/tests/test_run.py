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
RUN_ARMS = sorted(arm.name for arm in RUN.ARMS)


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
    outcome = RUN.result("tidy", "abc", "key", RUN.Run(summary, 3), {}, date(2026, 11, 13))

    # Agents $0.23, plus four graders at 1000 * $4/M + 100 * $10/M.
    assert (summary.cost_usd, summary.unpriced) == (0.25, 1)
    assert outcome["hash"] == "abc"
    assert outcome["date"] == "2026-11-13"
    assert (outcome["repeats"], outcome["cost_usd"]) == (3, 0.25)
    # Rounded only after subtracting: 2/3 - 1/3, not 0.667 - 0.333.
    assert outcome["delta"] == {"claude": 0.5, "codex": 0.333}
    assert outcome["arms"]["claude-with-skill"] == {
        "pass_rate": 1.0,
        "skill_used": 1.0,
        "runs": 1,
        "errors": 0,
    }
    assert outcome["arms"]["codex-without-skill"] == {
        "pass_rate": 0.333,
        "skill_used": 0.0,
        "runs": 1,
        "errors": 0,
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

FOUR_EVALS = {
    "skill_name": "tidy",
    "evals": [{**SUITE["evals"][0], "id": number, "files": []} for number in range(4)],
}
KIT = {
    "skills/tidy/SKILL.md": "---\nname: tidy\n---\n",
    "evals/tidy/evals.json": json.dumps(FOUR_EVALS),
}
TODAY = date(2026, 11, 13)

type Price = Callable[[RUN.Unit], float | None]


def stub(price: Price, broken: Broken | None = None) -> tuple[Any, list[float]]:
    # Skill arms pass both expectations, the others one.
    spent: list[float] = []

    def evaluate(unit: RUN.Unit, workspace: object) -> object:
        label = unit.arm.label(unit.case["id"])
        cost = price(unit)
        spent.append(cost or 0.0)
        if broken is not None and unit.arm.name == broken[0]:
            return RUN.summarize({"results": {"results": [broken[1](label)]}})
        passes = [True, unit.arm.with_skill]
        rows = [row(label, passes, cost, skill_used=unit.arm.with_skill)]
        return RUN.summarize({"results": {"results": rows}})

    return evaluate, spent


@pytest.mark.parametrize(
    ("price", "repeats", "cost"),
    [
        # Each call's graders add 1000 * $4/M + 100 * $10/M.
        pytest.param(0.05, 3, 2.64, id="three-rounds-fit"),
        pytest.param(0.2, 1, 3.28, id="one-round-fits"),
    ],
)
def test_a_clean_run_records_its_result(
    git_repo: GitRepoFactory, price: float, repeats: int, cost: float
) -> None:
    kit = git_repo(KIT).path
    evaluate, spent = stub(lambda unit: price)

    outcome = RUN.record(kit, "tidy", kit / "run", evaluate, TODAY)

    assert json.loads((kit / "evals/tidy/result.json").read_text()) == outcome
    assert (outcome["repeats"], len(spent)) == (repeats, 16 * repeats)
    assert outcome["cost_usd"] == pytest.approx(cost)
    assert outcome["delta"] == {"claude": 0.5, "codex": 0.5}
    assert outcome["arms"]["codex-without-skill"]["runs"] == 4 * repeats


@pytest.mark.parametrize(
    ("price", "broken", "link", "error"),
    [
        pytest.param(
            lambda unit: 0.05,
            ("claude-without-skill", errored),
            None,
            "provider error",
            id="provider-error",
        ),
        pytest.param(
            lambda unit: 0.05,
            ("codex-with-skill", grader_failed),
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


CHANGED_SKILL = {"skills/tidy/SKILL.md": "---\nname: tidy\ndescription: Tidy.\n---\n"}
CHANGED_SUITE = {"evals/tidy/evals.json": json.dumps({**FOUR_EVALS, "skill_name": "tidier"})}
WITH_SKILL = ["claude-with-skill", "codex-with-skill"]


@pytest.mark.parametrize(
    ("edits", "model", "rerun"),
    [
        pytest.param(CHANGED_SKILL, RUN.CLAUDE_MODEL, WITH_SKILL, id="skill-edit-reuses"),
        pytest.param(CHANGED_SUITE, RUN.CLAUDE_MODEL, RUN_ARMS, id="suite-edit-reruns"),
        pytest.param({}, "claude-other", RUN_ARMS, id="model-change-reruns"),
        pytest.param(
            {"runner.py": "# edited\n"}, RUN.CLAUDE_MODEL, RUN_ARMS, id="runner-edit-reruns"
        ),
    ],
)
def test_a_second_run_reuses_the_baseline_arms_only_while_their_inputs_hold(
    git_repo: GitRepoFactory,
    monkeypatch: pytest.MonkeyPatch,
    edits: dict[str, str],
    model: str,
    rerun: list[str],
) -> None:
    kit = git_repo({**KIT, "runner.py": "# runner\n"}).path
    monkeypatch.setattr(RUN, "RUNNER_FILES", (kit / "runner.py",))
    evaluate, _ = stub(lambda unit: 0.2)
    first = RUN.record(kit, "tidy", kit / "first", evaluate, TODAY)
    for path, text in edits.items():
        (kit / path).write_text(text)
    monkeypatch.setattr(RUN, "CLAUDE_MODEL", model)
    ran: list[str] = []

    def tracked(unit: RUN.Unit, workspace: object) -> object:
        ran.append(unit.arm.name)
        return evaluate(unit, workspace)

    second = RUN.record(kit, "tidy", kit / "second", tracked, TODAY)

    assert sorted(set(ran)) == rerun
    assert second["arms"] == first["arms"]
    assert second["delta"] == first["delta"]
    assert second["cost_usd"] == pytest.approx(first["cost_usd"] * len(rerun) / 4)


# Codex has no per-call cap, so one Codex call can pass its $1.15 bound.
@pytest.mark.parametrize(
    ("codex", "error"),
    [
        pytest.param(2.5, r"stopped within \$5\.00: codex-\S+ round 1 cost", id="within-cap"),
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


# A round of 16 calls costs $4.88: it fits $10, not $5.
@pytest.mark.parametrize(("skill", "recorded"), [("conventions", True), ("tidy", False)])
def test_conventions_alone_may_spend_up_to_7_dollars(
    git_repo: GitRepoFactory, skill: str, recorded: bool
) -> None:
    kit = git_repo({path.replace("tidy", skill): text for path, text in KIT.items()}).path
    evaluate, spent = stub(lambda unit: 0.3)

    if recorded:
        outcome = RUN.record(kit, skill, kit / "run", evaluate, TODAY)
        assert (outcome["repeats"], outcome["cost_usd"]) == (1, pytest.approx(4.88))
    else:
        with pytest.raises(RUN.BudgetError, match=r"stopped within \$5\.00"):
            RUN.record(kit, skill, kit / "run", evaluate, TODAY)

    assert (kit / f"evals/{skill}/result.json").exists() is recorded
    assert sum(spent) <= {"conventions": 10.0, "tidy": 5.0}[skill]


# Each Claude call reserves $0.75 plus twice each grader's cap.
@pytest.mark.parametrize(
    ("skill", "cap", "bound"), [("conventions", 0.25, 1.75), ("tidy", 0.1, 1.15)]
)
def test_conventions_alone_lets_a_grader_call_spend_up_to_25_cents(
    tmp_path: Path, skill: str, cap: float, bound: float
) -> None:
    config = RUN.build_config(skill, SUITE["evals"], RUN.ARMS, RUN.Workspace(tmp_path))
    unit = RUN.Unit(skill, SUITE["evals"][0], RUN.ARMS[0], 0)

    assert config["defaultTest"]["options"]["provider"]["config"]["max_budget_usd"] == cap
    assert unit.bound_usd == pytest.approx(bound)


def test_no_skill_prints_usage(tmp_path: Path) -> None:
    result = run_script(RUNNER, cwd=tmp_path, env=dict(os.environ))

    assert result.returncode == 2
    assert "Usage:" in result.stderr
