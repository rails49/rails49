"""Which tests of the suite run.

Tests marked `github` or `by_hand` do not. Tests marked `daily` run where
`PYTEST_DAILY` names their file: it holds paths from control's folder with a
space between two, or `all` for every file. The root `scripts/gate.py` sets it.

A `-m` on the command line chooses instead: `-m daily` runs every `daily` test.
"""

import os
from collections.abc import Collection, Mapping

import pytest


def chosen(tests: Mapping[str, Collection[str]], daily: str) -> set[str]:
    """The ids of the tests that run, of `tests`, the markers of each id, with
    `daily` as `PYTEST_DAILY` holds it."""
    files = daily.split()

    def runs(test: str, markers: Collection[str]) -> bool:
        if "github" in markers or "by_hand" in markers:
            return False
        return "daily" not in markers or "all" in files or test.split("::")[0] in files

    return {test for test, markers in tests.items() if runs(test, markers)}


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    if config.getoption("-m"):
        return
    markers = {item.nodeid: {m.name for m in item.iter_markers()} for item in items}
    keep = chosen(markers, os.environ.get("PYTEST_DAILY", ""))
    config.hook.pytest_deselected(items=[i for i in items if i.nodeid not in keep])
    items[:] = [item for item in items if item.nodeid in keep]
