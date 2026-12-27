"""The publisher on the wire, against a real ``mosquitto``, on a fake result source and on the
real L1 loop; and its thread and connection, on the test connection."""

import json
import logging
import re
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fake_connection import FakeConnect, FakeConnection, Published
from fake_l1 import (
    TRACK,
    WIDTH,
    Clock,
    FakeChecks,
    FakeDetector,
    FakeScorer,
    FakeSource,
    UnstalledSettings,
    aligned,
    detection,
    picture,
    running,
    wait_for,
    write_archive,
)
from rails49_testing.broker import Broker, mosquitto, no_broker
from rails49_testing.ports import free_port
from rails49_testing.subscriber import Received, Subscriber

from occupancy_service.capture import Frame
from occupancy_service.l1 import L1Entry, L1Loop, L1Result
from occupancy_service.l1_changes import L1Change, L1Changes, L1Subscription
from occupancy_service.live_check import check
from occupancy_service.profile import ProfileError
from occupancy_service.publisher import Publisher, PublisherSettings, Sender, paho_connect
from occupancy_service.server import LiveServer, ServerSettings

CLEAR = L1Entry("clear")
OCCUPIED = L1Entry("occupied", confidence=0.93)
NO_FRAMES = L1Entry("unknown", reason="no frames")
OWN = "occupancy/archive-1/sensor/"
CONTROL = "tc49/layout/sensor"
OWN_L0 = "occupancy/archive-1/l0"
BLOCK_LENGTHS = "tc49/occupancy/state/block_lengths"
# A straight track along y = 200, beside TRACK.
SECOND_TRACK = {"nodes": [{"x": 0, "y": 200, "heading": 0}, {"x": WIDTH, "y": 200, "heading": 0}]}


class FakeResults:
    """A result source a test drives by hand. Its L1 changes are ``L1Loop``'s, from the same
    ``L1Changes``, with a new manifest at each new archive ``id``."""

    def __init__(self, l1: Mapping[str, L1Entry], archive_id: str = "archive-1") -> None:
        self.l1 = dict(l1)
        self.archive_id = archive_id
        self.frame: Frame | None = None
        self._lock = threading.Lock()  # Taken before the L1Changes lock, as L1Loop does.
        self._changes = L1Changes()
        self._manifest = object()
        self._changes.update(self.l1, self._manifest)

    def latest(self) -> L1Result:
        with self._lock:
            return L1Result(self.frame, dict(self.l1), {}, None, {}, self.archive_id)

    def subscribe(self) -> L1Subscription:
        with self._lock:
            return self._changes.subscribe()

    def show(self, l1: Mapping[str, L1Entry], archive_id: str = "archive-1") -> None:
        """Change the result, telling subscribers what ``L1Loop`` would."""
        with self._lock:
            if archive_id != self.archive_id:
                self._manifest = object()
            self.l1, self.archive_id = dict(l1), archive_id
            self._changes.update(self.l1, self._manifest)


@contextmanager
def a_broker(folder: Path) -> Iterator[Broker]:
    """A started ``Broker``, as the ``broker`` fixture of ``rails49_testing`` makes it."""
    binary = mosquitto()
    if binary is None:
        no_broker("no mosquitto installed")
    started = Broker(folder, binary)
    try:
        started.start()
        yield started
    finally:
        started.stop()


@pytest.fixture(scope="module")
def broker(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Broker]:
    """One broker for the tests that neither stop it, read its log nor have a message retained."""
    with a_broker(tmp_path_factory.mktemp("broker")) as shared:
        yield shared


@pytest.fixture
def fresh_broker(tmp_path: Path) -> Iterator[Broker]:
    """A broker of the test's own, for a test that stops it, reads its log or has a message
    retained, as the ``control`` profile's block lengths are."""
    with a_broker(tmp_path) as fresh:
        yield fresh


@contextmanager
def subscribed(broker: Broker) -> Iterator[Subscriber]:
    subscriber = Subscriber(broker.port)
    try:
        yield subscriber
    finally:
        subscriber.close()


def settings_for(broker: Broker, *profiles: str, **settings: Any) -> PublisherSettings:
    return PublisherSettings(
        host="127.0.0.1", port=broker.port, profiles=profiles or ("occupancy",), **settings
    )


