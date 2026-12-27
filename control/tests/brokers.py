"""What a suite against a real broker does with an `MqttBus`, and the
promises the bus keeps there.

The broker itself, a `mosquitto` on a port of its own, and the `broker`
fixture come from `rails49_testing.broker`, which `tests/conftest.py` loads.
Here rather than in `tests/harness.py`, which is the in-process assembly and
nothing else: the apps that come up alone against a broker (ADR-0059,
decision 5) each want the same helpers.
"""

import time
from collections.abc import Callable, Iterator
from typing import Protocol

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


def passed_on(writer: MqttBus, reader: MqttBus) -> None:
    """Return once all that `writer` has published is waiting for `reader` to
    drain, where it subscribes to it.

    `subscribe` returns once the broker has taken what its client sent before
    and the client holds what the broker sent it before. Nothing is published
    on this topic."""
    for bus in (writer, reader):
        bus.subscribe("test/passed_on", lambda topic, payload: None)


def picture(broker: Broker) -> dict[str, Payload]:
    """Everything the broker holds, as a client that connects now is handed
    it: the whole retained state of the railroad, which is what a page opened
    after the reload reads (ADR-0032)."""
    late = MqttBus(port=broker.port)
    assert late.wait_connected(), "the witness never reached the broker"
    late.subscribe("tc49/#", lambda topic, payload: None)
    held = late.last_values
    late.close()
    return held


def taken_off(bus: MqttBus, broker: Broker, topic: str) -> None:
    """Clear the row on `topic`, and wait until the broker holds none."""
    bus.clear(topic)
    assert until(lambda: topic not in picture(broker)), f"{topic} is still held"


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


class Held:
    """`time` as an app's module reads it, with `monotonic` standing until a
    test moves it."""

    localtime = staticmethod(time.localtime)

    def __init__(self) -> None:
        self.now = 100.0

    def monotonic(self) -> float:
        return self.now


class Waited(Protocol):
    """What an app's loop waits on once a turn: its bus, or its stop."""

    def wait(self, timeout_s: float, /) -> bool: ...


class Turns:
    """The turns of an app's loop, counted by its waits on `waited`."""

    def __init__(self, waited: Waited, monkeypatch: pytest.MonkeyPatch) -> None:
        self._waits = 0
        wait = waited.wait

        def counted(timeout_s: float) -> bool:
            self._waits += 1
            return wait(timeout_s)

        monkeypatch.setattr(waited, "wait", counted)

    def whole(self) -> None:
        """Return once the loop has made a turn that began after this call."""
        # The turn that the first of the two waits ends may have begun before.
        waits = self._waits
        assert until(lambda: self._waits >= waits + 2), "the loop does not turn"


def says_it_each_second(
    app: MqttBus,
    witness: MqttBus,
    said: Callable[[], list[Payload]],
    turns: Turns,
    held: Held,
) -> None:
    """An app that has said something once says it again when a second of its
    clock has passed and not before, with its loop turning. `said` is what
    `witness` has heard of it."""

    def heard() -> int:
        turns.whole()
        passed_on(app, witness)
        witness.drain()
        return len(said())

    for count in (1, 2, 3):
        assert heard() == count, "said again while the clock stood"
        held.now += 0.5
        assert heard() == count, "said again within the second"
        held.now += 0.5
        assert heard() == count + 1, "not said once the second was over"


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
