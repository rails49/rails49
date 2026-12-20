"""A signal shows `stop` before the track it leads onto is released (#2194).

On a cancel, a placement by hand and a removal, the `state/aspects` row of
the table the transition returned goes out before its `track_opened`, and so
before any `track_kept` or `align` the sweep that follows makes for another
train. A row equal to the last one is not sent.

The dispatcher of `crossover-yard/meet` on a bus of its own, with the power on
and the invariants checked. `freight_1` stands in yard_w and goes to yard_e by
dn_w and dn_e. Each test reads every message in the order it came out.
"""

from collections.abc import Callable

from bus.bus import Payload

from tc49.dispatcher import FullRoute, Incremental
from tests.dispatcher.test_aspects import FIRST, SECOND
from tests.dispatcher.test_lock_rules import a_bus_dispatcher, deliver
from tests.harness import load, settled
from tests.invariants import checked

ALIGN = "tc49/layout/align"
ASPECTS = "tc49/dispatch/state/aspects"
CANCEL_WANTED = "tc49/dispatch/cancel_wanted"
TRACK_KEPT = "tc49/dispatch/track_kept"
TRACK_OPENED = "tc49/dispatch/track_opened"
MOVE_WITHDRAWN = "tc49/layout/move_withdrawn"
PLACEMENT_WANTED = "tc49/dispatch/placement_wanted"
REQUEST_SUBMITTED = "tc49/dispatch/request_submitted"
SET = "tc49/layout/state/set"

THIRD = "east_ladder.from_dn"
"""The transit out of dn_e into yard_e."""

LEAVING_YARD_W_AND_DN_W = ("yard_w.B", "dn_w.B")
"""The ends that lead onto `FIRST` and `SECOND`, and so onto dn_w and dn_e."""


class Heard:
    """A dispatcher on a bus of its own, and every message on that bus in the
    order it came out."""

    def __init__(self, strategy: type[Incremental | FullRoute] = Incremental) -> None:
        self.bus, self.dispatcher, _ = a_bus_dispatcher(strategy)
        layout, roster, _ = load("crossover-yard/meet")
        checked(self.bus, layout, roster, strategy)
        self.messages: list[tuple[str, Payload]] = []
        self.bus.subscribe("#", lambda t, p: self.messages.append((t, p)))
        self.bus.drain()

    def deliver(self, topic: str, payload: Payload) -> None:
        deliver(self.bus, topic, payload)

    def wants(self, rid: str, train: str, depart: str, dest: str) -> None:
        self.deliver(
            REQUEST_SUBMITTED,
            {"id": rid, "train": train, "depart": depart, "dest": [dest]},
        )

    def since(self, start: int) -> list[str]:
        """The topic of each message from message `start` on."""
        return [topic for topic, _ in self.messages[start:]]


def not_stop_at(
    heard: Heard,
    start: int,
    ends: tuple[str, ...],
    topic: str,
    match: Callable[[Payload], bool] = lambda _: True,
) -> list[dict[str, str]]:
    """For each message on `topic` from message `start` on that `match`es,
    what each of `ends` shows that is not `stop` in the aspects row standing
    when it came out. There is at least one such message."""
    shown: dict[str, str] = {}
    found: list[dict[str, str]] = []
    for at, (each, payload) in enumerate(heard.messages):
        if at >= start and each == topic and match(payload):
            found.append(proceeding({end: shown[end] for end in ends}))
        if each == ASPECTS:
            shown = payload["aspects"]
    assert found, f"no {topic} came out"
    return found


def of(train: str) -> Callable[[Payload], bool]:
    return lambda payload: payload["train"] == train


def proceeding(shown: dict[str, str]) -> dict[str, str]:
    return {end: aspect for end, aspect in shown.items() if aspect != "stop"}


def under_way(heard: Heard) -> None:
    """`freight_1` asks for yard_e, and is granted its move into dn_w with
    dn_e locked ahead: yard_w.B shows `clear` and dn_w.B `caution`."""
    heard.wants("freight_1-1", "freight_1", "yard_w.B", "yard_e.A")
    shown = heard.bus.last_values[ASPECTS]["aspects"]
    assert proceeding(shown) == {"yard_w.B": "clear", "dn_w.B": "caution"}


