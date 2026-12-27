"""What a suite against a real broker does with an `MqttBus`, and the
promises the bus keeps there.

The broker itself, a `mosquitto` on a port of its own, and the `broker`
fixture come from `rails49_testing.broker`, which `tests/conftest.py` loads.
Here rather than in `tests/harness.py`, which is the in-process assembly and
nothing else: the apps that come up alone against a broker (ADR-0059,
decision 5) each want the same helpers.
"""

from collections.abc import Callable, Iterator

import pytest
from bus.bus import Payload
from bus.mqtt import MqttBus
from rails49_testing.broker import Broker, until


def drained(bus: MqttBus, predicate: Callable[[], bool], timeout: float = 5.0) -> bool:
    """Drain until the test's condition holds, or give up. Draining is the
    only thing that delivers, so waiting for a delivery means draining."""

    def once() -> bool:
        bus.drain()
        return predicate()

    return until(once, timeout)


def passed_on(writer: MqttBus, reader: MqttBus) -> None:
    """Return once all that `writer` has published is waiting for `reader` to
    drain, where it subscribes to it. Nothing is published on this topic."""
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
