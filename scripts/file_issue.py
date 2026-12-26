#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# ///
"""File what a scheduled run of a workflow found.

Usage, in a job of that workflow that needs every other one:
    uv run scripts/file_issue.py               a red run: open an issue, or
                                               comment on the one that is open
    uv run scripts/file_issue.py --slow-tests  the tests of control that became
                                               slow: open an issue, or replace
                                               the text of the one that is open

GitHub's own variables name the workflow, the run and its commit. Only the
workflows `ci` and `daily` call this, and no gate does: it reads and writes
GitHub through `gh`.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Sequence

# The most characters GitHub takes in an issue or a comment.
LIMIT = 65_536
# The conclusion of a job or a step that turns no run red; empty while it runs.
GOOD = ("", "success", "skipped")
# What GitHub puts before each line of a log, and the colours of a runner.
NOT_TEXT = re.compile(r"^\ufeff?\d{4}-\d\d-\d\dT\S+Z |\x1b\[[\d;]*m", re.MULTILINE)
# A failing test as pytest, vitest and node name it.
FAILING = re.compile(
    r"^(?:FAILED|ERROR) (\S+\.py.*?)(?: - .*)?$|\bFAIL  (.+)$|✖ (.+) \([\d.]+ms\)$", re.MULTILINE
)
# What pytest ends with: each failing test with its whole message, which for a
# random case holds the failing example.
SUMMARY = re.compile(
    r"^=+ short test summary info =+\n(.*?)^(?:=+ )?\d+ (?:failed|passed|errors?)\b[^\n]* in [\d.]+s",
    re.MULTILINE | re.DOTALL,
)

# The limit and the list control/tests/slow.py ends pytest with; no line where the
# list is empty.
SLOW = re.compile(
    r"^=+ tests over ([\d.]+) s without the marker daily =+\n((?: *[\d.]+ s  .+\n)*)",
    re.MULTILINE,
)


def gh(*args: str, text: str | None = None, check: bool = True) -> str:
    """What `gh` prints, given TEXT on its input."""
    return subprocess.run(
        ["gh", *args], input=text, check=check, stdout=subprocess.PIPE, text=True
    ).stdout


def log(job: dict) -> str:
    """The text of the job's log. Empty where there is none: the job was
    skipped, still runs or lost its runner."""
    path = f"repos/{{owner}}/{{repo}}/actions/jobs/{job['databaseId']}/logs"
    return NOT_TEXT.sub("", gh("api", "--allow-escape-sequences", path, check=False))


def failed(run: dict) -> list[dict]:
    """The jobs that turned the run red. `gate` fails when another one does."""
    return [job for job in run["jobs"] if job["conclusion"] not in GOOD and job["name"] != "gate"]


def failing_tests(log: str) -> list[str]:
    """The name of each failing test, once."""
    return list(dict.fromkeys("".join(names) for names in FAILING.findall(log)))


def block(text: str) -> str:
    """TEXT as a code block, where GitHub links no `#1` and mails no `@name`."""
    return f"\n````\n{text.rstrip()}\n````\n"


def open_issue(label: str, first: str) -> str | None:
    """The number of the open issue with LABEL whose body starts with FIRST."""
    listed = gh(
        *("issue", "list", "--state", "open", "--label", label),
        *("--limit", "1000", "--json", "number,body"),
    )
    numbers = [str(i["number"]) for i in json.loads(listed) if i["body"].startswith(first)]
    return numbers[0] if numbers else None


def create(title: str, label: str, text: str) -> None:
    labels = ("--label", label, "--label", "ready-for-agent")
    gh("issue", "create", "--title", title, *labels, "--body-file", "-", text=text)


def slow_tests(run: dict) -> None:
    """Put the run's list of slow tests in the open issue, or open one for it.
    An empty list opens none. A run that printed no list changes nothing."""
    jobs, tests, limit = [], [], ""
    for job in run["jobs"]:
        found = SLOW.search(log(job))
        if found:
            jobs.append(f"[{job['name']}]({job['url']})")
            limit = found[1]
            tests += found[2].splitlines()
    if not jobs:
        return
    tests.sort(key=lambda line: -float(line.split()[0]))
    first = "Control's Python tests that became slow without the marker `daily`."
    # GitHub shows every line break of an issue, so a paragraph has none.
    text = (
        f"{first} Each took over {limit} s in a scheduled run.\n\n"
        "Make each one faster, or mark it `daily` (the root `AGENTS.md`, The gate)."
        " Its seconds are those on GitHub's runner, its fixtures included.\n\n"
        "Each scheduled run that runs control's tests replaces this text."
        " When the list is `none`, close the issue.\n\n"
        f"[This run]({run['url']}) on {os.environ['GITHUB_SHA']}, {', '.join(jobs)}:\n"
        f"{block('\n'.join(tests) or 'none')}"
    )[:LIMIT]
    number = open_issue("control", first)
    if number:
        gh("issue", "edit", number, "--body-file", "-", text=text)
    elif tests:
        create("control tests: tests that became slow", "control", text)


def red_run(run: dict) -> None:
    workflow = os.environ["GITHUB_WORKFLOW"]
    passed = json.loads(
        gh(
            *("run", "list", "--workflow", workflow, "--event", "schedule"),
            *("--status", "success", "--limit", "1", "--json", "headSha"),
        )
    )
    last = "No scheduled run has passed."
    if passed:
        last = f"The last commit a scheduled run passed on is {passed[0]['headSha']}."
    body = f"[This run]({run['url']}) failed on {os.environ['GITHUB_SHA']}. {last}\n"
    summaries = ""
    for job in failed(run):
        text = log(job)
        steps = [f"`{step['name']}`" for step in job["steps"] if step["conclusion"] not in GOOD]
        body += f"\n[{job['name']}]({job['url']})"
        body += f", step {', '.join(steps)}\n" if steps else "\n"
        tests = failing_tests(text)
        if tests:
            body += block("\n".join(tests))
        summaries += "".join(SUMMARY.findall(text))
    if summaries:
        body += "\nWhat pytest says of them:\n" + block(summaries)
    first = f"The scheduled run of `{workflow}` on `main` is red."
    body = f"{first}\n\n{body}"[:LIMIT]
    number = open_issue("bug", first)
    if number:
        gh("issue", "comment", number, "--body-file", "-", text=body)
    else:
        create(f"{workflow}: the scheduled run on main is red", "bug", body)


def main(argv: Sequence[str] = ()) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--slow-tests", action="store_true")
    args = parser.parse_args(argv)
    run = json.loads(gh("run", "view", os.environ["GITHUB_RUN_ID"], "--json", "url,jobs"))
    if args.slow_tests:
        slow_tests(run)
    else:
        red_run(run)


if __name__ == "__main__":
    main(sys.argv[1:])
