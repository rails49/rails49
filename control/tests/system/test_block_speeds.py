"""A train `layout` drives runs at the speed limit where its front is, with
every app that has a say in it on one bus (#1659, GLOSSARY.md, **Speed
limit**).

`layout`, the scheduler and the dispatcher on the line of
`test_far_sensor_stop.py`, with `tc49.lib.invariants` held throughout. A
block's passing speed is the limit while the signal at its far end shows
`caution` or `clear` (#2087); its stopping speed limits only a train that
starts from standstill in it with that signal at `stop`. A train that enters
a block whose far signal shows `stop` slows toward creep speed from the
entry report (#1885). Past a far sensor, until the next entry sensor
reports, the limit is the higher of the two blocks' passing speeds, whatever
either far signal shows (#2113).
"""

import logging

import pytest

from tests.layout.railroad import levels, reads, settle, speeds
from tests.system.test_far_sensor_stop import CREEP, TO_GRANTED_S, Railroad, steps

DISPUTED = "tc49/dispatch/state/disputed"

GRANTED = 0.12
"""What the train's maximum speed, 30 km/h, writes once reached: 30 over the
250 km/h assumed at full (rails49/.github#90)."""
STOPPING_KMH = 20
"""The stopping speed `b` and `c` give, in scale km/h."""
FIRST_STEP_DOWN = 0.117
"""What the first step down from 30 km/h at the deceleration would write, in
the turn it is asked: half a step under 30 km/h, 29.25. The slowing toward
creep speed is gentler."""


def kmh(railroad: Railroad) -> float:
    """The last speed written, in scale km/h."""
    return round(speeds(railroad.written)[-1][1] * 250, 3)


def test_a_train_passes_a_block_at_its_passing_speed_and_slows_in_the_next() -> None:
    """The train is asked into `c.A`. Its head in `b` locks `c` too, so the
    signal at `b.B` shows `caution` and the one at `c.B` shows `stop`. The
    train's maximum speed is 60 km/h, `b` gives a passing speed of 40 and
    `c` a stopping speed of 20. The train stands over `a.B`, so it starts at
    its 60, as `a` gives no passing speed, and slows to the 40 of `b` from
    `b.A`. It enters `c` at 60 and slows toward creep speed, not to the
    stopping speed of `c` (#1885)."""
    railroad = Railroad(
        fields={"b": {"passing_speed": 40}, "c": {"stopping_speed": STOPPING_KMH}},
        maximum=60,
    )
    railroad.requests("c.A")
    steps(railroad, 8.0)
    assert kmh(railroad) == 60.0

    reached: list[float] = []
    for end in ("b.A", "b.B", "c.A"):
        railroad.read(end)
        steps(railroad, 8.0)
        reached.append(kmh(railroad))

    assert [payload["into"] for _topic, payload in railroad.granted] == ["b", "c"]
    assert reached[:2] == [40.0, 60.0]
    assert 10.0 < reached[2] < 60.0


def written_to_c(fields: dict[str, float]) -> list[tuple[str, float]]:
    """Every speed written to a train asked from `a` into `c.A`, with
    maximum speed 60, where `c` gives `fields`."""
    railroad = Railroad(fields={"c": fields}, maximum=60)
    railroad.requests("c.A")
    steps(railroad, 8.0)
    for end in ("b.A", "b.B", "c.A", "c.B"):
        railroad.read(end)
        steps(railroad, 8.0)
    return speeds(railroad.written)


def test_a_block_the_train_stops_in_does_not_hold_it_to_its_passing_speed() -> None:
    """`c.B` shows `stop` throughout, so the 20 km/h `c` gives a train that
    passes it is no limit: the train is written what it is where `c` gives no
    passing speed, 60 km/h up to `c.A` and a far stop from there (#2087)."""
    written = written_to_c({"passing_speed": 20})

    assert written == written_to_c({})
    assert written[-1] == ("3", 0.0)


