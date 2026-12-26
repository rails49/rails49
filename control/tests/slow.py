"""The tests that became slow: to be made faster or marked `daily`.

Where `PYTEST_DAILY` is `all`, pytest ends with the tests that took over 2 s
without the marker `daily`, or `none`. The root `scripts/file_issue.py` reads
that list from a run's logs.
"""

import os
from collections import defaultdict
from collections.abc import Iterable

import pytest

LIMIT = 2


def slow(reports: Iterable[pytest.TestReport]) -> list[tuple[float, str]]:
    """The seconds and the id of each test over the limit without the marker
    `daily`, its set-up and teardown included, the slowest first."""
    seconds = defaultdict[str, float](float)
    for report in reports:
        if "daily" not in report.keywords:
            seconds[report.nodeid] += report.duration
    return sorted(((s, test) for test, s in seconds.items() if s > LIMIT), reverse=True)


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    if os.environ.get("PYTEST_DAILY") != "all":
        return
    held = [report for reports in terminalreporter.stats.values() for report in reports]
    listed = slow(report for report in held if isinstance(report, pytest.TestReport))
    terminalreporter.write_sep("=", f"tests over {LIMIT} s without the marker daily")
    for seconds, test in listed:
        terminalreporter.write_line(f"{seconds:6.1f} s  {test}")
    if not listed:
        terminalreporter.write_line("none")
