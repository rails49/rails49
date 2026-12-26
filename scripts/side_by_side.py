#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# ///
"""Run checks side by side.

Usage, from the folder the checks run in:
    <root>/scripts/side_by_side.py [--first CHECK ...] --then CHECK ...

A CHECK is `<name>: <command>`, and bash runs the command. Those of --first,
the installs the others need, run one after another, and their output is
printed as it comes. Then those of --then run at once, and the output of each
is printed whole when it ends. Every check runs even after one has failed.
The last line is `green`, or `red: ` and the names of the failed ones.

Ctrl-C, SIGTERM or SIGHUP ends the checks and what they started, prints what
each had written, then ends this.
"""

import argparse
import contextlib
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SIGNALS = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)
# Seconds a check has to end after SIGTERM, before SIGKILL.
GRACE = 5.0


def runs(process: subprocess.Popen[bytes]) -> bool:
    """Whether the process, or one it started in its group, still runs."""
    if process.poll() is None:
        return True
    try:
        os.killpg(process.pid, 0)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def end(processes: list[subprocess.Popen[bytes]], grace: float) -> None:
    """End the processes and all in their groups."""
    for process in processes:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGTERM)
    limit = time.monotonic() + grace
    while time.monotonic() < limit and any(runs(process) for process in processes):
        time.sleep(0.01)
    for process in processes:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)


def run(
    commands: dict[str, str], cwd: Path, whole: bool, variables: dict[str, str] | None = None
) -> list[str]:
    """Run the commands at once; return the names of those that failed.

    WHOLE holds the output of each back until it ends or is ended. A signal of
    SIGNALS ends the commands, then this process. VARIABLES are added to the
    environment."""
    # `uv run` points VIRTUAL_ENV at the environment of the script it runs; the
    # commands' own `uv run` targets their folder's `.venv` and would warn.
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"} | (variables or {})
    running: dict[str, subprocess.Popen[bytes]] = {}
    failed: set[str] = set()
    received: list[int] = []
    before = {
        number: signal.signal(number, lambda number, _: received.append(number))
        for number in SIGNALS
    }
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as logs:

        def show(name: str, verdict: str) -> None:
            seconds = time.monotonic() - start
            print(f"\n=== {name}: {verdict} {seconds:.0f} s ===", flush=True)
            sys.stdout.buffer.write(Path(logs, name).read_bytes())
            sys.stdout.flush()

        try:
            for name, command in commands.items():
                with Path(logs, name).open("wb") as log:
                    running[name] = subprocess.Popen(
                        ["bash", "-c", command],
                        cwd=cwd,
                        env=env,
                        stdin=subprocess.DEVNULL if whole else None,
                        stdout=log if whole else None,
                        stderr=log if whole else None,
                        start_new_session=True,
                    )
            while running and not received:
                time.sleep(0.01)
                for name, process in list(running.items()):
                    if process.poll() is None:
                        continue
                    del running[name]
                    if process.returncode:
                        failed.add(name)
                    if whole:
                        show(name, "failed in" if process.returncode else "passed in")
        finally:
            # A folder's gate, whose output is not held back, first ends its own checks.
            end([*running.values()], GRACE if whole else 2 * GRACE)
            if whole and received:
                for name in running:
                    show(name, f"ended by {signal.Signals(received[0]).name} after")
            for number, handler in before.items():
                signal.signal(number, handler)
    if received:
        sys.exit(128 + received[0])
    return [name for name in commands if name in failed]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=str(__doc__).splitlines()[0])
    parser.add_argument("--first", nargs="+", default=[])
    parser.add_argument("--then", nargs="+", required=True)
    args = parser.parse_args(argv)
    failed: list[str] = []
    for check in args.first:
        name, command = check.split(": ", 1)
        print(f"\n=== {name} ===", flush=True)
        failed += run({name: command}, Path.cwd(), whole=False)
    failed += run(dict(check.split(": ", 1) for check in args.then), Path.cwd(), whole=True)
    print(f"\nred: {', '.join(failed)}" if failed else "\ngreen")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
