"""The port a test's server listens on, picked so nothing else can take it.

The caller is told the number before anything binds it, so a number picked by
binding `:0` and closing the socket would be a number nobody holds: the kernel
is free to hand it to the next outbound connection, which it draws from that
same ephemeral range.

So the numbers come from below that range, where no outbound socket is given
one. They come in blocks, and a process claims a block before it hands out a
number of it, so no two processes on the machine are given the same, whichever
run they belong to. A number a program outside the runs is listening on is
stepped over.
"""

import random
import socket
from collections.abc import Iterator
from pathlib import Path

LOCAL_RANGE = Path("/proc/sys/net/ipv4/ip_local_port_range")
"""Where Linux says which numbers it hands out by itself. A Mac says it
through `sysctl` and keeps IANA's, which is the fallback below."""

BAND = 4096
"""How many numbers the runs on a machine share, counting down from the
ephemeral range. Wide enough that no suite exhausts it and narrow enough to
stay clear of the registered ports a developer's machine is serving."""

BLOCK = 32
"""How many numbers a process claims at a time."""


def ephemeral_first() -> int:
    """The bottom of the range the kernel draws outbound connections from."""
    try:
        first, _last = LOCAL_RANGE.read_text().split()
    except OSError:
        return 49152  # IANA's, and what a Mac uses
    return int(first)


EPHEMERAL_FIRST = ephemeral_first()
FIRST = max(1024, EPHEMERAL_FIRST - BAND)


def bound(port: int) -> socket.socket | None:
    """A socket that holds this number on loopback, where everything a suite
    starts listens. None when something else has it."""
    holder = socket.socket()
    try:
        holder.bind(("127.0.0.1", port))
    except OSError:
        holder.close()
        return None
    return holder


class Ports:
    """The numbers one process hands out from a band, each of them once.
    `free_port` uses the one instance below.

    A claim is the block's first number, bound for as long as the process
    runs and never handed out. The kernel lets go of it however the process
    ends."""

    def __init__(self, first: int, last: int) -> None:
        self._claims: list[socket.socket] = []
        self._numbers = self._walk(range(first, last + 1))

    def take(self) -> int:
        port = next(self._numbers, None)
        if port is None:
            raise RuntimeError("no free port left in the band")
        return port

    def _walk(self, band: range) -> Iterator[int]:
        starts = band[::BLOCK]
        for start in random.sample(starts, len(starts)):
            claim = bound(start)
            if claim is None:
                continue
            self._claims.append(claim)
            for port in range(start + 1, min(start + BLOCK, band.stop)):
                # Only a number of a claimed block is tried: trying one binds
                # it, and would fail the app of another process that has it.
                if holder := bound(port):
                    holder.close()
                    yield port


_ports = Ports(FIRST, EPHEMERAL_FIRST - 1)


def free_port() -> int:
    """A port nothing is listening on, given to no other process on this
    machine while this one runs."""
    return _ports.take()
