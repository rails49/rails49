"""Tests of `MqttBus` against a real broker, one per test."""

import json
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from paho.mqtt import client as paho
from paho.mqtt.enums import CallbackAPIVersion
from rails49_testing.broker import Broker, until

from bus.bus import Bus, Payload
from bus.mqtt import BrokerLost, MqttBus, address
from tests.brokers import drained

POWER = "tc49/layout/state/power"
SENSOR = "tc49/layout/sensor"
ALLOCATION = "tc49/dispatch/state/allocation"


@pytest.fixture
def raw(broker: Broker) -> Iterator[paho.Client]:
    """A client that is not ours, as any other participant may be."""
    client = paho.Client(CallbackAPIVersion.VERSION2, protocol=paho.MQTTv311)
    client.connect("127.0.0.1", broker.port)
    client.loop_start()
    assert until(client.is_connected), "raw client never reached the broker"
    try:
        yield client
    finally:
        client.disconnect()
        client.loop_stop()


@pytest.fixture
def saving(broker: Broker, tmp_path: Path) -> Iterator[Callable[[], MqttBus]]:
    """Makes clients that keep their saved copies in one directory, as the apps
    on one box do."""
    saved = _saved(tmp_path)
    saved.mkdir()
    made: list[MqttBus] = []

    def make() -> MqttBus:
        bus = MqttBus(port=broker.port, saved=saved)
        assert bus.wait_connected(), "client never reached the broker"
        made.append(bus)
        return bus

    try:
        yield make
    finally:
        for bus in made:
            bus.close()


@pytest.fixture
def retries_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """No client waits its seconds between two tries to connect."""

    def at_once(client: paho.Client) -> None: ...

    monkeypatch.setattr(paho.Client, "_reconnect_wait", at_once)


def _saved(tmp_path: Path) -> Path:
    return tmp_path / "saved"


def _restarted(broker: Broker) -> None:
    """The broker comes back holding nothing: it keeps no persistence."""
    broker.stop()
    broker.start()


def _through(writer: MqttBus, witness: MqttBus, topic: str, payload: Payload) -> None:
    """Publish, and return once the broker has passed it on, so that a
    subscription made next is late."""
    heard: list[Payload] = []
    witness.subscribe(topic, lambda topic, payload: heard.append(payload))
    writer.publish(topic, payload)
    assert drained(witness, lambda: len(heard) == 1), f"nothing reached {topic}"


def _waiting(bus: MqttBus) -> list[bool]:
    """What a wait of a minute on `bus` returns, once it has ended."""
    ended: list[bool] = []
    threading.Thread(target=lambda: ended.append(bus.wait(60.0)), daemon=True).start()
    return ended


def test_the_binding_is_a_bus(buses: Callable[[], MqttBus]) -> None:
    """The annotation is the test: Pyright checks that `MqttBus` is a `Bus`."""
    bus: Bus = buses()

    assert bus.last_values == {}


def test_state_published_before_a_subscriber_reaches_it(
    buses: Callable[[], MqttBus],
) -> None:
    writer, witness, reader = buses(), buses(), buses()
    _through(writer, witness, POWER, {"power": "on"})

    seen: list[Payload] = []
    reader.subscribe(POWER, lambda topic, payload: seen.append(payload))

    assert drained(reader, lambda: len(seen) == 1)
    assert seen[0]["power"] == "on"


def test_event_published_before_a_subscriber_does_not(
    buses: Callable[[], MqttBus],
) -> None:
    writer, witness, reader = buses(), buses(), buses()
    _through(writer, witness, SENSOR, {"addr": "a.A"})

    seen: list[str] = []
    reader.subscribe("tc49/#", lambda topic, payload: seen.append(payload["addr"]))
    # Behind what the broker sent for the subscription.
    writer.publish(SENSOR, {"addr": "b.A"})

    assert drained(reader, lambda: "b.A" in seen)
    assert seen == ["b.A"]


