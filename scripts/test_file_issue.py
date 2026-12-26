"""Tests of scripts/file_issue.py, against a `gh` on the path that keeps a
GitHub of its own in a JSON file.

Run from the repository root:
    uv run --no-project --with pytest pytest -p no:cacheprovider scripts/test_file_issue.py
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from file_issue import main

GREEN = "1" * 40
RED = "2" * 40

# Lines of logs of this repository's runs, as GitHub gives them.
PYTEST = """\
\ufeff2026-12-13T17:14:18.7181314Z Current runner version: '2.338.2'
2026-12-13T20:29:04.4675165Z =================================== FAILURES ===================================
2026-12-13T20:29:04.4693745Z =========================== short test summary info ============================
2026-12-13T20:29:04.4694941Z FAILED tests/test_publisher.py::test_a[a b] - AssertionError: assert [] == ['clean']
2026-12-13T20:29:04.4695941Z   
2026-12-13T20:29:04.4696941Z   At index 0 diff
2026-12-13T20:29:04.4697941Z ERROR tests/deploy/test_mirror_serves.py::test_b - AssertionError: docker build failed:
2026-12-13T20:29:04.4698941Z ERROR: failed to build: failed to solve
2026-12-13T20:29:04.4699069Z 1 failed, 1362 passed, 24 skipped, 1 error in 44.98s
2026-12-13T20:29:04.5200351Z Gates failed: occupancy
"""
VITEST = """\
2026-12-17T11:05:02.5990405Z  \x1b[31m❯\x1b[39m tests/save.test.ts \x1b[2m(\x1b[22m\x1b[2m32 tests\x1b[22m\x1b[2m)\x1b[22m
2026-12-17T11:05:24.1976053Z \x1b[41m\x1b[1m FAIL \x1b[22m\x1b[49m tests/save.test.ts\x1b[2m > \x1b[22mleave\x1b[2m > \x1b[22msaves (#1946)
2026-12-17T11:05:24.3411878Z [ERR_PNPM_RECURSIVE_RUN_FIRST_FAIL] @occupancy/ui@0.0.0 test: `vitest run`
"""
NODE = """\
2026-12-17T11:05:24.1976053Z ✖ the stub answers a save (0.59375ms)
2026-12-17T11:05:24.1977053Z ✔ the stub lists its archives (0.0775ms)
2026-12-17T11:05:24.1978053Z ✖ failing tests:
2026-12-17T11:05:24.1979053Z ✖ the stub answers a save (0.59375ms)
"""

GH = f"""#!{sys.executable} -IS
import json, os, re, sys
from pathlib import Path

state = Path(os.environ["GITHUB"])
github = json.loads(state.read_text())
args = sys.argv[1:]


def option(name):
    return args[args.index(name) + 1]


match args[:2]:
    case ["run", "view"]:
        print(json.dumps(github["run"]))
    case ["run", "list"]:
        asked = (option("--workflow"), option("--event"), option("--status"))
        assert asked == (os.environ["GITHUB_WORKFLOW"], "schedule", "success")
        print(json.dumps([{{"headSha": sha}} for sha in github["passed"]]))
    case ["api", *_]:
        job = re.search(r"/actions/jobs/(\\d+)/logs$", args[-1]).group(1)
        if job not in github["logs"]:
            sys.exit("gh: Not Found (HTTP 404)")
        print(github["logs"][job], end="")
    case ["issue", "list"]:
        assert option("--state") == "open"
        found = [i for i in github["issues"] if i["open"] and option("--label") in i["labels"]]
        print(json.dumps([{{"number": i["number"], "body": i["body"]}} for i in found]))
    case ["issue", "create"]:
        labels = [value for name, value in zip(args, args[1:]) if name == "--label"]
        issue = {{"title": option("--title"), "body": sys.stdin.read(), "labels": labels}}
        issue |= {{"number": len(github["issues"]) + 1, "open": True, "comments": []}}
        github["issues"].append(issue)
    case ["issue", "edit"]:
        github["issues"][int(args[2]) - 1]["body"] = sys.stdin.read()
    case ["issue", "comment"]:
        github["issues"][int(args[2]) - 1]["comments"].append(sys.stdin.read())
    case _:
        sys.exit(f"gh stub: unexpected {{args}}")
state.write_text(json.dumps(github))
"""


def job(number: int, name: str, conclusion: str, **steps: str) -> dict[str, object]:
    return {
        "databaseId": number,
        "name": name,
        "conclusion": conclusion,
        "url": f"https://example.org/job/{number}",
        "steps": [{"name": step, "conclusion": result} for step, result in steps.items()],
    }


class GitHub:
    """What the `gh` on the path reads and writes."""

    def __init__(self, state: Path) -> None:
        self.state = state
        self.set(passed=[GREEN], issues=[], logs={}, run={})

    def set(self, **values: object) -> None:
        held = json.loads(self.state.read_text()) if self.state.exists() else {}
        self.state.write_text(json.dumps(held | values))

    def red(self, *jobs: dict[str, object], logs: dict[str, str] | None = None) -> None:
        self.set(run={"url": "https://example.org/run", "jobs": jobs}, logs=logs or {})

    @property
    def issues(self) -> list[dict]:
        return json.loads(self.state.read_text())["issues"]


@pytest.fixture
def github(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> GitHub:
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text(GH)
    gh.chmod(0o755)
    state = tmp_path / "github.json"
    monkeypatch.setenv("PATH", str(gh.parent), prepend=os.pathsep)
    monkeypatch.setenv("GITHUB", str(state))
    monkeypatch.setenv("GITHUB_WORKFLOW", "ci")
    monkeypatch.setenv("GITHUB_RUN_ID", "7")
    monkeypatch.setenv("GITHUB_SHA", RED)
    github = GitHub(state)
    github.red(job(1, "bus", "failure", check="failure"))
    return github


def blocks(body: str) -> list[str]:
    """The text of each code block of Markdown."""
    return re.findall(r"^````\n(.*?)^````$", body, re.MULTILINE | re.DOTALL)


def test_a_red_run_opens_an_issue_when_none_is_open(github: GitHub) -> None:
    main()

    [issue] = github.issues
    assert issue["title"] == "ci: the scheduled run on main is red"
    assert issue["labels"] == ["bug", "ready-for-agent"]
    assert "https://example.org/run" in issue["body"]


def test_a_later_red_run_comments_on_the_open_issue(github: GitHub) -> None:
    main()
    github.red(job(2, "look", "failure", check="failure"))
    main()

    [issue] = github.issues
    assert "bus" in issue["body"]
    [comment] = issue["comments"]
    assert "look" in comment


def test_a_red_run_after_the_issue_is_closed_opens_another(github: GitHub) -> None:
    main()
    github.set(issues=[issue | {"open": False} for issue in github.issues])
    main()

    assert [issue["comments"] for issue in github.issues] == [[], []]


def test_each_workflow_has_an_issue_of_its_own(
    github: GitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    main()
    monkeypatch.setenv("GITHUB_WORKFLOW", "daily")
    main()

    assert [issue["title"].split(":")[0] for issue in github.issues] == ["ci", "daily"]
    assert [issue["comments"] for issue in github.issues] == [[], []]


def test_another_open_bug_gets_no_comment(github: GitHub) -> None:
    other = {"number": 1, "body": "A lamp.", "labels": ["bug"], "open": True, "comments": []}
    github.set(issues=[other])
    main()

    assert [issue["comments"] for issue in github.issues] == [[], []]


def test_the_issue_names_the_commit_that_failed_and_the_last_that_passed(github: GitHub) -> None:
    main()

    [issue] = github.issues
    assert f"failed on {RED}" in issue["body"]
    assert f"a scheduled run passed on is {GREEN}" in issue["body"]


def test_the_issue_says_when_no_scheduled_run_has_passed(github: GitHub) -> None:
    github.set(passed=[])
    main()

    [issue] = github.issues
    assert "No scheduled run has passed." in issue["body"]


@pytest.mark.parametrize(
    ("log", "tests"),
    [
        (
            PYTEST,
            [
                "tests/test_publisher.py::test_a[a b]",
                "tests/deploy/test_mirror_serves.py::test_b",
            ],
        ),
        (VITEST, ["tests/save.test.ts > leave > saves (#1946)"]),
        (NODE, ["the stub answers a save"]),
        ("2026-12-17T11:05:24.1976053Z E501 Line too long\n", []),
    ],
    ids=["pytest", "vitest", "node", "no test"],
)
def test_the_issue_names_the_failing_tests_of_each_job(
    github: GitHub, log: str, tests: list[str]
) -> None:
    github.red(job(1, "bus", "failure"), job(2, "look", "success"), logs={"1": log, "2": VITEST})
    main()

    [issue] = github.issues
    named = blocks(issue["body"])[0].splitlines() if tests else blocks(issue["body"])
    assert named == tests


def test_a_job_with_no_log_is_named_with_its_failing_step(github: GitHub) -> None:
    github.red(
        job(1, "look", "failure", setup="success", chromium="failure", check="skipped"),
        job(2, "gate", "failure", results="failure"),
    )
    main()

    [issue] = github.issues
    assert "[look](https://example.org/job/1), step `chromium`" in issue["body"]
    assert "gate" not in issue["body"]


def test_a_job_that_ran_out_of_time_is_named(github: GitHub) -> None:
    github.red(job(1, "look", "cancelled", check="cancelled"))
    main()

    [issue] = github.issues
    assert "[look](https://example.org/job/1), step `check`" in issue["body"]


STATEFUL = """\
2026-12-26T04:20:11.1000000Z E       AssertionError: planted
2026-12-26T04:20:11.1000000Z =========================== short test summary info ============================
2026-12-26T04:20:11.1000000Z FAILED tests/system/test_layout_stateful.py::TestLayout::runTest - AssertionError: planted
2026-12-26T04:20:11.1000000Z Failing test case:
2026-12-26T04:20:11.1000000Z state = LayoutUnderTheAssembly()
2026-12-26T04:20:11.1000000Z state.time_passes(seconds=5.0)
2026-12-26T04:20:11.1000000Z state.teardown()
2026-12-26T04:20:11.1000000Z 
2026-12-26T04:20:11.1000000Z You can reproduce this test case by temporarily adding @reproduce_failure('6.165.8', b'AAB')
2026-12-26T04:20:11.1000000Z 1 failed, 14 passed in 26.37s
2026-12-26T04:20:12.1000000Z Post job cleanup.
"""


def test_the_issue_holds_the_failing_example_of_a_random_case(github: GitHub) -> None:
    github.red(job(1, "control", "failure"), logs={"1": STATEFUL})
    main()

    [issue] = github.issues
    [names, summary] = blocks(issue["body"])
    assert names == "tests/system/test_layout_stateful.py::TestLayout::runTest\n"
    assert "Failing test case:\nstate = LayoutUnderTheAssembly()\n" in summary
    assert "@reproduce_failure('6.165.8', b'AAB')" in summary
    assert "Post job cleanup" not in summary


def test_a_long_message_is_cut_and_every_failing_test_is_named(github: GitHub) -> None:
    long = STATEFUL.replace(
        "planted\n2026-12-26T04:20:11.1000000Z Failing", "x" * 70_000 + "\nFailing"
    )
    github.red(job(1, "bus", "failure"), job(2, "look", "failure"), logs={"1": long, "2": VITEST})
    main()

    [issue] = github.issues
    # GitHub refuses a longer one.
    assert len(issue["body"]) <= 65_536
    assert "tests/save.test.ts > leave > saves (#1946)" in issue["body"]


# Every phase of every test takes 1.5 s by its report, and no time.
CONFTEST = """
import pytest

@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport():
    report = yield
    report.duration = 1.5
    return report
"""


@pytest.fixture(scope="module")
def slow_log(tmp_path_factory: pytest.TempPathFactory) -> str:
    """The log of a job in which `test_a.py::test_slow` took 4.5 s, as control's
    plugin and GitHub write it."""
    suite = tmp_path_factory.mktemp("suite")
    (suite / "conftest.py").write_text(CONFTEST)
    (suite / "test_a.py").write_text("def test_slow() -> None: ...\n")
    control = Path(__file__).resolve().parents[1] / "control"
    printed = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "tests.slow", "-p", "no:cacheprovider"],
        cwd=suite,
        env=os.environ | {"PYTEST_DAILY": "all", "PYTHONPATH": str(control)},
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return re.sub("^", "2026-12-26T04:20:11.1000000Z ", printed, flags=re.MULTILINE)


def test_a_slow_test_opens_an_issue_when_none_is_open(github: GitHub, slow_log: str) -> None:
    github.red(job(1, "control", "success"), logs={"1": slow_log})
    main(["--slow-tests"])

    [issue] = github.issues
    assert issue["labels"] == ["control", "ready-for-agent"]
    assert blocks(issue["body"]) == ["   4.5 s  test_a.py::test_slow\n"]
    assert f"[This run](https://example.org/run) on {RED}" in issue["body"]


def test_a_later_list_takes_the_place_of_the_one_in_the_open_issue(
    github: GitHub, slow_log: str
) -> None:
    github.red(job(1, "control", "success"), logs={"1": slow_log})
    main(["--slow-tests"])
    github.red(job(1, "control", "success"), logs={"1": slow_log.replace("test_a", "test_b")})
    main(["--slow-tests"])

    [issue] = github.issues
    assert blocks(issue["body"]) == ["   4.5 s  test_b.py::test_slow\n"]
    assert issue["comments"] == []


def test_the_limit_is_the_one_the_log_names(github: GitHub, slow_log: str) -> None:
    for limit in ("2", "3.5"):
        text = re.sub(r"tests over \S+ s", f"tests over {limit} s", slow_log)
        github.red(job(1, "control", "success"), logs={"1": text})
        main(["--slow-tests"])

        [issue] = github.issues
        assert f"over {limit} s" in issue["body"]


def test_an_empty_list_opens_no_issue_and_empties_the_open_one(
    github: GitHub, slow_log: str
) -> None:
    empty = re.sub(r"   4\.5 s .*", "none", slow_log)
    github.red(job(1, "control", "success"), logs={"1": empty})
    main(["--slow-tests"])
    assert github.issues == []

    github.set(logs={"1": slow_log})
    main(["--slow-tests"])
    github.set(logs={"1": empty})
    main(["--slow-tests"])
    [issue] = github.issues
    assert blocks(issue["body"]) == ["none\n"]


def test_the_lists_of_a_run_s_jobs_are_one_with_the_slowest_test_first(
    github: GitHub, slow_log: str
) -> None:
    other = slow_log.replace("   4.5 s  test_a", "  12.0 s  test_b")
    github.red(
        job(1, "part-1", "failure"),
        job(2, "part-2", "success"),
        job(3, "look", "success"),
        logs={"1": slow_log, "2": other, "3": VITEST},
    )
    main(["--slow-tests"])

    [issue] = github.issues
    assert blocks(issue["body"]) == [
        "  12.0 s  test_b.py::test_slow\n   4.5 s  test_a.py::test_slow\n"
    ]
    jobs = "[part-1](https://example.org/job/1), [part-2](https://example.org/job/2):"
    assert jobs in issue["body"]


def test_a_run_in_which_no_job_printed_a_list_leaves_the_issue(
    github: GitHub, slow_log: str
) -> None:
    github.red(job(1, "control", "success"), logs={"1": slow_log})
    main(["--slow-tests"])
    before = github.issues
    github.red(job(1, "control", "cancelled"), logs={"1": VITEST})
    main(["--slow-tests"])

    assert github.issues == before
