"""The request a train has waiting when its request under way is cancelled:
when it launches, and from which block.

The dispatcher of `crossover-yard/meet` on a bus of its own (`Bare`), so the
test says which transits are set, what the sensors read and when `layout`
takes a move back. `freight_1` stands in yard_w with two requests: `first`,
out of yard_w and by `FIRST` into dn_w, and `second`, which states its own
`depart`.
"""

import pytest
from bus.bus import Payload

from tc49.dispatcher.dispatch import ALLOCATION
from tests.dispatcher.test_aspects import FIRST, REQUEST_SUBMITTED, SECOND, Bare
from tests.dispatcher.test_lock_rules import deliver
from tests.harness import settled
from tests.kept_track import kept

CANCEL_WANTED = "tc49/dispatch/cancel_wanted"
MOVE_WITHDRAWN = "tc49/layout/move_withdrawn"


class TwoRequests(Bare):
    """`Bare` with `transits` set, `first` to `dest` launched and `second`
    listed behind it."""

    def __init__(self, dest: str, second: tuple[str, str], *transits: str) -> None:
        super().__init__()
        self.set(*transits)
        self._ask("first", "yard_w.B", dest)
        self._ask("second", *second)
        self._heard: list[tuple[str, Payload]] = []
        self.bus.subscribe(
            "tc49/#", lambda topic, payload: self._heard.append((topic, payload))
        )

    def _ask(self, rid: str, depart: str, dest: str) -> None:
        deliver(
            self.bus,
            REQUEST_SUBMITTED,
            {"id": rid, "train": "freight_1", "depart": depart, "dest": [dest]},
        )

    def enters_dn_w(self) -> None:
        """The nose of `freight_1` in dn_w and its tail still over dn_w.A."""
        deliver(self.bus, *settled("yard_w.B"))
        deliver(self.bus, *settled("dn_w.A"))
        deliver(self.bus, *settled("yard_w.B", False))

    def clears_dn_w_a(self) -> None:
        """The whole train in dn_w, which ends its move."""
        deliver(self.bus, *settled("dn_w.A", False))

    def cancels_first(self) -> None:
        deliver(self.bus, CANCEL_WANTED, {"id": "first"})

    def takes_the_move_back(self) -> None:
        """`layout` answers that the train is still in yard_w."""
        deliver(
            self.bus,
            MOVE_WITHDRAWN,
            {"train": "freight_1", "transit": FIRST, "into": "dn_w"},
        )

    def events(self) -> list[str]:
        """What was published since `second` was listed, but for the state
        rows."""
        return [
            topic.rsplit("/", 1)[-1]
            for topic, _ in self._heard
            if "/state/" not in topic
        ]

    def since(self, leaf: str) -> list[str]:
        """The `events` after the one `leaf`."""
        events = self.events()
        return events[events.index(leaf) + 1 :]

    def launched(self) -> dict[str, list[str]]:
        """The route chosen for each request launched."""
        return {line["id"]: line["route"] for line in self.said("route_chosen")}

    def listed(self) -> list[str]:
        return [r["id"] for r in self.bus.last_values[ALLOCATION]["requests"]]

    def track(self) -> list[str]:
        """The track kept for `freight_1`, tail to head."""
        return [p for p, train in kept(self.dispatcher).items() if train == "freight_1"]


WRONG_ORIGIN = [{"id": "second", "reason": "wrong_origin"}]


def test_a_request_from_a_block_the_route_did_not_reach_is_rejected() -> None:
    """`first` goes to dn_e and is cancelled with the train at rest in dn_w,
    its next transit not set. dn_e.B is the end the route would have left
    by, and the train is not in dn_e."""
    yard = TwoRequests("dn_e.A", ("dn_e.B", "yard_e.A"), FIRST)
    yard.enters_dn_w()
    yard.clears_dn_w_a()

    yard.cancels_first()

    assert yard.said("request_rejected") == WRONG_ORIGIN
    assert yard.track() == ["dn_w"]


