"""The translator as its own process: what it takes for it to come up alone.

Against a real broker and a real listener on real sockets, because that is what
is under test — an app started against nothing, in whatever order the machine
brings the two up (control ADR-0059, decision 5). The station is reached by
address here rather than by the injected connection `test_translator.py`
drives: an address is what `--station` gives and opening it is what this command
line has to get right. Nothing needs hardware, which is the rule the whole gate
sits under.

The store is a fake of `control`'s routes on loopback (`tests/stores.py`) and
the railroad is named on the broker by a client standing in for `layout`,
because between them they decide which script this process runs — and a
script's text changing under it is one of the ways this process ends
(ADR-0015 d.3).

The loop runs on a thread here and is ended with the event `serve` takes; in
the deployment it is the main thread, asyncio owns it, and a signal ends it.
The tests of a broker that restarts run `python -m dccex` in a process of its
own (`Process`), because what they test is the client `main` builds.
What a test waits on is the station's end of the wire — a message arriving
there is the app having drained the broker's queue on the loop thread and
written to the socket.
"""

import json
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from bus.bus import Payload
from bus.mqtt import MqttBus
from rails49_testing.broker import Broker, until
from rails49_testing.ports import free_port
from rails49_testing.waits import stopped_in_a_wait

from dccex import __main__ as dccex_main
from dccex.__main__ import serve
from dccex.journal import Journal
from dccex.store import Scripts
from tests.brokers import drained
from tests.stores import Store

pytestmark = pytest.mark.broker

RAILROAD = "tc49/layout/state/railroad"
WANTED_TRACK = "tc49/layout/state/wanted/track"
WANTED_TRACTION = "tc49/layout/state/wanted/traction/10"
DEVICE_TRACK = "tc49/layout/state/device/track"
DEVICE_LINK = "tc49/layout/state/device/link"

TRACK_ON = b"<1>"
TRACK_OFF = b"<0>"
MARK = b"<JM 32000 1>"
"""What the app sends first on a connect."""
HALF_SPEED_10 = b"<t 10 63 1>"
HALTED_10 = b"<t 10 0 1>"

TIMEOUT_S = 5.0

BACKOFF_S = 0.01
"""The retry the suite gives the app, where the deployment starts at half a
second and doubles to eight: a station that appears three lines after the app
went looking for it is what these tests wait on, and waiting out a deployed
backoff to see it would be waiting on nothing else."""

SCRIPT_S = 0.05
"""How often the suite's app asks the store for its script, where the
deployment asks every few seconds: what a test waits on is a script applied
one line ago."""

PERIOD_S = 0.01
"""The longest the suite's app waits with nothing arriving, where the
deployment waits a tenth of a second."""

LONG_PERIOD_S = 60.0
"""A period no test waits out: only a message ends the app's wait."""

SCRIPT = """\
@on("power")
def power(t):
    t.default()
    t.send("<= A LIMIT 3000>")
"""

LIMIT_A = b"<= A LIMIT 3000>"


class Station:
    """A command station's end of the port, on loopback.

    Bound when `opens()` is called and not before, so a test can have the app
    go looking for a mirror that is not up yet — the port is taken from the
    same place a broker's is, and held only by having been asked for.

    One connection, answered with a status line so that the app has heard the
    station *speak* — `device/link` goes `up` on an answer and not on an open
    socket — and everything it is sent kept for the test to read.
    """

    def __init__(self) -> None:
        self.port = free_port()
        self._heard = bytearray()
        self._lock = threading.Lock()
        self._listener: socket.socket | None = None

    def opens(self) -> None:
        listener = socket.socket()
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", self.port))
        listener.listen(1)
        self._listener = listener
        threading.Thread(target=self._serve, args=(listener,), daemon=True).start()

    def _serve(self, listener: socket.socket) -> None:
        try:
            connection, _ = listener.accept()
        except OSError:
            return  # closed before anything connected, which is a test ending
        with connection:
            try:
                # Answering: district A is dark. The district is named
                # because the journal keeps no `<p…>` that names none
                # (ADR-0022 d.2 as amended, #269), and the line below is the
                # record this app is asserted to have written.
                connection.sendall(b"<p0 A>")
                while True:
                    arrived = connection.recv(4096)
                    if not arrived:
                        return
                    with self._lock:
                        self._heard += arrived
            except OSError:
                return

    def heard(self) -> bytes:
        with self._lock:
            return bytes(self._heard)

    def waits_for(self, message: bytes) -> bool:
        """Whether that message has arrived, waiting up to `TIMEOUT_S` for it:
        the wire between the app writing and this end reading is a thread
        boundary, so arrival is a wait and never a given."""
        deadline = time.monotonic() + TIMEOUT_S
        while message not in self.heard():
            if time.monotonic() > deadline:
                return False
            time.sleep(0.01)
        return True

    def close(self) -> None:
        if self._listener is not None:
            self._listener.close()