def test_a_handler_runs_on_the_thread_thatdrained(
    buses: Callable[[], MqttBus],
) -> None:
    writer, reader = buses(), buses()
    threads: list[threading.Thread] = []
    reader.subscribe(
        POWER, lambda topic, payload: threads.append(threading.current_thread())
    )

    writer.publish(POWER, {"power": "off"})
    # The value has reached the client, and no handler has run.
    assert until(lambda: POWER in reader.last_values)
    assert threads == []

    drainer = threading.Thread(target=reader.drain)
    drainer.start()
    drainer.join()

    assert threads == [drainer]


def test_a_state_payload_is_stamped_from_wall_time(
    buses: Callable[[], MqttBus],
) -> None:
    writer, reader = buses(), buses()
    seen: list[Payload] = []
    reader.subscribe(POWER, lambda topic, payload: seen.append(payload))

    before = time.time()
    writer.publish(POWER, {"at": 1.0, "power": "on"})
    assert drained(reader, lambda: len(seen) == 1)

    assert before <= seen[0]["at"] <= time.time()
    assert list(seen[0]) == ["at", "power"]


def test_an_event_payload_is_not_stamped(buses: Callable[[], MqttBus]) -> None:
    writer, reader = buses(), buses()
    seen: list[Payload] = []
    reader.subscribe(SENSOR, lambda topic, payload: seen.append(payload))

    writer.publish(SENSOR, {"addr": "a.A"})
    assert drained(reader, lambda: len(seen) == 1)
    assert seen[0] == {"addr": "a.A"}


def test_filters_deliver_as_the_bus_matches(buses: Callable[[], MqttBus]) -> None:
    writer, reader = buses(), buses()
    seen: dict[str, list[str]] = {"exact": [], "plus": [], "hash": []}
    reader.subscribe(SENSOR, lambda topic, payload: seen["exact"].append(topic))
    reader.subscribe("tc49/layout/+", lambda topic, payload: seen["plus"].append(topic))
    reader.subscribe(
        "tc49/dispatch/#", lambda topic, payload: seen["hash"].append(topic)
    )

    writer.publish(SENSOR, {"addr": "a.A"})
    writer.publish("tc49/dispatch/request_completed", {"id": "r-1"})

    assert drained(reader, lambda: all(len(one) == 1 for one in seen.values()))
    assert seen["exact"] == [SENSOR]
    assert seen["plus"] == [SENSOR]
    assert seen["hash"] == ["tc49/dispatch/request_completed"]


def test_an_invalid_filter_is_refused(buses: Callable[[], MqttBus]) -> None:
    bus = buses()
    with pytest.raises(ValueError):
        bus.subscribe("tc49/layout/dispatch#", lambda topic, payload: None)


def test_last_values_holds_the_state_topics_heard(
    buses: Callable[[], MqttBus],
) -> None:
    writer, reader = buses(), buses()
    heard: list[str] = []
    reader.subscribe("tc49/#", lambda topic, payload: heard.append(topic))
    writer.publish(POWER, {"power": "on"})
    writer.publish(SENSOR, {"addr": "a.A"})

    assert drained(reader, lambda: heard == [POWER, SENSOR])

    assert list(reader.last_values) == [POWER]
    assert reader.last_values[POWER]["power"] == "on"
    assert list(writer.last_values) == [POWER]


def test_an_unreadable_payload_is_dropped(
    buses: Callable[[], MqttBus], raw: paho.Client
) -> None:
    reader = buses()
    seen: list[Payload] = []
    reader.subscribe("tc49/#", lambda topic, payload: seen.append(payload))

    raw.publish(SENSOR, b"{not json", qos=0)
    raw.publish(SENSOR, b'{"addr": "a.A"}', qos=0)

    assert drained(reader, lambda: seen != [])
    assert seen == [{"addr": "a.A"}]


def test_a_cleared_retained_value_leaves_the_picture(
    buses: Callable[[], MqttBus], raw: paho.Client
) -> None:
    writer, reader = buses(), buses()
    writer.publish(POWER, {"power": "on"})
    reader.subscribe(POWER, lambda topic, payload: None)
    assert until(lambda: POWER in reader.last_values)

    raw.publish(POWER, b"", qos=0, retain=True)

    assert until(lambda: POWER not in reader.last_values)


