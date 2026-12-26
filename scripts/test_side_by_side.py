"""Tests of scripts/side_by_side.py, and of the check scripts of control and
occupancy, which run their checks with it.

Run from the repository root:
    uv run --no-project --with pytest pytest -p no:cacheprovider scripts/test_side_by_side.py
"""

import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SIDE_BY_SIDE = ROOT / "scripts" / "side_by_side.py"

# The header a check's output starts with.
VERDICT = r"passed in|failed in|ended by SIG[A-Z]+ after"
HEADER = re.compile(rf"^=== (.+?)(?:: (?:{VERDICT}) \d+ s)? ===\n", re.MULTILINE)
# A function for a check's command: wait until the file $1 is there, 20 s at most.
UNTIL = 'until_there() { for _ in {1..400}; do [ -e "$1" ] && return; sleep 0.05; done; exit 9; }; '


def run(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SIDE_BY_SIDE), *args],
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )


def sections(output: str) -> dict[str, str]:
    """What is printed under the header of each check, the verdict left out."""
    parts = HEADER.split(re.sub(r"\n(?:green|red: .+)\n$", "", output))
    return {name: text.strip() for name, text in zip(parts[1::2], parts[2::2])}


def test_checks_run_at_once_and_the_output_of_each_is_in_one_piece(tmp_path: Path) -> None:
    done = run(
        tmp_path,
        "--then",
        f"a: {UNTIL} echo a begins; touch a; until_there b; echo a ends >&2",
        f"b: {UNTIL} echo b begins; touch b; until_there a; echo b ends >&2",
    )

    assert done.returncode == 0, done.stdout
    assert sections(done.stdout) == {"a": "a begins\na ends", "b": "b begins\nb ends"}
    assert done.stdout.splitlines()[-1] == "green"


def test_every_check_runs_after_a_failed_one_and_the_failed_ones_are_named_at_the_end(
    tmp_path: Path,
) -> None:
    done = run(
        tmp_path,
        "--then",
        f"slow: {UNTIL} until_there quick; echo slow ran; exit 3",
        "quick: echo quick ran; touch quick; exit 1",
        f"last: {UNTIL} until_there quick; echo last ran",
    )

    assert done.returncode == 1
    assert sections(done.stdout) == {
        "slow": "slow ran",
        "quick": "quick ran",
        "last": "last ran",
    }
    assert done.stdout.splitlines()[-1] == "red: slow, quick"


def test_the_first_ones_end_before_the_rest_start_and_a_failed_one_stops_none(
    tmp_path: Path,
) -> None:
    done = run(
        tmp_path,
        *("--first", "one: echo 1 >> order; exit 1", "two: sleep 0.1; echo 2 >> order"),
        *("--then", "a: cat order", "b: cat order; exit 1"),
    )

    assert done.returncode == 1
    assert sections(done.stdout) == {"one": "", "two": "", "a": "1\n2", "b": "1\n2"}
    assert done.stdout.splitlines()[-1] == "red: one, b"


def eventually(condition: Callable[[], bool]) -> bool:
    """Whether CONDITION comes true, 20 s at most."""
    for _ in range(400):
        if condition():
            return True
        time.sleep(0.05)
    return False


def gone(pid: Path) -> bool:
    """Whether the process whose number is in the file PID runs no more."""
    try:
        os.kill(int(pid.read_text()), 0)
    except ProcessLookupError:
        return True
    return False


def started(folder: Path, names: str) -> bool:
    return all((folder / name).exists() and (folder / name).read_text() for name in names)


# A check's command that starts a process, writes its number to a file and waits for it.
WAITS = "sleep 60 & echo $! > {}; wait"


TWO = ["--then", f"a: {WAITS.format('a')}", f"b: {WAITS.format('b')}"]


@pytest.mark.parametrize(
    ("args", "names", "number"),
    [
        (TWO, "ab", signal.SIGINT),
        (TWO, "ab", signal.SIGTERM),
        (TWO, "ab", signal.SIGHUP),
        (["--first", f"a: {WAITS.format('a')}", "--then", "b: true"], "a", signal.SIGTERM),
    ],
)
def test_a_signal_leaves_no_check_running(
    tmp_path: Path, args: list[str], names: str, number: signal.Signals
) -> None:
    process = subprocess.Popen([sys.executable, str(SIDE_BY_SIDE), *args], cwd=tmp_path)
    assert eventually(lambda: started(tmp_path, names))

    process.send_signal(number)

    assert process.wait(20) == 128 + number
    assert eventually(lambda: all(gone(tmp_path / name) for name in names))