@contextmanager
def publishing(
    source: Any, settings: PublisherSettings, clock: Callable[[], float] = time.monotonic
) -> Iterator[Publisher]:
    publisher = Publisher(settings, source, clock=clock)
    publisher.start()
    try:
        yield publisher
    finally:
        publisher.stop()


def profile_file(
    folder: Path,
    name: str = "fast",
    topic: str = "own/{sensor}",
    repeat: float = 0.1,
    occupied: str = '{ state = "occupied", confidence = "{confidence}" }',
    clear: str = '{ state = "clear" }',
    unknown: str = '{ state = "unknown", reason = "{reason}" }',
) -> str:
    """A profile that differs from the own-vocabulary one where a test needs it to."""
    path = folder / f"{name}.toml"
    path.write_text(f"""
topic = "{topic}"
repeat = {repeat}
[payload]
occupied = {occupied}
clear = {clear}
unknown = {unknown}
""")
    return str(path)


def payload(message: Received) -> Any:
    return json.loads(message.payload)


class Passes:
    """The passes of a publisher, each counted as its ``Sender.step`` ends."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._ended = 0
        step = Sender.step

        def counted(
            sender: Sender, changes: Sequence[L1Change], newest: L1Result, now: float
        ) -> None:
            step(sender, changes, newest, now)
            self._ended += 1

        monkeypatch.setattr(Sender, "step", counted)

    def whole(self) -> None:
        """Wait until a pass that began after this call has ended. The first to end may have begun
        before."""
        ended = self._ended
        wait_for(lambda: self._ended >= ended + 2)


@pytest.fixture
def passes(monkeypatch: pytest.MonkeyPatch) -> Passes:
    return Passes(monkeypatch)


def test_the_default_is_the_own_vocabulary_profile_only() -> None:
    assert PublisherSettings().profiles == ("occupancy",)


def test_a_bad_profile_stops_the_publisher_being_made(tmp_path: Path) -> None:
    with pytest.raises(ProfileError):
        Publisher(PublisherSettings(profiles=("nothing-here",)), FakeResults({}))


def test_two_profiles_may_not_share_a_name(tmp_path: Path) -> None:
    path = profile_file(tmp_path, name="control")
    with pytest.raises(ProfileError, match="control"):
        Publisher(PublisherSettings(profiles=("control", path)), FakeResults({}))


def test_own_vocabulary_topics_and_payloads(broker: Broker) -> None:
    source = FakeResults({"a": OCCUPIED, "b": CLEAR, "c": NO_FRAMES})
    with subscribed(broker) as subscriber, publishing(source, settings_for(broker)):
        wait_for(lambda: all(subscriber.on(OWN + id) for id in "abc"))
    assert payload(subscriber.on(OWN + "a")[0]) == {"state": "occupied", "confidence": 0.93}
    assert payload(subscriber.on(OWN + "b")[0]) == {"state": "clear"}
    assert payload(subscriber.on(OWN + "c")[0]) == {"state": "unknown", "reason": "no frames"}


def test_the_control_profile_has_exactly_its_keys_and_is_not_retained(
    fresh_broker: Broker,
) -> None:
    broker = fresh_broker
    source = FakeResults({"a": OCCUPIED, "b": CLEAR, "c": NO_FRAMES})
    with subscribed(broker) as subscriber, publishing(source, settings_for(broker, "control")):
        wait_for(lambda: {payload(m)["addr"] for m in subscriber.on(CONTROL)} == set("abc"))
        by_addr = {payload(message)["addr"]: payload(message) for message in subscriber.on(CONTROL)}
        assert by_addr == {
            "a": {"addr": "a", "occupancy": "occupied"},
            "b": {"addr": "b", "occupancy": "clear"},
            "c": {"addr": "c", "occupancy": "unknown", "reason": "no frames"},
        }
        # A broker marks a message retained only for one who subscribes after it.
        with subscribed(broker) as late:
            late.client.publish("test/marker")  # It comes back behind what is retained.
            late.wait_for(lambda m: m.topic == "test/marker")
            assert [message for message in late.on(CONTROL) if message.retain] == []


def retained_lengths(broker: Broker, live: Subscriber, lengths: Mapping[str, int]) -> Any:
    """Once ``lengths`` has gone out to ``live`` on the block lengths topic, what one who subscribes
    then is handed there, without its stamp."""
    live.wait_for(lambda m: m.topic == BLOCK_LENGTHS and payload(m)["lengths"] == lengths)
    with subscribed(broker) as late:
        message = late.wait_for(lambda m: m.topic == BLOCK_LENGTHS)
    assert message.retain
    body = payload(message)
    assert isinstance(body.pop("at"), float)
    return body


def test_the_control_profile_publishes_each_listed_blocks_length_retained(
    fresh_broker: Broker, tmp_path: Path
) -> None:
    """``Main`` lies on one track, 100 mm long. ``Cross`` has an end on each track, and the
    sensors ``Lone.A`` and ``Lone.B`` are no listed block."""
    sensors = {
        "Main.A": (60.0, 120.0),
        "Main.B": (160.0, 120.0),
        "Cross.A": (200.0, 120.0),
        "Cross.B": (200.0, 200.0),
        "Lone.A": (220.0, 120.0),
        "Lone.B": (300.0, 120.0),
    }
    archive = write_archive(
        tmp_path / "archive", sensors, blocks=["Main", "Cross"], tracks=[TRACK, SECOND_TRACK]
    )
    loop = L1Loop(UnstalledSettings(archive), FakeSource(), FakeScorer({}))
    with subscribed(fresh_broker) as live, publishing(loop, settings_for(fresh_broker, "control")):
        assert retained_lengths(fresh_broker, live, {"Main": 100}) == {"lengths": {"Main": 100}}


def test_another_archive_replaces_the_block_lengths_and_no_archive_has_none(
    fresh_broker: Broker, tmp_path: Path
) -> None:
    main = {"Main.A": (60.0, 120.0), "Main.B": (160.0, 120.0)}
    first = write_archive(tmp_path / "first", main, blocks=["Main"])
    other = {"Siding.A": (10.0, 120.0), "Siding.B": (260.0, 120.0)}
    second = write_archive(tmp_path / "second", other, blocks=["Siding"])
    loop = L1Loop(UnstalledSettings(first), FakeSource(), FakeScorer({}))
    with subscribed(fresh_broker) as live, publishing(loop, settings_for(fresh_broker, "control")):
        assert retained_lengths(fresh_broker, live, {"Main": 100}) == {"lengths": {"Main": 100}}
        loop.open(second)
        assert retained_lengths(fresh_broker, live, {"Siding": 250}) == {"lengths": {"Siding": 250}}
        loop.open(None)
        assert retained_lengths(fresh_broker, live, {}) == {"lengths": {}}


def test_every_sensor_is_unknown_at_startup_on_the_real_loop(
    broker: Broker, tmp_path: Path
) -> None:
    archive = write_archive(tmp_path / "archive", {"s1": (160.0, 120.0), "s2": (170.0, 120.0)})
    loop = L1Loop(UnstalledSettings(archive), FakeSource(), FakeScorer({}))
    with subscribed(broker) as subscriber, publishing(loop, settings_for(broker)):
        wait_for(lambda: subscriber.on(OWN + "s1") and subscriber.on(OWN + "s2"))
    for id in ("s1", "s2"):
        assert payload(subscriber.on(OWN + id)[0]) == {"state": "unknown", "reason": "no frames"}


def test_scoring_stalled_goes_out_when_results_stop_and_the_publisher_keeps_running(
    broker: Broker, tmp_path: Path
) -> None:
    archive = write_archive(tmp_path / "archive", {"s1": (160.0, 120.0)})
    clock = Clock()
    source = FakeSource(clock)
    settings = UnstalledSettings(archive, stalled_after=5)
    loop = L1Loop(settings, source, FakeScorer({"s1": 0.9}), clock=clock)
    path = profile_file(tmp_path, topic="own/{sensor}", repeat=0.1)
    with (
        running(loop),
        subscribed(broker) as subscriber,
        publishing(loop, settings_for(broker, path), clock),
    ):
        source.show()
        subscriber.wait_for(lambda m: payload(m)["state"] == "occupied")
        clock.now += 5.01  # No new frame from here, with the camera still fine.
        stalled = subscriber.wait_for(lambda m: payload(m).get("reason") == "scoring stalled")
        for _ in range(3):  # It keeps on repeating.
            count = len(subscriber.messages)
            clock.now += 0.1
            wait_for(lambda count=count: len(subscriber.messages) > count)
        assert payload(subscriber.messages[-1])["reason"] == "scoring stalled"
        source.show()
        subscriber.wait_for(lambda m: m.at > stalled.at and payload(m)["state"] == "occupied")


def test_every_profile_carries_a_drift_refusal_as_any_unknown(
    fresh_broker: Broker, tmp_path: Path
) -> None:
    broker = fresh_broker
    archive = write_archive(tmp_path / "archive", {"s1": (160.0, 120.0)})
    (archive / "first.png").write_bytes(picture())
    source = FakeSource()
    checks = FakeChecks()
    settings = UnstalledSettings(archive, drift_every=0.01)
    loop = L1Loop(settings, source, FakeScorer({"s1": 0.9}), make_drift_check=checks)
    with (
        running(loop),
        subscribed(broker) as subscriber,
        publishing(loop, settings_for(broker, "occupancy", "control")),
    ):
        source.show()
        subscriber.wait_for(lambda m: m.topic == f"{OWN}s1" and payload(m)["state"] == "occupied")
        checks.fit = aligned(error_px=100.0)
        own = subscriber.wait_for(
            lambda m: m.topic == f"{OWN}s1" and payload(m).get("reason") == "drift"
        )
        control = subscriber.wait_for(
            lambda m: m.topic == CONTROL and payload(m).get("reason") == "drift"
        )
    assert payload(own) == {"state": "unknown", "reason": "drift"}
    assert payload(control) == {"addr": "s1", "occupancy": "unknown", "reason": "drift"}


def test_a_restarted_broker_gets_every_sensor_with_no_restart_here(
    fresh_broker: Broker, tmp_path: Path, passes: Passes
) -> None:
    source = FakeResults({"a": CLEAR, "b": CLEAR})
    settings = settings_for(fresh_broker, profile_file(tmp_path, repeat=60), retry_every=0.01)
    clock = Clock()
    with publishing(source, settings, clock) as publisher:

        def sent_since(time: datetime) -> bool:
            last = publisher.last_messages()
            return all(id in last and last[id]["fast"].time > time for id in "ab")

        wait_for(lambda: sent_since(datetime.min.replace(tzinfo=UTC)))
        fresh_broker.stop()
        source.show({"a": OCCUPIED, "b": CLEAR})  # Lost with the broker, and not lost after it.
        passes.whole()
        down = datetime.now(UTC)
        fresh_broker.start()
        # The clock stands still, so no repeat comes: this is what the new connection carries.
        wait_for(lambda: sent_since(down))
        assert publisher.last_messages()["a"]["fast"].message["state"] == "occupied"
        with subscribed(fresh_broker) as after:
            clock.now += 60
            wait_for(lambda: after.on("own/a") and after.on("own/b"))
            assert payload(after.on("own/a")[-1])["state"] == "occupied"


def test_it_connects_to_a_broker_that_starts_later(
    fresh_broker: Broker, caplog: pytest.LogCaptureFixture
) -> None:
    fresh_broker.stop()
    settings = settings_for(fresh_broker, retry_every=0.01)
    clock = Clock()
    with publishing(FakeResults({"a": CLEAR}), settings, clock) as publisher:
        wait_for(lambda: "cannot reach" in caplog.text)
        fresh_broker.start()
        wait_for(publisher.last_messages)
        with subscribed(fresh_broker) as subscriber:
            clock.now += 1  # The next repeat.
            wait_for(lambda: subscriber.on(OWN + "a"))


def test_a_stop_with_no_broker_returns(
    fresh_broker: Broker, caplog: pytest.LogCaptureFixture
) -> None:
    fresh_broker.stop()
    publisher = Publisher(settings_for(fresh_broker, retry_every=0.01), FakeResults({"a": CLEAR}))
    publisher.start()
    wait_for(lambda: "cannot reach" in caplog.text)
    thread = publisher._thread
    publisher.stop()
    # stop() also returns, after 10 s, with the thread still running.
    assert thread is not None and not thread.is_alive()


@pytest.mark.parametrize(
    "bad",
    [
        "bad+id",
        "bad#id",
        "bad/id",
        "bad\tid",
        "bad\x7fid",
        "bad\x9fid",
        "bad\ufdd0id",
        "bad\uffffid",
        "bad\U0001ffffid",
    ],
)
def test_a_sensor_id_a_topic_cannot_carry_is_logged_once_and_skipped_there(
    broker: Broker, tmp_path: Path, caplog: pytest.LogCaptureFixture, bad: str
) -> None:
    fast = profile_file(tmp_path, repeat=60)
    named = '{ addr = "{sensor}" }'
    fast_list = profile_file(tmp_path, name="named", topic="list", repeat=60, clear=named)
    source = FakeResults({bad: CLEAR, "good": CLEAR})
    clock = Clock()
    with (
        caplog.at_level(logging.WARNING, "occupancy_service"),
        subscribed(broker) as subscriber,
        publishing(source, settings_for(broker, fast, fast_list), clock),
    ):
        for sent in (1, 2, 3):
            wait_for(lambda sent=sent: len(subscriber.on("own/good")) == sent)
            wait_for(lambda sent=sent: len(subscriber.on("list")) == 2 * sent)
            clock.now += 60
        addrs = {payload(message)["addr"] for message in subscriber.on("list")}
        assert addrs == {bad, "good"}
        topics = {message.topic for message in subscriber.messages}
        assert topics == {"own/good", "list"}
    # Still connected throughout: a broker drops a client that publishes to a wildcard.
    refusals = [record for record in caplog.records if repr(bad) in record.getMessage()]
    assert len(refusals) == 1
    assert "fast" in refusals[0].getMessage()
    assert not [record for record in caplog.records if "lost" in record.getMessage()]


def test_last_messages_hold_the_newest_per_sensor_and_profile(
    broker: Broker, tmp_path: Path
) -> None:
    text = profile_file(tmp_path, name="text", topic="text/{sensor}", clear='{ s = "OFF" }')
    source = FakeResults({"a": CLEAR})
    with (
        subscribed(broker) as subscriber,
        publishing(source, settings_for(broker, "occupancy", text)) as publisher,
    ):
        assert wait_for(lambda: subscriber.on("text/a"))
        wait_for(lambda: len(publisher.last_messages().get("a", {})) == 2)
        messages = publisher.last_messages()["a"]
        assert messages["occupancy"].message == {"state": "clear"}
        assert messages["text"].message == {"s": "OFF"}
        before = messages["occupancy"].time
        assert before.utcoffset() is not None
        source.show({"a": OCCUPIED})
        wait_for(
            lambda: (
                publisher.last_messages()["a"]["occupancy"].message
                == {"state": "occupied", "confidence": 0.93}
            )
        )
        assert publisher.last_messages()["a"]["occupancy"].time > before


def test_the_real_service_reports_what_it_sent_in_latest(broker: Broker, tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "archive", {"s1": (160.0, 120.0)})
    source = FakeSource()
    loop = L1Loop(UnstalledSettings(archive), source, FakeScorer({"s1": 0.9}))
    with (
        running(loop),
        subscribed(broker) as subscriber,
        publishing(loop, settings_for(broker)) as publisher,
    ):
        server = LiveServer(ServerSettings(port=0, after_wait=0), loop, publisher.last_messages)
        server.start()
        try:
            source.show()
            subscriber.wait_for(lambda m: payload(m)["state"] == "occupied")
            base = f"http://127.0.0.1:{server.port}/live"
            assert check(base, timeout=5) == []
        finally:
            server.stop()


def test_no_python_file_under_src_names_the_controller() -> None:
    src = Path(__file__).parent.parent / "src"
    named = [path for path in src.rglob("*.py") if "tc49" in path.read_text()]
    assert named == []
    assert len(list(src.rglob("*.py"))) > 3


def test_the_keepalive_is_5_s_by_default() -> None:
    assert PublisherSettings().keepalive == 5


def connected_clients(broker: Broker) -> list[str]:
    """The id of every connection this service made, in the broker's log."""
    return re.findall(r"New client connected from \S+ as (occupancy-service-\S+) ", read(broker))


