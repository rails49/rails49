"""The last move of a join: a person drives the train with a throttle, held to
the shunting speed, up to the standing cars, and `layout` drives nothing itself
(#2130, docs/layout/README.md, *The last move of a join*).

Run on a line of three blocks, `w`, `x` and `y`, each entered at `.A` and left
at `.B`. `single`, one locomotive at address 3, stands in `w` with its nose to
`w.B`, and is granted into `x`. Every far signal shows `clear`.

Every sensor reads `clear` until a test says otherwise, and none goes silent.
The confirm time and the clear hold are half a second here.
"""

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import AUTOMATIC, MANUAL

from tc49.layout import LayoutInterface
from tc49.layout.interface import ARRIVAL_ALLOWANCE_S
from tc49.layout.momentum import SHUNTING_SPEED_KMH
from tc49.lib.layout import Layout
from tests.layout.railroad import (
    ALIGN,
    ALLOCATION,
    ASPECTS,
    BENCH_MAX_KMH,
    FORCED_STOPS,
    OVERDUE,
    SPEEDS,
    commanded,
    energised,
    faces,
    gives,
    move,
    reads,
    runs,
    speeds,
    stand,
    stock,
    switches,
    takes,
    turns,
)

BLOCKS = ("w", "x", "y")
TRAIN = "single"
STANDS = 0.5
NEVER_SILENT_S = 1e9
SHUNTING = SHUNTING_SPEED_KMH / 250
"""What the shunting speed writes, over the 250 km/h assumed at full."""


def line(stop_position: str) -> Layout:
    """The line, `x` with the stop position given."""
    return Layout.from_document(
        {
            "layout": "line",
            "blocks": {
                block: {
                    "length": 1000,
                    **({"stop_position": stop_position} if block == "x" else {}),
                }
                for block in BLOCKS
            },
            "connections": {
                "wx": {"transits": {"t": ["w.B", "x.A"]}},
                "xy": {"transits": {"t": ["x.B", "y.A"]}},
            },
        }
    )


class Rig:
    """The app on the line, `single` standing in `w` on a live railroad.

    `written` is every traction write since the rig was built."""

    def __init__(self, driving: str = AUTOMATIC, stop_position: str = "far") -> None:
        self.clock = Clock()
        self.bus = InProcessBus(self.clock)
        self.app = LayoutInterface(
            self.bus,
            line(stop_position),
            stock(),
            self.clock,
            NEVER_SILENT_S,
            sensor_silence_s=NEVER_SILENT_S,
            point_gap=0.0,
            confirm_time_s=STANDS,
            clear_hold_s=STANDS,
        )
        self.bus.drain()
        for block in BLOCKS:
            for end in "AB":
                reads(self.bus, f"{block}.{end}", "clear")
        self.runs(1.0)
        if driving == AUTOMATIC:
            switches(self.bus, AUTOMATIC)
        energised(self.bus)
        stand(self.bus, TRAIN, "w")
        faces(self.bus, **{TRAIN: "w.A-to-B"})
        self.bus.publish(ASPECTS, {"aspects": {f"{b}.B": "clear" for b in BLOCKS}})
        self.bus.drain()
        self.written = commanded(self.bus)

    def runs(self, seconds: float) -> None:
        """Time passing in steps of `STEP_S`, as the loop makes it pass."""
        runs(self.bus, self.app, self.clock, seconds)

    def crosses(self, join: bool | None = True) -> None:
        """The move into `x`, its `align` first."""
        self.bus.publish(ALIGN, {"connection": "wx", "transit": "t", "points": []})
        self.bus.drain()
        move(self.bus, TRAIN, "wx", "t", "x", last=True, join=join)

    def lists(self, granted: bool) -> None:
        """`state/allocation` listing `single`'s join, its last move granted
        where `granted`."""
        request = {"id": "g1", "train": TRAIN, "join": "ore"}
        self.bus.publish(
            ALLOCATION,
            {
                "trains": {TRAIN: "w"},
                "crossing": {},
                "kept": {},
                "requests": [{**request, "join_granted": True} if granted else request],
            },
        )
        self.bus.drain()

    def wrote(self) -> list[tuple[str, float]]:
        return speeds(self.written)

    def row(self) -> Payload:
        """`single`'s row on `state/speeds`."""
        rows: Payload = self.bus.last_values[SPEEDS]["speeds"]  # type: ignore[assignment]
        return rows[TRAIN]  # type: ignore[return-value]


def test_in_automatic_a_joins_move_writes_no_speed() -> None:
    rig = Rig()
    rig.crosses()
    rig.runs(5.0)
    assert rig.wrote() == []


@pytest.mark.parametrize("join", [None, False])
def test_a_move_that_is_no_joins_is_driven(join: bool | None) -> None:
    rig = Rig()
    rig.crosses(join)
    rig.runs(1.0)
    assert rig.wrote() != []