def test_a_block_the_train_passes_holds_it_to_its_passing_speed() -> None:
    """The train is asked into `d.A`, and `c` gives a passing speed of 20.
    Its head in `b` locks `d` too, so `c.B` shows `caution` before the front
    reaches `b.B`. Past `b.B` the limit is the higher of the passing speeds
    of `b`, which gives none, and `c`: the train keeps its 60 to `c.A`. From
    there it slows to 20, keeps it through `c`, and goes back to its 60 at
    `c.B`."""
    railroad = Railroad(fields={"c": {"passing_speed": 20}}, maximum=60)
    railroad.requests("d.A")
    steps(railroad, 8.0)
    railroad.read("b.A")
    steps(railroad, 8.0)
    assert kmh(railroad) == 60.0

    railroad.written.clear()
    railroad.read("b.B")
    steps(railroad, 8.0)
    assert railroad.written == []

    railroad.read("c.A")
    steps(railroad, 8.0)
    assert kmh(railroad) == 20.0

    railroad.read("c.B")
    steps(railroad, 8.0)
    assert kmh(railroad) == 60.0


def running_into_b() -> Railroad:
    """The train granted into `b`, whose stopping speed of 20 km/h does not
    limit it, and running at its maximum speed of 30: its front is past `a.B`, which read
    `occupied` when the move was acted on. The steps up to that speed are
    taken out of `written`."""
    railroad = Railroad(fields={"b": {"stopping_speed": STOPPING_KMH}})
    railroad.requests("b.A")
    steps(railroad, TO_GRANTED_S)
    del railroad.written[:-1]
    assert speeds(railroad.written) == [("3", GRANTED)]
    return railroad


def test_the_limit_is_asked_at_the_entry_sensors_first_report_and_kept() -> None:
    railroad = running_into_b()
    settled = levels(railroad.bus)

    # The same turn, before the confirm time: the first step of the slowing
    # toward creep speed, gentler than one at the deceleration.
    reads(railroad.bus, "b.A", "occupied")
    [before, first] = speeds(railroad.written)
    assert before == ("3", GRANTED)
    assert FIRST_STEP_DOWN < first[1] < GRANTED

    # The sensor reads `clear` again before the confirm time: no level stood,
    # and the train goes on down toward creep speed.
    settle(railroad.bus, railroad.app, railroad.clock, after=0.2)
    reads(railroad.bus, "b.A", "clear")
    railroad.settle()
    steps(railroad, 1.0)
    lowered = [speed for _addr, speed in speeds(railroad.written)]
    assert lowered == sorted(lowered, reverse=True)
    assert CREEP < lowered[-1] < first[1]
    assert settled == []

    # No level stood on the entry sensor, so the head is not in when the far
    # sensor's `occupied` stands: no arrival for `layout` or the dispatcher
    # (#1492). The train stood in `a` from the start, so the dispatcher takes
    # the reading as one its first move may make and disputes nothing
    # (difference 12). The entry report put the train in order, so `layout`
    # stops it in that turn and it stands, its move outstanding.
    railroad.read("b.B")
    assert speeds(railroad.written)[-1] == ("3", 0.0)
    assert railroad.completed == []
    assert railroad.moving() is True
    assert railroad.bus.last_values[DISPUTED]["blocks"] == []


def test_a_far_occupied_with_no_entry_reading_is_the_arrival_and_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The entry sensor unknown, so the far sensor's reading is the head in
    (#1492): it stands for the confirm time, and the arrival writes the
    train `0.0`. By difference 7 of #2197 the train was already stopped as the
    entry sensor was listed."""
    railroad = running_into_b()
    reads(railroad.bus, "b.A", "unknown", "a test")
    settle(railroad.bus, railroad.app, railroad.clock, after=0.3)
    assert speeds(railroad.written) == [("3", GRANTED), ("3", 0.0)]

    with caplog.at_level(logging.INFO, logger="tc49.layout.interface"):
        reads(railroad.bus, "b.B", "occupied")
        settle(railroad.bus, railroad.app, railroad.clock, after=0.25)
        assert railroad.completed == []
        settle(railroad.bus, railroad.app, railroad.clock, after=0.05)

    railroad.arrives()
    assert speeds(railroad.written) == [("3", GRANTED), ("3", 0.0), ("3", 0.0)]
    assert caplog.messages == ["freight arrived at b.B with no reading from b.A"]
    assert len(railroad.completed) == 1
    assert railroad.moving() is False
