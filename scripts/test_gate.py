"""Tests of scripts/gate.py.

Run from the repository root:
    uv run --no-project --with pytest pytest -p no:cacheprovider scripts/test_gate.py
"""

import io
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

import gate
from gate import ALLOWED, KEPT, folders, gate_command, main, run_gates, select
from test_side_by_side import UNTIL, eventually, gone, sections, started

ROOT = Path(__file__).resolve().parent.parent
EVERY_FOLDER = [
    "bus",
    "classifier",
    "control",
    "dccex",
    "detector",
    "installation",
    "jmri",
    "look",
    "occupancy",
    "rails49.org",
    "testing",
]

# Paths in control: the dispatcher's rules, another source file, the suite's
# shared scaffolding, the test file of the search and another test file.
RULES = "src/tc49/dispatcher/rules.py"
ROUTING = "src/tc49/dispatcher/routing.py"
HARNESS = "tests/harness.py"
SEARCH = "tests/dispatcher/test_search.py"
RELOAD = "tests/system/test_reload.py"


@pytest.mark.parametrize(
    ("paths", "selected"),
    [
        (
            ["look/src/look-panel.ts"],
            ["control", "dccex", "installation", "look", "occupancy"],
        ),
        (["dccex/src/dccex/translator.py"], ["dccex"]),
        (["occupancy/ui/src/main.ts"], ["occupancy"]),
        (
            ["testing/src/rails49_testing/broker.py"],
            ["bus", "control", "dccex", "occupancy", "testing"],
        ),
        (["README.md"], []),
        ([ALLOWED], EVERY_FOLDER),
        (["scripts/side_by_side.py"], EVERY_FOLDER),
        ([".github/actions/apt-packages/action.yml"], EVERY_FOLDER),
        (["control/src/tc49/lib/layout.py"], ["control"]),
        (["bus/src/bus/mqtt.py"], ["bus", "control", "dccex"]),
        (
            ["detector/bin/test.sh", "classifier/README.md"],
            ["classifier", "detector", "occupancy"],
        ),
        ([], []),
        ([".github/workflows/release.yml"], ["installation"]),
        ([".github/workflows/images-dccex.yml"], ["dccex", "installation"]),
        ([".github/workflows/images-control.yml"], ["control", "installation"]),
        ([".github/workflows/images-occupancy-service.yml"], ["installation", "occupancy"]),
    ],
)
def test_a_change_selects_its_folders_and_their_dependents(
    paths: list[str], selected: list[str]
) -> None:
    assert select(paths, ROOT) == selected


def test_the_allowed_list_names_every_folder() -> None:
    assert folders(ROOT) == EVERY_FOLDER


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_a_folder_gate_is_its_agents_md_gate_line(tmp_path: Path) -> None:
    write(tmp_path / "AGENTS.md", "# x\n\nThe gate:\n\ngate: pnpm install && bin/test.sh\n")
    assert gate_command(tmp_path) == "pnpm install && bin/test.sh"


def test_a_folder_with_no_gate_line_runs_its_check_script(tmp_path: Path) -> None:
    write(tmp_path / "AGENTS.md", "# x\n")
    write(tmp_path / "scripts" / "check.sh", "#!/bin/sh\n")
    (tmp_path / "scripts" / "check.sh").chmod(0o755)
    assert gate_command(tmp_path) == "./scripts/check.sh"


def test_a_folder_with_neither_has_no_gate(tmp_path: Path) -> None:
    write(tmp_path / "AGENTS.md", "# x\n")
    assert gate_command(tmp_path) is None


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=A", "-c", "user.email=a@example.org", *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def table(root: Path, *names: str) -> None:
    """Make ROOT a git work tree whose import table lists NAMES."""
    write(root / ALLOWED, "".join(f"[{name}]\n" for name in names))
    git(root, "init", "-q", "-b", "main")


