"""What the rule list changed at the dispatcher's bus seam (#2197, #2213).

The dispatcher of `crossover-yard/meet` on a bus of its own, with the power
on, every transit set and the invariants checked from before it comes up.
`freight_1` stands in yard_w and goes to yard_e by dn_w and dn_e; `express_2`
stands in up_e. Each test reads every message in the order it came out, or
the picture. Difference numbers are those of #2197.
"""

from typing import Any

import pytest
from bus.bus import Payload
from bus.inventory import ON

from tc49.bench.runner import DEFAULT_K, placement
from tc49.dispatcher import Dispatcher, Incremental
from tc49.dispatcher.dispatch import ALLOCATION, ASPECTS
from tc49.lib.scenario import RequestSpec, Scenario, TrainSpec
from tests.dispatcher.test_lock_rules import every_transit
from tests.harness import (
    POWER,
    build,
    events,
    kept_pieces,
    live,
    load,
    press,
    retaining,
    settled,
    stock,
)
from tests.invariants import POINTS_BEHIND_A_PROCEED, check, checked
from tests.kept_track import kept_for

CANCEL_WANTED = "tc49/dispatch/cancel_wanted"
DISPUTED = "tc49/dispatch/state/disputed"
POINT_WANTED = "tc49/dispatch/point_wanted"
MOVE_WITHDRAWN = "tc49/layout/move_withdrawn"
PLACEMENT_WANTED = "tc49/dispatch/placement_wanted"
REQUEST_SUBMITTED = "tc49/dispatch/request_submitted"
SET = "tc49/layout/state/set"
WITHDRAW_WANTED = "tc49/layout/withdraw_wanted"

INTO_DN_W = "west_ladder.to_dn"
INTO_DN_E = "crossover.dn_straight"
INTO_YARD_E = "east_ladder.from_dn"


class OnABus:
    """A dispatcher on a bus of its own, come up on a bus holding `retained`,
    and every message on that bus in the order it came out."""

    def __init__(
        self,
        retained: dict[str, Payload] | None = None,
        placed: tuple[str, ...] = ("freight_1", "express_2"),
    ) -> None:
        layout, roster, scenario = load("crossover-yard/meet")
        self.bus = retaining(retained or {})
        checked(self.bus, layout, roster)
        self.messages: list[tuple[str, Payload]] = []
        self.bus.subscribe("#", lambda t, p: self.messages.append((t, p)))
        self.bus.drain()
        self.messages.clear()  # the rows the bus held, handed to a new subscriber
        self.dispatcher = Dispatcher(
            self.bus,
            layout,
            roster,
            {
                train: at
                for train, at in placement(scenario.trains).items()
                if train in placed
            },
            Incremental(layout, DEFAULT_K),
        )
        self.bus.drain()
        self.deliver(POWER, {"power": ON})
        self.deliver(SET, {"transits": every_transit(layout)})

    def deliver(self, topic: str, payload: Payload) -> None:
        self.bus.publish(topic, payload)
        self.bus.drain()

    def read(self, sensor: str, occupied: bool = True) -> None:
        self.deliver(*settled(sensor, occupied))

    def wants(self, rid: str, train: str, depart: str, dest: str) -> None:
        self.deliver(
            REQUEST_SUBMITTED,
            {"id": rid, "train": train, "depart": depart, "dest": [dest]},
        )

    def since(self, start: int, *topics: str) -> list[tuple[str, Payload]]:
        """Each message from message `start` on, on one of `topics`, with
        the last part of its topic."""
        return [
            (topic.rsplit("/", 1)[-1], payload)
            for topic, payload in self.messages[start:]
            if topic in topics
        ]

    @property
    def picture(self) -> dict[str, Any]:
        return self.bus.last_values[ALLOCATION]

    def kept(self) -> dict[str, str]:
        return kept_pieces(self.picture)


def under_way() -> OnABus:
    """`freight_1` asks for yard_e and is told into dn_w, with dn_e kept
    ahead and not told."""
    railroad = OnABus()
    railroad.wants("freight_1-1", "freight_1", "yard_w.B", "yard_e.A")
    assert railroad.picture["kept"]["freight_1"] == {
        "pieces": ["yard_w", INTO_DN_W, "dn_w", INTO_DN_E, "dn_e"],
        "told": 3,
    }
    return railroad