def test_a_signal_prints_what_the_checks_it_ends_had_written(tmp_path: Path) -> None:
    # On stderr bash would name the process it started that SIGTERM ended.
    says_so = "exec 2> /dev/null; trap 'echo ending; exit' TERM"
    checks = [
        "quick: echo quick ran",
        f"a: echo a begins; {WAITS.format('a')}",
        f"b: {says_so}; echo b begins; {WAITS.format('b')}",
    ]
    with (tmp_path / "output").open("w") as output:
        process = subprocess.Popen(
            [sys.executable, str(SIDE_BY_SIDE), "--then", *checks], cwd=tmp_path, stdout=output
        )
    printed = (tmp_path / "output").read_text
    assert eventually(lambda: started(tmp_path, "ab") and "quick ran" in printed())

    process.terminate()

    assert process.wait(20) == 128 + signal.SIGTERM
    assert sections(printed()) == {
        "quick": "quick ran",
        "a": "a begins",
        "b": "b begins\nending",
    }
    ended = re.findall(r"^=== (.+) by SIGTERM after \d+ s ===$", printed(), re.MULTILINE)
    assert ended == ["a: ended", "b: ended"]


# A tool the check scripts call. It prints its command twice, with the part of
# pytest's suite it is given. An install ends at once; a check waits in between
# until a second one has begun, 20 s at most, and fails where its command
# matches $FAILS or is a pnpm that may install.
TOOL = f"""#!/bin/bash
[ "$1 $2" = "run --script" ] && exec {sys.executable} "${{@:3}}"
command="${{0##*/}} $*${{PYTEST_PART:+ --part=$PYTEST_PART}}"
echo "$command begins"
if [[ ! "$command" =~ install|sync ]]; then
  touch "$BEGUN/$$"
  for i in {{1..400}}; do [ "$(ls "$BEGUN" | wc -l)" -gt 1 ] && break; sleep 0.05; done
  [ "$i" -lt 400 ] || exit 9
  [ "${{0##*/}}" != pnpm ] || [ "$pnpm_config_verify_deps_before_run" = false ] || exit 8
fi
echo "$command ends"
[ -z "$FAILS" ] || [[ ! "$command" =~ $FAILS ]]
"""


def run_check_script(
    folder: Path, script: str, *options: str, begun: int = 0, **variables: str
) -> subprocess.CompletedProcess[str]:
    """Run a copy of the check script SCRIPT, a path from the root, in FOLDER
    with a TOOL for each tool it calls. BEGUN says how many checks its tools
    take as begun before the first."""
    app = folder / script.split("/")[0]
    tools = [folder / "tools" / name for name in ("uv", "pnpm", "node")]
    for name in ("playwright", "tsc", "vitest", "vite", "look-check"):
        tools.append(app / "ui" / "node_modules" / ".bin" / name)
    folder.mkdir(exist_ok=True)
    (folder / "tool").write_text(TOOL)
    (folder / "tool").chmod(0o755)
    for tool in tools:
        tool.parent.mkdir(parents=True, exist_ok=True)
        tool.symlink_to(folder / "tool")
    for copied in (script, "scripts/side_by_side.py"):
        (folder / copied).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / copied, folder / copied)
    (app / "service").mkdir()
    (folder / "begun").mkdir()
    for i in range(begun):
        (folder / "begun" / f"before-{i}").touch()
    path = f"{folder / 'tools'}{os.pathsep}{os.environ['PATH']}"
    return subprocess.run(
        [folder / script, *options],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=os.environ | {"PATH": path, "BEGUN": str(folder / "begun"), "FAILS": ""} | variables,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    ("script", "fails", "red"),
    [
        ("control/scripts/check.sh", "black|vitest", ["black", "vitest"]),
        ("occupancy/bin/test.sh", "pnpm lint|bin/$", ["ui lint", "bin pytest"]),
    ],
)
def test_a_check_script_runs_every_check_and_names_the_failed_ones_at_the_end(
    tmp_path: Path, script: str, fails: str, red: list[str]
) -> None:
    done = run_check_script(tmp_path, script, FAILS=fails)

    assert done.returncode == 1
    assert done.stdout.splitlines()[-1] == f"red: {', '.join(red)}"
    printed = sections(done.stdout)
    assert printed.keys() > {*red}
    for name, text in printed.items():
        begins, ends = text.splitlines()
        assert begins.removesuffix("begins") == ends.removesuffix("ends"), name
