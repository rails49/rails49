"""Tests of the CI workflow.

Every `uv sync` in CI carries `--locked`, so a stale `uv.lock` fails CI at its
sync step, as it fails the gate on a development machine (#1826).

The step of `select` that lists the changed files is run, on a repository of
two commits and with a `gh` on the path that knows one scheduled run.
"""

import os
import re
import subprocess
import textwrap
from pathlib import Path

import pytest

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
CI = WORKFLOWS / "ci.yml"
CHANGED = re.compile(
    r"- name: the changed files\n.*?        run: \|\n(.*?)\n(?=      \S)", re.DOTALL
)

# Prints the number of a run when asked for one that passed on $PASSED.
GH = """#!/bin/sh
case "$*" in
  "run list --workflow ci --event schedule --status success --commit $PASSED "*) echo 7 ;;
  "run list "*) ;;
  *) echo "gh stub: unexpected $*" >&2; exit 2 ;;
esac
"""


def test_every_uv_sync_is_locked() -> None:
    syncs = re.findall(r"uv sync\b[^\n]*", CI.read_text())
    assert syncs
    assert [s for s in syncs if "--locked" not in s.split()] == []


def git(repo: Path, *args: str) -> str:
    identity = ("-c", "user.name=A", "-c", "user.email=a@example.org")
    return subprocess.run(
        ["git", "-C", str(repo), *identity, *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.mark.parametrize(
    ("event", "passed_on", "changed"),
    [
        ("pull_request", "HEAD^", ["look/b.ts"]),
        ("pull_request", "HEAD", ["look/b.ts"]),
        ("workflow_dispatch", "HEAD", ["bus/a.py", "look/b.ts"]),
        ("schedule", "HEAD^", ["bus/a.py", "look/b.ts"]),
        ("schedule", "HEAD", []),
    ],
)
def test_the_files_a_run_takes_as_changed(
    tmp_path: Path, event: str, passed_on: str, changed: list[str]
) -> None:
    step = CHANGED.search(CI.read_text())
    assert step
    repo = tmp_path / "repo"
    git(tmp_path, "init", "-q", str(repo))
    for name in ("bus/a.py", "look/b.ts"):
        (repo / name).parent.mkdir()
        (repo / name).write_text("1\n")
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", name)
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text(GH)
    gh.chmod(0o755)

    subprocess.run(
        ["bash", "-e", "-c", textwrap.dedent(step.group(1))],
        cwd=repo,
        env={
            **os.environ,
            "PATH": f"{gh.parent}{os.pathsep}{os.environ['PATH']}",
            "PASSED": git(repo, "rev-parse", passed_on),
            "GITHUB_EVENT_NAME": event,
            "GITHUB_SHA": git(repo, "rev-parse", "HEAD"),
            "GITHUB_WORKFLOW": "ci",
            "RUNNER_TEMP": str(tmp_path),
        },
        check=True,
    )

    assert (tmp_path / "changed").read_text().split() == changed


def test_ci_runs_on_the_schedule_and_by_hand() -> None:
    triggers = CI.read_text().split("\non:\n")[1].split("\npermissions:")[0]
    assert re.findall(r"^  (\w+):", triggers, re.MULTILINE) == [
        "pull_request",
        "schedule",
        "workflow_dispatch",
    ]


@pytest.mark.parametrize(("workflow", "last"), [("ci.yml", "gate"), ("daily.yml", "control")])
def test_a_red_scheduled_run_is_filed(workflow: str, last: str) -> None:
    job = (WORKFLOWS / workflow).read_text().split("\n  file-red-run:\n")[1]
    assert f"    needs: {last}\n" in job
    condition = (
        f"!cancelled() && github.event_name == 'schedule' && needs.{last}.result != 'success'"
    )
    assert f"    if: ${{{{ {condition} }}}}\n" in job
    assert "issues: write" in job
    assert "run: uv run scripts/file_issue.py\n" in job
