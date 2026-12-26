"""Tests of `tests/slow.py`: which tests the list of slow ones holds."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.slow import slow

ROOT = Path(__file__).resolve().parents[1]


def phases(
    test: str, *seconds: float, marker: str = "parametrize"
) -> list[pytest.TestReport]:
    """The reports of a test whose set-up, call and teardown took `seconds`."""
    return [
        pytest.TestReport(
            test, ("", 0, ""), {marker: 1}, "passed", None, when, duration=duration
        )
        for when, duration in zip(("setup", "call", "teardown"), seconds)
    ]


def test_an_unmarked_test_over_2_s_is_listed_and_a_marked_one_is_not() -> None:
    reports = [
        *phases("test_a.py::test_marked", 0, 9, 0, marker="daily"),
        *phases("test_a.py::test_unmarked", 0, 3, 0),
        *phases("test_a.py::test_at_2_s", 0, 2, 0),
    ]
    assert slow(reports) == [(3, "test_a.py::test_unmarked")]


def test_the_seconds_hold_the_fixtures_and_the_slowest_test_comes_first() -> None:
    reports = [
        *phases("test_a.py::test_call", 0, 2.5, 0),
        *phases("test_a.py::test_fixtures", 1.5, 0.25, 1.25),
    ]
    assert slow(reports) == [
        (3, "test_a.py::test_fixtures"),
        (2.5, "test_a.py::test_call"),
    ]


# Every phase of every test takes 1.5 s by its report, and no time.
CONFTEST = """
import pytest

@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport():
    report = yield
    report.duration = 1.5
    return report
"""
SUITE = """
import pytest

@pytest.mark.daily
def test_marked() -> None: ...

def test_unmarked() -> None: ...
"""


@pytest.mark.parametrize(
    ("daily", "suite", "ends"),
    [
        ("all", SUITE, ["   4.5 s  test_suite.py::test_unmarked"]),
        ("all", SUITE.split("def test_unmarked")[0], ["none"]),
        ("test_suite.py", SUITE, None),
    ],
    ids=["one slow", "none slow", "not every daily test"],
)
def test_a_run_of_every_daily_test_ends_with_the_list(
    tmp_path: Path, daily: str, suite: str, ends: list[str] | None
) -> None:
    (tmp_path / "pytest.ini").write_text("[pytest]\nmarkers = daily\n")
    (tmp_path / "conftest.py").write_text(CONFTEST)
    (tmp_path / "test_suite.py").write_text(suite)
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}

    plugins = ["-p", "tests.choice", "-p", "tests.slow", "-p", "no:cacheprovider"]
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", *plugins],
        cwd=tmp_path,
        env=env | {"PYTEST_DAILY": daily, "PYTHONPATH": str(ROOT)},
        check=True,
        capture_output=True,
        text=True,
    )

    _, *lists = done.stdout.split(" tests over 2 s without the marker daily ")
    # The heading's line and pytest's last one stand around the list.
    assert [text.splitlines()[1:-1] for text in lists] == (
        [] if ends is None else [ends]
    )