@pytest.fixture
def station() -> Iterator[Station]:
    serving = Station()
    try:
        yield serving
    finally:
        serving.close()


class App:
    """The translator running as `python -m dccex` runs it, on a thread
    so the test can watch the bus and the port while it is up.

    Its client is made when it starts and not before, so a test can stop the
    broker first and have the app go looking for one that is not there.
    """

    def __init__(
        self,
        broker: Broker,
        station: Station,
        store: Store | None = None,
        id: str = "dccex",
        journal: Journal | None = None,
        period_s: float = PERIOD_S,
    ) -> None:
        self.id = id
        self.period_s = period_s
        self._broker = broker
        self._station = station
        self._store = store
        self._journal = journal
        self._bus: MqttBus | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.waited = 0
        """How often it has said that it waits for the broker."""
        self.up = threading.Event()
        self.said_railroad = ""

    def start(self) -> None:
        self._bus = MqttBus(port=self._broker.port)
        self._thread = threading.Thread(
            target=serve,
            args=(self._bus, ("127.0.0.1", self._station.port), self._stop),
            kwargs={
                "scripts": None if self._store is None else Scripts(self._store.url),
                "journal": self._journal,
                "id": self.id,
                "period_s": self.period_s,
                "script_s": SCRIPT_S,
                "first_backoff_s": BACKOFF_S,
                "max_backoff_s": BACKOFF_S,
                "log": self._log,
            },
            daemon=True,
        )
        self._thread.start()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def stop(self) -> None:
        self._stop.set()
        if self._bus is not None:
            self._bus.publish(WANTED_TRACTION, {})  # It ends a long wait.
        if self._thread is not None:
            self._thread.join(timeout=10)
        if self._bus is not None:
            self._bus.close()

    def reaches(self, witness: MqttBus) -> None:
        """Return once `witness` has drained all that the app has published.
        `subscribe` returns once the broker has taken what its client sent
        before, and the client holds what the broker sent it before."""
        assert self._bus is not None, "it has not been started"
        for bus in (self._bus, witness):
            bus.subscribe("test/reaches", lambda topic, payload: None)
        witness.drain()

    def stops_in_its_next_wait(self, monkeypatch: pytest.MonkeyPatch) -> list[float]:
        assert self._bus is not None, "it has not been started"
        return stopped_in_a_wait(self._bus, self._stop, monkeypatch)

    def _log(self, line: str) -> None:
        """The app's log, dropped except for the three lines a test reads:
        that it waits for the broker, the railroad it came up on, whose script
        it asked for, and that it is on the broker and looping. What the log
        says is for a person watching a container; the suite asserts on the bus
        and on the wire."""
        if line == "waiting for the broker":
            self.waited += 1
        if line.startswith("railroad "):
            self.said_railroad = line.removeprefix("railroad ").strip("'")
        if line.startswith("up as"):
            self.up.set()


@pytest.fixture
def app(
    request: pytest.FixtureRequest, broker: Broker, station: Station, store: Store
) -> Iterator[App]:
    """The app, on the suite's period or on the one a test hands it with
    `indirect` parametrization."""
    running = App(broker, station, store, period_s=getattr(request, "param", PERIOD_S))
    try:
        yield running
    finally:
        running.stop()


