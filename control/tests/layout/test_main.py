"""The layout interface as its own process: what it takes for it to come up
alone.

Against a real broker and a real store on real sockets, because that is what
is under test — an app started against nothing, in whatever order the machine
brings the two up (ADR-0059, decision 5). The loop itself runs on a thread
here and is ended with the event `serve` takes; in the deployment it is the
main thread and a signal ends it.

The railroad is `crossover-yard`, off the store, where the rest of this suite
draws its own: what is under test here is the process, and a process reads the
documents an installation holds. A test of time sets the clock the loop reads
(`held`): a level settles by seconds passing, which is the one thing about this
app that no other app's command line has to do.
"""

import shutil
import threading
from collections.abc import Callable, Iterator
from http.server import HTTPServer
from pathlib import Path

import pytest
import yaml
from bus.bus import Payload
from bus.mqtt import MqttBus
from rails49_testing.broker import Broker, until
from rails49_testing.ports import free_port
from rails49_testing.waits import stopped_in_a_wait

from tc49.layout import __main__ as layout_main
from tc49.layout.__main__ import OWNED, retained, serve
from tc49.layout.interface import (
    ALIGN,
    ALIVE_CONFIRMED,
    ALLOCATION,
    DEVICE_TRACK,
    DRIVING,
    DRIVING_WANTED,
    FACING,
    FORCED_STOPS,
    MOVE,
    OVERDUE,
    PLACED,
    POWER,
    POWER_WANTED,
    RAILROAD,
    SENSOR,
    SET,
    SETTINGS,
    SETTINGS_WANTED,
    SETTLED_SENSOR,
    SPEEDS_NOW,
    TAKE_WANTED,
    TAKEN,
    WANTED_TRACK,
    WANTED_TRACTION,
)
from tc49.lib.clock_row import CLOCK, CLOCK_WANTED
from tc49.lib.documents import Documents
from tc49.lib.loading import BUILT, RAILROAD_WANTED
from tc49.lib.settings import (
    ARRIVAL_ALLOWANCE_S,
    CLEAR_HOLD_S,
    CONFIRM_TIME_S,
    POINT_GAP_S,
    REPORT_DELAY_S,
    SCALE,
    SENSOR_SILENCE_S,
    THROTTLE_SILENCE_S,
)
from tc49.store import AssetStore
from tc49.store.server import make_server
from tests.brokers import (
    Held,
    Turns,
    drained,
    passed_on,
    picture,
    says_it_each_second,
    taken_off,
)
from tests.harness import ASSETS, catalogued

NAME = "crossover-yard"
END = "up_w.A"
BLOCK = "up_w"
TRACTION = f"{WANTED_TRACTION}/3"
SETTLED = f"tc49/layout/state/settled/sensor/{END}"
FAR = "up_e.B"
RAILCAR = f"{WANTED_TRACTION}/21"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """An installation with one railroad on it, as the store on the layout
    box holds one: a drawing, a roster and the catalogue its cars name."""
    catalogued(tmp_path)
    (tmp_path / "layouts").mkdir()
    drawn(tmp_path, NAME)
    return tmp_path


def drawn(root: Path, railroad: str) -> None:
    """`railroad` on the installation at `root`: its drawing and its roster,
    the two documents this app reads."""
    for suffix in ("drawing", "roster"):
        shutil.copy(
            ASSETS / "layouts" / f"{railroad}.{suffix}.yaml",
            root / "layouts" / f"{railroad}.{suffix}.yaml",
        )


class Store:
    """That store, served on a port of its own — startable after the app has
    already gone looking for it, which is the order nothing here forbids."""

    def __init__(self, root: Path) -> None:
        self.port = free_port()
        self._root = root
        self._thread: threading.Thread | None = None
        self._server: HTTPServer | None = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> None:
        server = make_server(self._root, self.port)
        self._server = server
        self._thread = threading.Thread(target=server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)


@pytest.fixture
def store(root: Path) -> Iterator[Store]:
    serving = Store(root)
    try:
        yield serving
    finally:
        serving.stop()


class App:
    """The layout interface running as `python -m tc49.layout` runs it, on a
    thread so the test can watch the bus while it is up."""

    def __init__(
        self,
        broker: Broker,
        store: Store,
        railroad: str = NAME,
        log: Callable[[str], None] | None = None,
        period_s: float = 0.01,
    ) -> None:
        self.bus = MqttBus(port=broker.port)
        self.retried: list[str] = []
        """What the store client has said: a line for each request the store
        did not answer."""
        self._documents = Documents(
            store.url, log=self.retried.append, first_backoff_s=0.01, max_backoff_s=0.05
        )
        self.period_s = period_s
        self.stopping = threading.Event()
        self._thread = threading.Thread(
            target=serve,
            args=(self.bus, self._documents, railroad, self.stopping, period_s),
            kwargs={"log": log or quiet},
            daemon=True,
        )

    def start(self) -> None:
        self._thread.start()

    @property
    def running(self) -> bool:
        return self._thread.is_alive()

    def stop(self) -> None:
        self.stopping.set()
        if self._thread.ident is not None:  # started, and so joinable (#560)
            self._thread.join(timeout=10)
        self.bus.close()


@pytest.fixture
def app(broker: Broker, store: Store) -> Iterator[App]:
    running = App(broker, store)
    try:
        yield running
    finally:
        running.stop()


@pytest.fixture
def held(monkeypatch: pytest.MonkeyPatch) -> Held:
    """The app's own clock."""
    clock = Held()
    monkeypatch.setattr(layout_main, "time", clock)
    return clock


def takes(app: App, writer: MqttBus, turns: Turns) -> None:
    """Return once the app has taken all that `writer` has published."""
    passed_on(writer, app.bus)
    turns.whole()


def quiet(line: str) -> None:
    """The app's log, dropped: what it says is for a person watching a
    container, and the suite asserts on the bus."""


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


def built(heard: list[tuple[str, Payload]], topic: str, build: int) -> list[Payload]:
    """The rows on `topic` said by the `build`th build, the first being 1: the
    ones heard after its railroad row and before the next."""
    seen = 0
    said: list[Payload] = []
    for at, payload in heard:
        if at == RAILROAD:
            seen += 1
        elif at == topic and seen == build:
            said.append(payload)
    return said