EVENTS = (
    "tc49/dispatch/request_cancelled",
    "tc49/dispatch/track_opened",
    "tc49/dispatch/track_kept",
    "tc49/dispatch/train_placed",
    "tc49/dispatch/train_removed",
    "tc49/dispatch/move_granted",
    "tc49/layout/align",
    WITHDRAW_WANTED,
)


def test_a_cancel_ends_the_request_at_once() -> None:
    """`request_cancelled` comes at the cancel, with its reason, and the
    request is off the picture (difference 19)."""
    railroad = under_way()
    start = len(railroad.messages)

    railroad.deliver(CANCEL_WANTED, {"id": "freight_1-1"})

    said = railroad.since(start, *EVENTS)
    assert ("request_cancelled", {"id": "freight_1-1", "reason": "revoked"}) in said
    assert railroad.picture["requests"] == []


def test_a_cancel_opens_at_once_the_track_kept_ahead_and_not_told() -> None:
    """The told pieces stay kept until the train passes them."""
    railroad = under_way()
    start = len(railroad.messages)

    railroad.deliver(CANCEL_WANTED, {"id": "freight_1-1"})

    assert railroad.since(start, *EVENTS) == [
        (
            "withdraw_wanted",
            {"train": "freight_1", "transit": INTO_DN_W, "into": "dn_w"},
        ),
        ("track_opened", {"train": "freight_1", "pieces": [INTO_DN_E, "dn_e"]}),
        ("request_cancelled", {"id": "freight_1-1", "reason": "revoked"}),
    ]
    assert railroad.picture["kept"]["freight_1"] == {
        "pieces": ["yard_w", INTO_DN_W, "dn_w"],
        "told": 3,
    }


def test_the_told_pieces_open_as_the_cancelled_train_passes_them() -> None:
    """yard_w opens at the `clear` of the sensor the train leaves it by, with
    the nose in dn_w, and the transit into dn_w at dn_w.A's `clear`."""
    railroad = under_way()
    railroad.deliver(CANCEL_WANTED, {"id": "freight_1-1"})
    start = len(railroad.messages)

    for sensor, occupied in (
        ("yard_w.B", True),
        ("dn_w.A", True),
        ("yard_w.B", False),
        ("dn_w.A", False),
    ):
        railroad.read(sensor, occupied)

    assert railroad.since(start, *EVENTS) == [
        ("track_opened", {"train": "freight_1", "pieces": ["yard_w"]}),
        ("track_opened", {"train": "freight_1", "pieces": [INTO_DN_W]}),
    ]
    assert railroad.picture["kept"]["freight_1"] == {"pieces": ["dn_w"], "told": 1}


def test_a_move_withdrawn_after_a_cancel_is_taken_and_opens_the_told_pieces() -> None:
    railroad = under_way()
    railroad.deliver(CANCEL_WANTED, {"id": "freight_1-1"})
    start = len(railroad.messages)

    railroad.deliver(
        MOVE_WITHDRAWN, {"train": "freight_1", "transit": INTO_DN_W, "into": "dn_w"}
    )

    assert railroad.since(start, *EVENTS) == [
        ("track_opened", {"train": "freight_1", "pieces": [INTO_DN_W, "dn_w"]}),
    ]
    assert railroad.picture["kept"]["freight_1"] == {"pieces": ["yard_w"], "told": 1}


def test_a_move_taken_back_opens_its_told_pieces_and_a_later_telling_keeps_them() -> (
    None
):
    """`freight_1` is told into dn_e with its nose in dn_w. dn_e.A reads
    `occupied` before dn_w.B: the move is asked back. `layout` takes it
    back, and the pieces the train was told onto open. When dn_e.A reads
    `clear` the train is told into dn_e again, which keeps the pieces again
    and sends `align` again (difference 18)."""
    railroad = under_way()
    railroad.read("yard_w.B")
    railroad.read("dn_w.A")
    railroad.read("dn_e.A")
    start = len(railroad.messages)

    railroad.deliver(
        MOVE_WITHDRAWN, {"train": "freight_1", "transit": INTO_DN_E, "into": "dn_e"}
    )

    ahead = [INTO_DN_E, "dn_e", INTO_YARD_E, "yard_e"]
    assert railroad.since(start, *EVENTS) == [
        ("track_opened", {"train": "freight_1", "pieces": ahead}),
    ]
    assert railroad.picture["kept"]["freight_1"] == {
        "pieces": ["yard_w", INTO_DN_W, "dn_w"],
        "told": 3,
    }
    start = len(railroad.messages)

    railroad.read("dn_e.A", False)

    granted = {
        "id": "freight_1-1",
        "train": "freight_1",
        "transit": INTO_DN_E,
        "into": "dn_e",
        "aspect": "clear",
    }
    assert railroad.since(start, *EVENTS) == [
        ("track_kept", {"train": "freight_1", "pieces": [INTO_DN_E, "dn_e"]}),
        ("align", {"connection": "crossover", "transit": "dn_straight", "points": []}),
        ("track_kept", {"train": "freight_1", "pieces": [INTO_YARD_E, "yard_e"]}),
        ("align", {"connection": "east_ladder", "transit": "from_dn", "points": []}),
        ("move_granted", granted),
    ]


