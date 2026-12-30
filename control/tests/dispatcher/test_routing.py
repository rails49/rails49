"""Direct unit tests for candidates(): DISPATCH.md's route ordering."""

from typing import Any

import pytest

from tc49.dispatcher.routing import Route, candidates
from tc49.lib.layout import Layout
from tc49.store import AssetStore
from tests.harness import ASSETS


@pytest.fixture
def crossover() -> Layout:
    layout = AssetStore(ASSETS).get("crossover-yard")
    assert isinstance(layout, Layout)
    return layout


def test_routes_ordered_by_transit_count_then_block_ids(crossover: Layout) -> None:
    # yard_w.B to yard_e.A: four 3-transit routes, ordered by block-id sequence.
    routes = candidates(crossover, "yard_w", "yard_w.B", ("yard_e.A",), 600, k=4)
    assert [r.blocks for r in routes] == [
        ("yard_w", "dn_w", "dn_e", "yard_e"),
        ("yard_w", "dn_w", "up_e", "yard_e"),
        ("yard_w", "up_w", "dn_e", "yard_e"),
        ("yard_w", "up_w", "up_e", "yard_e"),
    ]
    assert routes[0].transits == (
        "west_ladder.to_dn",
        "crossover.dn_straight",
        "east_ladder.from_dn",
    )


def test_candidates_merge_every_arrival_end(crossover: Layout) -> None:
    # From up_e.A, entering yard_w through B: crossover to dn or straight to up.
    routes = candidates(crossover, "up_e", "up_e.A", ("yard_w.B",), 600, k=4)
    assert [r.blocks for r in routes] == [
        ("up_e", "dn_w", "yard_w"),
        ("up_e", "up_w", "yard_w"),
    ]


def test_k_caps_the_merged_list(crossover: Layout) -> None:
    routes = candidates(crossover, "yard_w", "yard_w.B", ("yard_e.A",), 600, k=1)
    assert len(routes) == 1


def test_fit_filters_whole_routes(crossover: Layout) -> None:
    # A train longer than the up/dn blocks (3200) can never leave the yard.
    routes = candidates(crossover, "yard_w", "yard_w.B", ("yard_e.A",), 5000, k=4)
    assert routes == []


@pytest.fixture
def meet() -> Layout:
    layout = AssetStore(ASSETS).get("single-track-meet")
    assert isinstance(layout, Layout)
    return layout


def test_short_blocks_lets_a_route_pass_through_a_shorter_block(meet: Layout) -> None:
    # w_main to e_main (2400 each) crosses a loop of 1600 either way (#1287).
    args = (meet, "w_main", "w_main.B", ("e_main.A",), 2000)
    assert candidates(*args, k=4) == []
    assert [r.blocks for r in candidates(*args, k=4, short_blocks=True)] == [
        ("w_main", "loop_dn", "e_main"),
        ("w_main", "loop_up", "e_main"),
    ]


def test_short_blocks_lets_a_route_end_in_a_shorter_block(crossover: Layout) -> None:
    # The up and dn blocks (3200) fit; yard_e (1400), the arrival, does not.
    args = (crossover, "yard_w", "yard_w.B", ("yard_e.A",), 2000)
    assert candidates(*args, k=1) == []
    assert [r.blocks for r in candidates(*args, k=1, short_blocks=True)] == [
        ("yard_w", "dn_w", "dn_e", "yard_e"),
    ]


def test_departure_end_fixes_the_first_transit(crossover: Layout) -> None:
    # Departing yard_w through A (the dead end): no transits, no routes.
    routes = candidates(crossover, "yard_w", "yard_w.A", ("yard_e.A",), 600, k=4)
    assert routes == []


