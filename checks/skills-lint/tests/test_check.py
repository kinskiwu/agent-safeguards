import json
from pathlib import Path

import pytest
from agentic import skill_evals
from support import KIT_ROOT, GitRepoFactory, load_script, run_script

CHECK = KIT_ROOT / "checks/skills-lint/check"
DESCRIPTION = "Lint things. Use when testing."
EVALS = "{}\n"
BAD_NAME = "is not lowercase words joined by hyphens, at most 64 characters"
BAD_DESCRIPTION = "description is not 1-1024 characters"
ONE_HARNESS = "user invocation is set in one harness only"
MISPLACED_EVALS = "evals belong in evals/{name}/, outside the skill folder"
QUOTED_NAME_NEXT_LINE = f'---\nname:\n  "fine-skill"\ndescription: {DESCRIPTION}\n---\n'
CODEX_USER_ONLY = (
    'interface:\n  display_name: "User only"\npolicy:\n  allow_implicit_invocation: false\n'
)
POLICY_ONLY = "policy:\n  allow_implicit_invocation: false\n"
NO_INTERFACE = (
    "agents/openai.yaml has no interface block, so Codex hides the skill even when named"
)


def skill(name: str, description: str | None = DESCRIPTION, extra: str = "") -> str:
    described = "" if description is None else f"description: {description}\n"
    return f"---\nname: {name}\n{described}{extra}---\n\n# {name}\n"


GOOD = {
    "skills/README.md": "# Skills\n",
    "skills/fine-skill/SKILL.md": skill("fine-skill", extra="metadata:\n  name: nested\n"),
    "evals/fine-skill/evals.json": EVALS,
    "skills/user-only/SKILL.md": skill("user-only", extra="disable-model-invocation: true\n"),
    "evals/user-only/evals.json": EVALS,
    "skills/user-only/agents/openai.yaml": CODEX_USER_ONLY,
    "skills/vendored/SKILL.md": skill(
        "vendored", description=">-\n  Folded text\n  on two lines."
    ),
    "skills/vendored/UPSTREAM": "v1.0.0\n",
    ".agents/skills/quoted/SKILL.md": skill("quoted", description='"Quoted: with a colon."'),
    "evals/quoted/evals.json": EVALS,
    ".claude/skills/wrapped/SKILL.md": skill("wrapped", description="\n  Lint\n\n  things."),
    "evals/wrapped/evals.json": EVALS,
}


def test_good_skills_pass(git_repo: GitRepoFactory) -> None:
    repo = git_repo(GOOD)

    result = run_script(CHECK, cwd=repo.path, env=repo.env)

    assert result.returncode == 0, result.stdout
    assert result.stdout.startswith("skills-lint PASS ")