def watching(broker: Broker) -> tuple[MqttBus, list[tuple[str, Payload]]]:
    """Another client of the same broker, and everything it hears: the app is
    only visible where anything else on the railroad sees it."""
    bus = MqttBus(port=broker.port)
    assert bus.wait_connected(), "the witness never reached the broker"
    heard: list[tuple[str, Payload]] = []
    bus.subscribe("tc49/#", lambda topic, payload: heard.append((topic, payload)))
    return bus, heard


def rows(heard: list[tuple[str, Payload]], topic: str) -> list[Payload]:
    """What arrived on one topic, in the order it arrived."""
    return [payload for said, payload in heard if said == topic]


def wanting(broker: Broker) -> MqttBus:
    """A client publishing the rows `layout` owns. Another process here,
    which is what the broker makes of the seam control#289 states in one:
    nothing says who published, and nothing here asks (rule 4)."""
    bus = MqttBus(port=broker.port)
    assert bus.wait_connected(), "the writer never reached the broker"
    return bus


def on_the_broker(hand: MqttBus) -> None:
    """Return once the broker holds the rows `hand` has published: it takes
    one client's messages in order, and answers this subscription behind
    them."""
    hand.subscribe(RAILROAD, lambda topic, payload: None)


def test_a_cold_start_publishes_the_apps_own_rows(
    broker: Broker, station: Station, app: App
) -> None:
    """Against an empty broker with no station on the other end: the two rows
    this app opens with, waiting for whoever subscribes next (control ADR-0059).

    The link it cannot make, keyed by the id it was started with (decision 7),
    and a supply that is off with the reason `DCC-EX not reachable` (#403).
    What cannot be read may not be called good.
    """
    witness, heard = watching(broker)
    app.start()

    link = f"{DEVICE_LINK}/{app.id}"
    assert drained(witness, lambda: rows(heard, DEVICE_TRACK) != []), "it said nothing"
    assert rows(heard, link)[-1]["link"] == "down"
    assert rows(heard, link)[-1]["id"] == app.id
    assert rows(heard, DEVICE_TRACK)[-1]["power"] == "off"
    assert rows(heard, DEVICE_TRACK)[-1]["reason"] == "DCC-EX not reachable"
    assert app.running, "the app stopped on its own"
    witness.close()


def test_its_link_row_is_keyed_by_the_id_it_was_started_with(
    broker: Broker, station: Station
) -> None:
    """`--id` is the whole of what a second translator on one railroad needs:
    the row is keyed by it, so the second's `up` does not erase the first's
    `down` (control ADR-0059, decision 7). A value and not a contract — it
    appears in no drawing and no list of ours."""
    named = App(broker, station, id="north-yard")
    witness, heard = watching(broker)
    try:
        named.start()
        assert drained(
            witness, lambda: rows(heard, f"{DEVICE_LINK}/north-yard") != []
        ), "nothing was published under the id it was given"
        assert rows(heard, f"{DEVICE_LINK}/dccex") == []
    finally:
        named.stop()
        witness.close()


def test_it_applies_the_desired_state_it_finds_on_the_broker(
    broker: Broker, station: Station, store: Store, app: App
) -> None:
    """The loop is what makes the app an app, and this is the whole path:
    `layout`'s retained rows are on the broker before this process exists,
    the client's network thread queues them, the drain hands them to the
    asyncio loop, and the loop writes them to the station.

    The power is not among them. The rails stay as the station reports them
    and come back when a person presses ON, which is the press below
    (ADR-0013 d.6).
    """
    store.opens()
    hand = wanting(broker)
    hand.publish(RAILROAD, {"name": "bench"})
    hand.publish(WANTED_TRACTION, {"addr": "10", "speed": 0.5})
    hand.publish(WANTED_TRACK, {"power": "on"})
    on_the_broker(hand)
    station.opens()
    app.start()

    assert station.waits_for(HALF_SPEED_10), "the locomotive was never commanded"
    assert TRACK_ON not in station.heard(), "the power was replayed"

    hand.publish(WANTED_TRACK, {"power": "on"})

    assert station.waits_for(TRACK_ON), "the press never reached the station"
    assert app.running, "the app stopped on its own"
    hand.close()


