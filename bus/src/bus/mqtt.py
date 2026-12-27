"""The MQTT binding of the bus, which the deployed apps run on (BUS.md).

The client's network thread records and queues what arrives. `drain()` runs the
handlers on the caller's thread, so an app keeps a single thread.
"""

import json
import os
import secrets
import sys
import threading
import time
from collections import deque
from pathlib import Path

from paho.mqtt import client as paho
from paho.mqtt.enums import CallbackAPIVersion, MQTTErrorCode
from paho.mqtt.properties import Properties
from paho.mqtt.reasoncodes import ReasonCode

from bus.bus import Handler, Payload, matches, stamped, validate_filter
from bus.inventory import is_state_topic

_Subscription = tuple[str, Handler]

QOS = 0
"""At QoS 0 the client drops what it cannot send. A higher QoS would hold it and
apply it late, on the reconnect (control's ADR-0050)."""

SAVED = ("tc49/dispatch/state/allocation", "tc49/schedule/state/facing")
"""The rows a binding given a directory keeps a copy of. No speed is saved: the
railroad comes up at rest (control's ADR-0054)."""

BROKER_EXAMPLE = "127.0.0.1:1883"


class BrokerLost(SystemExit):
    """Raised by `drain` on a client that does not rejoin. A `SystemExit`, so the
    process ends non-zero with the message on stderr."""


def address(text: str) -> tuple[str, int]:
    """The host and port of `<host>:<port>`. The brackets of an IPv6 host come
    off, because `getaddrinfo` refuses them.

    Raises `ValueError` with a sentence for the person who typed it. Not for
    use as an `argparse` type, which would print the value and not the sentence.
    """
    host, _, port = text.rpartition(":")
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    if not host or not port.isdigit():
        raise ValueError(
            f"'{text}' is not a broker address — write it <host>:<port>,"
            f" e.g. {BROKER_EXAMPLE}"
        )
    return host, int(port)


