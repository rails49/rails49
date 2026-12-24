"""A train this app drives stops at once when a sensor of its move reads
`occupied` out of order, and stands until a `clear` has stood there (#2247).

Run on the line of `test_arrival.py`. The two readings out of order of
`test_sensor_order.py`, each on a train running at its 60 km/h where this app
drives it:

- `entry`: a train carried through `x` into `y`, its head short of `x.B`,
  and `y.A` reading;
- `far`: a train running into `x`, its head not in, and `x.B` reading.

The confirm time is 0.3 s and the clear hold 1 s.
"""

from collections.abc import Callable

import pytest
from bus.inventory import AUTOMATIC, MANUAL

from tests.layout.railroad import (
    OVERDUE,
    POWER_WANTED,
    gives,
    reads,
    settle,
    switches,
    takes,
    turns,
)
from tests.layout.test_arrival import (
    STARTED,
    Rig,
    crossing,
    given,
    onward,
    stopped,
)


def carried(driving: str = AUTOMATIC) -> Rig:
    """A train running into `x` with its head in, granted on into `y`: its
    head is short of `x.B`."""
    rig = crossing(driving)
    rig.read("x.A")
    onward(rig)
    rig.takes_out()
    return rig


READINGS: dict[str, tuple[Callable[[str], Rig], str]] = {
    "entry": (carried, "y.A"),
    "far": (crossing, "x.B"),
}
"""Each reading out of order: the rig with the train running, and the
sensor."""


def running(reading: str, driving: str = AUTOMATIC) -> tuple[Rig, str]:
    rig_of, end = READINGS[reading]
    return rig_of(driving), end


def standing(reading: str) -> tuple[Rig, str]:
    """The train stopped for the reading, which has stood."""
    rig, end = running(reading)
    rig.read(end)
    assert rig.takes_out() == stopped()
    return rig, end


def powers(rig: Rig, word: str) -> None:
    rig.bus.publish(POWER_WANTED, {"power": word})
    rig.bus.drain()


def passes(rig: Rig, seconds: float) -> None:
    settle(rig.bus, rig.app, rig.clock, after=seconds)


# -- the train stops ----------------------------------------------------------


@pytest.mark.parametrize("reading", READINGS)
def test_the_reading_stops_the_train_at_once_when_it_has_stood(reading: str) -> None:
    rig, end = running(reading)

    reads(rig.bus, end, "occupied")
    passes(rig, 0.25)
    assert rig.wrote() == []

    passes(rig, 0.05)
    assert rig.wrote() == stopped()


@pytest.mark.parametrize("reading", READINGS)
def test_the_clear_that_stands_gives_the_speed_back(reading: str) -> None:
    rig, end = running(reading)
    rig.read(end)
    rig.takes_out()

    reads(rig.bus, end, "clear")
    passes(rig, 0.95)
    assert rig.wrote() == []

    passes(rig, 0.05)
    assert rig.wrote() == given(STARTED)


def test_a_move_acted_on_while_the_far_sensor_reads_out_of_order_writes_no_speed() -> (
    None
):
    """The train stands in `w`, and `x.B` reads before the move into `x`."""
    rig = Rig()
    rig.read("x.B")

    rig.crosses()

    assert rig.wrote() == []
    assert rig.app.position["single"] == "x"


def test_a_move_acted_on_while_the_entry_sensor_reads_out_of_order_stops_the_train() -> (
    None
):
    """The train runs into `x` with its head in, and `y.A` reads before the
    move into `y`: that reading is out of order for the move."""
    rig = crossing()
    rig.read("x.A")
    rig.read("y.A")
    rig.takes_out()

    onward(rig)

    assert rig.wrote() == stopped()
    assert rig.app.position["single"] == "y"


@pytest.mark.parametrize("reading", READINGS)
def test_the_reading_reported_again_writes_nothing_more(reading: str) -> None:
    rig, end = standing(reading)

    rig.read(end)
    rig.runs(2.0)

    assert rig.wrote() == []


