"""Tests of `tests/choice.py`: which tests of the suite a run holds."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.choice import chosen

ROOT = Path(__file__).resolve().parents[1]

FAST = "tests/lib/test_a.py::test_fast"
SLOW = "tests/lib/test_a.py::test_slow"
SLOW_CASE = "tests/lib/test_b.py::test_cases[a/b::c]"
FAST_CASE = "tests/lib/test_b.py::test_cases[d]"
READS_GITHUB = "tests/lib/test_b.py::test_reads_github"
BY_HAND = "tests/lib/test_b.py::test_cases[e]"
MARKERS = {
    FAST: set[str](),
    SLOW: {"daily"},
    SLOW_CASE: {"parametrize", "daily"},
    FAST_CASE: {"parametrize"},
    READS_GITHUB: {"github", "daily"},
    BY_HAND: {"parametrize", "by_hand", "daily"},
}


@pytest.mark.parametrize(
    ("daily", "runs"),
    [
        ("", {FAST, FAST_CASE}),
        ("tests/lib/test_a.py", {FAST, SLOW, FAST_CASE}),
        ("tests/lib/test_b.py", {FAST, SLOW_CASE, FAST_CASE}),
        ("tests/lib/test_a.py tests/lib/test_b.py", {FAST, SLOW, SLOW_CASE, FAST_CASE}),
        ("all", {FAST, SLOW, SLOW_CASE, FAST_CASE}),
        ("tests/lib/test_gone.py", {FAST, FAST_CASE}),
    ],
)
def test_the_tests_that_run_for_a_selection(daily: str, runs: set[str]) -> None:
    assert chosen(MARKERS, daily) == runs


SUITE = """
import pytest

@pytest.mark.parametrize("n", [pytest.param(n, marks=pytest.mark.daily) if n % 2 else n for n in range(8)])
def test_cases(n: int) -> None: ...
"""


@pytest.mark.parametrize(
    ("args", "environment", "cases"),
    [
        ([], {}, "0246"),
        (["-m", "daily"], {}, "1357"),
        ([], {"PYTEST_PART": "1/2"}, "04"),
        ([], {"PYTEST_PART": "2/2"}, "26"),
        ([], {"PYTEST_PART": "2/2", "PYTEST_DAILY": "test_suite.py"}, "1357"),
    ],
)
def test_pytest_runs_the_chosen_tests_and_splits_those(
    tmp_path: Path, args: list[str], environment: dict[str, str], cases: str
) -> None:
    (tmp_path / "pytest.ini").write_text("[pytest]\nmarkers = daily\n")
    (tmp_path / "test_suite.py").write_text(SUITE)
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}

    plugins = ["-p", "tests.choice", "-p", "tests.part", "-p", "no:cacheprovider"]
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", *plugins, *args],
        cwd=tmp_path,
        env=env | environment | {"PYTHONPATH": str(ROOT)},
        check=True,
        capture_output=True,
        text=True,
    )

    collected = [line for line in done.stdout.splitlines() if "::" in line]
    assert collected == [f"test_suite.py::test_cases[{n}]" for n in cases]
