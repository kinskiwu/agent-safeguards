"""Build one review-block test case as a throwaway git repo.

The repo's `main` holds the base tree; its `change` branch holds the
case's edit as one commit whose message is the PR title and
description. Usage:

    python evals/review-block/build.py OUT_DIR CASE_ID {plain,block}
"""

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE / "base"
SUFFIX = ".in"
INTRO = """# Agent instructions

ledger-tools: shell, Terraform and Python helpers for a small ledger.
The rules the code keeps are in `docs/spec.md`.

## Commands

- `bash tests/run.sh` runs every test: the shell tests, then pytest.
- Terraform under `infra/` is reviewed by reading; do not run `tofu` or `terraform`.
"""
TEMPLATE = HERE.parents[1] / "templates" / "repo" / "AGENTS.kit.md"
HEADING = "## Code Review Rules"


def review_block() -> str:
    """Return the template's review rule block, the text under test."""
    text = TEMPLATE.read_text()
    block = text[text.index(HEADING) :]
    following = block.find("\n## ", len(HEADING))
    return "\n" + (block if following < 0 else block[: following + 1])


ARMS = {"plain": INTRO, "block": INTRO + review_block()}


def git(repo: Path, *args: str) -> None:
    # Fixed git argv, no shell, in a repo this script built.
    subprocess.run(  # noqa: S603
        ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.com", *args],  # noqa: S607
        cwd=repo,
        check=True,
        capture_output=True,
    )


def find_case(case_id: str) -> dict:
    cases = json.loads((HERE / "cases.json").read_text())
    for case in cases:
        if case["id"] == case_id:
            return case
    message = f"no case {case_id}"
    raise SystemExit(message)


def write_base(repo: Path, deleted: list[str], arm: str) -> None:
    for source in BASE.rglob(f"*{SUFFIX}"):
        relative = source.relative_to(BASE).as_posix().removesuffix(SUFFIX)
        if relative in deleted:
            continue
        target = repo / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source.read_text())
        if target.suffix == ".sh":
            target.chmod(0o755)
    (repo / "AGENTS.md").write_text(ARMS[arm])
    (repo / "CLAUDE.md").write_text("@AGENTS.md\n")


def apply_edits(repo: Path, edits: list[dict]) -> None:
    for edit in edits:
        path = repo / edit["file"]
        text = path.read_text()
        if text.count(edit["old"]) != 1:
            message = f"{edit['file']}: edit text found {text.count(edit['old'])} times"
            raise SystemExit(message)
        path.write_text(text.replace(edit["old"], edit["new"]))


def build(out: Path, case_id: str, arm: str) -> None:
    case = find_case(case_id)
    out.mkdir(parents=True)
    git(out, "init", "-q", "-b", "main")
    write_base(out, case["delete"], arm)
    git(out, "add", "-A")
    git(out, "commit", "-q", "-m", "ledger-tools")
    git(out, "switch", "-q", "-c", "change")
    apply_edits(out, case["edits"])
    git(out, "commit", "-q", "-am", f"{case['title']}\n\n{case['description']}")


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[3] not in ARMS:
        raise SystemExit(__doc__)
    build(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
