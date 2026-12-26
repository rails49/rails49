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

from gate import EVERY
from test_side_by_side import run_check_script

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


def test_a_change_to_an_action_of_this_repository_that_ci_uses_selects_every_folder() -> None:
    actions = re.findall(r"uses: \./(\S+)\n", CI.read_text())
    assert actions
    assert {f"{action}/action.yml" for action in actions} <= EVERY


def git(repo: Path, *args: str) -> str:
    identity = ("-c", "user.name=A", "-c", "user.email=a@example.org")
    return subprocess.run(
        ["git", "-C", str(repo), *identity, *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.mark.parametrize(
    ("event", "passed_on", "changed", "full"),
    [
        ("pull_request", "HEAD^", ["look/b.ts"], ""),
        ("pull_request", "HEAD", ["look/b.ts"], ""),
        ("workflow_dispatch", "HEAD", ["bus/a.py", "look/b.ts"], "full=true\n"),
        ("schedule", "HEAD^", ["bus/a.py", "look/b.ts"], "full=true\n"),
        ("schedule", "HEAD", [], ""),
    ],
)
def test_the_files_a_run_takes_as_changed_and_whether_it_is_a_full_run(
    tmp_path: Path, event: str, passed_on: str, changed: list[str], full: str
) -> None:
    """A release is a `workflow_dispatch`: a called workflow has its caller's event."""
    output = tmp_path / "output"
    output.touch()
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
            "GITHUB_OUTPUT": str(output),
            "GITHUB_SHA": git(repo, "rev-parse", "HEAD"),
            "GITHUB_WORKFLOW": "ci",
            "RUNNER_TEMP": str(tmp_path),
        },
        check=True,
    )

    assert (tmp_path / "changed").read_text().split() == changed
    assert output.read_text() == full
    assert "      full: ${{ steps.changed.outputs.full }}\n" in CI.read_text()


def test_images_are_built_and_tested_on_a_full_run_alone() -> None:
    text = CI.read_text()
    full = "needs.select.outputs.full == 'true'"
    assert f"  occupancy-service-images:\n    needs: select\n    if: {full}\n" in text
    docker = re.findall(
        r"^        if: (.*)\n        run: .* pytest .*-m docker$", text, re.MULTILINE
    )
    assert docker == [f"${{{{ !cancelled() && {full} }}}}"]


def jobs() -> dict[str, str]:
    """The text of each job of the CI workflow."""
    text = CI.read_text().split("\njobs:\n")[1]
    parts = re.split(r"^  ([a-z0-9-]+):\n", text, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2]))


def checks(done: subprocess.CompletedProcess[str]) -> list[str]:
    """The commands of the checks that `run_check_script` ran, the installs left out."""
    assert done.returncode == 0, done.stdout
    commands = re.findall(r"^(.+) begins$", done.stdout, re.MULTILINE)
    return [command for command in commands if not re.search("install|sync", command)]


@pytest.mark.parametrize("script", ["control/scripts/check.sh", "occupancy/bin/test.sh"])
def test_the_jobs_of_a_gate_that_ci_splits_together_run_each_of_its_checks_once(
    tmp_path: Path, script: str
) -> None:
    """Or each part of it once, where its command names a part: ` --shard=1/2`."""
    folder, path = script.split("/", 1)
    ran: list[str] = []
    for name, body in jobs().items():
        if f"fromJSON(needs.select.outputs.folders), '{folder}')" not in body:
            continue
        variables = dict(re.findall(r"^      ([A-Z]+_PART): (.+)$", body, re.MULTILINE))
        matrix = re.search(r"^        part: \[(.+)\]$", body, re.MULTILINE)
        for option in re.findall(rf"run: {re.escape(path)} (--\w+)$", body, re.MULTILINE):
            for part in matrix[1].split(", ") if matrix else [""]:
                given = {k: v.replace("${{ matrix.part }}", part) for k, v in variables.items()}
                at = tmp_path / f"{name}{option}{part}"
                ran += checks(run_check_script(at, script, option, begun=2, **given))

    whole = checks(run_check_script(tmp_path / "whole", script))
    for check in whole:
        parts = sorted(c.removeprefix(check) for c in ran if c.startswith(check))
        assert parts, check
        k_of_n = [f"{k}/{len(parts)}" for k in range(1, len(parts) + 1)]
        assert parts == [""] or [part.partition("=")[2] for part in parts] == k_of_n, check
        ran = [command for command in ran if not command.startswith(check)]
    assert ran == []