def told_into_dn_w(**kept: Payload) -> dict[str, Any]:
    """The picture of a run where `freight_1` was told from yard_w into dn_w
    for request `freight_1-1`, and `express_2` stands in up_e; `kept` takes
    the place of a train's kept track."""
    return {
        "trains": {"freight_1": "yard_w", "express_2": "up_e"},
        "crossing": {"freight_1": INTO_DN_W},
        "kept": {
            "freight_1": {"pieces": ["yard_w", INTO_DN_W, "dn_w"], "told": 3},
            "express_2": {"pieces": ["up_e"], "told": 1},
            **kept,
        },
        "split": [],
        "requests": [
            {
                "id": "freight_1-1",
                "train": "freight_1",
                "depart": "yard_w.B",
                "dest": ["yard_e.A"],
                "via": [],
                "route": [
                    *("yard_w", INTO_DN_W, "dn_w", INTO_DN_E, "dn_e"),
                    *(INTO_YARD_E, "yard_e"),
                ],
                "standing": 0,
            }
        ],
    }


def test_a_restart_asks_back_each_told_move_and_keeps_the_told_pieces() -> None:
    """One `withdraw_wanted` for the move into dn_w, and yard_w, the transit
    and dn_w stay kept (difference 15)."""
    railroad = OnABus({ALLOCATION: told_into_dn_w()})

    said = railroad.since(0, WITHDRAW_WANTED, "tc49/dispatch/track_kept")
    assert said == [
        (
            "withdraw_wanted",
            {"train": "freight_1", "transit": INTO_DN_W, "into": "dn_w"},
        ),
        ("track_kept", {"train": "freight_1", "pieces": ["yard_w", INTO_DN_W, "dn_w"]}),
        ("track_kept", {"train": "express_2", "pieces": ["up_e"]}),
    ]
    assert railroad.picture["kept"] == {
        "freight_1": {"pieces": ["yard_w", INTO_DN_W, "dn_w"], "told": 3},
        "express_2": {"pieces": ["up_e"], "told": 1},
    }


def test_a_restart_takes_the_sensors_the_bus_holds_as_under_the_train() -> None:
    """`freight_1`'s move into dn_w ended with its nose at dn_w.B and its
    tail over yard_w.B. The bus holds those readings when the dispatcher
    comes up, so rule 16 takes them as under the train and no block is
    disputed, before or after the rows the bus held are delivered."""
    picture = told_into_dn_w()
    picture["trains"]["freight_1"] = "dn_w"
    picture["crossing"] = {}
    held = dict(settled(sensor) for sensor in ("dn_w.B", "yard_w.B", "dn_w.A"))

    railroad = OnABus({ALLOCATION: picture, **held})

    assert [row["blocks"] for _, row in railroad.since(0, DISPUTED)] == [[]]
    assert railroad.picture["trains"]["freight_1"] == "dn_w"


def test_a_move_withdrawn_after_a_restart_is_taken() -> None:
    railroad = OnABus({ALLOCATION: told_into_dn_w()})
    start = len(railroad.messages)

    railroad.deliver(
        MOVE_WITHDRAWN, {"train": "freight_1", "transit": INTO_DN_W, "into": "dn_w"}
    )

    assert railroad.since(start, *EVENTS) == [
        ("track_opened", {"train": "freight_1", "pieces": [INTO_DN_W, "dn_w"]}),
    ]
    assert railroad.picture["kept"]["freight_1"] == {"pieces": ["yard_w"], "told": 1}
    assert railroad.picture["crossing"] == {}