def test_clearing_takes_the_row_off_the_broker(
    buses: Callable[[], MqttBus], broker: Broker
) -> None:
    writer, witness = buses(), buses()
    witness.subscribe("tc49/#", lambda topic, payload: None)
    writer.publish(POWER, {"power": "on"})
    assert until(lambda: POWER in witness.last_values)

    writer.clear(POWER)
    assert POWER not in writer.last_values
    assert until(lambda: POWER not in witness.last_values)

    late = buses()
    late.subscribe("tc49/#", lambda topic, payload: None)
    assert POWER not in late.last_values, "the broker still holds the row"


def test_an_event_topic_has_nothing_to_clear(buses: Callable[[], MqttBus]) -> None:
    with pytest.raises(ValueError):
        buses().clear(SENSOR)


def test_forgetting_drops_the_subscriptions_at_the_broker_too(
    buses: Callable[[], MqttBus],
) -> None:
    writer, reader = buses(), buses()
    heard: list[str] = []
    reader.subscribe("tc49/#", lambda topic, payload: heard.append(topic))
    writer.publish(SENSOR, {"addr": "yard_w.A"})
    assert drained(reader, lambda: heard == [SENSOR])

    reader.forget()
    # `subscribe` returns once the broker has taken what its client sent before.
    reader.subscribe(ALLOCATION, lambda topic, payload: None)
    writer.publish(SENSOR, {"addr": "yard_e.A"})
    writer.publish(POWER, {"power": "on"})
    writer.subscribe(ALLOCATION, lambda topic, payload: None)

    # The broker sends its retained values again to whatever subscribes next.
    again: list[str] = []
    reader.subscribe("tc49/#", lambda topic, payload: again.append(topic))
    reader.drain()

    assert again == [POWER], "the broker still sent for a forgotten filter"
    assert heard == [SENSOR], "a forgotten filter still delivered"


def test_a_wait_ends_when_a_message_arrives(buses: Callable[[], MqttBus]) -> None:
    writer, reader = buses(), buses()
    reader.subscribe(SENSOR, lambda topic, payload: None)
    assert reader.wait(0) is False
    ended = _waiting(reader)

    writer.publish(SENSOR, {"addr": "a.A"})

    assert until(lambda: ended == [True])


def test_a_wait_with_nothing_arriving_ends_with_its_timeout(
    buses: Callable[[], MqttBus],
) -> None:
    reader = buses()
    reader.subscribe(SENSOR, lambda topic, payload: None)

    assert reader.wait(0) is False


def test_a_wait_on_a_message_already_queued_ends_at_once(
    buses: Callable[[], MqttBus],
) -> None:
    writer, reader = buses(), buses()
    reader.subscribe(SENSOR, lambda topic, payload: None)
    writer.publish(SENSOR, {"addr": "a.A"})
    assert reader.wait(5.0)

    ended = _waiting(reader)

    assert until(lambda: ended == [True])


def test_after_a_drain_a_wait_blocks_again(buses: Callable[[], MqttBus]) -> None:
    writer, reader = buses(), buses()
    heard: list[str] = []
    reader.subscribe(SENSOR, lambda topic, payload: heard.append(payload["addr"]))
    writer.publish(SENSOR, {"addr": "a.A"})
    assert drained(reader, lambda: heard == ["a.A"])

    assert reader.wait(0) is False

    writer.publish(SENSOR, {"addr": "b.A"})
    assert reader.wait(5.0) is True


def test_after_a_forget_a_message_queued_before_it_does_not_end_a_wait(
    buses: Callable[[], MqttBus],
) -> None:
    writer, reader = buses(), buses()
    reader.subscribe(SENSOR, lambda topic, payload: None)
    writer.publish(SENSOR, {"addr": "a.A"})
    assert reader.wait(5.0)

    reader.forget()

    assert reader.wait(0) is False