def test_a_joins_move_is_never_overdue() -> None:
    rig = Rig()
    rig.crosses()
    rig.runs(ARRIVAL_ALLOWANCE_S + 2.0)
    assert rig.bus.last_values[OVERDUE]["trains"] == []


@pytest.mark.parametrize("stop_position", ["far", "centered"])
def test_the_entered_blocks_sensors_stop_no_train_on_a_joins_move(
    stop_position: str,
) -> None:
    """The train comes in, the whole of it, and runs on to the far sensor."""
    rig = Rig(MANUAL, stop_position)
    rig.crosses()
    takes(rig.bus, TRAIN)
    turns(rig.bus, TRAIN, BENCH_MAX_KMH)
    rig.runs(2.0)
    reads(rig.bus, "x.A", "occupied")
    rig.runs(2.0)
    reads(rig.bus, "w.B", "clear")
    rig.runs(2.0)
    reads(rig.bus, "x.B", "occupied")
    rig.runs(3.0)

    assert rig.wrote() != []
    assert ("3", 0.0) not in rig.wrote()
    assert rig.bus.last_values[FORCED_STOPS]["trains"] == []


def test_a_far_sensor_going_unknown_stops_no_train_on_a_joins_move() -> None:
    """The whole train is in, the far sensor not reached."""
    rig = Rig(MANUAL)
    rig.crosses()
    takes(rig.bus, TRAIN)
    turns(rig.bus, TRAIN, BENCH_MAX_KMH)
    rig.runs(2.0)
    reads(rig.bus, "x.A", "occupied")
    rig.runs(2.0)
    reads(rig.bus, "w.B", "clear")
    reads(rig.bus, "x.A", "clear")
    rig.runs(2.0)
    reads(rig.bus, "x.B", "unknown", "a test")
    rig.runs(3.0)

    assert rig.wrote() != []
    assert ("3", 0.0) not in rig.wrote()


def test_a_held_train_is_held_to_the_shunting_speed_on_a_joins_move() -> None:
    rig = Rig()
    rig.crosses()
    takes(rig.bus, TRAIN)
    turns(rig.bus, TRAIN, BENCH_MAX_KMH, shunting=False)
    rig.runs(5.0)

    assert rig.wrote()[-1] == ("3", SHUNTING)
    assert rig.row()["shunting"] is True


def test_a_train_held_before_the_joins_move_is_held_to_the_shunting_speed() -> None:
    rig = Rig()
    takes(rig.bus, TRAIN)
    rig.crosses()
    turns(rig.bus, TRAIN, BENCH_MAX_KMH)
    rig.runs(5.0)

    assert rig.wrote()[-1] == ("3", SHUNTING)
    assert rig.row()["shunting"] is True


def test_a_train_let_go_of_on_a_joins_move_is_left_standing() -> None:
    rig = Rig()
    rig.crosses()
    takes(rig.bus, TRAIN)
    turns(rig.bus, TRAIN, BENCH_MAX_KMH)
    rig.runs(2.0)
    gives(rig.bus, TRAIN)
    rig.runs(2.0)

    assert rig.wrote()[-1] == ("3", 0.0)


def test_after_the_train_is_placed_its_throttle_takes_it_out_of_shunting() -> None:
    rig = Rig()
    rig.crosses()
    takes(rig.bus, TRAIN)
    turns(rig.bus, TRAIN, 0.0)
    stand(rig.bus, TRAIN, "x")
    faces(rig.bus, **{TRAIN: "x.A-to-B"})
    turns(rig.bus, TRAIN, 0.0, shunting=False)

    assert rig.row()["shunting"] is False


@pytest.mark.parametrize("granted", [True, False])
def test_the_join_lasts_while_the_allocation_says_its_last_move_is_granted(
    granted: bool,
) -> None:
    """A join cancelled `no_join`, or revoked at a restart of the dispatcher,
    ends with no placement."""
    rig = Rig()
    rig.crosses()
    takes(rig.bus, TRAIN)
    rig.lists(granted)
    turns(rig.bus, TRAIN, 0.0, shunting=False)

    assert rig.row()["shunting"] is granted


def test_a_join_ended_with_no_placement_has_the_far_sensor_stop_a_held_train() -> None:
    rig = Rig(MANUAL)
    rig.crosses()
    takes(rig.bus, TRAIN)
    turns(rig.bus, TRAIN, BENCH_MAX_KMH)
    rig.lists(False)
    rig.runs(2.0)
    reads(rig.bus, "x.A", "occupied")
    rig.runs(2.0)
    reads(rig.bus, "w.B", "clear")
    rig.runs(2.0)
    reads(rig.bus, "x.B", "occupied")
    rig.runs(3.0)

    assert rig.wrote()[-1] == ("3", 0.0)
    assert rig.bus.last_values[FORCED_STOPS]["trains"] != []
