"""A route that holds a block or a transit more than once (#2097).

The route is built by hand on `reversing-loops`: no request can ask for one
yet. `t` leaves A1 and runs once round the loop A1, CE1, C2, CW and on into
CE1, so the route comes to A1, to CE1 and to the transit `OUT` twice.
"""

from collections.abc import Sequence
from dataclasses import replace

from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import ON

from tc49.dispatcher import Dispatcher, Incremental
from tc49.dispatcher.dispatch import Request, State
from tc49.dispatcher.locking import Launched, Move, ReadOnlyState, Refused
from tc49.dispatcher.table import (
    Active,
    Disputed,
    Following,
    MoveEnded,
    Released,
    Route,
    Table,
    aspect_of,
    aspects,
    granting,
    locked_ahead,
    reading,
)
from tests.dispatcher.test_lock_rules import deliver, every_transit
from tests.harness import POWER, load, settled, stock

ALIGN = "tc49/layout/align"
MOVE = "tc49/layout/move"
REQUEST_SUBMITTED = "tc49/dispatch/request_submitted"
SET = "tc49/layout/state/set"

OUT = "j1.A1_A__CE1_B"
UP = "j5.C2_A__CE1_A"
DOWN = "j4.C2_B__CW_B"
BACK = "j1.A1_B__CW_A"

LOOP = Route(("A1", "CE1", "C2", "CW", "A1", "CE1"), (OUT, UP, DOWN, BACK, OUT))

SENSORS = [
    ("A1.A", "CE1.B"),
    ("CE1.A", "C2.A"),
    ("C2.B", "CW.B"),
    ("CW.A", "A1.B"),
    ("A1.A", "CE1.B"),
]
"""For each move of `LOOP`, the sensor `t` leaves by and the one it enters
by."""


def standing(at: int, occupying: Sequence[str], ahead: Sequence[str] = ()) -> State:
    """`t` on `LOOP`, standing at position `at` of it with no move, occupying
    `occupying` tail to head and holding `ahead` beyond. The power is on and
    every transit set. No sensor has reported."""
    layout, _, _ = load("reversing-loops/positions")
    return State(
        layout,
        {"t": 250},
        Table(
            layout,
            dict.fromkeys([*occupying, *ahead], "t"),
            {"t": LOOP.blocks[at]},
            {"t": Active("t-1", LOOP, at, None)},
            occupied={"t": list(occupying)},
            set_transits=frozenset(LOOP.transits),
        ),
        power=ON,
    )


def grant(state: State) -> Move | Refused:
    return Incremental(state.layout, 2).grant("t", state)


def test_a_block_is_granted_a_second_time_once_it_is_released() -> None:
    """`t` stands in CW with its tail still in A1. The move into A1 is
    refused `held`, naming A1 and no holder. With the tail out of A1 it is
    granted, and `OUT` and CE1 are its second block."""
    tail_in = standing(3, ["A1", OUT, "CE1", UP, "C2", DOWN, "CW"])

    assert grant(tail_in) == Refused("held", [{"resource": "A1", "holder": ""}])

    tail_out = standing(3, ["C2", DOWN, "CW"])
    move = grant(tail_out)

    assert move == Move("CW", BACK, "A1", [BACK, "A1"])
    assert isinstance(move, Move)
    tail_out.table, _ = granting(tail_out.table, "t", move)
    assert Incremental(tail_out.layout, 2).reach_ahead("t", tail_out) == [OUT, "CE1"]


def test_a_transit_is_granted_a_second_time_once_it_is_released() -> None:
    """`t` stands in A1 the second time with its tail still on `OUT`. The
    move over `OUT` is refused `held`, naming `OUT` and no holder. With the
    tail off `OUT` and out of CE1 it is granted."""
    tail_on = standing(4, [OUT, "CE1", UP, "C2", DOWN, "CW", BACK, "A1"])

    assert grant(tail_on) == Refused("held", [{"resource": OUT, "holder": ""}])

    tail_off = standing(4, ["CW", BACK, "A1"])

    assert grant(tail_off) == Move("A1", OUT, "CE1", [OUT, "CE1"])


def test_a_block_held_from_the_first_time_is_not_locked_ahead() -> None:
    """`t` stands in C2 with its tail still in A1, the second block ahead.
    The move into CW locks nothing beyond CW, and is granted at `caution`."""
    state = standing(2, ["A1", OUT, "CE1", UP, "C2"])

    move = grant(state)

    assert move == Move("C2", DOWN, "CW", [DOWN, "CW"])
    assert isinstance(move, Move)
    table, _ = granting(state.table, "t", move)
    assert BACK not in table.locks
    depth = locked_ahead(table, "t", LOOP, 2, frozenset(LOOP.transits))
    assert aspect_of(depth) == "caution"


