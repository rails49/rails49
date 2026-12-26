"""What a suite against a real broker does with an `MqttBus`, and the
promises the bus keeps there.

The broker itself, a `mosquitto` on a port of its own, and the `broker`
fixture come from `rails49_testing.broker`, which `tests/conftest.py` loads.
Here rather than in `tests/harness.py`, which is the in-process assembly and
nothing else: the apps that come up alone against a broker (ADR-0059,
decision 5) each want the same helpers.
"""

import threading
import time
from collections.abc import Callable, Iterator

import pytest
from bus.bus import Payload
from bus.mqtt import MqttBus
from rails49_testing.broker import Broker, until

from tc49.lib import startup


def drained(bus: MqttBus, predicate: Callable[[], bool], timeout: float = 5.0) -> bool:
    """Drain until the test's condition holds, or give up. Draining is the
    only thing that delivers, so waiting for a delivery means draining."""

    def once() -> bool:
        bus.drain()
        return predicate()

    return until(once, timeout)


def settle(bus: MqttBus, seconds: float = 0.5) -> None:
    """Long enough that anything the broker was going to send has arrived and
    been drained. What it takes to assert a negative."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        bus.drain()
        time.sleep(0.01)


def stopped_in_a_wait(
    bus: MqttBus, stopping: threading.Event, monkeypatch: pytest.MonkeyPatch
) -> list[float]:
    """Set an app's stop in the next wait its loop begins on `bus`, and end
    that wait. The timeout of every wait begun from here on: one, where the
    app sees the stop within a period."""
    waits: list[float] = []

    def wait(timeout_s: float) -> bool:
        waits.append(timeout_s)
        stopping.set()
        return False

    monkeypatch.setattr(bus, "wait", wait)
    return waits


BEAT_S = 0.1
"""The beat a test gives an app in place of the deployed second: `ALIVE_S`
in `lib/startup.py` and `layout/__main__.py`, `CLOCK_S` in
`simulator/sim.py`."""


@pytest.fixture
def alive_beat(monkeypatch: pytest.MonkeyPatch) -> None:
    """`ALIVE_S` of `lib/startup.py` at `BEAT_S` for the test."""
    monkeypatch.setattr(startup, "ALIVE_S", BEAT_S)


def follows_the_beat(
    witness: MqttBus, said: Callable[[], list[Payload]], slow: Callable[[], None]
) -> bool:
    """Whether an app goes on saying something, and no more of it comes once
    `slow` has made its beat an hour, with its loop still turning. `said` is
    what `witness` has heard of it."""
    if not drained(witness, lambda: len(said()) >= 5):
        return False
    slow()
    for _ in range(10):
        before = len(said())
        settle(witness, 0.3)
        if len(said()) == before:
            return True
    return False


@pytest.fixture
def buses(broker: Broker) -> Iterator[Callable[[], MqttBus]]:
    """Make a client on this test's broker, connected before it comes back.
    Every one is closed when the test ends, whatever it did with them."""
    made: list[MqttBus] = []

    def make() -> MqttBus:
        bus = MqttBus(port=broker.port)
        assert bus.wait_connected(), "client never reached the broker"
        made.append(bus)
        return bus

    try:
        yield make
    finally:
        for bus in made:
            bus.close()
