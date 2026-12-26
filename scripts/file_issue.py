#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# ///
"""File a red scheduled run of a workflow: open an issue, or comment on the one
that is open.

Usage, in a job of that workflow that needs every other one:
    uv run scripts/file_issue.py

GitHub's own variables name the workflow, the run and its commit. Only the
workflows `ci` and `daily` call this, and no gate does: it reads and writes
GitHub through `gh`.
"""

import json
import os
import re
import subprocess

LABELS = ("bug", "ready-for-agent")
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


def gh(*args: str, text: str | None = None, check: bool = True) -> str:
    """What `gh` prints, given TEXT on its input."""
    return subprocess.run(
        ["gh", *args], input=text, check=check, stdout=subprocess.PIPE, text=True
    ).stdout


def failed(run: dict) -> list[dict]:
    """The jobs that turned the run red. `gate` fails when another one does."""
    return [job for job in run["jobs"] if job["conclusion"] not in GOOD and job["name"] != "gate"]


def failing_tests(log: str) -> list[str]:
    """The name of each failing test, once."""
    return list(dict.fromkeys("".join(names) for names in FAILING.findall(log)))


def block(text: str) -> str:
    """TEXT as a code block, where GitHub links no `#1` and mails no `@name`."""
    return f"\n````\n{text.rstrip()}\n````\n"


def file(title: str, first: str, body: str) -> None:
    """Comment on the open issue whose body starts with FIRST, or open one."""
    listed = gh(
        *("issue", "list", "--state", "open", "--label", "bug"),
        *("--limit", "1000", "--json", "number,body"),
    )
    text = f"{first}\n\n{body}"[:LIMIT]
    for issue in json.loads(listed):
        if issue["body"].startswith(first):
            gh("issue", "comment", str(issue["number"]), "--body-file", "-", text=text)
            return
    labels = [arg for label in LABELS for arg in ("--label", label)]
    gh("issue", "create", "--title", title, *labels, "--body-file", "-", text=text)


def main() -> None:
    workflow = os.environ["GITHUB_WORKFLOW"]
    run = json.loads(gh("run", "view", os.environ["GITHUB_RUN_ID"], "--json", "url,jobs"))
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
        path = f"repos/{{owner}}/{{repo}}/actions/jobs/{job['databaseId']}/logs"
        # A job whose runner was lost has no log.
        log = NOT_TEXT.sub("", gh("api", "--allow-escape-sequences", path, check=False))
        steps = [f"`{step['name']}`" for step in job["steps"] if step["conclusion"] not in GOOD]
        body += f"\n[{job['name']}]({job['url']})"
        body += f", step {', '.join(steps)}\n" if steps else "\n"
        tests = failing_tests(log)
        if tests:
            body += block("\n".join(tests))
        summaries += "".join(SUMMARY.findall(log))
    if summaries:
        body += "\nWhat pytest says of them:\n" + block(summaries)
    first = f"The scheduled run of `{workflow}` on `main` is red."
    file(f"{workflow}: the scheduled run on main is red", first, body)


if __name__ == "__main__":
    main()