def test_congested_blocks_demote_tied_candidates(crossover: Layout) -> None:
    # The same four tied routes as above, with the down main congested: the
    # penalty counts congested blocks beyond the origin, so the clear route
    # leads, single-block routes follow in block-id order, and the fully
    # congested route comes last.
    routes = candidates(
        crossover,
        "yard_w",
        "yard_w.B",
        ("yard_e.A",),
        600,
        k=4,
        congested=frozenset({"dn_w", "dn_e"}),
    )
    assert [r.blocks for r in routes] == [
        ("yard_w", "up_w", "up_e", "yard_e"),
        ("yard_w", "dn_w", "up_e", "yard_e"),
        ("yard_w", "up_w", "dn_e", "yard_e"),
        ("yard_w", "dn_w", "dn_e", "yard_e"),
    ]


def test_transit_count_still_dominates_congestion(crossover: Layout) -> None:
    # Congestion is a tie-break, not an additive cost: the one-transit route
    # stays first even with its arrival block congested and the two-transit
    # routes clear.
    routes = candidates(
        crossover,
        "up_w",
        "up_w.B",
        ("up_e.A", "yard_e.A"),
        600,
        k=4,
        congested=frozenset({"up_e"}),
    )
    assert routes[0].blocks == ("up_w", "up_e")


def test_routes_are_simple_paths(crossover: Layout) -> None:
    # All routes from up_w.B to up_e entering through A; none may revisit a block.
    routes = candidates(crossover, "up_w", "up_w.B", ("up_e.A",), 600, k=10)
    for route in routes:
        assert len(set(route.blocks)) == len(route.blocks)
        assert len(set(route.transits)) == len(route.transits)
    assert routes[0] == Route(("up_w", "up_e"), ("crossover.up_straight",))


# An oval: station `a`, station `b` of two tracks, and `c` back round to `a`.
# Off `c.B` a siding runs into `neck` and on into `stub`, which ends there.
#
#     a ]==+== b1 ==+== c ]==+==[ a
#          +== b2 ==+        +==[ neck ]==[ stub |
OVAL = Layout.from_document(
    {
        "layout": "oval",
        "blocks": {
            "a": {"length": 1000},
            "b1": {"length": 1000},
            "b2": {"length": 800},
            "c": {"length": 1000},
            "neck": {"length": 1000},
            "stub": {"length": 1000},
        },
        "connections": {
            "west": {"transits": {"to_b1": ["a.B", "b1.A"], "to_b2": ["a.B", "b2.A"]}},
            "east": {
                "transits": {"from_b1": ["b1.B", "c.A"], "from_b2": ["b2.B", "c.A"]}
            },
            "north": {
                "transits": {"to_a": ["c.B", "a.A"], "to_neck": ["c.B", "neck.A"]}
            },
            "siding": {"transits": {"to_stub": ["neck.B", "stub.A"]}},
        },
    }
)


def blocks_via(
    vias: tuple[frozenset[str], ...], arrivals: tuple[str, ...], **kwargs: Any
) -> list[tuple[str, ...]]:
    """The block sequences of the routes from `a`, leaving by `a.B`."""
    kwargs = {"k": 10, "train_length": 600} | kwargs
    routes = candidates(OVAL, "a", "a.B", arrivals, vias=vias, **kwargs)
    return [r.blocks for r in routes]


def test_a_via_of_two_tracks_is_passed_on_either() -> None:
    assert blocks_via((frozenset({"b1.A", "b2.A"}),), ("c.A",)) == [
        ("a", "b1", "c"),
        ("a", "b2", "c"),
    ]


def test_a_via_is_passed_entering_by_its_end() -> None:
    # Leaving `a` by B, a train enters `b2` by A and never by B.
    assert blocks_via((frozenset({"b1.A", "b2.B"}),), ("c.A",)) == [
        ("a", "b1", "c"),
    ]


def test_two_vias_are_passed_in_the_order_given() -> None:
    c, b2 = frozenset({"c.A"}), frozenset({"b2.A"})
    assert blocks_via((c, b2), ("c.A",)) == [
        ("a", "b1", "c", "a", "b2", "c"),
        ("a", "b2", "c", "a", "b2", "c"),
    ]
    assert blocks_via((b2, c), ("c.A",)) == [
        ("a", "b2", "c", "a", "b1", "c"),
        ("a", "b2", "c", "a", "b2", "c"),
    ]