def test_a_restart_ends_every_request() -> None:
    """The picture's requests, the one under way and one waiting, are each
    cancelled `revoked`, and the first picture lists none."""
    picture = told_into_dn_w()
    waiting = {
        "id": "express_2-1",
        "train": "express_2",
        "depart": "up_e.A",
        "dest": ["yard_w.B"],
        "via": [],
    }
    picture["requests"].append(waiting)

    railroad = OnABus({ALLOCATION: picture})

    assert railroad.since(0, "tc49/dispatch/request_cancelled") == [
        ("request_cancelled", {"id": "freight_1-1", "reason": "revoked"}),
        ("request_cancelled", {"id": "express_2-1", "reason": "revoked"}),
    ]
    allocations = [p for t, p in railroad.messages if t == ALLOCATION]
    assert [each["requests"] for each in allocations] == [[]]


def test_a_restart_with_a_pictured_piece_the_railroad_lacks_comes_up_in_its_block() -> (
    None
):
    """The block `freight_1` was told into is gone from the drawing. Its
    request is cancelled before it is placed (ADR-0049)."""
    lacking = {"pieces": ["yard_w", INTO_DN_W, "gone"], "told": 3}

    railroad = OnABus({ALLOCATION: told_into_dn_w(freight_1=lacking)})

    assert railroad.picture["kept"]["freight_1"] == {"pieces": ["yard_w"], "told": 1}
    assert railroad.picture["trains"]["freight_1"] == "yard_w"
    assert railroad.since(0, *EVENTS) == [
        ("request_cancelled", {"id": "freight_1-1", "reason": "revoked"}),
        ("train_placed", {"train": "freight_1", "block": "yard_w"}),
        ("track_kept", {"train": "express_2", "pieces": ["up_e"]}),
    ]


def test_a_restart_with_a_pictured_piece_another_train_has_comes_up_in_its_block() -> (
    None
):
    """`freight_1` comes up first, told from yard_w into up_w. `express_2`'s
    pictured track also runs into up_w, so it comes up in up_e alone."""
    railroad = OnABus(
        {
            ALLOCATION: told_into_dn_w(
                freight_1={
                    "pieces": ["yard_w", "west_ladder.to_up", "up_w"],
                    "told": 3,
                },
                express_2={
                    "pieces": ["up_e", "crossover.up_straight", "up_w"],
                    "told": 3,
                },
            )
        }
    )

    assert railroad.picture["kept"] == {
        "freight_1": {"pieces": ["yard_w", "west_ladder.to_up", "up_w"], "told": 3},
        "express_2": {"pieces": ["up_e"], "told": 1},
    }
    assert railroad.picture["trains"]["express_2"] == "up_e"
    assert [p["train"] for _, p in railroad.since(0, WITHDRAW_WANTED)] == ["freight_1"]
    placed = ("train_placed", {"train": "express_2", "block": "up_e"})
    assert placed in railroad.since(0, *EVENTS)


def test_the_aspects_row_goes_out_before_the_first_track_opened_of_a_step() -> None:
    """Rule 2's second half: a telling is taken back before the piece opens.
    The dispatcher publishes the aspects row of the table a transition
    returned before that transition's first `track_opened`, so at the cancel
    yard_w.B and dn_w.B show `stop` as the track kept ahead opens."""
    railroad = under_way()
    start = len(railroad.messages)

    railroad.deliver(CANCEL_WANTED, {"id": "freight_1-1"})

    said = [topic for topic, _ in railroad.messages[start:]]
    assert said.index(ASPECTS) < said.index("tc49/dispatch/track_opened")
    shown = railroad.bus.last_values[ASPECTS]["aspects"]
    assert {end: shown[end] for end in ("yard_w.B", "dn_w.B")} == {
        "yard_w.B": "stop",
        "dn_w.B": "stop",
    }


def test_with_the_aspects_row_after_the_track_opened_the_invariants_fail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rule 2 deleted: the dispatcher publishes what a transition returns
    and only then its aspects row. At the cancel the `track_opened` of the
    track kept ahead comes out under signals that still show better than
    `stop` into it."""
    take = Dispatcher._take  # pyright: ignore[reportPrivateUsage]
    publish_aspects = Dispatcher._publish_aspects  # pyright: ignore[reportPrivateUsage]

    def nothing(_: Dispatcher) -> None:
        pass

    def aspects_last(self: Dispatcher, result: Any) -> Any:
        monkeypatch.setattr(Dispatcher, "_publish_aspects", nothing)
        try:
            return take(self, result)
        finally:
            monkeypatch.setattr(Dispatcher, "_publish_aspects", publish_aspects)
            publish_aspects(self)

    railroad = under_way()
    monkeypatch.setattr(Dispatcher, "_take", aspects_last)

    with pytest.raises(AssertionError, match="dn_w.B shows caution as freight_1"):
        railroad.deliver(CANCEL_WANTED, {"id": "freight_1-1"})


NO_WANTED_POINT = POINTS_BEHIND_A_PROCEED | {"adr_0022_points_set_for_the_crossing"}
"""The invariants on `wanted/point`, which the simulator does not write.
`reversing-loops`'s points carry addresses, so these are left out."""