def test_the_payload_on_the_wire_is_json(
    buses: Callable[[], MqttBus], raw: paho.Client
) -> None:
    bus = buses()
    wire: list[bytes] = []
    raw.on_message = lambda client, userdata, message: wire.append(message.payload)

    bus.publish(POWER, {"power": "on"})
    # Retained, so it does not matter when this subscription lands.
    raw.subscribe(POWER, qos=0)

    assert until(lambda: len(wire) == 1)
    sent = json.loads(wire[0])
    assert sent["power"] == "on"
    assert isinstance(sent["at"], float)


def test_a_text_on_the_wire_is_its_utf8_retained(
    buses: Callable[[], MqttBus], raw: paho.Client
) -> None:
    bus = buses()
    text = "tc49/ui/state/text/track-A"
    wire: list[bytes] = []
    raw.on_message = lambda client, userdata, message: wire.append(message.payload)

    bus.publish_text(text, "A \x1b[32mon\x1b[0m ⇄")
    # Subscribed after the publish: what arrives is the retained value.
    raw.subscribe(text, qos=0)

    assert until(lambda: len(wire) == 1)
    assert wire[0] == "A \x1b[32mon\x1b[0m ⇄".encode()
    assert text not in bus.last_values


@pytest.mark.usefixtures("retries_at_once")
def test_a_lost_connection_is_said_and_retried(
    broker: Broker, buses: Callable[[], MqttBus], capsys: pytest.CaptureFixture[str]
) -> None:
    bus = buses()
    bus.subscribe(POWER, lambda topic, payload: None)

    broker.stop()
    assert until(lambda: not bus.connected)
    assert "lost" in capsys.readouterr().err

    broker.start()
    assert bus.wait_connected(timeout=30.0)


@pytest.mark.usefixtures("retries_at_once")
def test_an_app_that_does_not_rejoin_ends_at_the_next_drain(broker: Broker) -> None:
    bus = MqttBus(port=broker.port, rejoin=False)
    try:
        assert bus.wait_connected()
        bus.drain()

        broker.stop()
        assert until(lambda: not bus.connected)
        broker.start()

        with pytest.raises(BrokerLost) as lost:
            bus.drain()
        assert lost.value.code != 0
    finally:
        bus.close()