def test_a_row_reaches_the_station_as_it_arrives(
    broker: Broker, station: Station, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A row waits for no period: the loop takes a row when it arrives, and
    the period, here a minute, is only the longest it waits with nothing
    arriving (rails49/.github#88)."""
    running = App(broker, station, period_s=60.0)
    hand = wanting(broker)
    try:
        station.opens()
        running.start()
        assert running.up.wait(TIMEOUT_S), "it never came up"
        assert station.waits_for(MARK), "the link was never made"

        hand.publish(WANTED_TRACTION, {"addr": "10", "speed": 0.5})

        assert station.waits_for(HALF_SPEED_10), "the row waited out the period"
        running.stops_in_its_next_wait(monkeypatch)
        hand.publish(WANTED_TRACTION, {})  # It ends the wait of a minute.
        assert until(lambda: not running.running), "it never ended"
    finally:
        running.stop()
        hand.close()


def test_it_comes_up_against_a_station_that_is_not_there_yet(
    broker: Broker, station: Station, app: App
) -> None:
    """The order nothing forbids: no `depends_on` anywhere, so the app is
    started before the mirror it drives and retries rather than exiting, as
    the apps that read documents retry the store (control ADR-0059, decision 5).

    A desired value that arrives while the link is down is remembered and
    applied on the connect, which is the same thing that happens to the
    retained one at startup. The power is the exception and is not replayed
    at all (ADR-0013 d.6).
    """
    witness, heard = watching(broker)
    app.start()
    assert app.up.wait(10), "it never came up"
    hand = wanting(broker)
    hand.publish(WANTED_TRACTION, {"addr": "10", "speed": 0.5})
    assert drained(
        witness, lambda: rows(heard, f"{DEVICE_LINK}/{app.id}") != []
    ), "it never said anything about the link it could not make"
    assert rows(heard, f"{DEVICE_LINK}/{app.id}")[-1]["link"] == "down"

    station.opens()

    assert station.waits_for(HALF_SPEED_10), "the link was never made"
    assert drained(
        witness, lambda: rows(heard, f"{DEVICE_LINK}/{app.id}")[-1]["link"] == "up"
    ), "the link came up and the row did not say so"
    hand.close()
    witness.close()


def test_it_comes_up_against_a_broker_that_is_not_there_yet(
    broker: Broker, station: Station, app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The other order nothing forbids. The two opening rows are publishes, and
    a publish made to a broker that is not there is dropped rather than queued
    (control ADR-0050), so the app waits for the broker before it is built at
    all — and the station is not touched meanwhile."""
    monkeypatch.setattr(dccex_main, "BROKER_S", 0.01)
    broker.stop()
    station.opens()
    app.start()
    assert until(lambda: app.waited >= 2), "it did not go on waiting for the broker"
    assert not app.up.is_set(), "it said it was up with no broker to be up on"
    # The station takes the first connection made to it and no other.
    with socket.create_connection(("127.0.0.1", station.port), TIMEOUT_S) as first:
        assert first.recv(16) == b"<p0 A>", "it drove the station meanwhile"

    broker.start()

    # Reconnected on the client's own backoff, whose first step is a second.
    assert app.up.wait(30), "it never came up once the broker was there"
    witness, heard = watching(broker)
    assert drained(
        witness, lambda: rows(heard, f"{DEVICE_LINK}/{app.id}") != []
    ), "it never published its own rows"
    witness.close()


def test_it_stands_the_railroad_down_on_its_way_out(
    broker: Broker, station: Station, store: Store, app: App
) -> None:
    """The process ending is not by itself an instruction to the railroad: the
    station goes on running whatever it was last told, so every locomotive this
    app has commanded is sent zero and only then is the track cut.

    The zeros come first because the station keeps a speed per locomotive and
    resumes it, so cutting the supply over a held speed only postpones the
    motion.
    """
    store.opens()
    hand = wanting(broker)
    hand.publish(RAILROAD, {"name": "bench"})
    hand.publish(WANTED_TRACTION, {"addr": "10", "speed": 0.5})
    station.opens()
    app.start()
    assert station.waits_for(HALF_SPEED_10), "the locomotive was never commanded"

    app.stop()

    assert station.waits_for(TRACK_OFF), "the rails were left live"
    heard = station.heard()
    assert heard.index(HALTED_10) < heard.index(TRACK_OFF), "cut over a held speed"
    hand.close()


def test_a_stop_mid_period_ends_it_within_the_period(
    broker: Broker,
    station: Station,
    store: Store,
    app: App,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nothing wakes the wait on a stop, so the stop is seen when the period
    runs out: within one period, and the railroad is stood down on the way
    out as on every exit."""
    store.opens()
    hand = wanting(broker)
    hand.publish(RAILROAD, {"name": "bench"})
    hand.publish(WANTED_TRACTION, {"addr": "10", "speed": 0.5})
    station.opens()
    app.start()
    assert station.waits_for(HALF_SPEED_10), "the locomotive was never commanded"

    waits = app.stops_in_its_next_wait(monkeypatch)

    assert until(lambda: not app.running), "it went on past the stop"
    assert waits == [app.period_s], "the stop waited too long"
    assert station.waits_for(TRACK_OFF), "the rails were left live"
    heard = station.heard()
    assert heard.index(HALTED_10) < heard.index(TRACK_OFF), "cut over a held speed"
    hand.close()


def test_a_desired_value_it_cannot_read_leaves_it_running(
    broker: Broker, station: Station, app: App
) -> None:
    """A frame claiming to be a desired value is one more thing anyone can
    publish, and on the broker whoever publishes it is another process: a
    translator that raised on one would be taken down from outside
    (`bus`'s `docs/BUS.md`, rule 4, control#289).

    Each is dropped whole — not remembered either, so a connect does not
    replay something that sent nothing when it arrived — and the honest value
    after them still reaches the station.

    Published one after another while the app is up, rather than left on the
    broker: a state topic holds the last value, so three retained frames on
    one row would be one frame by the time this process subscribed.
    """
    station.opens()
    app.start()
    assert station.waits_for(MARK), "the link was never made"

    hand = wanting(broker)
    for payload in (
        {"addr": "10"},  # a locomotive and no speed
        {"addr": "10", "speed": "fast"},
        {"addr": "10", "speed": True},  # a boolean is not a speed
    ):
        hand.publish(WANTED_TRACTION, payload)
    hand.publish(WANTED_TRACTION, {"addr": "10", "speed": 0.5})

    assert station.waits_for(HALF_SPEED_10), "the honest value was dropped too"
    assert station.heard().count(b"<t 10") == 1, "something unreadable was commanded"
    assert app.running, "a frame from another process took the translator down"
    hand.close()


@pytest.mark.parametrize("app", [PERIOD_S, LONG_PERIOD_S], indirect=True)
def test_it_runs_the_script_the_store_has_for_the_running_railroad(
    broker: Broker, station: Station, store: Store, app: App
) -> None:
    """The whole path of a script: the railroad named on the broker before
    this process exists, the text fetched off the store's face, and the
    handler standing in for the command a desired value makes (ADR-0015
    d.2)."""
    store.holds("bench", SCRIPT)
    store.opens()
    hand = wanting(broker)
    hand.publish(RAILROAD, {"name": "bench"})
    on_the_broker(hand)
    station.opens()
    app.start()
    assert app.up.wait(TIMEOUT_S), "it never came up"
    assert app.said_railroad == "bench", "it came up on no railroad"
    assert station.waits_for(MARK), "the link was never made"

    hand.publish(WANTED_TRACK, {"power": "on"})

    assert station.waits_for(LIMIT_A), "the handler never ran"
    heard = station.heard()
    assert heard.index(TRACK_ON) < heard.index(LIMIT_A), "the default came second"
    assert app.running, "the app stopped on its own"
    hand.close()


@pytest.mark.parametrize("app", [PERIOD_S, LONG_PERIOD_S], indirect=True)
def test_a_new_script_text_stands_the_railroad_down_and_ends_the_process(
    broker: Broker, station: Station, store: Store, app: App
) -> None:
    """A script applied on the page while the railroad runs: this process
    exits, and the exit stands the railroad down as every exit does, so the
    new script takes effect from power off at the next ON (ADR-0015 d.3).
    Bringing it up again is compose's."""
    store.holds("bench", SCRIPT)
    store.opens()
    hand = wanting(broker)
    hand.publish(RAILROAD, {"name": "bench"})
    on_the_broker(hand)
    station.opens()
    app.start()
    assert app.up.wait(TIMEOUT_S), "it never came up"
    assert app.said_railroad == "bench", "it came up on no railroad"
    assert station.waits_for(MARK), "the link was never made"
    hand.publish(WANTED_TRACK, {"power": "on"})
    assert station.waits_for(LIMIT_A), "the handler never ran"

    store.holds("bench", SCRIPT.replace("3000", "2500"))

    def ended() -> bool:
        hand.publish(WANTED_TRACTION, {})  # It ends a long wait.
        return not app.running

    assert until(ended), "the process went on running the old script"
    assert station.waits_for(TRACK_OFF), "the railroad was left live"
    hand.close()


@pytest.mark.parametrize("app", [PERIOD_S, LONG_PERIOD_S], indirect=True)
def test_a_railroad_that_gives_the_same_text_leaves_it_running(
    broker: Broker, station: Station, store: Store, app: App
) -> None:
    """The comparison is the text and never the name, so a railroad loaded
    under this app that has the same script leaves the process running and
    its rows as they were (ADR-0015 d.3)."""
    store.holds("bench", SCRIPT)
    store.holds("yard", SCRIPT)
    store.opens()
    witness, heard = watching(broker)
    hand = wanting(broker)
    hand.publish(RAILROAD, {"name": "bench"})
    on_the_broker(hand)
    station.opens()
    app.start()
    assert app.up.wait(TIMEOUT_S), "it never came up"
    assert drained(
        witness,
        lambda: rows(heard, f"{DEVICE_LINK}/{app.id}")[-1:] != []
        and rows(heard, f"{DEVICE_LINK}/{app.id}")[-1]["link"] == "up",
    ), "the link never came up"
    said = len(rows(heard, f"{DEVICE_LINK}/{app.id}"))

    hand.publish(RAILROAD, {"name": "yard"})
    # It has taken the first answer by the time it asks again.
    assert until(
        lambda: store.asked.count("yard") >= 2
    ), "it stopped asking for a script that had not changed"
    hand.publish(WANTED_TRACTION, {"addr": "10", "speed": 0.5})
    assert station.waits_for(HALF_SPEED_10), "the process ended"

    assert TRACK_OFF not in station.heard(), "the railroad was stood down"
    app.reaches(witness)
    assert len(rows(heard, f"{DEVICE_LINK}/{app.id}")) == said, "the row moved"
    hand.close()
    witness.close()


def test_the_journal_it_is_given_a_file_for_is_kept(
    broker: Broker, station: Station, store: Store, tmp_path: Path
) -> None:
    """`--journal` down to the file: the station answers with the rails dark
    and the line is on the disk, in the process the deployment runs
    (ADR-0022 d.1).

    The app writes it on the loop thread, which is the thread that reads the
    station, so a line is on the disk before the next one is read.
    """
    path = tmp_path / "journal.jsonl"
    running = App(broker, station, store, journal=Journal(path))
    try:
        station.opens()
        running.start()
        assert running.up.wait(TIMEOUT_S)
        assert station.waits_for(MARK)
        assert until(lambda: len(_kept(path)) == 2), _kept(path)
        kept = _kept(path)
    finally:
        running.stop()
    assert [line["said"] for line in kept if "said" in line] == ["<p0 A>"]
    assert [line["link"] for line in kept if "link" in line] == ["up"]


def _kept(path: Path, limit_s: float = TIMEOUT_S) -> list[dict[str, object]]:
    """The journal as it stands, waiting up to `limit_s` for the app's first
    line: the file is written on another thread, so a line arriving is a wait
    and never a given."""
    deadline = time.monotonic() + limit_s
    while not path.exists() or not path.read_text():
        if time.monotonic() > deadline:
            break
        time.sleep(0.01)
    return [json.loads(said) for said in path.read_text().splitlines()]


# -- a broker that restarts under it (#426) ---------------------------------

POINT_104 = "tc49/layout/state/device/point/104"

REPORTS_104 = '@on("start")\ndef s(t):\n    t.point("104", "closed")\n'

LOST_S = 30.0
"""How long the process is given to end once the broker is gone, before it
counts as one that does not. The loss is seen at the next drain, within the
deployed period of a tenth of a second."""


class Process:
    """`python -m dccex` in a process of its own, as compose runs it.

    The thread `App` runs builds its own client. This one runs `main`, whose
    client is the one under test: it does not rejoin a broker that restarted.
    What it writes to stdout and stderr goes to a file the test reads.
    """

    def __init__(
        self, broker: Broker, station: Station, store: Store, log: Path
    ) -> None:
        self._command = [
            sys.executable,
            "-m",
            "dccex",
            "--broker",
            f"127.0.0.1:{broker.port}",
            "--store",
            store.url,
            "--station",
            f"127.0.0.1:{station.port}",
        ]
        self._log = log
        self._process: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        with self._log.open("wb") as out:
            self._process = subprocess.Popen(
                self._command, stdout=out, stderr=subprocess.STDOUT
            )

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def said(self) -> str:
        return self._log.read_text() if self._log.exists() else ""

    def ends(self, limit_s: float = LOST_S) -> bool:
        """Whether it ended on its own within `limit_s`."""
        return until(lambda: not self.running, limit_s)

    def stop(self) -> None:
        """SIGTERM, which `main` turns into the interrupt that ends it, and a
        kill if that does not."""
        process = self._process
        if process is None or process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


@pytest.fixture
def process(
    broker: Broker, station: Station, store: Store, tmp_path: Path
) -> Iterator[Process]:
    running = Process(broker, station, store, tmp_path / "dccex.log")
    try:
        yield running
    finally:
        running.stop()


def test_it_ends_when_its_broker_restarts(
    broker: Broker, store: Store, process: Process
) -> None:
    """It ends and says so, and its container's restart brings it up cold
    (control#1210)."""
    store.opens()
    process.start()
    assert until(lambda: "up as" in process.said(), TIMEOUT_S), process.said()

    broker.stop()
    broker.start()

    assert process.ends(), f"it rejoined the restarted broker:\n{process.said()}"
    assert "lost, exiting" in process.said()


def test_a_broker_restart_stands_the_railroad_down(
    broker: Broker, station: Station, store: Store, process: Process
) -> None:
    """The way out is the stand-down every exit takes: zero to the locomotive
    it drove, then the track off."""
    store.opens()
    hand = wanting(broker)
    hand.publish(RAILROAD, {"name": "bench"})
    hand.publish(WANTED_TRACTION, {"addr": "10", "speed": 0.5})
    hand.close()
    station.opens()
    process.start()
    assert station.waits_for(HALF_SPEED_10), process.said()

    broker.stop()
    broker.start()

    assert process.ends(), f"it rejoined the restarted broker:\n{process.said()}"
    assert station.waits_for(TRACK_OFF), "the rails were left live"
    heard = station.heard()
    assert heard.index(HALTED_10) < heard.index(TRACK_OFF), "cut over a held speed"


def test_the_restarted_app_reports_a_point_again(
    broker: Broker, station: Station, store: Store, process: Process, tmp_path: Path
) -> None:
    """The row a rejoined app left missing: the script reported the point
    before the restart, and a cold process reports it again on its first
    connect."""
    store.holds("bench", REPORTS_104)
    store.opens()
    hand = wanting(broker)
    hand.publish(RAILROAD, {"name": "bench"})
    hand.close()
    station.opens()
    process.start()
    before, _ = watching(broker)
    assert drained(before, lambda: POINT_104 in before.last_values), process.said()
    before.close()

    broker.stop()
    broker.start()
    assert process.ends(), f"it rejoined the restarted broker:\n{process.said()}"

    # What compose does next: the container up again, and `layout`, cold too,
    # naming the railroad on the empty broker.
    hand = wanting(broker)
    hand.publish(RAILROAD, {"name": "bench"})
    hand.close()
    again = Station()
    restarted = Process(broker, again, store, tmp_path / "again.log")
    try:
        again.opens()
        restarted.start()
        after, _ = watching(broker)
        assert drained(
            after, lambda: POINT_104 in after.last_values, timeout=3 * TIMEOUT_S
        ), f"the point was not reported again:\n{restarted.said()}"
        assert after.last_values[POINT_104]["position"] == "closed"
        after.close()
    finally:
        restarted.stop()
        again.close()
