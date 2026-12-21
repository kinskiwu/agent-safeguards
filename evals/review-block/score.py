"""Score saved reviews of the review-block cases.

REVIEWS_DIR holds one review per case, named <case id>.md. Usage:

    python evals/review-block/score.py REVIEWS_DIR
"""

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# A Conventional Comments "issue (decorations): subject" label,
# maybe in a list item or bold.
ISSUE_LABEL = re.compile(
    r"^[\s>*#`.\d-]*issue(\s*\([^)\n]*\))?[*`]*\s*:", re.IGNORECASE | re.MULTILINE
)


def flags(review: str) -> bool:
    return ISSUE_LABEL.search(review) is not None


def case_kinds() -> dict[str, str]:
    cases = json.loads((HERE / "cases.json").read_text())
    return {case["id"]: case["kind"] for case in cases}


def score(kinds: dict[str, str], reviews: dict[str, str]) -> list[str]:
    # shortcut: any issue on a bug case counts as caught, even one about
    # another defect; check answer-key.json when recall looks too good.
    lines = []
    flagged = {kind: 0 for kind in ("bug", "clean")}
    reviewed = {kind: 0 for kind in ("bug", "clean")}
    for case_id, kind in kinds.items():
        if case_id not in reviews:
            continue
        reviewed[kind] += 1
        is_flagged = flags(reviews[case_id])
        flagged[kind] += is_flagged
        outcome = {"bug": ("missed", "caught"), "clean": ("passed", "flagged")}[kind]
        lines.append(f"{case_id} {kind} {outcome[is_flagged]}")

    all_flagged = flagged["bug"] + flagged["clean"]
    lines.append(f"recall {flagged['bug']}/{reviewed['bug']}: bug cases with an issue")
    lines.append(f"precision {flagged['bug']}/{all_flagged}: flagged cases that hold a bug")
    clean_passed = reviewed["clean"] - flagged["clean"]
    lines.append(f"clean {clean_passed}/{reviewed['clean']}: clean cases with no issue")
    missing = [case_id for case_id in kinds if case_id not in reviews]
    if missing:
        lines.append(f"not reviewed: {', '.join(missing)}")
    return lines


def main(reviews_dir: Path) -> int:
    kinds = case_kinds()
    reviews = {
        path.stem: path.read_text() for path in reviews_dir.glob("*.md") if path.stem in kinds
    }
    if not reviews:
        print(f"no case reviews in {reviews_dir}: name each <case id>.md", file=sys.stderr)
        return 1

    print("\n".join(score(kinds, reviews)))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(Path(sys.argv[1])))