def test_the_gates_run_from_their_folders_and_a_failure_is_reported(tmp_path: Path) -> None:
    table(tmp_path, "bad", "good", "none")
    write(tmp_path / "good" / "AGENTS.md", "gate: pwd > ran\n")
    write(tmp_path / "bad" / "AGENTS.md", "gate: pwd > ran && exit 3\n")
    write(tmp_path / "none" / "AGENTS.md", "# no gate\n")

    failed = run_gates(["bad", "good", "none"], tmp_path)

    assert failed == ["bad"]
    assert (tmp_path / "good" / "ran").read_text().strip() == str((tmp_path / "good").resolve())
    assert (tmp_path / "bad" / "ran").exists()
    assert not (tmp_path / "none" / "ran").exists()


def test_a_gate_does_not_inherit_the_gate_scripts_virtual_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # `uv run scripts/gate.py` sets VIRTUAL_ENV to the script's own environment;
    # a folder gate's `uv run` would warn that it does not match `.venv`.
    monkeypatch.setenv("VIRTUAL_ENV", "/elsewhere")
    table(tmp_path, "a")
    write(tmp_path / "a" / "AGENTS.md", 'gate: echo "${VIRTUAL_ENV-unset}" > ran\n')

    assert run_gates(["a"], tmp_path) == []
    assert (tmp_path / "a" / "ran").read_text().strip() == "unset"


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A git repository on branch `work` off `main`. Folder `a` takes `c`; `b` and `control`
    take nothing. Each folder's gate, and the root checks, add a line to `<name>.runs` beside
    it. The line of `control`'s check script is the PYTEST_DAILY it got."""
    monkeypatch.delenv("PYTEST_DAILY", raising=False)
    monkeypatch.setattr(gate, "ROOT_CHECKS", {"check": f"echo ran >> {tmp_path}/root.runs"})
    root = tmp_path / "repo"
    files = {
        ALLOWED: '[a]\ntakes = ["c"]\n\n[b]\n\n[c]\n\n[control]\n',
        "scripts/gate.py": "# the gate\n",
        "scripts/side_by_side.py": "# the runner\n",
        ".github/workflows/ci.yml": "# ci\n",
        ".github/actions/apt-packages/action.yml": "# apt\n",
        ".github/workflows/images-a.yml": "# a\n",
        ".github/workflows/images-b.yml": "# b\n",
        "r49.toml": "# pin\n",
        "README.md": "# readme\n",
        ".gitignore": "*.log\n",
        "control/scripts/check.sh": f'#!/bin/sh\necho "$PYTEST_DAILY" >> {tmp_path}/control.runs\n',
        f"control/{RULES}": "# rules\n",
        f"control/{ROUTING}": "# routing\n",
        f"control/{HARNESS}": "# harness\n",
        f"control/{SEARCH}": "# search\n",
        f"control/{RELOAD}": "# reload\n",
    }
    for name in "abc":
        files[f"{name}/AGENTS.md"] = f"gate: echo ran >> {tmp_path}/{name}.runs\n"
        files[f"{name}/src.txt"] = "1\n"
    for path, text in files.items():
        write(root / path, text)
    (root / "control" / "scripts" / "check.sh").chmod(0o755)
    git(root, "init", "-q", "-b", "main")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "start")
    git(root, "switch", "-q", "-c", "work")
    return root


def runs(repo: Path, name: str) -> int:
    log = repo.parent / f"{name}.runs"
    return len(log.read_text().splitlines()) if log.exists() else 0


def change(repo: Path, path: str, text: str = "# changed\n") -> None:
    with (repo / path).open("a") as file:
        file.write(text)


def commit(repo: Path, path: str) -> None:
    change(repo, path)
    git(repo, "commit", "-qam", f"change {path}")