def test_a_via_in_a_terminal_block_gives_no_route() -> None:
    assert blocks_via((frozenset({"stub.A"}),), ("a.A",)) == []


def test_a_via_left_only_by_the_end_it_is_entered_by_gives_no_route() -> None:
    # Beyond `neck` lies only `stub`, which ends: a train cannot go on.
    assert blocks_via((frozenset({"neck.A"}),), ("a.A",)) == []


def test_a_via_elsewhere_lets_a_route_come_back_to_its_start() -> None:
    assert blocks_via((frozenset({"b1.A"}),), ("a.A",)) == [("a", "b1", "c", "a")]


def test_without_a_via_a_route_does_not_come_back_to_its_start() -> None:
    assert blocks_via((), ("a.A",)) == []


def test_a_via_at_the_trains_own_block_leaves_it_and_comes_back() -> None:
    assert blocks_via((frozenset({"a.A"}),), ("b1.A",)) == [
        ("a", "b1", "c", "a", "b1"),
        ("a", "b2", "c", "a", "b1"),
    ]


def test_no_block_comes_twice_between_two_points() -> None:
    # Only one way from `b1` on to `b2`: the route may not go round through
    # `b1` once more before the via, nor through `b2` before the arrival.
    assert blocks_via((frozenset({"b1.A"}),), ("b2.A",)) == [
        ("a", "b1", "c", "a", "b2"),
    ]
    # From `c` back to `c` the route goes round once.
    assert blocks_via((frozenset({"c.A"}),), ("c.A",)) == [
        ("a", "b1", "c", "a", "b1", "c"),
        ("a", "b1", "c", "a", "b2", "c"),
        ("a", "b2", "c", "a", "b1", "c"),
        ("a", "b2", "c", "a", "b2", "c"),
    ]


def test_whole_routes_are_ordered_by_transits_before_block_ids() -> None:
    assert blocks_via((frozenset({"c.A"}),), ("a.A", "b1.A")) == [
        ("a", "b1", "c", "a"),
        ("a", "b2", "c", "a"),
        ("a", "b1", "c", "a", "b1"),
        ("a", "b2", "c", "a", "b1"),
    ]


def test_a_congested_block_that_comes_twice_counts_once() -> None:
    routes = blocks_via(
        (frozenset({"c.A"}),),
        ("b1.A", "b2.A"),
        congested=frozenset({"b1", "b2"}),
    )
    assert routes == [
        ("a", "b1", "c", "a", "b1"),
        ("a", "b2", "c", "a", "b2"),
        ("a", "b1", "c", "a", "b2"),
        ("a", "b2", "c", "a", "b1"),
    ]


def test_whole_routes_tied_on_transits_and_congestion_go_by_block_ids() -> None:
    assert blocks_via((frozenset({"c.A"}),), ("b1.A", "b2.A")) == [
        ("a", "b1", "c", "a", "b1"),
        ("a", "b1", "c", "a", "b2"),
        ("a", "b2", "c", "a", "b1"),
        ("a", "b2", "c", "a", "b2"),
    ]


def test_k_counts_whole_routes() -> None:
    assert blocks_via((frozenset({"c.A"}),), ("b1.A", "b2.A"), k=3) == [
        ("a", "b1", "c", "a", "b1"),
        ("a", "b1", "c", "a", "b2"),
        ("a", "b2", "c", "a", "b1"),
    ]


def test_a_block_too_short_anywhere_on_the_whole_route_leaves_it_out() -> None:
    # `b2` (800) is shorter than the train (900).
    args = ((frozenset({"c.A"}),), ("b1.A", "b2.A"))
    assert blocks_via(*args, train_length=900) == [("a", "b1", "c", "a", "b1")]
    assert len(blocks_via(*args, train_length=900, short_blocks=True)) == 4


def test_a_block_out_of_use_anywhere_on_the_whole_route_leaves_it_out() -> None:
    routes = blocks_via(
        (frozenset({"c.A"}),), ("b1.A", "b2.A"), out_of_use=frozenset({"b2"})
    )
    assert routes == [("a", "b1", "c", "a", "b1")]