def test_a_cold_start_publishes_the_apps_own_rows(
    broker: Broker, store: Store, app: App
) -> None:
    """Against an empty broker with nothing else running: the four rows this
    app opens with, waiting for whoever subscribes next (ADR-0059).

    Which railroad this is, and then a railroad that is dark and has nobody's
    hand on a throttle — the state a person turns on from (ADR-0051), and the
    one every binding of the interface comes up in.
    """
    store.start()
    witness, heard = watching(broker)
    app.start()

    assert drained(witness, lambda: rows(heard, TAKEN) != []), "it published nothing"
    assert rows(heard, RAILROAD)[-1]["name"] == NAME
    assert rows(heard, WANTED_TRACK)[-1]["power"] == "off"
    assert rows(heard, POWER)[-1]["power"] == "off"
    assert rows(heard, DRIVING)[-1]["driving"] == "manual"
    assert rows(heard, TAKEN)[-1]["taken"] == {}
    assert app.running, "the app stopped on its own"
    witness.close()


def test_it_comes_up_against_a_store_that_is_not_there_yet(
    broker: Broker, store: Store, app: App
) -> None:
    """The order nothing forbids: no `depends_on` anywhere, so the app is
    started before the store it reads and waits rather than exiting."""
    witness, heard = watching(broker)
    app.start()
    assert until(lambda: app.retried != []), "it never asked the store"
    passed_on(app.bus, witness)
    witness.drain()
    assert heard == [], "the app published before it had a railroad"

    store.start()

    assert drained(witness, lambda: rows(heard, TAKEN) != []), "it never came up"
    witness.close()


def test_a_traction_row_a_previous_process_left_is_zeroed(
    broker: Broker, store: Store, app: App
) -> None:
    """A traction row is retained, so a broker that outlived the last process
    hands the speed it was left at back verbatim and a translator subscribed
    to it sends that speed at the first connect: the locomotive rolls the
    moment somebody powers the rails, with no grant and nothing that says why
    (#333, ADR-0054). The row's one writer zeroes it coming up, which on this
    binding means waiting for the broker to hand it over first."""
    store.start()
    left = MqttBus(port=broker.port)
    assert left.wait_connected()
    left.publish(TRACTION, {"addr": "3", "speed": 0.7})
    assert until(lambda: TRACTION in left.last_values)
    left.close()

    witness, heard = watching(broker)
    app.start()

    assert drained(witness, lambda: rows(heard, TAKEN) != []), "it never came up"
    written = [payload["speed"] for payload in rows(heard, TRACTION)]
    assert written == [0.7, 0.0], "the speed the last process left was not zeroed"
    witness.close()


def test_the_allocation_a_dispatcher_left_is_held_before_the_build(
    broker: Broker,
) -> None:
    """The app takes where each train stands from the retained allocation as
    it is constructed (#960)."""
    left = MqttBus(port=broker.port)
    assert left.wait_connected()
    left.publish(
        ALLOCATION, {"trains": {"freight_1": BLOCK}, "crossing": {}, "kept": {}}
    )
    assert until(lambda: ALLOCATION in left.last_values)
    left.close()

    bus = MqttBus(port=broker.port)
    assert bus.wait_connected()
    retained(bus)

    assert bus.last_values[ALLOCATION]["trains"] == {"freight_1": BLOCK}
    bus.close()


def with_a_railcar(root: Path) -> None:
    """The railroad's stock with one addressed car on it, a train of its own:
    no committed roster addresses a car (ADR-0030). It is a locomotive with
    maximum speed 0.5 km/h, which the first step of a start reaches, so a
    move it is driven on wakes the loop at no step after that
    (rails49/.github#90, #1659)."""
    roster = root / "layouts" / f"{NAME}.roster.yaml"
    car = (
        "  railcar_car: { model: bench-600, addr: '21', kind: locomotive,"
        " max_speed: 0.5 }\n"
    )
    text = roster.read_text().replace("cars:\n", f"cars:\n{car}", 1)
    roster.write_text(
        text + "  railcar: { cars: [{ car: railcar_car }], colour: orange }\n"
    )


def test_it_acts_on_a_command_it_finds_on_the_broker(
    broker: Broker, store: Store, app: App
) -> None:
    """The drain half of the loop: a press published by anything at all is
    written through to the device vocabulary, where whatever answers for the
    supply reads it (ADR-0051)."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, TAKEN) != []), "it never came up"

    # A person's press, as the panel sends one. It does not say who published
    # it, and nothing here asks (rule 4).
    hand = MqttBus(port=broker.port)
    assert hand.wait_connected()
    hand.publish(POWER_WANTED, {"power": "on"})

    assert drained(
        witness, lambda: rows(heard, WANTED_TRACK)[-1]["power"] == "on"
    ), "the press was dropped"
    hand.close()
    witness.close()


def test_a_train_made_after_it_came_up_is_driven(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    """A train made in the stock view while the app runs is on the store's
    roster and not on the one the app was built from: the take reads the
    roster again, so the release in `manual` stops its addressed car
    (ADR-0092, decision 2)."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, TAKEN) != []), "it never came up"

    with_a_railcar(root)
    hand = MqttBus(port=broker.port)
    assert hand.wait_connected()
    hand.publish(TAKE_WANTED, {"train": "railcar", "throttle": "t-1"})
    assert drained(
        witness, lambda: rows(heard, TAKEN)[-1]["taken"] == {"railcar": "t-1"}
    ), "the take was dropped"
    hand.publish(TAKE_WANTED, {"train": "railcar", "throttle": None})

    assert drained(witness, lambda: rows(heard, RAILCAR) != []), "nothing written"
    assert rows(heard, RAILCAR)[-1]["speed"] == 0.0
    hand.close()
    witness.close()