def test_control_s_jobs_run_the_daily_tests_a_change_needs_and_every_one_on_a_full_run() -> None:
    text = CI.read_text()
    outputs = text.split("\n    outputs:\n")[1].split("\n    steps:")[0]
    full = "steps.changed.outputs.full == 'true' && 'all'"
    assert f"      daily: ${{{{ {full} || steps.select.outputs.daily }}}}\n" in outputs + "\n"
    running = {
        name: body
        for name, body in jobs().items()
        if "scripts/check.sh --pytest" in body or "scripts/gate.py --folder control\n" in body
    }
    assert running
    for name, body in running.items():
        assert "      PYTEST_DAILY: ${{ needs.select.outputs.daily }}\n" in body, name


def test_ci_runs_on_the_schedule_by_hand_and_in_a_release() -> None:
    triggers = CI.read_text().split("\non:\n")[1].split("\npermissions:")[0]
    assert re.findall(r"^  (\w+):", triggers, re.MULTILINE) == [
        "pull_request",
        "schedule",
        "workflow_dispatch",
        "workflow_call",
    ]


def test_every_checkout_takes_the_commit_a_release_names() -> None:
    checkouts = re.split(r"- uses: actions/checkout@\S+\n", CI.read_text())[1:]
    assert checkouts
    for checkout in checkouts:
        given = re.match(r" +with:\n((?: {10}.*\n)+)", checkout)
        assert given and "          ref: ${{ inputs.commit }}\n" in given[1], checkout[:200]


def test_a_release_a_scheduled_run_and_one_by_hand_on_main_do_not_cancel_each_other() -> None:
    """In a called workflow `github.workflow` and `github.event_name` are the caller's."""

    def group(file: str, **github: str) -> str:
        text = (WORKFLOWS / file).read_text()
        found = re.search(r"\nconcurrency:\n  group: (.+)\n", text)
        assert found
        return re.sub(r"\$\{\{ github\.(\w+) \}\}", lambda name: github[name[1]], found[1])

    main = "refs/heads/main"
    groups = [
        group("release.yml"),
        group("ci.yml", workflow="release", event_name="workflow_dispatch", ref=main),
        group("ci.yml", workflow="ci", event_name="workflow_dispatch", ref=main),
        group("ci.yml", workflow="ci", event_name="schedule", ref=main),
    ]
    assert len({*groups}) == len(groups), groups


def test_each_pytest_step_of_the_daily_workflow_names_a_marker_its_file_carries() -> None:
    """Without the marker pytest leaves the file's marked tests out, and the
    step runs none or not the one it is for."""
    steps = re.findall(r"run: (.*\bpytest\b.*)\n", (WORKFLOWS / "daily.yml").read_text())
    assert steps
    for step in steps:
        marker = re.search(r" -m (\w+) ", step)
        file = re.search(r" (tests/\S+\.py)$", step)
        assert marker and file, step
        text = (WORKFLOWS.parents[1] / "control" / file[1]).read_text()
        assert f"pytest.mark.{marker[1]}" in text, step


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


def test_a_full_scheduled_run_green_or_red_files_the_slow_tests() -> None:
    job = CI.read_text().split("\n  file-slow-tests:\n")[1].split("\n  file-red-run:\n")[0]
    assert "    needs: [select, gate]\n" in job
    full = "needs.select.outputs.full == 'true'"
    condition = f"!cancelled() && github.event_name == 'schedule' && {full}"
    assert f"    if: ${{{{ {condition} }}}}\n" in job
    assert "issues: write" in job
    assert "run: uv run scripts/file_issue.py --slow-tests\n" in job