@pytest.mark.parametrize("transits", [(FIRST,), (FIRST, SECOND)])
def test_a_request_waits_until_the_told_move_is_taken_back(
    transits: tuple[str, ...],
) -> None:
    """Until `layout` answers, nothing is published for `second` and it stays
    listed, also with its own first transit set, where a launch would tell its
    move at once. Then the train is still in yard_w, and `second` leaves
    dn_w."""
    yard = TwoRequests("dn_w.A", ("dn_w.B", "yard_e.A"), *transits)

    yard.cancels_first()

    assert yard.events() == ["cancel_wanted", "withdraw_wanted", "request_cancelled"]
    assert yard.listed() == ["second"]

    yard.takes_the_move_back()

    assert yard.said("request_rejected") == WRONG_ORIGIN
    assert yard.track() == ["yard_w"]


def test_a_request_behind_a_move_not_yet_told_is_judged_at_the_cancel() -> None:
    """`first` waits for `FIRST` to be set, so there is no move to take
    back."""
    yard = TwoRequests("dn_w.A", ("dn_w.B", "yard_e.A"))

    yard.cancels_first()

    assert "withdraw_wanted" not in yard.events()
    assert yard.said("request_rejected") == WRONG_ORIGIN
    assert yard.track() == ["yard_w"]


def test_a_request_launches_when_a_reading_ends_the_told_move() -> None:
    """`layout` takes nothing back: the train runs into dn_w, and `second`
    launches from there."""
    yard = TwoRequests("dn_w.A", ("dn_w.B", "yard_e.A"), FIRST)
    yard.cancels_first()
    yard.enters_dn_w()
    assert "second" not in yard.launched()

    yard.clears_dn_w_a()

    assert yard.launched()["second"][:3] == ["dn_w", SECOND, "dn_e"]


def test_a_take_back_that_comes_after_the_move_ended_is_dropped() -> None:
    """The nose at dn_w.B ends the move with the tail still in yard_w.
    `second` is under way from dn_w by then, and keeps its track."""
    yard = TwoRequests("dn_w.A", ("dn_w.B", "yard_e.A"), FIRST)
    yard.cancels_first()
    for sensor in ("yard_w.B", "dn_w.A", "dn_w.B"):
        deliver(yard.bus, *settled(sensor))
    track = yard.track()
    assert track == ["yard_w", FIRST, "dn_w", SECOND, "dn_e"]

    yard.takes_the_move_back()

    assert yard.since("move_withdrawn") == []
    assert yard.track() == track


def test_a_bare_end_launches_from_the_block_the_train_never_left() -> None:
    """`B` is yard_w.B once the move is taken back. The track into dn_w is
    kept and aligned again and the move is told again (difference 18)."""
    yard = TwoRequests("dn_w.A", ("B", "yard_e.A"), FIRST)
    yard.cancels_first()
    assert "second" not in yard.launched()

    yard.takes_the_move_back()

    assert yard.launched()["second"][:3] == ["yard_w", FIRST, "dn_w"]
    after = yard.since("move_withdrawn")
    assert after[:4] == ["track_opened", "route_chosen", "track_kept", "align"]
    assert after[-2:] == ["move_granted", "move"]
    kept_for_it = [each["pieces"] for each in yard.said("track_kept")]
    assert kept_for_it.count([FIRST, "dn_w"]) == 2
    assert yard.said("move_granted")[-1]["into"] == "dn_w"


def test_a_request_into_the_block_told_does_not_complete_at_the_cancel() -> None:
    """The train is not in dn_w yet, so `second` has not arrived there."""
    yard = TwoRequests("dn_w.A", ("yard_w.B", "dn_w.A"), FIRST)

    yard.cancels_first()

    assert yard.said("request_completed") == []

    yard.takes_the_move_back()

    assert yard.said("request_completed") == []
    assert yard.launched()["second"] == ["yard_w", FIRST, "dn_w"]
