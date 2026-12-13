import io
from collections.abc import Callable, Iterable, Iterator

import pytest
from agentic import report


def fake_clock(*readings: float) -> Callable[[], float]:
    values = iter(readings)
    return lambda: next(values)


def run(find: Callable[[], Iterable[str]]) -> tuple[int, str]:
    out = io.StringIO()
    status = report.run_check("demo", find, out, fake_clock(10.0, 10.25))
    return status, out.getvalue()


def test_findings_decide_pass_or_fail() -> None:
    assert run(lambda: []) == (0, "demo PASS 0.25s\n")
    assert run(lambda: ["a.py:1 first", "b.py:2 second"]) == (
        1,
        "demo FAIL 0.25s 2 findings\n  a.py:1 first\n  b.py:2 second\n",
    )


def raise_skipped() -> list[str]:
    raise report.Skipped("no Python files")


def raise_value_error() -> list[str]:
    raise ValueError("bad input")


def fail_while_finding() -> Iterator[str]:
    yield "a.py:1 first"
    raise OSError("disk gone")


@pytest.mark.parametrize(
    ("find", "expected"),
    [
        pytest.param(raise_skipped, (0, "demo PASS 0.25s skipped: no Python files\n"), id="skip"),
        pytest.param(
            raise_value_error, (1, "demo FAIL 0.25s error: ValueError: bad input\n"), id="crash"
        ),
        pytest.param(
            fail_while_finding,
            (1, "demo FAIL 0.25s error: OSError: disk gone\n"),
            id="crash-while-finding",
        ),
        pytest.param(
            lambda: None,
            (1, "demo FAIL 0.25s error: TypeError: 'NoneType' object is not iterable\n"),
            id="no-findings-returned",
        ),
        pytest.param(
            lambda: ["one"], (1, "demo FAIL 0.25s 1 finding\n  one\n"), id="singular-finding"
        ),
    ],
)
def test_skips_pass_and_errors_fail(
    find: Callable[[], Iterable[str]], expected: tuple[int, str]
) -> None:
    assert run(find) == expected