def test_a_gate_that_passed_on_the_same_files_does_not_run_again(
    repo: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    assert main(["--folder", "a"], repo) == 0
    assert main(["--folder", "a"], repo) == 0

    assert runs(repo, "a") == 1
    assert "== a: passed before, not run" in capfd.readouterr().out


@pytest.mark.parametrize(
    ("path", "runs_again"),
    [
        ("a/src.txt", True),
        ("c/src.txt", True),
        ("a/new.txt", True),
        ("a/new.log", False),
        (ALLOWED, True),
        ("scripts/gate.py", True),
        ("scripts/side_by_side.py", True),
        (".github/workflows/ci.yml", True),
        (".github/actions/apt-packages/action.yml", True),
        ("r49.toml", True),
        (".github/workflows/images-a.yml", True),
        (".github/workflows/images-b.yml", False),
        ("b/src.txt", False),
        ("README.md", False),
    ],
)
def test_a_change_to_what_the_gate_reads_runs_it_again(
    repo: Path, path: str, runs_again: bool
) -> None:
    main(["--folder", "a"], repo)
    change(repo, path)
    main(["--folder", "a"], repo)

    assert runs(repo, "a") == (2 if runs_again else 1)


def test_a_rebase_over_a_change_in_another_folder_keeps_the_pass(
    repo: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    commit(repo, "a/src.txt")
    main(["--folder", "a"], repo)
    git(repo, "switch", "-q", "main")
    commit(repo, "b/src.txt")
    git(repo, "switch", "-q", "work")
    git(repo, "rebase", "-q", "main")

    assert main(["--base", "main"], repo) == 0

    assert runs(repo, "a") == 1
    assert "== a: passed before, not run" in capfd.readouterr().out


def test_a_failed_gate_runs_again(repo: Path) -> None:
    (repo / "a" / "AGENTS.md").write_text("gate: echo ran >> ../../a.runs && exit 1\n")

    assert main(["--folder", "a"], repo) == 1
    assert main(["--folder", "a"], repo) == 1

    assert runs(repo, "a") == 2


def test_rerun_runs_the_gate_and_records_the_pass(repo: Path) -> None:
    main(["--folder", "a"], repo)
    change(repo, "a/src.txt")
    main(["--folder", "a", "--rerun"], repo)
    main(["--folder", "a", "--rerun"], repo)
    main(["--folder", "a"], repo)

    assert runs(repo, "a") == 3


def test_a_pass_by_name_counts_for_the_root_gate(repo: Path) -> None:
    commit(repo, "a/src.txt")
    main(["--folder", "a"], repo)
    main(["--base", "main"], repo)

    assert runs(repo, "a") == 1


def test_a_pass_in_the_root_gate_counts_for_a_run_by_name(repo: Path) -> None:
    commit(repo, "c/src.txt")
    main(["--base", "main"], repo)
    main(["--folder", "a"], repo)
    main(["--folder", "c"], repo)

    assert (runs(repo, "a"), runs(repo, "c")) == (1, 1)


def test_two_worktrees_with_different_files_keep_their_passes_apart(repo: Path) -> None:
    other = repo.parent / "other"
    git(repo, "worktree", "add", "-q", "-b", "other", str(other))
    change(repo, "a/src.txt", "here\n")
    change(other, "a/src.txt", "there\n")

    for root in (repo, other, repo, other):
        main(["--folder", "a"], root)

    assert runs(repo, "a") == 2


def test_the_record_keeps_the_latest_passes_of_a_folder(repo: Path) -> None:
    for i in range(KEPT + 1):
        (repo / "a" / "src.txt").write_text(f"{i}\n")
        main(["--folder", "a"], repo)
    (repo / "a" / "src.txt").write_text(f"{KEPT}\n")
    main(["--folder", "a"], repo)
    assert runs(repo, "a") == KEPT + 1

    (repo / "a" / "src.txt").write_text("0\n")
    main(["--folder", "a"], repo)
    assert runs(repo, "a") == KEPT + 2


def daily_runs(repo: Path) -> list[str]:
    """The PYTEST_DAILY of each run of control's check script."""
    log = repo.parent / "control.runs"
    return log.read_text().splitlines() if log.exists() else []


@pytest.mark.parametrize(
    ("changed", "daily"),
    [
        ([RULES], SEARCH),
        ([SEARCH], SEARCH),
        ([RELOAD], RELOAD),
        ([RELOAD, RULES], f"{SEARCH} {RELOAD}"),
        ([ROUTING], ""),
        ([HARNESS], ""),
    ],
)
def test_a_change_runs_the_daily_tests_it_needs(repo: Path, changed: list[str], daily: str) -> None:
    for path in changed:
        commit(repo, f"control/{path}")

    assert main(["--base", "main"], repo) == 0

    assert daily_runs(repo) == [daily]


def test_select_prints_the_folders_and_the_daily_tests_as_outputs_of_ci_s_job(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = ["c/src.txt", f"control/{RELOAD}", f"control/{RULES}"]
    monkeypatch.setattr("sys.stdin", io.StringIO("\n".join(paths)))

    assert main(["--select"], repo) == 0

    assert capsys.readouterr().out == f'folders=["a", "c", "control"]\ndaily={SEARCH} {RELOAD}\n'


def test_the_rules_and_the_search_are_where_the_gate_looks_for_them() -> None:
    assert (ROOT / gate.RULES).is_file()
    assert (ROOT / "control" / gate.SEARCH).is_file()


def test_control_s_gate_by_name_runs_the_daily_tests_the_branch_needs(repo: Path) -> None:
    commit(repo, f"control/{RULES}")

    main(["--folder", "control"], repo)

    assert daily_runs(repo) == [SEARCH]


@pytest.mark.parametrize("given", ["all", RELOAD, ""])
def test_a_run_that_is_given_its_daily_tests_runs_those(
    repo: Path, monkeypatch: pytest.MonkeyPatch, given: str
) -> None:
    commit(repo, f"control/{RULES}")
    # A job's checkout in CI has no branch `main` to compare with.
    git(repo, "branch", "-D", "main")
    monkeypatch.setenv("PYTEST_DAILY", given)

    assert main(["--folder", "control"], repo) == 0

    assert daily_runs(repo) == [given]


@pytest.mark.parametrize(
    ("ran", "asked", "runs_again"),
    [
        ("", RELOAD, True),
        ("", "all", True),
        (SEARCH, RELOAD, True),
        (SEARCH, f"{SEARCH} {RELOAD}", True),
        (SEARCH, "all", True),
        (SEARCH, "", False),
        (f"{SEARCH} {RELOAD}", RELOAD, False),
        ("all", RELOAD, False),
        ("all", "all", False),
    ],
)
def test_a_pass_counts_where_it_ran_the_daily_tests_asked_for(
    repo: Path, monkeypatch: pytest.MonkeyPatch, ran: str, asked: str, runs_again: bool
) -> None:
    for given in (ran, asked):
        monkeypatch.setenv("PYTEST_DAILY", given)
        main(["--folder", "control"], repo)

    assert daily_runs(repo) == ([ran, asked] if runs_again else [ran])


def test_a_pass_of_a_folder_that_leaves_no_test_out_counts_for_every_run(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    main(["--folder", "b"], repo)
    monkeypatch.setenv("PYTEST_DAILY", "all")
    main(["--folder", "b"], repo)

    assert runs(repo, "b") == 1


def test_the_root_checks_run_every_time(repo: Path) -> None:
    main(["--base", "main"], repo)
    main(["--base", "main"], repo)
    main(["--root"], repo)

    assert runs(repo, "root") == 3


def test_the_root_checks_run_side_by_side_and_the_failed_ones_are_named_at_the_end(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    here = repo.parent
    checks = {
        "a": f"{UNTIL} echo a begins; touch {here}/a; until_there {here}/b; echo a ends; exit 1",
        "b": f"{UNTIL} echo b begins; touch {here}/b; until_there {here}/c; echo b ends",
        "c": f"{UNTIL} echo c begins; touch {here}/c; until_there {here}/a; echo c ends; exit 1",
    }
    monkeypatch.setattr(gate, "ROOT_CHECKS", checks)
    commit(repo, "b/src.txt")

    assert main(["--base", "main"], repo) == 1

    printed = capfd.readouterr()
    root = printed.out.partition("Folders to gate:")[0]
    assert sections(root) == {name: f"{name} begins\n{name} ends" for name in "abc"}
    assert runs(repo, "b") == 1
    assert printed.err.splitlines()[-1] == "Gates failed: root (a, c)"


def test_a_signal_to_the_gate_leaves_no_check_of_a_folder_running(repo: Path) -> None:
    """Not even a check that does not end on SIGTERM, which the folder's gate kills after its grace."""
    ignores = "trap '' TERM; echo $$ > {}; for _ in {{1..600}}; do sleep 0.05; done"
    checks = [f"{name}: {ignores.format(name)}" for name in "xy"]
    short = "import side_by_side; side_by_side.GRACE = 0.2; side_by_side.main()"
    command = shlex.join([sys.executable, "-c", short, "--then", *checks])
    write(repo / "a" / "AGENTS.md", f"gate: true && {command}\n")
    start = "import gate; from pathlib import Path; gate.main(['--folder', 'a'], Path.cwd())"
    env = {**os.environ, "PYTHONPATH": str(ROOT / "scripts")}
    process = subprocess.Popen([sys.executable, "-c", start], cwd=repo, env=env)
    assert eventually(lambda: started(repo / "a", "xy"))

    process.terminate()

    process.wait(20)
    assert eventually(lambda: all(gone(repo / "a" / name) for name in "xy"))


def test_the_root_gate_prints_the_seconds_each_gate_took(
    repo: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    commit(repo, "c/src.txt")
    main(["--base", "main"], repo)

    out = capfd.readouterr().out
    assert re.search(r"^== a: passed in \d+ s$", out, re.MULTILINE)
    assert re.search(r"^== c: passed in \d+ s$", out, re.MULTILINE)


def test_every_folder_with_a_gate_has_a_ci_job_that_runs_it() -> None:
    """`test_ci.py` holds the jobs of a folder whose gate CI splits to its whole gate."""
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "scripts/gate.py --select" in workflow
    split = ["control", "occupancy"]
    for folder in folders(ROOT):
        if gate_command(ROOT / folder) is None:
            continue
        assert f"contains(fromJSON(needs.select.outputs.folders), '{folder}')" in workflow
        assert folder in split or f"uv run scripts/gate.py --folder {folder}" in workflow


def test_every_ci_job_has_a_timeout() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    jobs = re.split(r"^  ([a-z0-9-]+):\n", workflow.split("\njobs:\n")[1], flags=re.MULTILINE)
    names = jobs[1::2]
    assert "gate" in names
    for name, body in zip(names, jobs[2::2]):
        assert re.search(r"^    timeout-minutes: \d+$", body, re.MULTILINE), name


def test_the_gate_job_needs_every_job_before_it() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    jobs = re.split(r"^  ([a-z0-9-]+):\n", workflow.split("\njobs:\n")[1], flags=re.MULTILINE)
    names = jobs[1::2]
    gate = jobs[2::2][names.index("gate")]
    needs = re.findall(r"^      - ([a-z0-9-]+)$", gate.split("    needs:\n")[1], re.MULTILINE)
    assert sorted(needs) == sorted(set(names) - {"gate", "file-slow-tests", "file-red-run"})


def test_ci_runs_the_root_checks_in_every_run_and_no_other_job_waits_for_them() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    jobs = re.split(r"^  ([a-z0-9-]+):\n", workflow.split("\njobs:\n")[1], flags=re.MULTILINE)
    bodies = dict(zip(jobs[1::2], jobs[2::2]))
    assert "uv run scripts/gate.py --root" in bodies["root-checks"]
    assert not re.search(r"^    (?:needs|if):", bodies["root-checks"], re.MULTILINE)
    assert [name for name, body in bodies.items() if "root-checks" in body] == ["gate"]
