"""A request for the train's own block sends it round, with the scheduler,
the dispatcher and the simulator on one bus (#2294).

A timetable entry that names the train's own block is one lap, and Send to
start blocks turns a train that stands in its start block the wrong way
round. The simulator has a fast clock that runs one minute for each second
of its run clock, and `tc49.lib.invariants` is held throughout.
"""

from collections.abc import Callable
from typing import Any

from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import leaf

from tc49.bench.runner import NONCE, facing, placement
from tc49.dispatcher import Dispatcher
from tc49.lib.clock_row import FastClockRow
from tc49.lib.fast_clock import FastClock, KeptClock
from tc49.lib.layout import Layout
from tc49.lib.scenario import TrainSpec
from tc49.lib.timetable import Timetable, read_timetable
from tc49.scheduler import Scheduler
from tc49.simulator import Simulator
from tests.dispatcher.test_stopping_places import reversing_loop
from tests.harness import stock
from tests.invariants import checked
from tests.scheduler.test_recording import Store
from tests.system.test_vias_on_one_bus import station_loop

SIX = 6 * 3600
"""06:00 in seconds since midnight, where the fast clock starts."""

POWER_WANTED = "tc49/layout/power_wanted"
TIMETABLE_WANTED = "tc49/schedule/timetable_wanted"
START_WANTED = "tc49/schedule/timetable_start_wanted"
TO_START_WANTED = "tc49/schedule/timetable_to_start_wanted"
FACING = "tc49/schedule/state/facing"
ALLOCATION = "tc49/dispatch/state/allocation"


class Railroad:
    """`layout` with every app on one bus, the trains standing as `stands`
    has them, power off and the store holding `held`."""

    def __init__(
        self, layout: Layout, stands: dict[str, TrainSpec], *held: Timetable
    ) -> None:
        roster = stock(**dict.fromkeys(stands, 500))
        self.clock = Clock()
        self.bus = InProcessBus(self.clock)
        self.heard: list[tuple[str, Payload]] = []
        self.bus.subscribe(
            "#", lambda topic, payload: self.heard.append((topic, payload))
        )
        stood = placement(stands)
        clock = FastClockRow(
            self.bus,
            FastClock(SIX, 60.0, self.clock.now),
            KeptClock(SIX, 60.0),
            lambda: self.clock.now,
            lambda kept: None,
        )
        self.simulator = Simulator(
            self.bus,
            layout,
            self.clock,
            stood,
            transit_s=1.0,
            clear_s=1.0,
            fast=lambda: clock,
        )
        Scheduler(self.bus, layout, facing(stands), nonce=NONCE, store=Store(*held))
        Dispatcher(self.bus, layout, roster, stood)
        checked(self.bus, layout, roster)
        self.bus.drain()

    def press(self, topic: str, payload: Payload) -> None:
        """A gesture as a page puts it on the bus."""
        self.bus.publish(topic, payload)
        self.bus.drain()

    def runs(self, until: Callable[[], bool]) -> None:
        """The simulator's live loop, its waits not slept, until `until`
        holds."""
        left = 200

        def stop() -> bool:
            nonlocal left
            if until():
                return True
            assert left, "the railroad did not get there in 200 turns"
            left -= 1
            return False

        self.simulator.run_live(3600.0, sleep=lambda seconds: None, stop=stop)

    def said(self, name: str) -> list[dict[str, Any]]:
        """Every payload heard on the topics whose leaf is `name`, in order."""
        return [dict(payload) for topic, payload in self.heard if leaf(topic) == name]

    def completed(self) -> list[str]:
        return [payload["id"] for payload in self.said("request_completed")]

    def routes(self) -> dict[str, list[str]]:
        """Each request's latest route, by id."""
        return {
            payload["id"]: payload["route"] for payload in self.said("route_chosen")
        }


LAP = read_timetable(
    {
        "timetable": "lap",
        "layout": "station-loop",
        "start": "06:00",
        "repeat": "1d00:00",
        "trains": {"t": {"at": "home", "facing": "A-to-B", "leading": "head"}},
        "entries": [
            {"at": "06:01", "train": "t", "to": ["home"]},
            {"at": "06:02", "train": "t", "to": ["east"]},
        ],
    }
)
"""`t` once round the loop from `home` and back, then on to `east`."""


def test_a_timetable_entry_that_names_the_trains_own_block_runs_one_lap() -> None:
    """The lap is still under way at 06:02. The next entry goes out once the
    lap has ended, and starts from `home`."""
    railroad = Railroad(station_loop(), {"t": TrainSpec("home", "A-to-B")}, LAP)
    railroad.press(TIMETABLE_WANTED, {"timetable": "lap"})
    railroad.press(POWER_WANTED, {"power": "on"})
    railroad.press(START_WANTED, {})

    railroad.runs(lambda: len(railroad.completed()) == 2)

    lap, on = railroad.said("request_submitted")
    assert lap["dest"] == ["home.A", "home.B"]
    route = railroad.routes()
    assert route[lap["id"]][:3] == ["home", "he.t", "east"]
    assert route[lap["id"]][-3:] == ["west", "wh.t", "home"]
    assert route[on["id"]] == ["home", "he.t", "east"]
    said = [
        (leaf(topic), payload["id"])
        for topic, payload in railroad.heard
        if leaf(topic) in ("request_submitted", "request_completed")
    ]
    assert said == [
        ("request_submitted", lap["id"]),
        ("request_completed", lap["id"]),
        ("request_submitted", on["id"]),
        ("request_completed", on["id"]),
    ]


TURNED = read_timetable(
    {
        "timetable": "turned",
        "layout": "reversing-loop",
        "start": "06:00",
        "repeat": "1d00:00",
        "trains": {"t": {"at": "T1", "facing": "B-to-A", "leading": "head"}},
        "entries": [],
    }
)
"""`t` recorded in `T1` pointing at its buffer."""


def test_send_to_start_blocks_turns_a_train_in_its_start_block_by_the_loop() -> None:
    """`t` stands in `T1` pointing away from the buffer, the other way round
    from the record. Send to start blocks sends it out, round the reversing
    loop and back into `T1` by `T1.B`, pointing as recorded."""
    railroad = Railroad(reversing_loop(), {"t": TrainSpec("T1", "A-to-B")}, TURNED)
    railroad.press(TIMETABLE_WANTED, {"timetable": "turned"})
    railroad.press(POWER_WANTED, {"power": "on"})
    railroad.press(TO_START_WANTED, {})

    railroad.runs(lambda: len(railroad.completed()) == 1)

    [sent] = railroad.said("request_submitted")
    assert sent["dest"] == ["T1.B"]
    assert "R" in railroad.routes()[sent["id"]]
    assert railroad.bus.last_values[ALLOCATION]["trains"] == {"t": "T1"}
    assert railroad.bus.last_values[FACING]["facing"] == {"t": "T1.B-to-A"}
    assert railroad.bus.last_values[FACING]["leading"] == {"t": "head"}