def test_an_app_that_does_not_rejoin_still_waits_for_its_first_broker(
    broker: Broker, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused, again = threading.Event(), threading.Event()

    def wait(client: paho.Client) -> None:
        """In place of the seconds between two tries to connect."""
        refused.set()
        again.wait(30.0)

    monkeypatch.setattr(paho.Client, "_reconnect_wait", wait)
    broker.stop()
    bus = MqttBus(port=broker.port, rejoin=False)
    try:
        assert refused.wait(5.0), "it never tried to connect"
        bus.drain()
        broker.start()
        again.set()
        assert bus.wait_connected()
        bus.drain()
    finally:
        again.set()
        bus.close()


def test_a_broker_address_is_a_host_and_a_port() -> None:
    assert address("broker:1883") == ("broker", 1883)


def test_an_ipv6_broker_address_keeps_its_colons_and_loses_its_brackets() -> None:
    assert address("[::1]:1883") == ("::1", 1883)


@pytest.mark.parametrize("written", ("broker", "broker:", ":1883", "broker:mqtt"))
def test_an_address_that_is_not_one_is_refused_in_words(written: str) -> None:
    with pytest.raises(ValueError, match="<host>:<port>"):
        address(written)


@pytest.mark.parametrize("topic", (ALLOCATION, "tc49/schedule/state/facing"))
def test_a_saved_row_comes_back_after_the_broker_restarts(
    saving: Callable[[], MqttBus], broker: Broker, topic: str
) -> None:
    writer = saving()
    writer.publish(topic, {"trains": {"ic": "yard_w"}})
    writer.close()
    _restarted(broker)

    reader = saving()

    assert reader.last_values[topic]["trains"] == {"ic": "yard_w"}


def test_the_brokers_row_wins_over_the_saved_copy(
    saving: Callable[[], MqttBus], buses: Callable[[], MqttBus]
) -> None:
    # Each publish waited for in turn, so the broker ends on the second.
    witness = buses()
    heard: list[Payload] = []
    witness.subscribe(ALLOCATION, lambda topic, payload: heard.append(payload))
    saving().publish(ALLOCATION, {"trains": {"ic": "yard_w"}})
    assert drained(
        witness, lambda: [one["trains"] for one in heard[-1:]] == [{"ic": "yard_w"}]
    )
    # Published by a client that keeps no copy, so the copy still says yard_w.
    buses().publish(ALLOCATION, {"trains": {"ic": "yard_e"}})
    assert drained(witness, lambda: heard[-1]["trains"] == {"ic": "yard_e"})

    reader = saving()
    reader.subscribe(ALLOCATION, lambda topic, payload: None)

    assert until(lambda: reader.last_values[ALLOCATION]["trains"] == {"ic": "yard_e"})


def test_a_cleared_row_does_not_come_back_after_the_broker_restarts(
    saving: Callable[[], MqttBus], broker: Broker
) -> None:
    writer = saving()
    writer.publish(ALLOCATION, {"trains": {"ic": "yard_w"}})
    writer.clear(ALLOCATION)
    writer.close()
    _restarted(broker)

    reader = saving()
    reader.subscribe("tc49/#", lambda topic, payload: None)

    assert ALLOCATION not in reader.last_values


def test_a_row_not_in_the_list_is_not_saved(
    saving: Callable[[], MqttBus], tmp_path: Path
) -> None:
    saving().publish(POWER, {"power": "on"})

    assert list(_saved(tmp_path).iterdir()) == []


def test_an_unreadable_saved_copy_is_no_value_and_said(
    saving: Callable[[], MqttBus],
    broker: Broker,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    writer = saving()
    writer.publish(ALLOCATION, {"trains": {"ic": "yard_w"}})
    writer.close()
    _restarted(broker)
    for copy in _saved(tmp_path).iterdir():
        copy.write_text("{not json")

    reader = saving()

    assert ALLOCATION not in reader.last_values
    assert ALLOCATION in capsys.readouterr().err


def test_a_saved_copy_that_cannot_be_read_is_no_value_and_said(
    saving: Callable[[], MqttBus],
    broker: Broker,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    writer = saving()
    writer.publish(ALLOCATION, {"trains": {"ic": "yard_w"}})
    writer.close()
    _restarted(broker)
    for copy in _saved(tmp_path).iterdir():
        copy.unlink()
        copy.mkdir()

    reader = saving()

    assert ALLOCATION not in reader.last_values
    assert ALLOCATION in capsys.readouterr().err


def test_a_copy_that_cannot_be_written_is_said_and_the_row_still_published(
    broker: Broker,
    buses: Callable[[], MqttBus],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    writer = MqttBus(port=broker.port, saved=tmp_path / "missing")
    assert writer.wait_connected(), "client never reached the broker"
    try:
        _through(writer, buses(), ALLOCATION, {"trains": {"ic": "yard_w"}})
    finally:
        writer.close()

    assert ALLOCATION in capsys.readouterr().err


def test_a_copy_that_cannot_be_deleted_is_said_and_the_row_still_cleared(
    broker: Broker,
    buses: Callable[[], MqttBus],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # A file where the directory should be: nothing in it can be deleted.
    saved = tmp_path / "saved"
    saved.write_text("")
    witness = buses()
    writer = MqttBus(port=broker.port, saved=saved)
    assert writer.wait_connected(), "client never reached the broker"
    try:
        _through(writer, witness, ALLOCATION, {"trains": {"ic": "yard_w"}})
        capsys.readouterr()
        writer.clear(ALLOCATION)
    finally:
        writer.close()

    assert drained(witness, lambda: ALLOCATION not in witness.last_values)
    assert ALLOCATION in capsys.readouterr().err


def test_a_binding_given_no_directory_reads_no_saved_copy(
    saving: Callable[[], MqttBus], buses: Callable[[], MqttBus], broker: Broker
) -> None:
    writer = saving()
    writer.publish(ALLOCATION, {"trains": {"ic": "yard_w"}})
    writer.close()
    _restarted(broker)

    reader = buses()
    reader.subscribe("tc49/#", lambda topic, payload: None)

    assert reader.last_values == {}
