"""A move is granted only over a transit on `tc49/layout/state/set` (#1425).

The dispatcher of `crossover-yard/meet` on a bus of its own (`Bare`), so the
test says which transits are set. `freight_1` goes from yard_w to yard_e, by
`FIRST` into dn_w and `SECOND` into dn_e.
"""

from tc49.dispatcher.dispatch import ALLOCATION
from tests.dispatcher.test_aspects import FIRST, SECOND, Bare
from tests.dispatcher.test_lock_rules import deliver
from tests.harness import settled
from tests.kept_track import placed_in


def test_a_launch_over_a_transit_not_set_waits_for_the_row() -> None:
    """The launch chooses its route and locks its first transit. The move
    follows the row that lists the transit, and the increment ahead is locked
    in that row's sweep."""
    bare = Bare()
    bare.wants_yard_e()

    assert len(bare.said("route_chosen")) == 1
    assert bare.said("track_kept")[-1]["pieces"] == [FIRST, "dn_w"]
    assert bare.said("move_granted") == []

    bare.set(FIRST)

    assert [p["transit"] for p in bare.said("move_granted")] == [FIRST]
    assert bare.said("track_kept")[-1]["pieces"] == [SECOND, "dn_e"]


def test_a_launch_over_a_transit_already_set_is_granted_at_once() -> None:
    bare = Bare()
    bare.set(FIRST)
    bare.wants_yard_e()

    assert [p["transit"] for p in bare.said("move_granted")] == [FIRST]


def test_a_train_waiting_for_its_points_is_not_refused() -> None:
    """`freight_1` reaches dn_w, holding `SECOND` ahead. Its next move waits
    for that transit to be set, with no `grant_refused` and no refusal on
    `state/allocation`, and is granted once the row lists it."""
    bare = Bare()
    bare.wants_yard_e()
    bare.set(FIRST)
    # Placed, its nose is shown first at yard_w.B, the sensor it leaves by
    # (difference 12).
    for sensor, occupied in (
        ("yard_w.B", True),
        ("dn_w.A", True),
        ("yard_w.B", False),
        ("dn_w.A", False),
    ):
        deliver(bare.bus, *settled(sensor, occupied))
    assert placed_in(bare.dispatcher, "freight_1") == "dn_w"

    assert [p["into"] for p in bare.said("move_granted")] == ["dn_w"]
    assert bare.said("grant_refused") == []
    [request] = bare.bus.last_values[ALLOCATION]["requests"]
    assert "refused" not in request

    bare.set(FIRST, SECOND)

    assert [p["into"] for p in bare.said("move_granted")] == ["dn_w", "dn_e"]