# -- nothing gives the train a speed while the reading stands -------------------


@pytest.mark.parametrize("reading", READINGS)
def test_a_cut_and_on_gives_no_speed(reading: str) -> None:
    rig, _end = standing(reading)
    powers(rig, "off")
    rig.takes_out()

    powers(rig, "on")

    assert rig.wrote() == []


@pytest.mark.parametrize("reading", READINGS)
def test_a_switch_to_automatic_gives_no_speed(reading: str) -> None:
    rig, end = running(reading, MANUAL)
    rig.read(end)

    switches(rig.bus, AUTOMATIC)
    assert rig.wrote() == []

    rig.read(end, "clear")
    assert rig.wrote() == given(STARTED)


@pytest.mark.parametrize("reading", READINGS)
def test_a_release_in_automatic_stops_a_running_train(reading: str) -> None:
    rig, end = running(reading)
    takes(rig.bus, "single")
    turns(rig.bus, "single", 50)
    rig.read(end)
    rig.takes_out()

    gives(rig.bus, "single")

    assert rig.wrote() == stopped()


@pytest.mark.parametrize("reading", READINGS)
def test_a_release_in_automatic_gives_a_standing_train_no_speed(reading: str) -> None:
    rig, end = standing(reading)
    takes(rig.bus, "single")

    gives(rig.bus, "single")
    assert rig.wrote() == []

    rig.read(end, "clear")
    assert rig.wrote() == given(STARTED)


# -- the speed back -------------------------------------------------------------


def test_the_speed_waits_for_the_other_sensor_out_of_order() -> None:
    """`y.B` reads before the head is in `y` too."""
    rig, _end = standing("entry")
    rig.read("y.B")

    rig.read("y.A", "clear")
    rig.runs(2.0)
    assert rig.wrote() == []

    rig.read("y.B", "clear")
    assert rig.wrote() == given(STARTED)


def test_the_speed_waits_for_a_sensor_of_the_move_that_is_unknown() -> None:
    rig, _end = standing("far")
    rig.unknown("x.A")

    rig.read("x.B", "clear")
    rig.runs(2.0)
    assert rig.wrote() == []

    rig.read("x.A", "clear")
    assert rig.wrote() == given(STARTED)


def test_a_reading_out_of_order_keeps_a_train_stopped_for_an_unknown_sensor() -> None:
    rig, _end = running("entry")
    rig.unknown("y.B")
    assert rig.takes_out() == stopped()
    rig.read("y.A")

    rig.read("y.B", "clear")
    rig.runs(2.0)
    assert rig.wrote() == []

    rig.read("y.A", "clear")
    assert rig.wrote() == given(STARTED)


@pytest.mark.parametrize("reading", READINGS)
def test_the_arrival_allowance_waits_while_the_train_stands(reading: str) -> None:
    """It starts again in full with the speed back."""
    rig, end = standing(reading)

    passes(rig, 120.0)
    assert rig.bus.last_values[OVERDUE]["trains"] == []

    rig.read(end, "clear")
    passes(rig, 59.0)
    assert rig.bus.last_values[OVERDUE]["trains"] == []
    passes(rig, 1.0)
    assert [row["train"] for row in rig.bus.last_values[OVERDUE]["trains"]] == [
        "single"
    ]


# -- who drives -------------------------------------------------------------------


@pytest.mark.parametrize("reading", READINGS)
def test_a_train_a_throttle_holds_is_not_stopped(reading: str) -> None:
    rig, end = running(reading)
    takes(rig.bus, "single")
    turns(rig.bus, "single", 60)
    rig.takes_out()

    rig.read(end)
    rig.runs(1.0)

    assert rig.wrote() == []


@pytest.mark.parametrize("reading", READINGS)
def test_in_manual_nothing_is_written(reading: str) -> None:
    rig, end = running(reading, MANUAL)

    rig.read(end)
    rig.read(end, "clear")

    assert rig.wrote() == []