def test_a_build_says_the_speeds_again_and_no_throttle_holds_a_train(
    broker: Broker, store: Store, app: App
) -> None:
    store.start()
    witness, heard = watching(broker)
    witness.publish(
        ALLOCATION, {"trains": {"freight_1": BLOCK}, "crossing": {}, "kept": {}}
    )
    assert drained(witness, lambda: rows(heard, ALLOCATION) != []), "no row was left"
    app.start()

    def said(build: int) -> list[object]:
        """The entry for the train in each row of the build that has one."""
        each = [row["speeds"] for row in built(heard, SPEEDS_NOW, build)]
        return [row["freight_1"] for row in each if "freight_1" in row]  # type: ignore[operator,index]

    assert drained(witness, lambda: said(1) != []), "no speeds came"
    own = said(1)[-1]
    witness.publish(TAKE_WANTED, {"train": "freight_1", "throttle": "t-1"})
    assert drained(
        witness, lambda: rows(heard, TAKEN)[-1]["taken"] == {"freight_1": "t-1"}
    ), "the take was dropped"

    witness.publish(RAILROAD_WANTED, {"railroad": NAME})
    assert drained(witness, lambda: said(2) != []), "the next build said no speeds"
    assert said(2)[-1] == own
    assert drained(
        witness, lambda: rows(heard, TAKEN)[-1]["taken"] == {}
    ), "the next build kept the throttle"
    witness.close()


