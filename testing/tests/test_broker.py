"""A real mosquitto: started, stalled, killed and started again, and a
subscriber that hears it."""

import sys
import threading
from pathlib import Path

from paho.mqtt import client as paho
from paho.mqtt import publish
from paho.mqtt.enums import CallbackAPIVersion

from rails49_testing.broker import Broker, listening, until
from rails49_testing.subscriber import Subscriber


def send(broker: Broker, topic: str, payload: bytes, retain: bool = False) -> None:
    publish.single(  # pyright: ignore[reportUnknownMemberType]
        topic, payload, retain=retain, hostname="127.0.0.1", port=broker.port
    )


def test_a_broker_that_cannot_start_says_why_at_once(tmp_path: Path) -> None:
    binary = tmp_path / "mosquitto"
    binary.write_text("#!/bin/sh\necho the reason >&2\nexit 3\n")
    binary.chmod(0o755)
    broker = Broker(tmp_path, str(binary), clock=lambda: 0.0)
    said: list[str] = []

    def start() -> None:
        try:
            broker.start()
        except RuntimeError as failed:
            said.append(str(failed))

    # The clock stands, so `start` does not end on its limit of 10 s.
    threading.Thread(target=start, daemon=True).start()
    assert until(lambda: said != [], timeout=30)
    broker.stop()
    assert "exit code 3:\nthe reason" in said[0]


def test_a_broker_that_misses_the_first_sigterm_is_told_again(tmp_path: Path) -> None:
    binary = tmp_path / "mosquitto"
    binary.write_text(
        f"#!{sys.executable}\n"
        "import signal, socket, sys\n"
        "told = []\n"
        "def end(*_):\n"
        "    told.append(1)\n"
        "    if len(told) > 1: sys.exit()\n"
        "signal.signal(signal.SIGTERM, end)\n"
        "listening = socket.create_server(('127.0.0.1', int(sys.argv[2])))\n"
        "while True: listening.accept()\n"
    )
    binary.chmod(0o755)
    broker = Broker(tmp_path, str(binary))
    try:
        broker.start()
        broker.stop()
        assert broker.process is None
    finally:
        broker.kill()


def test_a_subscriber_hears_what_is_published(broker: Broker) -> None:
    subscriber = Subscriber(broker.port)
    try:
        send(broker, "a/b", b"hello")
        heard = subscriber.wait_for(lambda message: message.topic == "a/b")
        assert heard.payload == b"hello"
        assert subscriber.on("a/b") == [heard]
    finally:
        subscriber.close()


def test_a_stalled_broker_still_accepts_a_connection(broker: Broker) -> None:
    broker.stall()
    assert until(lambda: listening(broker.port))


def test_a_killed_broker_comes_back_on_its_port_holding_nothing(
    broker: Broker,
) -> None:
    port = broker.port
    send(broker, "kept/until/restart", b"retained", retain=True)
    broker.stall()
    broker.kill()
    assert not listening(port)

    broker.start()
    assert broker.port == port
    subscriber = Subscriber(port)
    try:
        send(broker, "after/restart", b"new")
        subscriber.wait_for(lambda message: message.topic == "after/restart")
        assert subscriber.on("kept/until/restart") == []
    finally:
        subscriber.close()


def test_a_client_tries_again_at_once(
    broker: Broker, tries_at_once: list[paho.Client]
) -> None:
    broker.stop()
    client = paho.Client(CallbackAPIVersion.VERSION2)
    client.connect_async("127.0.0.1", broker.port)
    client.loop_start()
    try:
        assert until(lambda: len(tries_at_once) >= 3)
        broker.start()
        assert until(client.is_connected)
    finally:
        client.disconnect()
        client.loop_stop()
    assert set(tries_at_once) == {client}