def disconnected_clients(broker: Broker) -> list[str]:
    """Those that sent DISCONNECT: a broker logs that it "closed" any other."""
    return re.findall(r"Client (occupancy-service-\S+) disconnected\.", read(broker))


def read(broker: Broker) -> str:
    return broker.log.read_text(errors="replace")


class FailingResults(FakeResults):
    """A result source whose ``latest()`` raises once ``failing`` is set."""

    failing = False

    def latest(self) -> L1Result:
        if self.failing:
            raise RuntimeError("the source broke")
        return super().latest()


def publisher_errors(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [
        record
        for record in caplog.records
        if record.name == "occupancy_service.publisher" and record.levelno >= logging.ERROR
    ]


def test_a_connection_that_cannot_be_made_is_logged_and_stop_returns(
    caplog: pytest.LogCaptureFixture,
) -> None:
    publisher = Publisher(PublisherSettings(host=""), FakeResults({"a": CLEAR}))
    publisher.start()
    wait_for(lambda: publisher_errors(caplog))
    publisher.stop()
    assert len(publisher_errors(caplog)) == 1


def test_one_l0_message_per_detector_run_on_the_real_loop(
    broker: Broker, tmp_path: Path, passes: Passes
) -> None:
    archive = write_archive(tmp_path / "a", {"a": (160, 120)})
    source = FakeSource()
    detector = FakeDetector([detection(160, 120)])
    settings = UnstalledSettings(archive, detect_every=0, combine_l0=True)
    loop = L1Loop(settings, source, FakeScorer({"a": 0.1}), detector=detector)
    with (
        subscribed(broker) as subscriber,
        publishing(loop, settings_for(broker, "occupancy", "control")) as publisher,
    ):
        wait_for(lambda: subscriber.on(OWN + "a"))  # Connected before the first run.
        with running(loop):
            for _ in range(4):
                at = source.show().arrived_at.isoformat()
                subscriber.wait_for(
                    lambda m, at=at: m.topic == OWN_L0 and payload(m)["captured_at"] == at
                )
            subscriber.wait_for(
                lambda m: (
                    m.topic == OWN + "a" and payload(m) == {"state": "occupied", "confidence": 0.8}
                )
            )
            passes.whole()
            publisher.stop()
        # Its last message, behind any L0 too many.
        subscriber.wait_for(lambda m: payload(m).get("reason") == "service stopped")
        assert len(subscriber.on(OWN_L0)) == detector.runs == 4


def test_the_paho_connection_is_fresh_once_and_ends_with_a_disconnect(fresh_broker: Broker) -> None:
    """What the test connection stands in for, on the wire."""
    connect = paho_connect(settings_for(fresh_broker))
    with subscribed(fresh_broker) as subscriber:
        clean = connect("occupancy-service-clean", "clean")
        wait_for(clean.is_connected)
        assert clean.take_fresh() and not clean.take_fresh()
        assert clean.publish("said/clean", b"hello")
        subscriber.wait_for(lambda m: m.topic == "said/clean")
        clean.disconnect()
        clean.join()
        assert clean.has_ended() and not clean.publish("said/clean", b"again")
    # The broker logs the disconnect once it has read the packet.
    assert wait_for(lambda: disconnected_clients(fresh_broker)) == ["occupancy-service-clean"]


def test_a_paho_connection_that_never_connected_ends_after_disconnect(
    caplog: pytest.LogCaptureFixture,
) -> None:
    nothing_listens = PublisherSettings(host="127.0.0.1", port=free_port(), retry_every=0.01)
    with caplog.at_level(logging.WARNING, "occupancy_service.publisher"):
        connection = paho_connect(nothing_listens)("occupancy-service-alone", "alone")
        # Past its first connect attempt, and it goes on trying.
        wait_for(lambda: "cannot reach" in caplog.text)
    assert not connection.is_connected() and not connection.has_ended()
    connection.disconnect()
    wait_for(connection.has_ended)
    connection.join()


# The publisher's thread and connection, on the test connection.


@contextmanager
def faked(
    source: Any, *profiles: str, clock: Callable[[], float] = time.monotonic
) -> Iterator[tuple[Publisher, FakeConnect]]:
    """A publisher on the test connection, with ``profiles`` active."""
    connect = FakeConnect()
    settings = PublisherSettings(profiles=profiles or ("occupancy",))
    publisher = Publisher(settings, source, connect=connect, clock=clock)
    publisher.start()
    try:
        yield publisher, connect
    finally:
        publisher.stop()


def shared_connected(connect: FakeConnect) -> FakeConnection:
    """The shared connection, once it has been made, connected."""
    wait_for(lambda: connect.made)
    shared = connect.made[0]
    shared.connect()
    return shared


def bodies(connection: FakeConnection, topic: str) -> list[bytes]:
    return [message.body for message in connection.on(topic)]


def sent(message: Published) -> Any:
    return json.loads(message.body)


def test_one_connection_with_a_random_client_id_is_disconnected_and_joined_once_on_stop() -> None:
    source = FakeResults({"a": OCCUPIED})
    with faked(source, "occupancy", "control") as (_, connect):
        shared = shared_connected(connect)
        wait_for(lambda: shared.on(OWN + "a") and shared.on(CONTROL))
    assert len(connect.made) == 1
    assert re.fullmatch(r"occupancy-service-[0-9a-f]{8}", shared.client_id)
    assert sent(shared.on(OWN + "a")[-1]) == {"state": "unknown", "reason": "service stopped"}
    assert (shared.disconnects, shared.joins) == (1, 1)


def test_every_sensor_goes_out_every_repeat_with_nothing_changing(
    tmp_path: Path, passes: Passes
) -> None:
    """On a topic per sensor and on one topic for all. The shipped profiles' repeats are
    ``test_profile``'s."""
    own = profile_file(tmp_path, repeat=60)
    addr = '{ addr = "{sensor}" }'
    listed = profile_file(tmp_path, "listed", "list", 60, addr, addr, addr)
    clock = Clock()
    with faked(FakeResults({"a": CLEAR, "b": OCCUPIED}), own, listed, clock=clock) as (_, connect):
        shared = shared_connected(connect)

        def counts() -> list[int]:
            addrs = [sent(message)["addr"] for message in shared.on("list")]
            own = [len(shared.on("own/a")), len(shared.on("own/b"))]
            return [*own, addrs.count("a"), addrs.count("b")]

        wait_for(lambda: counts() == [1] * 4)
        for times in (2, 3):
            clock.now += 60
            wait_for(lambda times=times: counts() == [times] * 4)
        passes.whole()
        assert counts() == [3] * 4


def test_a_change_goes_out_at_once_and_once(tmp_path: Path, passes: Passes) -> None:
    """Which sensors a change sends is ``test_active_profile``'s."""
    source = FakeResults({"a": CLEAR})
    # The clock stands still, so no repeat comes.
    with faked(source, profile_file(tmp_path, repeat=60), clock=Clock()) as (_, connect):
        shared = shared_connected(connect)
        wait_for(lambda: shared.on("own/a"))
        source.show({"a": OCCUPIED})
        wait_for(lambda: sent(shared.on("own/a")[-1])["state"] == "occupied")
        passes.whole()
        assert [sent(message)["state"] for message in shared.on("own/a")] == ["clear", "occupied"]


def test_no_active_profile_makes_no_connection() -> None:
    connect = FakeConnect()
    publisher = Publisher(PublisherSettings(profiles=()), FakeResults({"a": CLEAR}), connect)
    publisher.start()
    publisher.stop()
    assert connect.made == []


def test_an_error_in_the_sending_loop_is_logged_and_disconnects_cleanly_sending_nothing_more(
    caplog: pytest.LogCaptureFixture,
) -> None:
    source = FailingResults({"a": CLEAR, "b": CLEAR})
    with faked(source, "control", "occupancy") as (_, connect):
        shared = shared_connected(connect)
        wait_for(lambda: shared.on(CONTROL) and shared.on(OWN + "b"))
        source.failing = True
        wait_for(lambda: shared.joins == 1)  # The last thing its thread does.
        assert b"service stopped" not in b"".join(bodies(shared, OWN + "a"))
    assert (shared.disconnects, shared.joins) == (1, 1)
    assert len(connect.made) == 1
    (error,) = publisher_errors(caplog)
    assert error.exc_info is not None and "the source broke" in str(error.exc_info[1])