def by_hand(trace: str) -> list[list[dict[str, Any]]]:
    """The points of each `align` that names no transit: the throws a person
    asked for that went out."""
    return [
        line["points"] for line in events(trace, "align") if line["transit"] is None
    ]


def test_a_throw_is_dropped_on_a_kept_transit_and_on_a_route_ahead() -> None:
    """On `reversing-loops`, `mover` is sent from C4 to C6 and keeps up to
    A1. `110` is on j2's transit out of C4, which is kept; `113` on j3's
    transit into C6, on the route ahead of the kept track. Both are dropped.
    `107` is on j4, on neither, and goes through."""
    assembly = live("reversing-loops/positions")
    check(assembly, without=NO_WANTED_POINT)
    press(
        assembly, "tc49/schedule/request_wanted", {"train": "mover", "dest": ["C6.A"]}
    )
    assert kept_for(assembly.dispatcher, "j2.C4_A__CE2_A") == "mover"
    assert kept_for(assembly.dispatcher, "j3.C3b_B__C6_A") is None

    for addr in ("110", "113", "107"):
        press(assembly, POINT_WANTED, {"addr": addr, "position": "thrown"})

    assert by_hand(assembly.trace) == [
        [{"addr": "107", "position": "thrown", "reported": False}]
    ]


LOOPER = Scenario(
    "looper",
    "reversing-loops",
    {"looper": TrainSpec("A1", "B-to-A")},
    (RequestSpec("looper", "A1.A", ("A2.A",)),),
)
"""`looper` from A1 to A2 round a loop, out through j1 by one transit and
back through it by another that conflicts with the first."""


@pytest.mark.parametrize(
    ("scenario", "without"),
    [("crossover-yard/meet", frozenset[str]()), ("looper", NO_WANTED_POINT)],
)
def test_align_is_sent_once_for_each_transit_kept_and_none_against_a_kept_one(
    scenario: str, without: frozenset[str]
) -> None:
    """A whole run under `Incremental`: each transit is aligned once for each
    `track_kept` that keeps it, and at each `align` no kept transit
    conflicts with it, the train's own included."""
    if scenario == "looper":
        layout, _, _ = load("reversing-loops/positions")
        assembly = build(layout, stock(looper=250), LOOPER, Incremental)
    else:
        assembly = build(*load(scenario), Incremental)
    check(assembly, without=without)
    assembly.simulator.run(100_000)

    kept: dict[str, str] = {}
    keepings: dict[str, int] = {}
    aligned: dict[str, int] = {}
    against: list[str] = []
    for line in events(assembly.trace):
        if line["event"] in ("track_kept", "track_opened"):
            for piece in line["pieces"]:
                if "." not in piece:
                    continue
                if line["event"] == "track_kept":
                    kept[piece] = line["train"]
                    keepings[piece] = keepings.get(piece, 0) + 1
                else:
                    del kept[piece]
        elif line["event"] == "align" and line["transit"] is not None:
            transit = f"{line['connection']}.{line['transit']}"
            aligned[transit] = aligned.get(transit, 0) + 1
            against += [
                f"{transit} against {other} kept for {train}"
                for other, train in kept.items()
                if other != transit and assembly.layout.conflicts(transit, other)
            ]

    assert len(events(assembly.trace, "request_completed")) == len(
        events(assembly.trace, "request_submitted")
    )
    assert aligned == keepings
    assert against == []


def freight_1(railroad: OnABus) -> tuple[list[str], int, str, str | None]:
    """`freight_1`'s kept pieces and `told`, its block and the transit it is
    crossing, as the picture states them."""
    picture = railroad.picture
    kept = picture["kept"]["freight_1"]
    return (
        kept["pieces"],
        kept["told"],
        picture["trains"]["freight_1"],
        picture["crossing"].get("freight_1"),
    )


