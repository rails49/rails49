"""What the rule list changed at the dispatcher's bus seam (#2197, #2213).

The dispatcher of `crossover-yard/meet` on a bus of its own, with the power
on, every transit set and the invariants checked from before it comes up.
`freight_1` stands in yard_w and goes to yard_e by dn_w and dn_e; `express_2`
stands in up_e. Each test reads every message in the order it came out, or
the picture. Difference numbers are those of #2197.
"""

from typing import Any

from bus.bus import Payload
from bus.inventory import ON

from tc49.bench.runner import DEFAULT_K, placement
from tc49.dispatcher import Dispatcher, Incremental
from tc49.dispatcher.dispatch import ALLOCATION, ASPECTS
from tests.dispatcher.test_lock_rules import every_transit
from tests.harness import POWER, kept_pieces, load, retaining, settled
from tests.invariants import checked

CANCEL_WANTED = "tc49/dispatch/cancel_wanted"
MOVE_WITHDRAWN = "tc49/layout/move_withdrawn"
REQUEST_SUBMITTED = "tc49/dispatch/request_submitted"
SET = "tc49/layout/state/set"
WITHDRAW_WANTED = "tc49/layout/withdraw_wanted"

INTO_DN_W = "west_ladder.to_dn"
INTO_DN_E = "crossover.dn_straight"
INTO_YARD_E = "east_ladder.from_dn"


class OnABus:
    """A dispatcher on a bus of its own, come up on a bus holding `retained`,
    and every message on that bus in the order it came out."""

    def __init__(self, retained: dict[str, Payload] | None = None) -> None:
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
            placement(scenario.trains),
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
        the topic's last part for a dispatcher or layout topic."""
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
    """The block `freight_1` was told into is gone from the drawing."""
    lacking = {"pieces": ["yard_w", INTO_DN_W, "gone"], "told": 3}

    railroad = OnABus({ALLOCATION: told_into_dn_w(freight_1=lacking)})

    assert railroad.picture["kept"]["freight_1"] == {"pieces": ["yard_w"], "told": 1}
    assert railroad.picture["trains"]["freight_1"] == "yard_w"
    assert railroad.since(0, WITHDRAW_WANTED) == []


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
