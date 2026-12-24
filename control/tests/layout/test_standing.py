"""A train a throttle holds stands for its far sensor from that sensor's first
`occupied` report (#1689). A far sensor's `occupied` count that runs gives a
train this app drives no stop: where it stands with the head in, that is the
arrival (#1687); where it stands before the head is in, it is a reading out of
order, which stops the train (`test_readings_out_of_order.py`).

Run on the line of `test_arrival.py`: a train crossing into `x` comes in at
`x.A`, the entry sensor, and stops at `x.B`, the far sensor. The confirm time
is 0.3 s and the clear hold 1 s.
"""

from bus.inventory import AUTOMATIC, MANUAL

from tests.layout.railroad import levels, reads, settle, switches, takes, turns
from tests.layout.test_arrival import (
    ENTRY,
    FAR,
    STARTED,
    Rig,
    between_sensors,
    crossing,
    given,
    onward,
    stopped,
)


def passes(rig: Rig, seconds: float) -> None:
    settle(rig.bus, rig.app, rig.clock, after=seconds)


# -- a sensor coming back ---------------------------------------------------------


def test_a_sensor_coming_back_gives_a_train_its_speed_with_the_far_count_running() -> (
    None
):
    """The entry sensor listed, so the train is stopped for that. The entry
    sensor then reads occupied, which gives such a train its speed, though its
    far sensor has reported `occupied` since. That `occupied` standing with the
    head in is the arrival, which stops it."""
    rig = crossing()
    rig.unknown(ENTRY)
    assert rig.takes_out() == stopped()

    reads(rig.bus, ENTRY, "occupied")
    passes(rig, 0.1)
    reads(rig.bus, FAR, "occupied")
    passes(rig, 0.2)
    assert rig.takes_out() == given(STARTED)

    passes(rig, 0.1)
    assert rig.wrote() == stopped()


# -- who drives ---------------------------------------------------------------


def test_a_train_nobody_drives_is_written_nothing_on_the_first_report() -> None:
    rig = Rig(driving=MANUAL)
    rig.crosses()
    reads(rig.bus, ENTRY, "occupied")

    reads(rig.bus, FAR, "occupied")

    assert rig.wrote() == []


def test_a_train_a_throttle_holds_is_stopped_on_the_first_report_too() -> None:
    rig = between_sensors()
    takes(rig.bus, "single")
    turns(rig.bus, "single", 100)
    rig.takes_out()

    reads(rig.bus, FAR, "occupied")
    assert rig.takes_out() == stopped()

    # The arrival writes no second `0.0`.
    passes(rig, 0.3)
    assert rig.wrote() == []


# -- a count already running ------------------------------------------------------


def test_a_move_acted_on_while_the_far_count_runs_gives_the_train_its_speed() -> None:
    rig = Rig()
    reads(rig.bus, FAR, "occupied")

    rig.crosses()

    assert rig.wrote() == given(STARTED)
    assert rig.app.position["single"] == "x"


def test_that_move_does_not_end_when_the_occupied_has_stood() -> None:
    """The head is not in, so the reading is not the train's and ends nothing
    (#1492): it stops the train, and the `clear` that stands gives it its
    speed back."""
    rig = Rig()
    settled = levels(rig.bus)
    reads(rig.bus, FAR, "occupied")
    rig.crosses()
    rig.takes_out()

    passes(rig, 0.3)
    assert settled == [(FAR, "occupied")]
    assert rig.takes_out() == stopped()

    rig.read(FAR, "clear")
    assert rig.wrote() == given(STARTED)


def test_a_train_taken_up_while_the_far_count_runs_is_given_its_speed() -> None:
    """In `manual` the first report wrote nothing, nobody driving the train.
    The switch makes it this app's with the count running, and gives it its
    speed like any other. The count standing stops it."""
    rig = Rig(driving=MANUAL)
    rig.crosses()
    reads(rig.bus, FAR, "occupied")

    switches(rig.bus, AUTOMATIC)
    assert rig.takes_out() == given(STARTED)

    rig.settle()
    assert rig.takes_out()[-1:] == stopped()


def test_a_running_train_sent_on_while_the_next_far_count_runs_is_stopped() -> None:
    """Its head is not in `y`, so that count standing is no arrival: it is a
    reading out of order, which stops the train."""
    rig = crossing()
    reads(rig.bus, "y.B", "occupied")

    onward(rig)
    rig.arrives()

    assert rig.app.position["single"] == "y"
    assert rig.wrote() == stopped()
