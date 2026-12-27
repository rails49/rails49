"""What `MqttBus.subscribe` waits for, on a client whose broker answers in the
order a test gives."""

import json
import threading
from collections import deque
from collections.abc import Callable
from itertools import count
from typing import Any

import pytest
from paho.mqtt import client as paho
from paho.mqtt.enums import MQTTErrorCode
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.reasoncodes import ReasonCode

from bus.bus import Payload, matches
from bus.mqtt import MqttBus

POWER = "tc49/layout/state/power"
ON = {"power": "on"}


class Client:
    """`paho.Client` and the broker behind it.

    The broker's answers come one at a time, each when the app next waits for
    one: to a subscription the acknowledgement and then the rows it keeps, and
    to a message the message itself, where its topic is subscribed.
    """

    def __init__(self) -> None:
        self.on_connect: Any = None
        self.on_disconnect: Any = None
        self.on_message: Any = None
        self.on_subscribe: Any = None
        self.kept: dict[str, Payload] = {}
        self.filters: set[str] = set()
        self.loses_at = ""
        """The call whose answer is a lost connection, `subscribe` or
        `publish`; or `is_connected`, where it is lost just after a yes."""
        self.due: deque[Callable[[], None]] = deque()
        self.last: Callable[[], None] = lambda: None
        """The answer that came last."""
        self._connected = False
        self._mids = count(1)

    def connects(self) -> None:
        """The connection lands, on a session that holds no subscription."""
        self._connected = True
        self.filters.clear()
        self.on_connect(self, None, None, ReasonCode(PacketTypes.CONNACK), None)

    def loses(self) -> None:
        self._connected = False
        self.due.clear()
        lost = ReasonCode(PacketTypes.DISCONNECT, "Unspecified error")
        self.on_disconnect(self, None, None, lost, None)

    def is_connected(self) -> bool:
        connected = self._connected
        if connected and self.loses_at == "is_connected":
            self.loses()
        return connected

    def subscribe(self, topic: str, qos: int) -> tuple[MQTTErrorCode, int]:
        mid = next(self._mids)
        if not self._connected:
            return MQTTErrorCode.MQTT_ERR_SUCCESS, mid  # Queued, and never sent.
        self.filters.add(topic)
        if self.loses_at == "subscribe":
            self.due.append(self.loses)
        self.due.append(lambda: self.on_subscribe(self, None, mid, [], None))
        for row, payload in self.kept.items():
            if matches(topic, row):
                self._send(row, json.dumps(payload).encode())
        return MQTTErrorCode.MQTT_ERR_SUCCESS, mid

    def unsubscribe(self, topic: str) -> None:
        self.filters.discard(topic)

    def publish(
        self, topic: str, payload: bytes, qos: int, retain: bool = False
    ) -> None:
        if self.loses_at == "publish":
            self.due.append(self.loses)
        if any(matches(one, topic) for one in self.filters):
            self._send(topic, payload)

    def answers(self) -> None:
        assert self.due, "the app waits for an answer that never comes"
        self.last = self.due.popleft()
        self.last()

    def _send(self, topic: str, payload: bytes) -> None:
        message = paho.MQTTMessage(topic=topic.encode())
        message.payload = payload
        self.due.append(lambda: self.on_message(self, None, message))

    def reconnect_delay_set(self, min_delay: int, max_delay: int) -> None: ...

    def connect_async(self, host: str, port: int, keepalive: int) -> None: ...

    def loop_start(self) -> None: ...


def made_on(monkeypatch: pytest.MonkeyPatch, *clients: Client) -> None:
    """The next `MqttBus`es are made on `clients`, in turn."""
    left = iter(clients)

    def make(*args: object, **kwargs: object) -> Client:
        return next(left)

    monkeypatch.setattr(paho, "Client", make)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Client:
    """The client the next `MqttBus` is made on. Each wait of the app brings
    the next answer. One with no answer due would never end, and fails."""
    made = Client()
    made_on(monkeypatch, made)

    def wait(condition: threading.Condition, timeout: float | None = None) -> bool:
        # Every `Condition.wait` comes here, `Event.wait` included, and one of 0
        # only looks.
        if timeout == 0:
            return False
        made.answers()
        return True

    monkeypatch.setattr(threading.Condition, "wait", wait)
    return made


def ignored(topic: str, payload: Payload) -> None: ...


def test_a_subscribe_returns_with_the_row_the_broker_keeps(client: Client) -> None:
    client.kept[POWER] = ON
    bus = MqttBus()
    client.connects()

    bus.subscribe(POWER, ignored)

    assert bus.last_values == {POWER: ON}


@pytest.mark.parametrize("rejoin", (True, False))
@pytest.mark.parametrize("loses_at", ("is_connected", "subscribe", "publish"))
def test_a_connection_lost_during_a_subscribe_ends_it(
    client: Client, loses_at: str, rejoin: bool
) -> None:
    bus = MqttBus(rejoin=rejoin)
    client.connects()
    client.loses_at = loses_at

    bus.subscribe(POWER, ignored)

    assert not bus.connected


def test_a_subscribe_with_no_connection_returns_and_is_made_when_it_lands(
    client: Client,
) -> None:
    bus = MqttBus()

    bus.subscribe(POWER, ignored)
    client.connects()

    assert POWER in client.filters


def test_a_subscribe_after_a_reconnect_returns_with_the_row(client: Client) -> None:
    client.kept[POWER] = ON
    bus = MqttBus()
    client.connects()
    client.loses()
    client.connects()

    bus.subscribe(POWER, ignored)

    assert bus.last_values == {POWER: ON}


def test_a_subscribe_after_a_forget_returns_with_the_row(client: Client) -> None:
    client.kept[POWER] = ON
    bus = MqttBus()
    client.connects()
    bus.subscribe("tc49/dispatch/#", ignored)
    bus.forget()

    bus.subscribe(POWER, ignored)

    assert bus.last_values == {POWER: ON}


def test_a_late_marker_of_an_earlier_subscribe_does_not_end_the_next(
    client: Client,
) -> None:
    client.kept[POWER] = ON
    bus = MqttBus()
    client.connects()
    bus.subscribe("tc49/dispatch/#", ignored)
    marker = client.last

    client.due.append(marker)
    bus.subscribe(POWER, ignored)

    assert bus.last_values == {POWER: ON}


def test_a_subscribe_hands_the_app_nothing_of_its_own(client: Client) -> None:
    heard: list[str] = []
    bus = MqttBus()
    client.connects()

    bus.subscribe("#", lambda topic, payload: heard.append(topic))

    assert bus.wait(0) is False
    bus.drain()
    assert heard == []
    assert bus.last_values == {}


def test_two_clients_given_no_id_share_no_topic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A marker of the one would end a subscribe of the other."""
    one, other = Client(), Client()
    made_on(monkeypatch, one, other)
    for client in (one, other):
        MqttBus()
        client.connects()

    assert (len(one.filters), len(other.filters)) == (1, 1)
    assert one.filters.isdisjoint(other.filters)
