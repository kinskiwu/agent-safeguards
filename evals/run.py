#!/usr/bin/env python3
"""Run skill evals on Claude Code and Codex, with and without the skill.

Usage: uv run --locked python evals/run.py SKILL [SKILL ...]

Each skill's evals/<skill>/evals.json runs through promptfoo one call
at a time on four arms; the run writes evals/<skill>/result.json for
skills-lint. Needs Node, and existing Claude Code and Codex logins.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import deque
from collections.abc import Callable, Iterable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import astuple, dataclass
from datetime import date
from enum import StrEnum
from functools import partial
from pathlib import Path
from typing import Any

KIT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT_DIR / "lib"))

from agentic import skill_evals  # noqa: E402

PROMPTFOO_VERSION = "0.125.1"
SDK_PACKAGES = ("@anthropic-ai/claude-agent-sdk@0.3.312", "@openai/codex-sdk@0.156.1")
CLAUDE_MODEL = "claude-sonnet-5-5"
CODEX_MODEL = "gpt-5.6-sol"
GRADER_MODEL = "claude-sonnet-5-5"
EFFORT = "high"

REPEATS = 3
BUDGET_USD = 5.0
# Owner decision 2026-11-14: one round of conventions costs about $5.50.
SKILL_BUDGET_USD = {"conventions": 10.0}
CLAUDE_CALL_BUDGET_USD = 0.75
# promptfoo's Codex provider has no spend cap; going over stops a run.
CODEX_CALL_BOUND_USD = 0.75
GRADER_CALL_BUDGET_USD = 0.10
# Owner decision 2026-11-14: a conventions grader call hit $0.10.
SKILL_GRADER_CALL_BUDGET_USD = {"conventions": 0.25}
# promptfoo prices no grader call; Sonnet 5.5's 1-hour cache-write and
# output rates bound it from above.
GRADER_USD_PER_TOKEN = {"prompt": 4.0 / 1e6, "completion": 10.0 / 1e6}
# The SDK's cap counts input at $2/M or more, half the rate above.
GRADER_CALL_BOUND_FACTOR = 2
CONCURRENCY = 4
DIGITS = 3
BASELINE_KEY = "baseline_key"

CLAUDE_TOOLS = ["Write", "Edit", "Bash"]
SKILL_DIRS = {"claude": ".claude/skills", "codex": ".agents/skills"}
CODEX_LOGIN = "auth.json"
SHOW_WORKSPACE = Path(__file__).with_name("show-workspace.js")
RUNNER_FILES = (Path(__file__), SHOW_WORKSPACE)
PASSED_ENV = ("PATH", "HOME", "USER", "LOGNAME", "SHELL", "TMPDIR", "LANG", "LC_ALL", "TERM")
PROMPTFOO_ENV = {
    "PROMPTFOO_DISABLE_TELEMETRY": "1",
    "PROMPTFOO_DISABLE_UPDATE": "1",
    "PROMPTFOO_CACHE_ENABLED": "false",
}
FAILED_TESTS_EXIT = 100
# promptfoo's ResultFailureReason.ERROR: a failed, ungraded call.
ERROR_FAILURE = 2

RUBRIC = "Pass only if this holds: {expectation}\n\nContext, a good response overall: {expected}"
GRADER_PROMPT = (
    "You grade another agent's work. Follow the grading instructions in the prompt "
    "and reply with only the JSON object they ask for."
)


class Harness(StrEnum):
    CLAUDE = "claude"
    CODEX = "codex"


CALL_BOUND_USD = {Harness.CLAUDE: CLAUDE_CALL_BUDGET_USD, Harness.CODEX: CODEX_CALL_BOUND_USD}


@dataclass(frozen=True)
class Arm:
    harness: Harness
    with_skill: bool

    @property
    def name(self) -> str:
        return f"{self.harness}-{'with' if self.with_skill else 'without'}-skill"

    def label(self, eval_id: object) -> str:
        return f"{self.name}/{eval_id}"


ARMS = tuple(Arm(harness, with_skill) for harness in Harness for with_skill in (True, False))


@dataclass(frozen=True)
class Unit:
    skill: str
    case: dict[str, Any]
    arm: Arm
    round: int

    @property
    def name(self) -> str:
        return f"{self.arm.label(self.case['id'])} round {self.round + 1}"

    @property
    def folder(self) -> str:
        return f"{self.round}-{self.case['id']}-{self.arm.name}"

    @property
    def bound_usd(self) -> float:
        grader = GRADER_CALL_BOUND_FACTOR * grader_call_budget_usd(self.skill)
        graders = len(self.case["expectations"]) * grader
        return CALL_BOUND_USD[self.arm.harness] + graders


@dataclass(frozen=True)
class Workspace:
    root: Path

    @property
    def config(self) -> Path:
        return self.root / "promptfooconfig.yaml"

    @property
    def output(self) -> Path:
        return self.root / "output.json"

    @property
    def home(self) -> Path:
        return self.root / "home"

    @property
    def codex_home(self) -> Path:
        return self.root / "codex-home"

    @property
    def promptfoo_home(self) -> Path:
        return self.root / "promptfoo"

    def work_dir(self, eval_id: object, arm: Arm) -> Path:
        return self.root / "work" / str(eval_id) / arm.name


@dataclass(frozen=True)
class ArmResult:
    passed: int = 0
    expected: int = 0
    used: int = 0
    runs: int = 0
    errors: int = 0

    def __add__(self, other: ArmResult) -> ArmResult:
        return ArmResult(
            *(mine + theirs for mine, theirs in zip(astuple(self), astuple(other), strict=True))
        )

    @property
    def pass_rate(self) -> float:
        return self.passed / self.expected if self.expected else 0.0

    @property
    def skill_used(self) -> float:
        return self.used / self.runs if self.runs else 0.0


@dataclass(frozen=True)
class Summary:
    arms: dict[str, ArmResult]
    cost_usd: float
    unpriced: int

    def __add__(self, other: Summary) -> Summary:
        arms = {
            arm.name: self.arms.get(arm.name, ArmResult()) + other.arms.get(arm.name, ArmResult())
            for arm in ARMS
        }
        return Summary(arms, self.cost_usd + other.cost_usd, self.unpriced + other.unpriced)

    @property
    def errors(self) -> int:
        return sum(arm.errors for arm in self.arms.values())


NOTHING = Summary({arm.name: ArmResult() for arm in ARMS}, 0.0, 0)


@dataclass(frozen=True)
class Run:
    summary: Summary
    repeats: int


type Evaluate = Callable[[Unit, Workspace], Summary]


class RunError(RuntimeError):
    pass


class BudgetError(RunError):
    pass


def prepare(
    kit: Path,
    skill: str,
    cases: Iterable[dict[str, Any]],
    arms: Iterable[Arm],
    workspace: Workspace,
) -> None:
    for case in cases:
        for arm in arms:
            work = workspace.work_dir(case["id"], arm)
            work.mkdir(parents=True)
            for name in case.get("files", []):
                target = work / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(kit / "evals" / skill / name, target)
            if arm.with_skill:
                shutil.copytree(kit / "skills" / skill, work / SKILL_DIRS[arm.harness] / skill)

    workspace.home.mkdir(parents=True, exist_ok=True)
    workspace.codex_home.mkdir(parents=True, exist_ok=True)


def build_config(
    skill: str, cases: Iterable[dict[str, Any]], arms: Iterable[Arm], workspace: Workspace
) -> dict[str, Any]:
    providers = []
    tests = []
    for case in cases:
        labels = [arm.label(case["id"]) for arm in arms]
        providers += [provider(arm, skill, case["id"], workspace) for arm in arms]
        rubrics = [
            {
                "type": "llm-rubric",
                "value": RUBRIC.format(expectation=text, expected=case["expected_output"]),
            }
            for text in case["expectations"]
        ]
        tests.append(
            {
                "description": f"{skill} eval {case['id']}",
                "vars": {"prompt": case["prompt"]},
                "providers": labels,
                "assert": rubrics,
            }
        )

    return {
        "description": f"{skill} skill evals",
        "prompts": ["{{prompt}}"],
        "providers": providers,
        "tests": tests,
        "defaultTest": {
            "options": {"provider": grader(skill), "transform": f"file://{SHOW_WORKSPACE}"}
        },
    }


def provider(arm: Arm, skill: str, eval_id: object, workspace: Workspace) -> dict[str, Any]:
    work = workspace.work_dir(eval_id, arm)
    label = arm.label(eval_id)
    skills = [skill] if arm.with_skill else []
    match arm.harness:
        case Harness.CLAUDE:
            config = {
                "model": CLAUDE_MODEL,
                "effort": EFFORT,
                "apiKeyRequired": False,
                "working_dir": str(work),
                "copy_working_dir": "copy",
                # Project settings only: no user skills or plugins.
                "setting_sources": ["project"],
                "skills": skills,
                "append_allowed_tools": CLAUDE_TOOLS,
                "permission_mode": "acceptEdits",
                "sandbox": {"enabled": True, "autoAllowBashIfSandboxed": True},
                "max_budget_usd": CLAUDE_CALL_BUDGET_USD,
                "persist_session": False,
            }
            return {"id": "anthropic:claude-agent-sdk", "label": label, "config": config}
        case Harness.CODEX:
            config = {
                "model": CODEX_MODEL,
                "model_reasoning_effort": EFFORT,
                "working_dir": str(work),
                "copy_working_dir": "copy",
                "skip_git_repo_check": True,
                "sandbox_mode": "workspace-write",
                "approval_policy": "never",
                "network_access_enabled": False,
                "web_search_mode": "disabled",
                # A fresh home hides user config, AGENTS.md, skills.
                "cli_env": {"HOME": str(workspace.home), "CODEX_HOME": str(workspace.codex_home)},
            }
            return {"id": "openai:codex-sdk", "label": label, "config": config}


def grader(skill: str) -> dict[str, Any]:
    config = {
        "model": GRADER_MODEL,
        "apiKeyRequired": False,
        "custom_system_prompt": GRADER_PROMPT,
        "max_budget_usd": grader_call_budget_usd(skill),
        "persist_session": False,
    }
    return {"id": "anthropic:claude-agent-sdk", "config": config}


def summarize(output: dict[str, Any]) -> Summary:
    totals = dict(NOTHING.arms)
    cost = 0.0
    unpriced = 0
    for row in output["results"]["results"]:
        arm = row["provider"]["label"].split("/")[0]
        grading = row.get("gradingResult") or {}
        tokens = grading.get("tokensUsed") or {}
        if row.get("cost") is None:
            unpriced += 1
        cost += row.get("cost") or 0.0
        cost += sum(tokens.get(kind, 0) * rate for kind, rate in GRADER_USD_PER_TOKEN.items())
        components = grading.get("componentResults") or []
        if row.get("failureReason") == ERROR_FAILURE or any(map(grader_failed, components)):
            totals[arm] += ArmResult(errors=1)
            continue

        skill_calls = ((row.get("response") or {}).get("metadata") or {}).get("skillCalls") or []
        totals[arm] += ArmResult(
            passed=sum(1 for component in components if component.get("pass")),
            expected=len(row["testCase"]["assert"]),
            used=int(bool(skill_calls)),
            runs=1,
        )

    return Summary(totals, round(cost, 4), unpriced)


def grader_failed(component: dict[str, Any]) -> bool:
    # promptfoo fails a rubric whose grader call failed, tagged so.
    return (component.get("metadata") or {}).get("graderError") is True


def result(
    skill: str, digest: str, key: str, run: Run, cached: dict[str, Any], today: date
) -> dict[str, Any]:
    summary = run.summary
    arms = {name: cached.get(name) or stored(arm) for name, arm in summary.arms.items()}
    return {
        "skill": skill,
        "hash": digest,
        BASELINE_KEY: key,
        "date": today.isoformat(),
        "promptfoo": PROMPTFOO_VERSION,
        "sdks": list(SDK_PACKAGES),
        "models": {"claude": CLAUDE_MODEL, "codex": CODEX_MODEL, "grader": GRADER_MODEL},
        "effort": EFFORT,
        "repeats": run.repeats,
        "arms": arms,
        "delta": {harness.value: delta(summary, cached, harness) for harness in Harness},
        "cost_usd": round(summary.cost_usd, 4),
    }


def delta(summary: Summary, cached: dict[str, Any], harness: Harness) -> float:
    def pass_rate(arm: Arm) -> float:
        if arm.name in cached:
            return cached[arm.name]["pass_rate"]
        return summary.arms[arm.name].pass_rate

    return round(pass_rate(Arm(harness, True)) - pass_rate(Arm(harness, False)), DIGITS)


def baseline_key(kit: Path, evals: Path) -> str:
    # A without-skill arm sees the suite and runner, never the skill.
    inputs = [
        skill_evals.suite_hash(kit, evals),
        *(hashlib.sha256(path.read_bytes()).hexdigest() for path in RUNNER_FILES),
        PROMPTFOO_VERSION,
        *SDK_PACKAGES,
        CLAUDE_MODEL,
        CODEX_MODEL,
        GRADER_MODEL,
        EFFORT,
    ]
    return hashlib.sha256("\0".join(inputs).encode()).hexdigest()


def cached_baseline(path: Path, key: str) -> dict[str, Any]:
    try:
        previous = json.loads(path.read_text())
    except FileNotFoundError, json.JSONDecodeError:
        return {}
    if not isinstance(previous, dict) or previous.get(BASELINE_KEY) != key:
        return {}

    arms = previous.get("arms")
    names = [arm.name for arm in ARMS if not arm.with_skill]
    if not isinstance(arms, dict) or not all(name in arms for name in names):
        return {}
    return {name: arms[name] for name in names}


def stored(arm: ArmResult) -> dict[str, Any]:
    return {
        "pass_rate": round(arm.pass_rate, DIGITS),
        "skill_used": round(arm.skill_used, DIGITS),
        "runs": arm.runs,
        "errors": arm.errors,
    }


def budgeted_run(
    skill: str, suite: dict[str, Any], arms: Iterable[Arm], root: Path, evaluate: Evaluate
) -> Run:
    first = [Unit(skill, case, arm, 0) for case in suite["evals"] for arm in arms]
    budget = budget_usd(skill)
    spent = spend(skill, first, root, evaluate, NOTHING)

    # More rounds only with room left to reserve the costliest call.
    widest = max(unit.bound_usd for unit in first)
    if spent.cost_usd * REPEATS + widest > budget:
        print(f"{skill}: a round cost ${spent.cost_usd:.2f}, so one round", file=sys.stderr)
        return Run(spent, 1)

    later = [
        Unit(skill, unit.case, unit.arm, number) for number in range(1, REPEATS) for unit in first
    ]
    return Run(spend(skill, later, root, evaluate, spent), REPEATS)


def budget_usd(skill: str) -> float:
    return SKILL_BUDGET_USD.get(skill, BUDGET_USD)


def grader_call_budget_usd(skill: str) -> float:
    return SKILL_GRADER_CALL_BUDGET_USD.get(skill, GRADER_CALL_BUDGET_USD)


def spend(
    skill: str, units: list[Unit], root: Path, evaluate: Evaluate, spent: Summary
) -> Summary:
    # A call starts only if its bound fits beside spent and reserved.
    queue = deque(sorted(units, key=lambda unit: unit.bound_usd, reverse=True))
    running: dict[Future[Summary], Unit] = {}
    problems: list[str] = []
    budget = budget_usd(skill)
    with ThreadPoolExecutor(CONCURRENCY) as pool:
        while running or (queue and not problems):
            reserved = sum(unit.bound_usd for unit in running.values())
            while queue and not problems and len(running) < CONCURRENCY:
                unit = next_unit(queue, running.values())
                if unit is None or spent.cost_usd + reserved + unit.bound_usd > budget:
                    break
                queue.remove(unit)
                running[pool.submit(evaluate, unit, Workspace(root / unit.folder))] = unit
                reserved += unit.bound_usd

            if not running:
                problems.append(
                    f"${spent.cost_usd:.2f} spent leaves too little for {len(queue)} more calls"
                )
                break

            done, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in done:
                unit = running.pop(future)
                summary = future.result()
                spent += summary
                problems += overruns(unit, summary)

    if problems:
        if spent.cost_usd > budget:
            stop = f"stopped after ${spent.cost_usd:.2f}, over the ${budget:.2f} cap"
        else:
            stop = f"stopped within ${budget:.2f}"
        raise BudgetError(f"{skill}: {stop}: " + "; ".join(problems))
    return spent


def next_unit(queue: Iterable[Unit], running: Iterable[Unit]) -> Unit | None:
    # Codex calls run one at a time, so at most one can pass its bound.
    codex_running = any(unit.arm.harness is Harness.CODEX for unit in running)
    for unit in queue:
        if not (codex_running and unit.arm.harness is Harness.CODEX):
            return unit
    return None


def overruns(unit: Unit, summary: Summary) -> list[str]:
    found = []
    if summary.unpriced:
        found.append(f"{unit.name} reported no cost for {summary.unpriced} calls")
    if summary.cost_usd > unit.bound_usd:
        found.append(f"{unit.name} cost ${summary.cost_usd:.2f}, over ${unit.bound_usd:.2f}")
    return found


def record(kit: Path, skill: str, root: Path, evaluate: Evaluate, today: date) -> dict[str, Any]:
    folder, evals = kit / "skills" / skill, kit / "evals" / skill
    if links := skill_evals.symlinks(kit, folder, evals):
        raise RunError(f"{skill}: the eval hash skips symlinks; replace {', '.join(links)}")

    suite = json.loads((evals / "evals.json").read_text())
    digest = skill_evals.content_hash(kit, folder, evals)
    path = evals / skill_evals.RESULT_FILE
    key = baseline_key(kit, evals)
    cached = cached_baseline(path, key)
    arms = [arm for arm in ARMS if arm.name not in cached]
    run = budgeted_run(skill, suite, arms, root, evaluate)

    outcome = result(skill, digest, key, run, cached, today)
    if run.summary.cost_usd > (budget := budget_usd(skill)):
        raise BudgetError(f"{skill}: ${run.summary.cost_usd:.2f} is over ${budget:.2f}")
    if errors := run.summary.errors:
        # An ungraded call is no evidence, so no result stands.
        arms = json.dumps(outcome["arms"])
        raise RunError(f"{skill}: {errors} provider error(s), so no result: {arms}")

    path.write_text(json.dumps(outcome, indent=2) + "\n")
    return outcome


def promptfoo_eval(skill: str, unit: Unit, workspace: Workspace, env: dict[str, str]) -> Summary:
    prepare(KIT_DIR, skill, [unit.case], [unit.arm], workspace)
    link_codex_login(workspace)
    config = build_config(skill, [unit.case], [unit.arm], workspace)
    workspace.config.write_text(json.dumps(config, indent=2))

    command = [
        *("npx", "-y", f"promptfoo@{PROMPTFOO_VERSION}", "eval"),
        *("-c", str(workspace.config), "-o", str(workspace.output)),
        *("--no-cache", "--no-write", "--no-share", "--no-progress-bar", "--no-table"),
    ]
    call_env = env | {"PROMPTFOO_CONFIG_DIR": str(workspace.promptfoo_home)}
    finished = subprocess.run(command, cwd=workspace.root, env=call_env, check=False)  # noqa: S603
    if finished.returncode not in (0, FAILED_TESTS_EXIT) or not workspace.output.is_file():
        raise RuntimeError(f"promptfoo exited {finished.returncode} for {unit.name}")
    return summarize(json.loads(workspace.output.read_text()))


def link_codex_login(workspace: Workspace) -> None:
    # A link, not a copy, so a token refresh reaches the real login.
    source = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / CODEX_LOGIN
    if not source.is_file():
        raise RuntimeError("no Codex login: run `codex login` first")
    (workspace.codex_home / CODEX_LOGIN).symlink_to(source)


def install(root: Path, env: dict[str, str]) -> None:
    # promptfoo loads the SDKs from the config's folder or its parents.
    command = [
        "npm",
        "install",
        "--no-save",
        "--no-audit",
        "--no-fund",
        "--prefix",
        str(root),
        *SDK_PACKAGES,
    ]
    subprocess.run(command, env=env, check=True, stdout=subprocess.DEVNULL)  # noqa: S603


def main(skills: list[str]) -> int:
    if not skills:
        print(__doc__, file=sys.stderr)
        return 2

    env = {name: os.environ[name] for name in PASSED_ENV if name in os.environ} | PROMPTFOO_ENV
    with tempfile.TemporaryDirectory(prefix="skill-evals-") as temp:
        root = Path(temp)
        install(root, env)

        for skill in skills:
            evaluate = partial(promptfoo_eval, skill, env=env)
            try:
                outcome = record(KIT_DIR, skill, root / skill, evaluate, date.today())
            except RunError as error:
                print(error, file=sys.stderr)
                return 1

            print(json.dumps({key: outcome[key] for key in ("skill", "delta", "cost_usd")}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
