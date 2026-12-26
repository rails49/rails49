"""The number a test's server listens on is the process's own."""

import os
import socket
import subprocess
import sys
from collections.abc import Generator, Iterator
from contextlib import contextmanager

import pytest

from rails49_testing.ports import EPHEMERAL_FIRST, FIRST, Ports, free_port


@pytest.fixture
def port() -> Iterator[int]:
    """A number of a block this process claimed. The two after it were handed
    out as well: a number in TIME_WAIT refuses a bind."""
    ports = Ports(FIRST, EPHEMERAL_FIRST - 1)
    taken = [ports.take() for _ in range(3)]
    while taken != [taken[0], taken[0] + 1, taken[0] + 2]:
        taken = [*taken[1:], ports.take()]
    yield taken[0]


@contextmanager
def running(
    code: str, *args: int, **env: str
) -> Generator[tuple[subprocess.Popen[str], list[int]]]:
    """A Python process that runs `code`, and the numbers it printed. Its
    input ends with the `with` block."""
    with subprocess.Popen(
        [sys.executable, "-c", code, *map(str, args)],
        env=os.environ | env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as process:
        assert process.stdout is not None
        yield process, [int(n) for n in process.stdout.readline().split()]


def test_no_number_is_handed_out_twice_in_a_run() -> None:
    """Two fixtures asking one after the other, which is what a suite does:
    the second cannot be given what the first is about to bind."""
    picked = [free_port() for _ in range(200)]
    assert len(set(picked)) == len(picked)


def test_the_numbers_are_below_the_range_the_kernel_hands_out() -> None:
    """Nothing takes one of these by accident: an outbound connection is
    given an ephemeral port, and these are not ephemeral ports."""
    assert 1024 < EPHEMERAL_FIRST
    assert all(1024 < free_port() < EPHEMERAL_FIRST for _ in range(50))


def test_a_number_something_is_listening_on_is_stepped_over(port: int) -> None:
    """A program outside the run is holding its port, so the kernel refuses
    ours and the next is offered instead."""
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", port + 1))
        taken.listen()
        assert Ports(port, port + 2).take() == port + 2


def test_a_band_with_nothing_left_in_it_says_so(port: int) -> None:
    ports = Ports(port, port + 2)
    assert [ports.take(), ports.take()] == [port + 1, port + 2]
    with pytest.raises(RuntimeError, match="no free port"):
        ports.take()


def test_two_runs_at_once_are_given_no_number_in_common() -> None:
    """The first worker of each. The seed has both look in the same place
    first."""
    takes = """
import random, sys
random.seed(0)
from rails49_testing.ports import free_port
print(*[free_port() for _ in range(40)], flush=True)
sys.stdin.read()
"""
    worker = {"PYTEST_XDIST_WORKER": "gw0", "PYTEST_XDIST_WORKER_COUNT": "12"}
    with running(takes, **worker) as (_, ours), running(takes, **worker) as (_, theirs):
        assert len(ours) == len(theirs) == 40
        assert set(ours).isdisjoint(theirs)


def test_a_claim_ends_with_its_process_even_a_killed_one(port: int) -> None:
    takes = """
import sys
from rails49_testing.ports import Ports
ports = Ports(int(sys.argv[1]), int(sys.argv[2]))
print(ports.take(), flush=True)
sys.stdin.read()
"""
    with running(takes, port, port + 1) as (process, theirs):
        assert theirs == [port + 1]
        with pytest.raises(RuntimeError, match="no free port"):
            Ports(port, port + 1).take()
        process.kill()
    assert Ports(port, port + 1).take() == port + 1
