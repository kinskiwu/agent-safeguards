from collections.abc import Callable, Iterable
from typing import TextIO

PASSED = 0
FAILED = 1


class Skipped(Exception):  # noqa: N818
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def run_check(
    name: str,
    find: Callable[[], Iterable[str]],
    out: TextIO,
    clock: Callable[[], float],
) -> int:
    started = clock()
    try:
        findings = list(find())
    except Skipped as skipped:
        return write(out, name, "PASS", clock() - started, f"skipped: {skipped.reason}", PASSED)
    except Exception as error:
        detail = f"error: {type(error).__name__}: {error}"
        return write(out, name, "FAIL", clock() - started, detail, FAILED)

    elapsed = clock() - started
    if not findings:
        return write(out, name, "PASS", elapsed, "", PASSED)

    noun = "finding" if len(findings) == 1 else "findings"
    write(out, name, "FAIL", elapsed, f"{len(findings)} {noun}", FAILED)
    for finding in findings:
        out.write(f"  {finding}\n")
    return FAILED


def write(out: TextIO, name: str, result: str, seconds: float, detail: str, status: int) -> int:
    line = f"{name} {result} {seconds:.2f}s {detail}".rstrip()
    out.write(f"{line}\n")
    return status