def repo_with(change: dict[str, str | None]) -> dict[str, str]:
    return {path: text for path, text in (GOOD | change).items() if text is not None}


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        pytest.param(
            {".claude/skills/empty/notes.md": "x\n"},
            [".claude/skills/empty: no SKILL.md"],
            id="no-skill-md",
        ),
        pytest.param(
            {"skills/fine-skill/SKILL.md": "# Fine skill\n\n---\n\nText.\n"},
            ["skills/fine-skill: no frontmatter"],
            id="no-frontmatter",
        ),
        pytest.param(
            {"skills/fine-skill/SKILL.md": "---\nname: fine-skill\n"},
            ["skills/fine-skill: no frontmatter"],
            id="unclosed-frontmatter",
        ),
        pytest.param(
            {"skills/fine-skill/SKILL.md": skill("other-skill")},
            ["skills/fine-skill: name 'other-skill' does not match its folder"],
            id="name-mismatch",
        ),
        pytest.param(
            {"skills/fine-skill/SKILL.md": f"---\ndescription: {DESCRIPTION}\n---\n"},
            [
                "skills/fine-skill: name '' does not match its folder",
                f"skills/fine-skill: name '' {BAD_NAME}",
            ],
            id="no-name",
        ),
        *(
            pytest.param(
                {f"skills/{name}/SKILL.md": skill(name), f"evals/{name}/e.json": EVALS},
                [f"skills/{name}: name {name!r} {BAD_NAME}"],
                id=f"bad-name-{len(name)}",
            )
            for name in ("Bad_Skill", "double--hyphen", "a" * 65)
        ),
        *(
            pytest.param(
                {"skills/fine-skill/SKILL.md": skill("fine-skill", description)},
                [f"skills/fine-skill: {BAD_DESCRIPTION}"],
                id=case,
            )
            for case, description in [
                ("no-description", None),
                ("blank-description", ""),
                ("blank-description-then-blank-line", "\n"),
                ("empty-folded-description", ">-"),
                ("empty-literal-description", "|"),
                ("empty-quoted-description", '""'),
                ("long-description", "x" * 1025),
                ("long-folded-description", ">-\n" + "  x\n" * 513),
                ("long-literal-description", "|\n" + "  x\n" * 513),
                ("long-folded-after-blank-line", ">\n  x\n\n" + "  x\n" * 512),
                ("long-wrapped-description", "x\n" + "  x\n" * 512),
            ]
        ),
        pytest.param(
            {"evals/quoted/evals.json": None},
            [".agents/skills/quoted: no evals"],
            id="no-evals",
        ),
        pytest.param(
            {
                "evals/quoted/evals.json": None,
                "evals/quoted/.gitkeep": "",
                "evals/quoted/sub/.gitkeep": "",
            },
            [".agents/skills/quoted: no evals"],
            id="hidden-file-only",
        ),
        pytest.param(
            {
                "evals/quoted/evals.json": None,
                "evals/quoted/cases/basic.json": EVALS,
            },
            [],
            id="nested-evals",
        ),
        pytest.param(
            {
                "evals/quoted/evals.json": None,
                ".agents/skills/quoted/evals/evals.json": EVALS,
            },
            [f".agents/skills/quoted: {MISPLACED_EVALS.format(name='quoted')}"],
            id="evals-inside-skill",
        ),
        pytest.param(
            {".agents/skills/quoted/evals/evals.json": EVALS},
            [f".agents/skills/quoted: {MISPLACED_EVALS.format(name='quoted')}"],
            id="evals-in-both-places",
        ),
        pytest.param(
            {".agents/skills/quoted/evals/.gitkeep": ""},
            [],
            id="hidden-file-inside-skill",
        ),
        pytest.param(
            {"skills/vendored/evals/evals.json": EVALS},
            [],
            id="vendored-keeps-upstream-evals",
        ),
        pytest.param(
            {"skills/fine-skill/SKILL.md": QUOTED_NAME_NEXT_LINE},
            [],
            id="quoted-name-next-line",
        ),
        pytest.param(
            {"skills/user-only/agents/openai.yaml": None},
            [f"skills/user-only: {ONE_HARNESS}"],
            id="claude-only",
        ),
        pytest.param(
            {"skills/fine-skill/agents/openai.yaml": CODEX_USER_ONLY},
            [f"skills/fine-skill: {ONE_HARNESS}"],
            id="codex-only",
        ),
        pytest.param(
            {"skills/user-only/agents/openai.yaml": POLICY_ONLY},
            [f"skills/user-only: {NO_INTERFACE}"],
            id="policy-without-interface",
        ),
        pytest.param(
            {"skills/user-only/agents/openai.yaml": "interface:\n" + POLICY_ONLY},
            [f"skills/user-only: {NO_INTERFACE}"],
            id="empty-interface",
        ),
        pytest.param(
            {
                "skills/user-only/agents/openai.yaml": (
                    'interface:  # Codex UI\n  display_name: "User only"\n' + POLICY_ONLY
                )
            },
            [],
            id="interface-with-comment",
        ),
    ],
)
def test_findings(
    git_repo: GitRepoFactory, change: dict[str, str | None], expected: list[str]
) -> None:
    repo = git_repo(repo_with(change))

    assert list(load_script(CHECK).findings(repo.path)) == expected


KIT = {
    "evals/run.py": "",
    "skills/fine-skill/SKILL.md": skill("fine-skill"),
    "evals/fine-skill/evals.json": EVALS,
    "skills/vendored/SKILL.md": skill("vendored"),
    "skills/vendored/UPSTREAM": "v1.0.0\n",
}
GAIN = {"claude": 0.25, "codex": 0.1}
RUN = "run `uv run --locked python evals/run.py fine-skill`"
NAN = float("nan")

type ArmEdits = dict[str, dict[str, object]]


def write_result(root: Path, delta: dict[str, float], edits: ArmEdits) -> None:
    # Arms that agree with the delta, then edits; None drops a field.
    arms = {}
    for harness, gain in delta.items():
        arms[f"{harness}-with-skill"] = {"pass_rate": 0.5 + gain / 2, "errors": 0}
        arms[f"{harness}-without-skill"] = {"pass_rate": 0.5 - gain / 2, "errors": 0}
    for name, fields in edits.items():
        arm = arms.setdefault(name, {})
        for field, value in fields.items():
            if value is None:
                arm.pop(field, None)
            else:
                arm[field] = value

    digest = skill_evals.content_hash(root, root / "skills/fine-skill", root / "evals/fine-skill")
    result = {"skill": "fine-skill", "hash": digest, "arms": arms, "delta": delta}
    (root / "evals/fine-skill/result.json").write_text(json.dumps(result))


