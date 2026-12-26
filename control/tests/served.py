"""An app's `serve` run on the in-process bus, in the test's own thread: for a
test of what it does with a message that arrives while its loop runs."""

import threading
from collections.abc import Callable
from typing import cast

from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.mqtt import MqttBus

from tc49.bench.runner import railroad
from tc49.lib.documents import Documents
from tc49.lib.layout import Layout
from tc49.lib.roster import Roster
from tc49.store import AssetStore
from tests.harness import ASSETS

Serve = Callable[
    [MqttBus, Documents, str, threading.Event, float, float, Callable[[str], None]],
    None,
]


class _Bench(Documents):
    """The railroads in `bench/`, read without a server."""

    def __init__(self) -> None:
        super().__init__("http://unused")

    def layout(self, name: str) -> Layout:
        return railroad(AssetStore(ASSETS), name)[0]

    def roster(self, name: str, *, once: bool = False) -> Roster:
        return railroad(AssetStore(ASSETS), name)[1]


class _Turned(InProcessBus):
    """An in-process bus with the two waits `serve` takes from `MqttBus`.

    Every second `wait` publishes the next of `messages`, and the one after
    the last sets `stop`. The turn between two messages is for a rebuild: an
    app drops what is published before it is up again."""

    def __init__(
        self, messages: tuple[tuple[str, Payload], ...], stop: threading.Event
    ) -> None:
        super().__init__(Clock())
        self.heard: list[tuple[str, Payload]] = []
        self._turns: list[tuple[str, Payload] | None] = []
        for message in messages:
            self._turns += [message, None]
        self._stop = stop

    def publish(self, topic: str, payload: Payload) -> None:
        self.heard.append((topic, payload))
        super().publish(topic, payload)

    def wait_connected(self, timeout: float = 5.0) -> bool:
        return True

    def wait(self, timeout_s: float) -> bool:
        assert not self._stop.is_set(), "the app went on after its stop was set"
        if not self._turns:
            self._stop.set()
            return False
        message = self._turns.pop(0)
        if message is not None:
            self.publish(*message)
        return message is not None


def served(
    serve: Serve, name: str, *messages: tuple[str, Payload]
) -> list[tuple[str, Payload]]:
    """Everything published, `messages` included, while `serve` runs. It
    starts on railroad `name`, is sent `messages` one at a time while its loop
    runs, and is stopped once it has taken the last."""
    stop = threading.Event()
    bus = _Turned(messages, stop)
    serve(cast(MqttBus, bus), _Bench(), name, stop, 0.0, 0.0, lambda _line: None)
    return bus.heard