def test_a_block_held_from_the_first_time_adds_nothing_to_the_depth() -> None:
    """`t` stands in A1 the second time, still holding CE1 and `OUT` from the
    first: nothing is locked ahead, and the signal out of A1 shows `stop`.
    Holding them ahead instead, it shows `caution`."""
    behind = standing(4, [OUT, "CE1", UP, "C2", DOWN, "CW", BACK, "A1"])

    assert locked_ahead(behind.table, "t", LOOP, 4, behind.set) == 0
    assert aspects(behind.table, behind.power, frozenset())["A1.A"] == "stop"

    ahead = standing(4, ["CW", BACK, "A1"], ahead=[OUT, "CE1"])

    assert locked_ahead(ahead.table, "t", LOOP, 4, ahead.set) == 1
    assert aspects(ahead.table, ahead.power, frozenset())["A1.A"] == "caution"


def test_the_tail_leaving_a_block_the_first_time_releases_it() -> None:
    """`t` is in C2, its tail still on `OUT` and in CE1, and holds CW ahead.
    The route comes to CE1 again over `OUT`. With the whole train in C2,
    CE1 and what lies behind it are released, and CW is not."""
    move = Move("CE1", UP, "C2", [])
    state = standing(2, [OUT, "CE1", UP, "C2"], ahead=[DOWN, "CW"])
    table = replace(
        state.table,
        readings={"C2.A": True},
        following={
            "t": [
                Following(move, "CE1.A", "C2.A", "C2.B", exit_read=True, head_in=True)
            ]
        },
    )

    new, effects = reading(table, "C2.A", False)

    assert effects == [
        Disputed(frozenset()),
        Released("t", (OUT, "CE1", UP)),
        MoveEnded("t"),
    ]
    assert new.occupied["t"] == ["C2"]
    assert set(new.locks) == {"C2", DOWN, "CW"}


# -- at the bus ---------------------------------------------------------------


class Looping(Incremental):
    """`Incremental`, launching `LOOP` whatever the request asks for."""

    def launch(
        self, req: Request, origin: str, depart: str, state: ReadOnlyState
    ) -> Launched:
        return Launched(LOOP, 1, [OUT, "CE1"])


def started(
    points: Sequence[str] | None = None,
) -> tuple[InProcessBus, list[tuple[str, Payload]]]:
    """A dispatcher with `t` in A1, asked to CE1 and launched on `LOOP`, and
    everything it publishes with each `align` and `move`. `points` is the
    transits that are set, by default every one."""
    layout, _, _ = load("reversing-loops/positions")
    bus = InProcessBus(Clock())
    said: list[tuple[str, Payload]] = []
    Dispatcher(bus, layout, stock(t=250), {"t": "A1"}, Looping(layout, 2))
    for topic in ("tc49/dispatch/#", ALIGN, MOVE):
        bus.subscribe(topic, lambda topic, payload: said.append((topic, payload)))
    deliver(bus, POWER, {"power": ON})
    deliver(bus, SET, {"transits": every_transit(layout) if points is None else points})
    deliver(
        bus,
        REQUEST_SUBMITTED,
        {"id": "t-1", "train": "t", "depart": "A1.A", "dest": ["CE1.B"]},
    )
    return bus, said


def reads(bus: InProcessBus, *sensors: str, occupied: bool = True) -> None:
    """Each of `sensors` settling in turn, occupied or clear."""
    for sensor in sensors:
        deliver(bus, *settled(sensor, occupied))


def run(
    moves: int = len(SENSORS), points: Sequence[str] | None = None
) -> list[tuple[str, Payload]]:
    """What `started` gives while `t` runs the first `moves` moves of
    `LOOP`, the whole train in each block before its head leaves it: for
    each move the sensor it leaves by and the one it enters by read
    occupied and then clear."""
    bus, said = started(points)
    for ends in SENSORS[:moves]:
        reads(bus, *ends)
        reads(bus, *ends, occupied=False)
    return said


def aligned(payload: Payload) -> str:
    """The transit an `align` names."""
    return f"{payload['connection']}.{payload['transit']}"


def named(said: list[tuple[str, Payload]], leaf: str) -> list[Payload]:
    """The payloads published on the dispatcher's topic `leaf`."""
    return [payload for topic, payload in said if topic == f"tc49/dispatch/{leaf}"]


