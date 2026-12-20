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

from tc49.bench.runner import reported
from tc49.dispatcher import Dispatcher, Incremental
from tc49.dispatcher.dispatch import Request
from tc49.dispatcher.rules import (
    Active,
    Chain,
    Opened,
    Route,
    Table,
    aspects,
    keeping,
    placing,
    reading,
)
from tc49.dispatcher.strategy import Launched, ReadOnlyState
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


def standing(at: int, told: Sequence[str], ahead: Sequence[str] = ()) -> Table:
    """`t` on `LOOP` at position `at` of it, told onto `told`, tail to head,
    with its nose shown in the last block of it, and keeping `ahead` beyond.
    Every transit set and every sensor clear."""
    layout, _, _ = load("reversing-loops/positions")
    table = Table(layout, set_transits=frozenset(LOOP.transits))
    table, _ = placing(table, "t", told[0])
    for piece in [*told[1:], *ahead]:
        table, _ = keeping(table, "t", piece)
    chain = replace(
        table.chains["t"],
        told=len(told),
        reached=len(told) - 1,
        void=False,
        placed=False,
        active=Active("t-1", LOOP, at),
    )
    return replace(table, chains={"t": chain})


def test_a_block_held_from_the_first_time_adds_nothing_to_the_depth() -> None:
    """`t` stands in A1 the second time, still keeping CE1 from the first:
    nothing is kept ahead, and the signal out of A1 shows `stop`. Wholly in
    A1 and keeping `OUT` and CE1 ahead instead, it shows `caution`. `OUT`
    conflicts with `BACK`, so it is not kept while `BACK` is (rule 1)."""
    behind = standing(4, ["CE1", UP, "C2", DOWN, "CW", BACK, "A1"])

    assert aspects(behind, ON, frozenset())["A1.A"] == "stop"

    ahead = standing(4, ["A1"], ahead=[OUT, "CE1"])

    assert aspects(ahead, ON, frozenset())["A1.A"] == "caution"


def test_the_tail_leaving_a_block_the_first_time_opens_it() -> None:
    """`t` is in C2, its tail still on `OUT` and in CE1, and keeps CW ahead.
    The route comes to CE1 again over `OUT`. With the whole train beyond
    C2.A, CE1 and what lies behind it open, and CW does not."""
    layout, _, _ = load("reversing-loops/positions")
    chain = Chain(
        (OUT, "CE1", UP, "C2", DOWN, "CW"),
        ("A1.A", "CE1.B", "CE1.A", "C2.A", "C2.B", "CW.B", "CW.A"),
        told=4,
        reached=3,
        void=False,
        placed=False,
        ended=False,
        active=Active("t-1", LOOP, 2),
    )
    table = Table(
        layout,
        {"t": chain},
        readings={"C2.A": True},
        set_transits=frozenset(LOOP.transits),
    )

    new, results = reading(table, "C2.A", False)

    assert Opened("t", (OUT, "CE1", UP)) in results
    assert new.chains["t"].pieces == ("C2", DOWN, "CW")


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
    bus = reported(InProcessBus(Clock()), layout)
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
    """`OUT` is kept the second time while `t` crosses `BACK`, an earlier
    transit of the route that conflicts with it. Its second `align` is sent
    when `BACK` opens, and not before: the first `align` after that
    `track_opened`, behind the `track_kept` that keeps it, in the order the
    spec gives a transition's results."""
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
        if topic.endswith("/track_opened") and BACK in payload["pieces"]
    )
    assert said[released + 1][0].endswith("/track_kept")
    assert said[released + 2][0] == ALIGN
    assert aligned(said[released + 2][1]) == OUT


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
    """`t` is two blocks long. A1 opens at the clear of A1.A, its exit
    sensor, with the nose in CE1 (difference 1), and `BACK` and A1 are kept
    again as the block ahead of CW. The move into A1 is told once the nose
    is in CW. No kept track names a piece twice."""
    bus, said = started()
    reads(bus, "A1.A", "CE1.B", "CE1.A", "C2.A")
    reads(bus, "A1.A", "CE1.B", occupied=False)

    assert [each["pieces"] for each in named(said, "track_opened")] == [["A1"], [OUT]]
    assert named(said, "track_kept")[-1]["pieces"] == [BACK, "A1"]

    reads(bus, "C2.B", "CW.B")

    assert moved(said)[-1] == ("A1", False)
    for picture in named(said, "state/allocation"):
        for track in picture["kept"].values():
            assert len(set(track["pieces"])) == len(track["pieces"]), track


def test_a_block_held_from_the_first_time_is_the_second_block_once_released() -> None:
    """`t`'s move into CW is told at `caution` with its tail still in A1,
    which the route comes to again after CW: A1 is not kept ahead while it
    is kept behind. The reading that shows the tail beyond A1.A opens A1
    (difference 1) and gives it `BACK` and A1 while the move into CW still
    runs."""
    bus, said = started()
    reads(bus, "A1.A", "CE1.B", "CE1.A", "C2.A")

    assert named(said, "move_granted")[-1]["into"] == "CW"
    assert named(said, "move_granted")[-1]["aspect"] == "caution"
    assert all(BACK not in each["pieces"] for each in named(said, "track_kept"))

    reads(bus, "A1.A", "CE1.B", occupied=False)

    assert named(said, "track_kept")[-1]["pieces"] == [BACK, "A1"]
    assert moved(said)[-1] == ("CW", False)