@pytest.mark.parametrize(
    ("delta", "edits", "after", "expected"),
    [
        pytest.param(GAIN, {}, {}, [], id="fresh-result-and-vendored-exempt"),
        pytest.param(None, {}, {}, [f"skills/fine-skill: no eval result: {RUN}"], id="missing"),
        pytest.param(
            GAIN,
            {},
            {"skills/fine-skill/SKILL.md": skill("fine-skill", extra="license: MIT\n")},
            [f"skills/fine-skill: eval result is stale: {RUN}"],
            id="stale-skill",
        ),
        pytest.param(
            GAIN,
            {},
            {"evals/fine-skill/evals.json": '{"evals": []}\n'},
            [f"skills/fine-skill: eval result is stale: {RUN}"],
            id="stale-suite",
        ),
        pytest.param(
            GAIN,
            {},
            {"evals/fine-skill/result.json": "{"},
            [f"skills/fine-skill: eval result is unreadable: {RUN}"],
            id="unreadable",
        ),
        pytest.param(
            {"claude": 0.25, "codex": 0.0},
            {},
            {},
            ["skills/fine-skill: does not beat the no-skill baseline on codex (delta +0.00)"],
            id="no-gain-on-codex",
        ),
        pytest.param(
            {"claude": -0.5},
            {},
            {},
            [
                "skills/fine-skill: does not beat the no-skill baseline on claude (delta -0.50)",
                "skills/fine-skill: does not beat the no-skill baseline on codex (no delta)",
            ],
            id="loss-and-missing-harness",
        ),
        pytest.param(
            {"claude": NAN, "codex": 0.1},
            {},
            {},
            ["skills/fine-skill: does not beat the no-skill baseline on claude (no delta)"],
            id="nan-delta",
        ),
        pytest.param(
            GAIN,
            {"claude-with-skill": {"pass_rate": 0.1}, "claude-without-skill": {"pass_rate": 0.9}},
            {},
            [
                "skills/fine-skill: eval result delta +0.25 on claude does not match"
                f" its arms (-0.80): {RUN}"
            ],
            id="delta-disagrees-with-arms",
        ),
        pytest.param(
            GAIN,
            {"codex-with-skill": {"pass_rate": NAN}},
            {},
            [f"skills/fine-skill: eval result arm codex-with-skill is invalid: {RUN}"],
            id="nan-pass-rate",
        ),
        pytest.param(
            GAIN,
            {"claude-without-skill": {"errors": None}},
            {},
            [f"skills/fine-skill: eval result arm claude-without-skill is invalid: {RUN}"],
            id="no-error-count",
        ),
        pytest.param(
            GAIN,
            {"codex-without-skill": {"errors": 2}},
            {},
            [
                "skills/fine-skill: eval result has 2 provider errors on"
                f" codex-without-skill: {RUN}"
            ],
            id="provider-errors",
        ),
    ],
)
def test_kit_skill_needs_a_fresh_winning_result(
    git_repo: GitRepoFactory,
    delta: dict[str, float] | None,
    edits: ArmEdits,
    after: dict[str, str],
    expected: list[str],
) -> None:
    repo = git_repo(KIT)
    if delta is not None:
        write_result(repo.path, delta, edits)
    for path, text in after.items():
        (repo.path / path).write_text(text)

    assert list(load_script(CHECK).findings(repo.path)) == expected


@pytest.mark.parametrize(
    ("arguments", "returncode", "verdict"),
    [
        pytest.param((), 0, "PASS", id="pull-request-warns"),
        pytest.param(("--release",), 1, "FAIL", id="release-fails"),
    ],
)
def test_a_stale_result_fails_only_a_release(
    git_repo: GitRepoFactory, arguments: tuple[str, ...], returncode: int, verdict: str
) -> None:
    repo = git_repo(KIT)
    write_result(repo.path, GAIN, {})
    (repo.path / "evals/fine-skill/evals.json").write_text('{"evals": []}\n')

    result = run_script(CHECK, *arguments, cwd=repo.path, env=repo.env)

    stale = f"skills/fine-skill: eval result is stale: {RUN}"
    assert result.returncode == returncode, result.stdout
    assert result.stdout.startswith(f"skills-lint {verdict} ")
    assert stale in result.stdout + result.stderr


@pytest.mark.parametrize("has_result", [True, False])
def test_a_symlink_in_a_kit_skill_fails(git_repo: GitRepoFactory, has_result: bool) -> None:
    repo = git_repo({**KIT, "shared/rules.md": "Rule one.\n"})
    (repo.path / "skills/fine-skill/references").symlink_to(repo.path / "shared")
    if has_result:
        write_result(repo.path, GAIN, {})

    assert list(load_script(CHECK).findings(repo.path)) == [
        "skills/fine-skill: skills/fine-skill/references is a symlink, which the eval hash"
        " skips: replace it with its files"
    ]


def test_no_skills_is_a_skipped_pass(git_repo: GitRepoFactory) -> None:
    repo = git_repo({"README.md": "# Repo\n"})
    (repo.path / "skills").mkdir()

    result = run_script(CHECK, cwd=repo.path, env=repo.env)

    assert result.returncode == 0, result.stdout
    assert result.stdout.startswith("skills-lint PASS ")
    assert result.stdout.rstrip().endswith("skipped: no skills")