def test_a_level_settles_on_seconds_passing(
    broker: Broker,
    store: Store,
    app: App,
    held: Held,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The other half of the loop, and the half no other app's has: the clock
    is advanced to wall time and `settle()` called each turn, so a level
    that stands for the confirm time becomes the sensor's row.

    A detector publishes a level *change* and nothing else, so a process that
    made that call on a message alone would sit on a quiet
    railroad holding an arrival nobody was told about. Here no message
    arrives once the seconds pass.
    """
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, CLOCK) != []), "it never came up"

    detector = MqttBus(port=broker.port)
    assert detector.wait_connected()
    detector.publish(SENSOR, {"addr": END, "occupancy": "occupied"})
    takes(app, detector, Turns(app.bus, monkeypatch))
    held.now += 1.0  # More than the confirm time.

    assert drained(
        witness, lambda: rows(heard, SETTLED) != []
    ), "the level never settled"
    assert rows(heard, SETTLED)[-1]["addr"] == END
    assert app.running, "the app stopped on its own"
    detector.close()
    witness.close()


def crossing_into_up_e(
    broker: Broker, witness: MqttBus, heard: list[tuple[str, Payload]]
) -> MqttBus:
    """A train `layout` drives, running from `up_w` into `up_e`, whose far
    sensor is `up_e.B`: the railroad's stock given an addressed car before the
    app reads it, the three sensors the move reads, `up_w.B` and those of
    `up_e`, reading `clear` (#2218), the power on, the
    railroad in `automatic` and the move acted on. The train runs at its
    maximum speed of 0.5 km/h (`with_a_railcar`). What comes back is the client that
    said all of it, for the far sensor's report."""
    hand = MqttBus(port=broker.port)
    assert hand.wait_connected()

    def reported() -> bool:
        """A report is not retained, so one sent before `layout` subscribes is
        lost. A sensor reports again, and so does this (#1147)."""
        for end in (f"{BLOCK}.B", "up_e.A", FAR):
            hand.publish(SENSOR, {"addr": end, "occupancy": "clear"})
        return all(
            rows(heard, f"{SETTLED_SENSOR}/{end}") != [] for end in (f"{BLOCK}.B", FAR)
        )

    assert drained(witness, reported), "the sensors never read clear"
    hand.publish(DEVICE_TRACK, {"power": "on"})
    hand.publish(DRIVING_WANTED, {"driving": "automatic"})
    hand.publish(PLACED, {"train": "railcar", "block": BLOCK})
    hand.publish(
        FACING,
        {"facing": {"railcar": f"{BLOCK}.A-to-B"}, "leading": {"railcar": "head"}},
    )
    hand.publish(
        ALIGN, {"connection": "crossover", "transit": "up_straight", "points": []}
    )
    hand.publish(
        MOVE,
        {
            "train": "railcar",
            "connection": "crossover",
            "transit": "up_straight",
            "into": "up_e",
            "last": True,
        },
    )
    assert drained(
        witness, lambda: [row["speed"] for row in rows(heard, RAILCAR)][-1:] == [0.002]
    ), "the move was never driven"
    return hand


def test_a_far_sensor_report_mid_period_stops_the_train_and_stands_on_time(
    broker: Broker,
    store: Store,
    root: Path,
    held: Held,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The loop waits on the bus and on the next count: with a period of a
    minute the far sensor's first `occupied` report writes the `0.0` well
    inside the period, and the level is on `state/settled/sensor` once the
    confirm time, 0.3 s, is over, where a loop that waited out its period would
    say both up to a minute late (rails49/control#1461)."""
    with_a_railcar(root)
    (root / "installation.yaml").write_text("sensor_silence: 60\n")
    store.start()
    slow = App(broker, store, period_s=60.0)
    witness, heard = watching(broker)
    idle = threading.Event()
    wait = slow.bus.wait

    def waits(timeout_s: float) -> bool:
        """A wait for the next count is over at once, with its time passed on
        the clock. One for the period goes on until a message ends it."""
        if wait(0):
            return True
        if timeout_s < slow.period_s:
            # A sum of floats can fall short of the count by less than this.
            held.now += max(timeout_s, 0.001)
            return False
        idle.set()
        came = wait(timeout_s)
        idle.clear()
        return came

    monkeypatch.setattr(slow.bus, "wait", waits)
    try:
        slow.start()
        assert drained(witness, lambda: rows(heard, TAKEN) != []), "it never came up"
        hand = crossing_into_up_e(broker, witness, heard)
        settled = f"{SETTLED_SENSOR}/{FAR}"
        # The head in first: a far sensor's report before it is not the train
        # (#1492).
        hand.publish(SENSOR, {"addr": "up_e.A", "occupancy": "occupied"})
        assert drained(
            witness,
            lambda: rows(heard, f"{SETTLED_SENSOR}/up_e.A")[-1]["occupancy"]
            == "occupied",
        ), "the head never settled"
        assert until(idle.is_set), "it never waited for its period"

        began = held.now
        hand.publish(SENSOR, {"addr": FAR, "occupancy": "occupied"})

        assert drained(
            witness, lambda: rows(heard, RAILCAR)[-1]["speed"] == 0.0
        ), "the stop waited for the period"
        assert drained(
            witness, lambda: rows(heard, settled)[-1]["occupancy"] == "occupied"
        ), "the level that stood waited for the period"
        assert until(idle.is_set), "it never waited for its period"
        assert held.now - began == pytest.approx(CONFIRM_TIME_S, abs=0.01)
        stopped_in_a_wait(slow.bus, slow.stopping, monkeypatch)
        hand.publish(SENSOR, {})  # It ends the wait of a minute.
        assert until(lambda: not slow.running), "it never ended"
        hand.close()
    finally:
        slow.stop()
        witness.close()


def test_a_stop_set_mid_period_ends_the_app_within_one_period(
    broker: Broker, store: Store, app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, TAKEN) != []), "no start"

    waits = stopped_in_a_wait(app.bus, app.stopping, monkeypatch)

    assert until(lambda: not app.running), "it never ended"
    assert len(waits) == 1 and waits[0] <= app.period_s, f"it waited {waits}"
    witness.close()


def test_a_layout_built_on_a_railroad_says_once_a_second_that_it_is_up(
    broker: Broker,
    store: Store,
    app: App,
    held: Held,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """What something off the box watches to cut track power when the box goes
    silent (#716): said over and over while it is built, at the beat of the
    monotonic clock rather than once a turn — the loop here turns every
    10 ms, and a frame a turn would be the period leaking onto the wire."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, ALIVE_CONFIRMED) != []), "not said"

    says_it_each_second(
        app.bus,
        witness,
        lambda: rows(heard, ALIVE_CONFIRMED),
        Turns(app.bus, monkeypatch),
        held,
    )
    assert all(payload == {} for payload in rows(heard, ALIVE_CONFIRMED))
    witness.close()


def test_a_layout_built_on_a_railroad_says_the_fast_clock_once_a_second(
    broker: Broker,
    store: Store,
    app: App,
    held: Held,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every page draws the time it is sent and reads no wall clock of its own
    (ADR-0090): a time of day in whole seconds, and the speed-up, which is 1
    on a railroad with no start time of its own. At the beat of the monotonic
    clock, as `alive_confirmed` is, and not once a turn."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, CLOCK) != []), "no clock came"

    says_it_each_second(
        app.bus,
        witness,
        lambda: rows(heard, CLOCK),
        Turns(app.bus, monkeypatch),
        held,
    )
    said = rows(heard, CLOCK)
    assert all(set(payload) == {"at", "time", "speed_up"} for payload in said)
    assert all(payload["speed_up"] == 1 for payload in said)
    assert all(isinstance(payload["time"], int) for payload in said)
    assert all(0 <= payload["time"] < 24 * 60 * 60 for payload in said)
    witness.close()


def test_a_railroad_is_loaded_at_the_start_time_it_keeps(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    """Not the box's time of day (ADR-0090, decision 4)."""
    (root / "layouts" / f"{NAME}.clock.yaml").write_text(
        "start: '03:15'\nspeed_up: 4\n"
    )
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, CLOCK) != []), "no clock came"
    said = rows(heard, CLOCK)[0]
    assert said["speed_up"] == 4
    assert 3 * 3600 + 15 * 60 <= said["time"] < 3 * 3600 + 15 * 60 + 4 * 5
    witness.close()


def test_the_fast_clock_stands_while_power_is_off_and_runs_while_it_is_on(
    broker: Broker,
    store: Store,
    app: App,
    root: Path,
    held: Held,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The rule both bindings keep (`lib/clock_row.py`, #1350), by the power
    this app states: it comes up `off`, so the clock repeats its start time;
    it runs once the supply reports `on`; and after a press of OFF it repeats
    the time it stood at. At a speed-up of 60 a clock that runs moves a
    minute between two rows a second apart."""
    start = 3 * 3600 + 15 * 60
    (root / "layouts" / f"{NAME}.clock.yaml").write_text(
        "start: '03:15'\nspeed_up: 60\n"
    )
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, CLOCK) != []), "no clock came"
    assert rows(heard, CLOCK)[-1]["time"] == start
    turns = Turns(app.bus, monkeypatch)

    def a_second_on() -> object:
        """What the clock reads a second after what the app has published so
        far, its power among it."""
        takes(app, app.bus, turns)
        said = len(rows(heard, CLOCK))
        held.now += 1.0
        assert drained(witness, lambda: len(rows(heard, CLOCK)) > said), "no clock came"
        return rows(heard, CLOCK)[-1]["time"]

    assert a_second_on() == start

    hand = MqttBus(port=broker.port)
    assert hand.wait_connected()
    hand.publish(POWER_WANTED, {"power": "on"})
    assert drained(
        witness, lambda: rows(heard, WANTED_TRACK)[-1]["power"] == "on"
    ), "the press was dropped"
    hand.publish(DEVICE_TRACK, {"power": "on"})
    assert drained(
        witness, lambda: rows(heard, POWER)[-1]["power"] == "on"
    ), "the power never came on"
    assert a_second_on() == start + 60, "the clock stood with power on"

    hand.publish(POWER_WANTED, {"power": "off"})
    assert drained(
        witness, lambda: rows(heard, POWER)[-1]["power"] == "off"
    ), "the press was dropped"
    assert a_second_on() == start + 60, "the clock ran with power off"
    hand.close()
    witness.close()


def test_a_railroad_that_keeps_no_clock_has_none_written(
    broker: Broker,
    store: Store,
    app: App,
    root: Path,
) -> None:
    """Started at the box's time, which is not kept until somebody sets it.
    What is kept is written in order, so a clock kept at the start would be
    there before the settings are."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, CLOCK) != []), "no clock came"
    witness.publish(SETTINGS_WANTED, {"point_gap": 1.5})
    assert until(
        (root / "layouts" / f"{NAME}.settings.yaml").exists
    ), "the settings were never kept"
    assert not (root / "layouts" / f"{NAME}.clock.yaml").exists()
    witness.close()


def test_the_clock_a_person_sets_is_kept_with_the_railroad(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, CLOCK) != []), "no clock came"
    witness.publish(CLOCK_WANTED, {"time": 8 * 3600 + 30 * 60 + 12, "speed_up": 8})
    path = root / "layouts" / f"{NAME}.clock.yaml"
    assert until(
        lambda: path.exists() and "08:30" in path.read_text()
    ), "the clock was never kept"
    assert AssetStore(root).clock(NAME) == {"start": "08:30", "speed_up": 8.0}
    witness.close()


def test_a_layout_built_on_a_railroad_takes_the_clock_a_person_sets(
    broker: Broker, store: Store, app: App
) -> None:
    """A person sets the clock from any page (ADR-0090, decision 2), and every
    page is told at once rather than at the next beat."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, CLOCK) != []), "no clock came"

    witness.publish(CLOCK_WANTED, {"time": 8 * 3600, "speed_up": 8})
    assert drained(
        witness, lambda: any(row["speed_up"] == 8 for row in rows(heard, CLOCK))
    ), "the clock was never set"
    said = next(row for row in rows(heard, CLOCK) if row["speed_up"] == 8)
    assert 8 * 3600 <= said["time"] < 8 * 3600 + 8 * 2
    witness.close()


DAY_3_10 = 3 * 86400 + 10 * 3600
"""3d10:00: ten in the morning of day 3, in seconds since midnight of day 0."""


def test_a_rebuild_keeps_the_fast_clock_and_another_railroad_starts_on_day_0(
    broker: Broker,
    store: Store,
    app: App,
    root: Path,
    held: Held,
) -> None:
    """A rebuild under the same name starts the clock where the last build's
    stood, day included, at its speed-up (#1372). A build of another railroad
    starts on day 0 at the start that railroad keeps (ADR-0090, decision 4)."""
    drawn(root, "facing-pair")
    (root / "layouts" / "facing-pair.clock.yaml").write_text(
        "start: '03:15'\nspeed_up: 4\n"
    )
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, CLOCK) != []), "no clock came"
    witness.publish(CLOCK_WANTED, {"time": DAY_3_10, "speed_up": 8})
    assert drained(
        witness, lambda: any(row["speed_up"] == 8 for row in rows(heard, CLOCK))
    ), "the clock was never set"

    witness.publish(RAILROAD_WANTED, {"railroad": NAME})
    assert drained(
        witness, lambda: built(heard, CLOCK, 2) != []
    ), "the rebuild said no clock"
    held.now += 1.0
    assert drained(
        witness, lambda: len(built(heard, CLOCK, 2)) == 2
    ), "the rebuild said its clock only once"
    assert {(row["time"], row["speed_up"]) for row in built(heard, CLOCK, 2)} == {
        (DAY_3_10, 8)
    }

    witness.publish(RAILROAD_WANTED, {"railroad": "facing-pair"})
    assert drained(
        witness, lambda: built(heard, CLOCK, 3) != []
    ), "the other railroad said no clock"
    first = built(heard, CLOCK, 3)[0]
    assert (first["time"], first["speed_up"]) == (3 * 3600 + 15 * 60, 4)
    witness.close()


def test_a_railroad_is_loaded_at_the_settings_it_keeps(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    """Not the defaults (#1126)."""
    (root / "layouts" / f"{NAME}.settings.yaml").write_text("point_gap: 2.5\n")
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings came"
    assert rows(heard, SETTINGS)[0]["point_gap"] == 2.5
    witness.close()


def test_a_railroad_that_keeps_no_settings_runs_at_the_default_gap(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    """Half a second, and nothing kept until somebody sets it (#1127)."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings came"
    assert rows(heard, SETTINGS)[0]["point_gap"] == POINT_GAP_S == 0.5
    assert not (root / "layouts" / f"{NAME}.settings.yaml").exists()
    witness.close()


def test_settings_the_store_cannot_read_are_the_defaults(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    """A setting is no reason not to build a railroad (#1126)."""
    (root / "layouts" / f"{NAME}.settings.yaml").write_text("point_gap: 9\n")
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings came"
    assert rows(heard, SETTINGS)[0]["point_gap"] == POINT_GAP_S
    witness.close()


def test_the_settings_a_person_sets_are_said_and_kept_with_the_railroad(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    """Said at once to every page, and written beside the railroad's other
    documents with no rebuild (#1126)."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings came"
    witness.publish(SETTINGS_WANTED, {"point_gap": 1.5})
    assert drained(
        witness, lambda: any(row["point_gap"] == 1.5 for row in rows(heard, SETTINGS))
    ), "the settings were never said"
    path = root / "layouts" / f"{NAME}.settings.yaml"
    assert until(
        lambda: path.exists() and "1.5" in path.read_text()
    ), "the settings were never kept"
    assert AssetStore(root).settings(NAME) == {
        "point_gap": 1.5,
        "short_blocks": False,
    }
    witness.close()


def test_short_blocks_a_person_sets_is_kept_and_a_layout_started_after_says_it(
    broker: Broker, store: Store, root: Path
) -> None:
    """Said at once, written to the railroad's `settings.yaml` beside the gap
    as it stood, and read by the next app to start (#1286)."""
    store.start()
    first = App(broker, store)
    witness, heard = watching(broker)
    path = root / "layouts" / f"{NAME}.settings.yaml"
    try:
        first.start()
        assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings"
        assert rows(heard, SETTINGS)[0]["short_blocks"] is False
        witness.publish(SETTINGS_WANTED, {"short_blocks": True})
        assert drained(
            witness,
            lambda: any(row["short_blocks"] is True for row in rows(heard, SETTINGS)),
        ), "it was never said"
        assert until(path.exists), "never kept"
        assert AssetStore(root).settings(NAME) == {
            "point_gap": POINT_GAP_S,
            "short_blocks": True,
        }
    finally:
        first.stop()
        # The row the first one left would say true whatever the next one read.
        taken_off(witness, broker, SETTINGS)
        witness.close()

    witness, heard = watching(broker)
    second = App(broker, store)
    try:
        second.start()
        assert drained(
            witness,
            lambda: any(
                row.get("short_blocks") is True for row in rows(heard, SETTINGS)
            ),
        ), "the next layout never said the kept short_blocks"
    finally:
        second.stop()
        witness.close()


def test_a_railroad_and_installation_keeping_no_settings_say_the_defaults(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    """Five seconds and no `speeds`, and neither document written until
    somebody sets one (#1132, #1666, rails49/.github#90)."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings came"
    said = rows(heard, SETTINGS)[0]
    assert "speeds" not in said
    assert said["throttle_silence"] == THROTTLE_SILENCE_S == 5.0
    assert said["sensor_silence"] == SENSOR_SILENCE_S == 3.0
    assert said["arrival_allowance"] == ARRIVAL_ALLOWANCE_S == 60.0
    assert said["confirm_time"] == CONFIRM_TIME_S == 0.3
    assert said["clear_hold"] == CLEAR_HOLD_S == 1.0
    assert said["scale"] == SCALE == "N"
    assert not (root / "installation.yaml").exists()
    witness.close()


def test_the_app_starts_at_the_throttle_silence_the_installation_keeps(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    (root / "installation.yaml").write_text("throttle_silence: 12\n")
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings came"
    assert rows(heard, SETTINGS)[0]["throttle_silence"] == 12.0
    witness.close()


def test_a_throttle_silence_the_store_cannot_read_is_the_default(
    broker: Broker, store: Store, root: Path
) -> None:
    """Said, and run as none would be: a setting is no reason not to come up
    (#1132)."""
    (root / "installation.yaml").write_text("throttle_silence: 1\n")
    store.start()
    said: list[str] = []
    app = App(broker, store, log=said.append)
    witness, heard = watching(broker)
    try:
        app.start()
        assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings came"
        assert rows(heard, SETTINGS)[0]["throttle_silence"] == THROTTLE_SILENCE_S
        assert any("installation's settings are the defaults" in line for line in said)
    finally:
        app.stop()
        witness.close()


def test_a_sensor_silence_a_person_sets_is_kept_and_a_layout_started_after_says_it(
    broker: Broker, store: Store, root: Path
) -> None:
    """Said at once, written to `installation.yaml` beside the throttle
    silence, and read by the next app to start (#1149)."""
    store.start()
    first = App(broker, store)
    witness, heard = watching(broker)
    try:
        first.start()
        assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings"
        witness.publish(SETTINGS_WANTED, {"sensor_silence": 10})
        assert drained(
            witness,
            lambda: any(row["sensor_silence"] == 10 for row in rows(heard, SETTINGS)),
        ), "the silence was never said"
        assert until((root / "installation.yaml").exists), "never kept"
        assert AssetStore(root).installation() == {
            "throttle_silence": THROTTLE_SILENCE_S,
            "sensor_silence": 10.0,
            "arrival_allowance": ARRIVAL_ALLOWANCE_S,
            "confirm_time": CONFIRM_TIME_S,
            "clear_hold": CLEAR_HOLD_S,
            "scale": SCALE,
            "report_delay": REPORT_DELAY_S,
        }
    finally:
        first.stop()
        # The row the first one left would say 10 whatever the next one read.
        taken_off(witness, broker, SETTINGS)
        witness.close()

    witness, heard = watching(broker)
    second = App(broker, store)
    try:
        second.start()
        assert drained(
            witness,
            lambda: any(
                row.get("sensor_silence") == 10 for row in rows(heard, SETTINGS)
            ),
        ), "the next layout never said the kept silence"
    finally:
        second.stop()
        witness.close()


def test_an_arrival_allowance_a_person_sets_is_kept_and_a_layout_started_after_says_it(
    broker: Broker, store: Store, root: Path
) -> None:
    """Said at once, written to `installation.yaml` beside the two silences,
    and read by the next app to start (#1188)."""
    store.start()
    first = App(broker, store)
    witness, heard = watching(broker)
    try:
        first.start()
        assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings"
        witness.publish(SETTINGS_WANTED, {"arrival_allowance": 120})
        assert drained(
            witness,
            lambda: any(
                row["arrival_allowance"] == 120 for row in rows(heard, SETTINGS)
            ),
        ), "the allowance was never said"
        assert until((root / "installation.yaml").exists), "never kept"
        assert AssetStore(root).installation() == {
            "throttle_silence": THROTTLE_SILENCE_S,
            "sensor_silence": SENSOR_SILENCE_S,
            "arrival_allowance": 120.0,
            "confirm_time": CONFIRM_TIME_S,
            "clear_hold": CLEAR_HOLD_S,
            "scale": SCALE,
            "report_delay": REPORT_DELAY_S,
        }
    finally:
        first.stop()
        # The row the first one left would say 120 whatever the next one read.
        taken_off(witness, broker, SETTINGS)
        witness.close()

    witness, heard = watching(broker)
    second = App(broker, store)
    try:
        second.start()
        assert drained(
            witness,
            lambda: any(
                row.get("arrival_allowance") == 120 for row in rows(heard, SETTINGS)
            ),
        ), "the next layout never said the kept allowance"
    finally:
        second.stop()
        witness.close()


def test_a_confirm_time_and_clear_hold_a_person_sets_are_kept_and_a_layout_started_after_says_them(
    broker: Broker, store: Store, root: Path
) -> None:
    """Said at once, written to `installation.yaml` beside the silences, and
    read by the next app to start (rails49/.github#88)."""
    store.start()
    first = App(broker, store)
    witness, heard = watching(broker)
    try:
        first.start()
        assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings"
        witness.publish(SETTINGS_WANTED, {"confirm_time": 2, "clear_hold": 0})
        assert drained(
            witness,
            lambda: any(row["confirm_time"] == 2 for row in rows(heard, SETTINGS)),
        ), "the confirm time was never said"
        assert until((root / "installation.yaml").exists), "never kept"
        assert AssetStore(root).installation() == {
            "throttle_silence": THROTTLE_SILENCE_S,
            "sensor_silence": SENSOR_SILENCE_S,
            "arrival_allowance": ARRIVAL_ALLOWANCE_S,
            "confirm_time": 2.0,
            "clear_hold": 0.0,
            "scale": SCALE,
            "report_delay": REPORT_DELAY_S,
        }
    finally:
        first.stop()
        # The row the first one left would say 2 whatever the next one read.
        taken_off(witness, broker, SETTINGS)
        witness.close()

    witness, heard = watching(broker)
    second = App(broker, store)
    try:
        second.start()
        assert drained(
            witness,
            lambda: any(
                row.get("confirm_time") == 2 and row.get("clear_hold") == 0
                for row in rows(heard, SETTINGS)
            ),
        ), "the next layout never said the kept confirm time and clear hold"
    finally:
        second.stop()
        witness.close()


def test_a_scale_a_person_sets_is_kept_and_a_layout_started_after_says_it(
    broker: Broker, store: Store, root: Path
) -> None:
    """Said at once, written to `installation.yaml` beside the silences, and
    read by the next app to start, `0` still a string (rails49/.github#90)."""
    store.start()
    first = App(broker, store)
    witness, heard = watching(broker)
    try:
        first.start()
        assert drained(witness, lambda: rows(heard, SETTINGS) != []), "no settings"
        witness.publish(SETTINGS_WANTED, {"scale": "0"})
        assert drained(
            witness,
            lambda: any(row["scale"] == "0" for row in rows(heard, SETTINGS)),
        ), "the scale was never said"
        assert until((root / "installation.yaml").exists), "never kept"
        assert AssetStore(root).installation() == {
            "throttle_silence": THROTTLE_SILENCE_S,
            "sensor_silence": SENSOR_SILENCE_S,
            "arrival_allowance": ARRIVAL_ALLOWANCE_S,
            "confirm_time": CONFIRM_TIME_S,
            "clear_hold": CLEAR_HOLD_S,
            "scale": "0",
            "report_delay": REPORT_DELAY_S,
        }
    finally:
        first.stop()
        # The row the first one left would say 0 whatever the next one read.
        taken_off(witness, broker, SETTINGS)
        witness.close()

    witness, heard = watching(broker)
    second = App(broker, store)
    try:
        second.start()
        assert drained(
            witness,
            lambda: any(row.get("scale") == "0" for row in rows(heard, SETTINGS)),
        ), "the next layout never said the kept scale"
    finally:
        second.stop()
        witness.close()


def test_a_throttle_silence_a_person_sets_is_kept_and_outlives_a_load(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    """Written to `installation.yaml`, said at once, and the one the next
    railroad loaded starts at: it is the installation's, not the railroad's
    (#1132)."""
    drawn(root, "facing-pair")
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, POWER) != []), "no power"
    witness.publish(SETTINGS_WANTED, {"throttle_silence": 10})
    assert drained(
        witness,
        lambda: any(row["throttle_silence"] == 10 for row in rows(heard, SETTINGS)),
    ), "the silence was never said"
    path = root / "installation.yaml"
    assert until(path.exists), "the silence was never kept"
    assert AssetStore(root).installation() == {
        "throttle_silence": 10.0,
        "sensor_silence": SENSOR_SILENCE_S,
        "arrival_allowance": ARRIVAL_ALLOWANCE_S,
        "confirm_time": CONFIRM_TIME_S,
        "clear_hold": CLEAR_HOLD_S,
        "scale": SCALE,
        "report_delay": REPORT_DELAY_S,
    }
    assert not (root / "layouts" / f"{NAME}.settings.yaml").exists()

    witness.publish(RAILROAD_WANTED, {"railroad": "facing-pair"})
    assert drained(
        witness,
        lambda: (
            rows(heard, RAILROAD)[-1].get("name") == "facing-pair"
            and len(rows(heard, SETTINGS)) >= 3
        ),
    ), "the other railroad was never loaded"
    assert rows(heard, SETTINGS)[-1]["throttle_silence"] == 10.0
    witness.close()


def test_the_fast_clock_is_cleared_with_the_other_layout_rows() -> None:
    """A railroad loaded starts on a broker holding nothing of the last one
    (ADR-0060), the clock included: the next build starts it again."""
    assert CLOCK in OWNED


def test_the_settings_are_cleared_with_the_other_layout_rows() -> None:
    """The next build says them again for the railroad it loads (#1125)."""
    assert SETTINGS in OWNED


def test_a_load_clears_the_overdue_trains_and_the_next_build_says_none(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    """A train another railroad left overdue says nothing here, so the row is
    cleared with the others this app owns and the next build says it empty
    (#1189, ADR-0060)."""
    assert OVERDUE in OWNED
    drawn(root, "facing-pair")
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, OVERDUE) != []), "no row came"
    assert rows(heard, OVERDUE)[-1]["trains"] == []

    witness.publish(RAILROAD_WANTED, {"railroad": "facing-pair"})
    assert drained(
        witness,
        lambda: (
            rows(heard, RAILROAD)[-1].get("name") == "facing-pair"
            and len(rows(heard, OVERDUE)) >= 2
        ),
    ), "the next build never said the row"
    assert rows(heard, OVERDUE)[-1]["trains"] == []
    witness.close()


def test_a_load_clears_the_forced_stops_and_the_next_build_says_none(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    assert FORCED_STOPS in OWNED
    drawn(root, "facing-pair")
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, FORCED_STOPS) != []), "no row came"
    assert rows(heard, FORCED_STOPS)[-1]["trains"] == []

    witness.publish(RAILROAD_WANTED, {"railroad": "facing-pair"})
    assert drained(
        witness,
        lambda: (
            rows(heard, RAILROAD)[-1].get("name") == "facing-pair"
            and len(rows(heard, FORCED_STOPS)) >= 2
        ),
    ), "the next build never said the row"
    assert rows(heard, FORCED_STOPS)[-1]["trains"] == []
    witness.close()


def test_a_load_clears_the_set_transits_and_the_next_build_says_none(
    broker: Broker, store: Store, app: App, root: Path
) -> None:
    """A transit listed on one railroad names nothing on the next, so the row
    is cleared with the others this app owns and the next build says it empty
    (#1425, ADR-0060)."""
    assert SET in OWNED
    drawn(root, "facing-pair")
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, SET) != []), "no row came"
    assert rows(heard, SET)[-1]["transits"] == []
    witness.publish(
        "tc49/layout/align",
        {"connection": "west_ladder", "transit": "to_dn", "points": []},
    )
    assert drained(
        witness, lambda: rows(heard, SET)[-1]["transits"] == ["west_ladder.to_dn"]
    ), "the align listed nothing"

    witness.publish(RAILROAD_WANTED, {"railroad": "facing-pair"})
    assert drained(
        witness,
        lambda: (
            rows(heard, RAILROAD)[-1].get("name") == "facing-pair"
            and rows(heard, SET)[-1]["transits"] == []
        ),
    ), "the next build never said the row"
    witness.close()


def test_a_settled_reading_the_last_process_left_is_gone_coming_up(
    broker: Broker, store: Store, app: App
) -> None:
    """Every sensor is on `state/unknown_sensors` until it settles after a
    restart, so no reading of the last run is read as current (#1168)."""
    store.start()
    left = MqttBus(port=broker.port)
    assert left.wait_connected()
    left.publish(SETTLED, {"addr": END, "occupancy": "occupied"})
    assert until(lambda: SETTLED in left.last_values)
    left.close()

    witness, heard = watching(broker)
    app.start()

    assert drained(witness, lambda: rows(heard, TAKEN) != []), "it never came up"
    assert until(
        lambda: SETTLED not in picture(broker)
    ), "the last run's reading is still held"
    witness.close()


@pytest.mark.parametrize("railroad", ["facing-pair", NAME])
def test_a_load_clears_the_settled_readings(
    broker: Broker,
    store: Store,
    app: App,
    root: Path,
    held: Held,
    railroad: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Another railroad's name for a sensor says nothing here, and a rebuild
    under the same name starts every sensor on the list again (#1168)."""
    drawn(root, "facing-pair")
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, CLOCK) != []), "it never came up"
    witness.publish(SENSOR, {"addr": END, "occupancy": "occupied"})
    takes(app, witness, Turns(app.bus, monkeypatch))
    held.now += 1.0  # More than the confirm time.
    assert drained(
        witness, lambda: rows(heard, SETTLED) != []
    ), "the reading never settled"
    assert witness.last_values[SETTLED]["occupancy"] == "occupied"
    built = rows(heard, RAILROAD)[-1]["at"]

    witness.publish(RAILROAD_WANTED, {"railroad": railroad})

    assert drained(
        witness,
        lambda: (
            rows(heard, RAILROAD)[-1]["at"] != built
            and rows(heard, RAILROAD)[-1].get("name") == railroad
            and rows(heard, RAILROAD)[-1].get(BUILT) is True
        ),
    ), "the railroad was never loaded"
    assert until(
        lambda: SETTLED not in picture(broker)
    ), "the reading outlived the load"
    witness.close()


def test_a_report_naming_a_wildcard_does_not_take_the_app_down(
    broker: Broker,
    store: Store,
    app: App,
    held: Held,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A name that reaches a topic is a name a broker's client can refuse with
    a raise, and whoever typed it must not be able to end the app (#1168)."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    assert drained(witness, lambda: rows(heard, CLOCK) != []), "it never came up"
    witness.publish(SENSOR, {"addr": "up+w.A", "occupancy": "occupied"})
    witness.publish(SENSOR, {"addr": END, "occupancy": "occupied"})
    takes(app, witness, Turns(app.bus, monkeypatch))
    held.now += 1.0  # More than the confirm time.

    # The two settle in the order they were reported.
    assert drained(
        witness, lambda: rows(heard, SETTLED) != []
    ), "the app stopped on a report"
    witness.close()


def test_a_layout_standing_with_no_railroad_says_nothing(
    broker: Broker, store: Store
) -> None:
    """Standing is up with nothing built, and nothing a cut of track power
    would interrupt: loading a railroad needs the power off anyway. Until it
    is built on one it says that it is on none, and nothing else."""
    store.start()
    said: list[str] = []
    app = App(broker, store, railroad="nowhere", log=said.append)
    witness, heard = watching(broker)
    try:
        app.start()
        assert until(lambda: any("standing" in line for line in said)), "never stood"
        witness.publish(RAILROAD_WANTED, {"railroad": NAME})
        assert drained(
            witness, lambda: built(heard, CLOCK, 2) != []
        ), "it was not built on the railroad named"
        topics = [topic for topic, _ in heard]
        assert topics[:3] == [RAILROAD, RAILROAD_WANTED, RAILROAD]
        assert [row["name"] for row in rows(heard, RAILROAD)] == ["", NAME]
    finally:
        app.stop()
        witness.close()


def broken(root: Path, railroad: str) -> None:
    """`railroad`'s drawing with its last wire gone, which leaves a dangling
    pin: a drawing that is not a valid drawing, as a track plan being rebuilt
    is (ADR-0085)."""
    drawing = root / "layouts" / f"{railroad}.drawing.yaml"
    document = yaml.safe_load(drawing.read_text())
    document["wires"] = document["wires"][:-1]
    drawing.write_text(yaml.safe_dump(document, sort_keys=False))


def test_a_saved_drawing_that_does_not_derive_names_the_railroad_not_built(
    broker: Broker, store: Store, root: Path, app: App
) -> None:
    """A save names the loaded railroad again (ADR-0071), and the store then
    holds a drawing with a dangling pin under that name. The app stays up on
    what it was built on, and the row names the railroad with `built: false`
    so the page keeps the drawing open for the fix. The fix saved is the
    build arriving: `built: true` with a new stamp (ADR-0085, decision 4)."""
    store.start()
    witness, heard = watching(broker)
    app.start()
    # Power, not the railroad row: the constructor says power after the row,
    # and the gesture is dropped until the app has heard power read off.
    assert drained(witness, lambda: rows(heard, POWER) != []), "no power"
    assert rows(heard, RAILROAD)[-1][BUILT] is True
    drawing = root / "layouts" / f"{NAME}.drawing.yaml"
    valid = drawing.read_text()

    broken(root, NAME)
    hand = MqttBus(port=broker.port)
    assert hand.wait_connected()
    hand.publish(RAILROAD_WANTED, {"railroad": NAME})

    assert drained(witness, lambda: len(rows(heard, RAILROAD)) == 2), "not named"
    assert app.running, "the app stopped"
    unbuilt = rows(heard, RAILROAD)[-1]
    assert (unbuilt["name"], unbuilt[BUILT]) == (NAME, False)
    assert AssetStore(root).loaded() == NAME

    drawing.write_text(valid)
    hand.publish(RAILROAD_WANTED, {"railroad": NAME})

    assert drained(
        witness, lambda: rows(heard, RAILROAD)[-1].get(BUILT) is True
    ), "the fix was never built"
    rebuilt = rows(heard, RAILROAD)[-1]
    assert rebuilt["name"] == NAME
    assert rebuilt["at"] != unbuilt["at"]
    hand.close()
    witness.close()