class MqttBus:
    """Connects in the background from construction, whether or not the broker
    is there yet. An app waits on `wait_connected` before it publishes its
    opening rows, because a publish before the connection lands is dropped.

    `rejoin=False` is for an app that owns retained rows. A broker that
    restarted has lost them, and the app publishes a row only when its value
    moves, so a rejoined app would leave them missing (#1210). Once a
    connection that landed is lost, the next `drain` raises `BrokerLost`.

    `saved` is the directory that holds the copies of the `SAVED` rows, and
    `None` saves nothing. A copy that cannot be read, written or deleted is
    said on stderr, and the binding carries on without it.
    """

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 1883,
        client_id: str = "",
        keepalive: int = 60,
        rejoin: bool = True,
        saved: Path | None = None,
    ) -> None:
        self._where = f"{host}:{port}"
        self._saved = saved
        self._rejoin = rejoin
        self._lost = False
        # Held for whatever the network thread shares with the caller's: the
        # subscriptions, the queue and `last_values`.
        self._lock = threading.Lock()
        self._subscriptions: list[_Subscription] = []
        self._queue: deque[tuple[str, Payload]] = deque()
        self._waiting = threading.Event()
        self._last_values: dict[str, Payload] = self._read_saved()
        # What the broker has answered `subscribe` with: the ids of the
        # subscriptions acknowledged, and the markers that are back.
        self._answers: set[int | bytes] = set()
        self._answered = threading.Condition()
        self._losses = 0
        # The broker does not tell a client the id it gives one that has none,
        # and two clients on one marker topic would end each other's waits.
        client_id = client_id or secrets.token_hex(8)
        self._marker_topic = f"bus/marker/{client_id}"
        self._client = paho.Client(
            CallbackAPIVersion.VERSION2,
            client_id=client_id,
            protocol=paho.MQTTv311,
        )
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message
        self._client.on_subscribe = self._on_subscribe
        self._client.reconnect_delay_set(min_delay=1, max_delay=30)
        self._client.connect_async(host, port, keepalive)
        self._client.loop_start()

    @property
    def connected(self) -> bool:
        return self._client.is_connected()

    def wait_connected(self, timeout: float = 5.0) -> bool:
        """Whether the connection landed within `timeout` seconds."""
        deadline = time.monotonic() + timeout
        while not self.connected and time.monotonic() < deadline:
            time.sleep(0.01)
        return self.connected

    @property
    def last_values(self) -> dict[str, Payload]:
        """The latest value of each state topic this client has published or
        heard, and a saved copy until either replaces it. The kept rows the
        broker sent for a filter are here once `subscribe` has returned. QoS 0
        does not promise each of them."""
        with self._lock:
            return dict(self._last_values)

    def subscribe(self, topic_filter: str, handler: Handler) -> None:
        """Returns after the kept rows the broker sent for the filter. They are
        in `last_values`, and an event published next is not missed. QoS 0 does
        not promise each kept row: one the broker drops is missed.

        The wait ends when a marker the client sends itself is back. It has no
        time limit: a marker the broker drops leaves the caller waiting until
        the connection is lost. While disconnected `subscribe` returns at once,
        and the filter is subscribed when the connection lands.

        A second handler on a filter has the broker send the filter's retained
        values again, to the first handler too.
        """
        validate_filter(topic_filter)
        with self._lock:
            self._subscriptions.append((topic_filter, handler))
        # Read before `connected`, so that a connection lost after it said yes
        # ends the wait.
        losses = self._losses
        if self.connected:
            self._subscribe_and_wait(topic_filter, losses)

    def publish(self, topic: str, payload: Payload) -> None:
        """Raises where the payload does not encode as JSON."""
        retain = is_state_topic(topic)
        if retain:
            payload = stamped(payload, time.time())
            with self._lock:
                self._last_values[topic] = payload
        text = json.dumps(payload)
        self._write_saved(topic, text)
        self._client.publish(topic, text, qos=QOS, retain=retain)

    def publish_text(self, topic: str, text: str) -> None:
        self._client.publish(
            topic, text.encode(), qos=QOS, retain=is_state_topic(topic)
        )

    def clear(self, topic: str) -> None:
        """Publishes an empty retained payload, which takes the row off the
        broker. The local value goes at once, not on the echo. Raises
        `ValueError` on an event topic."""
        if not is_state_topic(topic):
            raise ValueError(f"nothing is retained on {topic!r}")
        with self._lock:
            self._last_values.pop(topic, None)
        path = self._saved_file(topic)
        if path is not None:
            try:
                path.unlink(missing_ok=True)
            except OSError as error:
                self._say(f"saved copy of {topic} not deleted: {error}")
        self._client.publish(topic, b"", qos=QOS, retain=True)

    def forget(self) -> None:
        """Drops every subscription, at the broker too, and every message not
        yet drained. `last_values` is kept."""
        with self._lock:
            filters = list(dict.fromkeys(one for one, _ in self._subscriptions))
            self._subscriptions.clear()
            self._queue.clear()
            self._waiting.clear()
        for topic_filter in filters:
            self._client.unsubscribe(topic_filter)

    def drain(self) -> None:
        """Delivers what is waiting when it starts, and nothing that arrives
        meanwhile. What a handler publishes comes back through the broker, so a
        later `drain` delivers it.

        Raises `BrokerLost`, before delivering anything, once a client that
        does not rejoin has lost its connection.
        """
        if self._lost:
            raise BrokerLost(f"mqtt: connection to {self._where} lost, exiting")
        with self._lock:
            waiting = list(self._queue)
            self._queue.clear()
            self._waiting.clear()
            subscriptions = list(self._subscriptions)
        for topic, payload in waiting:
            for topic_filter, handler in subscriptions:
                if matches(topic_filter, topic):
                    handler(topic, payload)

    def wait(self, timeout_s: float) -> bool:
        """Whether a message is waiting for `drain`. Blocks until one is, or
        until `timeout_s` has passed."""
        return self._waiting.wait(timeout_s)

    def close(self) -> None:
        self._client.disconnect()
        self._client.loop_stop()

    def _subscribe_and_wait(self, topic_filter: str, losses: int) -> None:
        """Never call this on the network thread, which is what reads the
        answers."""
        code, mid = self._client.subscribe(topic_filter, qos=QOS)
        if code != MQTTErrorCode.MQTT_ERR_SUCCESS or mid is None:
            self._say(f"subscription to {topic_filter} refused: {code}")
            return
        # Not before the acknowledgement: `connected` is true before
        # `_on_connect` has subscribed the marker's topic.
        if not self._wait_answer(mid, losses):
            return
        # Mosquitto sends the marker behind the rows. MQTT promises an order
        # only within one topic.
        marker = str(mid).encode()
        self._client.publish(self._marker_topic, marker, qos=QOS)
        self._wait_answer(marker, losses)

    def _wait_answer(self, answer: int | bytes, losses: int) -> bool:
        """Whether `answer` came. Blocks until it does, or until more
        connections than `losses` have been lost."""
        with self._answered:
            self._answered.wait_for(
                lambda: answer in self._answers or self._losses != losses
            )
            came = answer in self._answers
            self._answers.discard(answer)
            return came

    def _add_answer(self, answer: int | bytes) -> None:
        with self._answered:
            self._answers.add(answer)
            self._answered.notify_all()

    def _on_subscribe(
        self,
        client: paho.Client,
        userdata: object,
        mid: int,
        reason_codes: list[ReasonCode],
        properties: Properties | None = None,
    ) -> None:
        self._add_answer(mid)

    def _on_connect(
        self,
        client: paho.Client,
        userdata: object,
        flags: paho.ConnectFlags,
        reason_code: ReasonCode,
        properties: Properties | None = None,
    ) -> None:
        if reason_code.is_failure:
            self._say(f"refused by {self._where}: {reason_code}")
            return
        # A reconnect starts a clean session, so every filter goes again.
        client.subscribe(self._marker_topic, qos=QOS)
        with self._lock:
            filters = list(dict.fromkeys(one for one, _ in self._subscriptions))
        for topic_filter in filters:
            client.subscribe(topic_filter, qos=QOS)

    def _on_disconnect(
        self,
        client: paho.Client,
        userdata: object,
        flags: paho.DisconnectFlags,
        reason_code: ReasonCode,
        properties: Properties | None = None,
    ) -> None:
        if reason_code.is_failure:
            if self._rejoin:
                self._say(f"connection to {self._where} lost: {reason_code}, retrying")
            else:
                self._lost = True
        with self._answered:
            self._losses += 1
            self._answered.notify_all()

    def _on_message(
        self, client: paho.Client, userdata: object, message: paho.MQTTMessage
    ) -> None:
        topic = message.topic
        if topic == self._marker_topic:
            self._add_answer(message.payload)
            return
        if not message.payload:
            # A retained value was cleared, so there is no value to deliver.
            with self._lock:
                self._last_values.pop(topic, None)
            return
        try:
            payload: Payload = json.loads(message.payload)
        except ValueError:
            # An exception here would end the network thread.
            self._say(f"unreadable payload on {topic}, dropped")
            return
        with self._lock:
            if is_state_topic(topic):
                self._last_values[topic] = payload
            self._queue.append((topic, payload))
            self._waiting.set()

    def _saved_file(self, topic: str) -> Path | None:
        """`None` for a row that is not saved."""
        if self._saved is None or topic not in SAVED:
            return None
        return self._saved / f"{topic.replace('/', '.')}.json"

    def _read_saved(self) -> dict[str, Payload]:
        values: dict[str, Payload] = {}
        for topic in SAVED:
            path = self._saved_file(topic)
            if path is None:
                continue
            try:
                values[topic] = json.loads(path.read_bytes())
            except FileNotFoundError:
                continue
            except (OSError, ValueError):
                self._say(f"unreadable saved copy of {topic}, dropped")
        return values

    def _write_saved(self, topic: str, text: str) -> None:
        """Written beside the copy and renamed over it, so a power cut leaves
        the old copy or the new one."""
        path = self._saved_file(topic)
        if path is None:
            return
        temporary = path.with_name(f"{path.name}.tmp")
        try:
            with temporary.open("w") as file:
                file.write(text)
                file.flush()
                os.fsync(file.fileno())
            temporary.replace(path)
        except OSError as error:
            self._say(f"saved copy of {topic} not written: {error}")

    def _say(self, what: str) -> None:
        print(f"mqtt: {what}", file=sys.stderr, flush=True)