def test_a_cancel_with_locks_ahead_shows_stop_before_the_release() -> None:
    """`FullRoute` locks freight_1's whole route. `SECOND` is not set, so with
    its head in dn_w and its far sensor read (after `yard_w.B`, the sensor
    it leaves by, difference 12) the train waits for its points,
    with no move outstanding, and dn_e.B shows `caution` over yard_e.
    express_2 in up_e waits for yard_e. The cancel releases dn_e and yard_e,
    and the sweep locks yard_e for express_2 and aligns its transit: dn_w.B
    and dn_e.B show `stop` before all three."""
    heard = Heard(FullRoute)
    heard.deliver(SET, {"transits": [FIRST, THIRD, "east_ladder.from_up"]})
    heard.wants("freight_1-1", "freight_1", "yard_w.B", "yard_e.A")
    heard.wants("express_2-1", "express_2", "up_e.B", "yard_e.A")
    heard.deliver(*settled("yard_w.B"))  # placed: the nose shown first here
    heard.deliver(*settled("dn_w.A"))
    heard.deliver(*settled("dn_w.B"))
    assert proceeding(heard.bus.last_values[ASPECTS]["aspects"]) == {
        "dn_e.B": "caution"
    }
    start = len(heard.messages)

    heard.deliver(CANCEL_WANTED, {"id": "freight_1-1"})

    released = [p for t, p in heard.messages[start:] if t == TRACK_OPENED]
    assert released == [
        {"train": "freight_1", "pieces": [SECOND, "dn_e", THIRD, "yard_e"]}
    ]
    ends = ("dn_w.B", "dn_e.B")
    assert not_stop_at(heard, start, ends, TRACK_OPENED) == [{}]
    assert not_stop_at(heard, start, ends, TRACK_KEPT, of("express_2")) == [{}]
    east = not_stop_at(
        heard, start, ends, ALIGN, lambda p: p["connection"] == "east_ladder"
    )
    assert east == [{}]


def test_a_cancel_ended_by_a_withdrawal_shows_stop_before_the_release() -> None:
    """The cancel opens the transit into dn_e and dn_e, kept and not told,
    at once, and dn_w and its transit, told, stay until `layout` takes the move back (difference 19).
    Each opening comes after the aspects row that shows `stop`."""
    heard = Heard()
    under_way(heard)
    start = len(heard.messages)
    heard.deliver(CANCEL_WANTED, {"id": "freight_1-1"})
    assert [p["pieces"] for t, p in heard.messages[start:] if t == TRACK_OPENED] == [
        ["crossover.dn_straight", "dn_e"]
    ]

    heard.deliver(
        MOVE_WITHDRAWN, {"train": "freight_1", "transit": FIRST, "into": "dn_w"}
    )

    found = not_stop_at(
        heard, start, LEAVING_YARD_W_AND_DN_W, TRACK_OPENED, of("freight_1")
    )
    assert found == [{}] * len(found)


def test_a_placement_by_hand_shows_stop_before_the_release() -> None:
    """A person places freight_1 in yard_w, where it stands, with its move
    into dn_w outstanding."""
    heard = Heard()
    under_way(heard)
    start = len(heard.messages)

    heard.deliver(PLACEMENT_WANTED, {"train": "freight_1", "block": "yard_w"})

    found = not_stop_at(
        heard, start, LEAVING_YARD_W_AND_DN_W, TRACK_OPENED, of("freight_1")
    )
    assert found == [{}] * len(found)


def test_a_removal_shows_stop_before_the_release() -> None:
    """A person takes freight_1 off the layout with its move into dn_w
    outstanding."""
    heard = Heard()
    under_way(heard)
    start = len(heard.messages)

    heard.deliver(PLACEMENT_WANTED, {"train": "freight_1", "block": None})

    found = not_stop_at(
        heard, start, LEAVING_YARD_W_AND_DN_W, TRACK_OPENED, of("freight_1")
    )
    assert found == [{}] * len(found)


def test_a_release_that_changes_no_signal_sends_no_aspects_row() -> None:
    """No transit is set, so freight_1's launch locks `FIRST` and dn_w and
    every signal shows `stop`. The cancel releases them and sends no row."""
    heard = Heard()
    heard.deliver(SET, {"transits": []})
    heard.wants("freight_1-1", "freight_1", "yard_w.B", "yard_e.A")
    assert proceeding(heard.bus.last_values[ASPECTS]["aspects"]) == {}
    start = len(heard.messages)

    heard.deliver(CANCEL_WANTED, {"id": "freight_1-1"})

    assert TRACK_OPENED in heard.since(start)
    assert ASPECTS not in heard.since(start)