def test_the_picture_at_each_step_of_one_run() -> None:
    """A person places `freight_1` in yard_w and it runs to yard_e. Its
    request ends at yard_e.A's `clear`. `crossing` names a transit from the
    telling until the nose is in."""
    railroad = OnABus(placed=("express_2",))

    railroad.deliver(PLACEMENT_WANTED, {"train": "freight_1", "block": "yard_w"})
    assert freight_1(railroad) == (["yard_w"], 1, "yard_w", None)

    railroad.wants("freight_1-1", "freight_1", "yard_w.B", "yard_e.A")
    assert freight_1(railroad) == (
        ["yard_w", INTO_DN_W, "dn_w", INTO_DN_E, "dn_e"],
        3,
        "yard_w",
        INTO_DN_W,
    )

    railroad.read("yard_w.B")
    railroad.read("dn_w.A")  # the nose in dn_w; told into dn_e
    to_yard_e = ["dn_w", INTO_DN_E, "dn_e", INTO_YARD_E, "yard_e"]
    assert freight_1(railroad) == (
        ["yard_w", INTO_DN_W, *to_yard_e],
        5,
        "dn_w",
        INTO_DN_E,
    )

    railroad.read("yard_w.B", False)  # the tail out of yard_w
    assert freight_1(railroad) == ([INTO_DN_W, *to_yard_e], 4, "dn_w", INTO_DN_E)

    railroad.read("dn_w.A", False)
    assert freight_1(railroad) == (to_yard_e, 3, "dn_w", INTO_DN_E)

    railroad.read("dn_w.B")
    railroad.read("dn_e.A")  # the nose in dn_e; told into yard_e
    assert freight_1(railroad) == (to_yard_e, 5, "dn_e", INTO_YARD_E)

    railroad.read("dn_w.B", False)
    railroad.read("dn_e.A", False)
    assert freight_1(railroad) == (to_yard_e[2:], 3, "dn_e", INTO_YARD_E)

    railroad.read("dn_e.B")
    railroad.read("yard_e.A")  # the nose in yard_e
    assert freight_1(railroad) == (to_yard_e[2:], 3, "yard_e", None)

    railroad.read("dn_e.B", False)
    assert freight_1(railroad) == ([INTO_YARD_E, "yard_e"], 2, "yard_e", None)
    assert railroad.picture["requests"] != []

    railroad.read("yard_e.A", False)  # the end of the request
    assert freight_1(railroad) == (["yard_e"], 1, "yard_e", None)
    assert railroad.picture["requests"] == []


def test_a_placement_in_a_block_on_another_train_s_remaining_route_is_refused() -> None:
    """Property 10's route clause: yard_e is on `freight_1`'s route and not
    yet kept for it."""
    railroad = under_way()
    assert "yard_e" not in railroad.kept()
    start = len(railroad.messages)

    railroad.deliver(PLACEMENT_WANTED, {"train": "express_2", "block": "yard_e"})

    assert railroad.since(start, "tc49/dispatch/placement_refused", *EVENTS) == [
        (
            "placement_refused",
            {"train": "express_2", "block": "yard_e", "reason": "not_free"},
        )
    ]
    assert railroad.picture["trains"]["express_2"] == "up_e"


def test_a_removal_opens_everything_kept_and_disputes_a_block_still_occupied() -> None:
    """`freight_1` is crossing the transit into dn_w, with yard_w.B
    `occupied`. A person takes it off the layout: everything kept for it
    opens, the transit included, and yard_w is disputed (difference 4)."""
    railroad = under_way()
    railroad.read("yard_w.B")
    assert railroad.picture["crossing"] == {"freight_1": INTO_DN_W}
    start = len(railroad.messages)

    railroad.deliver(PLACEMENT_WANTED, {"train": "freight_1", "block": None})

    every = ["yard_w", INTO_DN_W, "dn_w", INTO_DN_E, "dn_e"]
    assert railroad.since(start, *EVENTS, DISPUTED) == [
        ("request_cancelled", {"id": "freight_1-1", "reason": "removed"}),
        ("track_opened", {"train": "freight_1", "pieces": every}),
        ("train_removed", {"train": "freight_1"}),
        ("disputed", {"at": 0.0, "blocks": ["yard_w"]}),
    ]
    assert "freight_1" not in railroad.picture["kept"]