def moved(said: list[tuple[str, Payload]]) -> list[tuple[object, object]]:
    """Each `move`'s block and its `last`."""
    return [
        (payload["into"], payload["last"]) for topic, payload in said if topic == MOVE
    ]


def test_a_transit_crossed_twice_is_aligned_each_time_it_is_locked() -> None:
    """`OUT` is locked the second time while `t` crosses `BACK`, an earlier
    transit of the route that conflicts with it. Its second `align` is sent
    when `BACK` is released, and not before."""
    said = run()

    assert [aligned(payload) for topic, payload in said if topic == ALIGN] == [
        OUT,
        UP,
        DOWN,
        BACK,
        OUT,
    ]
    released = next(
        at
        for at, (topic, payload) in enumerate(said)
        if topic.endswith("/lock_released") and BACK in payload["resources"]
    )
    assert said[released + 1][0] == ALIGN
    assert aligned(said[released + 1][1]) == OUT


def test_only_the_move_into_the_final_position_is_the_last() -> None:
    """The move into CE1 the first time carries `last` false, and the one
    into it at the end of the route `last` true. The request completes
    once, after that move."""
    said = run()

    assert moved(said) == [
        ("CE1", False),
        ("C2", False),
        ("CW", False),
        ("A1", False),
        ("CE1", True),
    ]
    assert named(said, "request_completed") == [{"id": "t-1"}]
    topics = [topic for topic, _ in said]
    assert topics.index("tc49/dispatch/request_completed") > topics.index(
        MOVE, topics.index(MOVE) + 4
    )


def test_the_request_does_not_complete_at_an_earlier_position() -> None:
    """Only `OUT` is set, so `t` is granted no move out of CE1. With the
    whole train in CE1 the first time the request is still running."""
    said = run(moves=1, points=[OUT])

    assert moved(said) == [("CE1", False)]
    assert named(said, "request_completed") == []
    running = named(said, "state/allocation")[-1]["requests"]
    assert [each["id"] for each in running] == ["t-1"]


def test_a_train_waits_for_its_own_tail_and_holds_nothing_twice() -> None:
    """`t` is two blocks long. Its head is in CW, and its tail has left the
    sensors of A1 and is in CE1: A1 is still on its `occupied` list. The
    move into A1 is refused `held`, naming A1 and no holder, until the tail
    is in C2, which releases A1. No `occupied` list names a block or
    transit twice."""
    bus, said = started()
    reads(bus, "A1.A", "CE1.B", "CE1.A", "C2.A")
    reads(bus, "A1.A", "CE1.B", occupied=False)
    reads(bus, "C2.B", "CW.B")
    reads(bus, "CE1.A", occupied=False)

    assert "A1" in named(said, "state/allocation")[-1]["occupied"]["t"]
    refusals = [
        (each["reason"], each["obstacles"]) for each in named(said, "grant_refused")
    ]
    assert refusals == [("held", [{"resource": "A1", "holder": ""}])] * 2
    assert moved(said)[-1] == ("CW", False)

    reads(bus, "C2.A", occupied=False)

    assert named(said, "lock_released")[-1]["resources"] == ["A1", OUT, UP]
    assert moved(said)[-1] == ("A1", False)
    for picture in named(said, "state/allocation"):
        occupying = picture["occupied"]["t"]
        assert len(set(occupying)) == len(occupying), occupying


def test_a_block_held_from_the_first_time_is_the_second_block_once_released() -> None:
    """`t`'s move into CW is granted at `caution` with its tail still in A1,
    which the route comes to again after CW: A1 is refused as its second
    block, with no `grant_refused`. The reading that shows the tail out of A1
    gives it `BACK` and A1 while the move into CW still runs."""
    bus, said = started()
    reads(bus, "A1.A", "CE1.B", "CE1.A", "C2.A")

    assert named(said, "move_granted")[-1]["into"] == "CW"
    assert named(said, "move_granted")[-1]["aspect"] == "caution"

    reads(bus, "A1.A", "CE1.B", "CE1.A", occupied=False)

    assert all(BACK not in each["resources"] for each in named(said, "lock_granted"))

    reads(bus, "C2.A", occupied=False)

    assert named(said, "lock_released")[-1]["resources"] == ["A1", OUT, UP]
    assert named(said, "lock_granted")[-1]["resources"] == [BACK, "A1"]
    assert moved(said)[-1] == ("CW", False)
    assert named(said, "grant_refused") == []
