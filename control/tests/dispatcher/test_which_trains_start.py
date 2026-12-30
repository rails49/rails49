"""Which trains start, and which way they take, at the bus.

Trains that want each other's tracks start together. When nothing can move by
the shortest ways, a train takes a longer one. Between equal ways chance
decides, from the request's id.
"""

from bus.inventory import OFF, ON, Refusal

from tc49.bench.runner import Assembly, assemble_live
from tc49.lib.layout import Layout
from tc49.lib.roster import Roster
from tc49.lib.scenario import TrainSpec
from tests.dispatcher.test_stopping_places import railroad, routes, wants
from tests.harness import events, minted, power, press, stock, ticks, train
from tests.invariants import check
from tests.track_plans import single_line

CANCEL_WANTED = "tc49/dispatch/cancel_wanted"
SUBMITTED = "tc49/dispatch/request_submitted"


def station_on_a_loop(tracks: int = 2) -> Layout:
    """Station tracks S1 to S`tracks`, left by their end B onto the line L1,
    then L2, which comes back into each track by its end A."""
    names = [f"S{n}" for n in range(1, tracks + 1)]
    return Layout.from_document(
        {
            "layout": "station-on-a-loop",
            "blocks": {b: {"length": 1000} for b in (*names, "L1", "L2")},
            "connections": {
                "out": {"transits": {s.lower(): [f"{s}.B", "L1.A"] for s in names}},
                "line": {"transits": {"l": ["L1.B", "L2.A"]}},
                "in": {"transits": {s.lower(): ["L2.B", f"{s}.A"] for s in names}},
            },
        }
    )


def completed(assembly: Assembly) -> set[str]:
    """The trains whose request has completed."""
    trains = {
        line["id"]: line["train"]
        for line in events(assembly.trace, "request_submitted")
    }
    return {trains[line["id"]] for line in events(assembly.trace, "request_completed")}


def test_two_trains_in_two_tracks_of_a_station_change_places() -> None:
    """`a` in S1 asks for S2, where `b` stands, and `b` for S1. Neither can
    start alone; together they can. Both arrive."""
    assembly = railroad(station_on_a_loop(), a="S1", b="S2")
    wants(assembly, "a", "S2.A")
    wants(assembly, "b", "S1.A")

    ticks(assembly, 120)

    assert completed(assembly) == {"a", "b"}
    route = routes(assembly)
    assert route["a"][-1] == "S2" and route["b"][-1] == "S1"


def test_three_trains_in_a_circle_change_places() -> None:
    """`a` in S1 asks for S2, `b` in S2 for S3 and `c` in S3 for S1. Neither
    alone nor two together can start; the three together can. All arrive."""
    assembly = railroad(station_on_a_loop(3), a="S1", b="S2", c="S3")
    wants(assembly, "a", "S2.A")
    wants(assembly, "b", "S3.A")
    wants(assembly, "c", "S1.A")

    ticks(assembly, 200)

    assert completed(assembly) == {"a", "b", "c"}


def test_two_trains_at_neighbouring_passing_stations_change_places() -> None:
    """`a` in p0_0 and `b` in p1_0 face each other over a line of two blocks,
    and each asks for the other's track. Neither can go there straight. One
    takes the free track beside the other, runs on through the reversing loop
    and comes back. Both arrive."""
    assembly = assemble_live(
        Layout.from_document(single_line(passing=2, tracks=1, line=2).document({})),
        stock(a=400, b=400),
        {"a": TrainSpec("p0_0", "A-to-B"), "b": TrainSpec("p1_0", "B-to-A")},
    )
    check(assembly)
    wants(assembly, "a", "p1_0.A", "p1_0.B")
    wants(assembly, "b", "p0_0.A", "p0_0.B")

    ticks(assembly, 400)

    assert completed(assembly) == {"a", "b"}


def test_a_swap_whose_train_with_no_leg_is_cancelled_leaves_the_other_waiting() -> None:
    """`a` and `b` start together to change places. `a`, first in the list,
    is given its legs to L1 and on to L2; `b` has no leg yet and is shown as
    waiting. Its request is cancelled before either train has moved. `a`
    runs to L2 and waits there, refused `held` on S2, where `b` stands."""
    assembly = railroad(station_on_a_loop(), a="S1", b="S2")
    wants(assembly, "a", "S2.A")
    wants(assembly, "b", "S1.A")

    assert routes(assembly) == {"a": ["S1", "out.s1", "L1", "line.l", "L2"]}
    [waiting] = [
        request
        for request in events(assembly.trace, "allocation")[-1]["requests"]
        if request["train"] == "b"
    ]
    assert "route" not in waiting
    press(assembly, CANCEL_WANTED, {"id": minted(assembly, "b")})

    ticks(assembly, 60)

    assert completed(assembly) == set()
    assert routes(assembly) == {"a": ["S1", "out.s1", "L1", "line.l", "L2"]}
    refused = events(assembly.trace, "grant_refused")[-1]
    assert (refused["id"], refused["reason"], refused["obstacles"]) == (
        minted(assembly, "a"),
        Refusal.HELD,
        [{"resource": "S2", "holder": "b"}],
    )


def test_a_swap_whose_train_with_a_leg_is_cancelled_before_it_moves_leaves_the_other_waiting() -> (
    None
):
    """As above, but `a`'s request is cancelled before either train has
    moved. `a` stops in L1, the block its move enters. `b` waits with no
    route, refused `held` on L1, where `a` stands."""
    assembly = railroad(station_on_a_loop(), a="S1", b="S2")
    wants(assembly, "a", "S2.A")
    wants(assembly, "b", "S1.A")
    press(assembly, CANCEL_WANTED, {"id": minted(assembly, "a")})

    ticks(assembly, 60)

    assert "b" not in routes(assembly)
    refused = events(assembly.trace, "grant_refused")[-1]
    assert (refused["id"], refused["reason"], refused["obstacles"]) == (
        minted(assembly, "b"),
        Refusal.HELD,
        [{"resource": "L1", "holder": "a"}],
    )


def track_taken(rid: str) -> tuple[str, str]:
    """`t`, in S1 of a station of four tracks, asked for S2, S3 or S4 by a
    request with id `rid`. The track it took, and the trace."""
    assembly = railroad(station_on_a_loop(4), t="S1")
    press(
        assembly,
        SUBMITTED,
        {"id": rid, "train": "t", "depart": "S1.B", "dest": ["S2.A", "S3.A", "S4.A"]},
    )
    ticks(assembly, 40)
    return routes(assembly)["t"][-1], assembly.trace


def test_chance_drawn_from_the_request_id_picks_between_equal_tracks() -> None:
    """Of requests to equal tracks with different ids, more than one track is
    taken. The same run twice gives the same trace."""
    ids = [f"t-{n}" for n in range(1, 7)]
    taken = [track_taken(rid) for rid in ids]

    assert len({track for track, _ in taken}) > 1
    assert [track_taken(rid) for rid in ids] == taken


def one_track_for_two(priority: int | None) -> Assembly:
    """`a` in S1 and `b` in S2, of priority `priority`, each asking for S3,
    `a` first, submitted while the power is off; then the power comes on."""
    assembly = assemble_live(
        station_on_a_loop(3),
        Roster("test", {"a": train(400), "b": train(400, priority)}),
        {"a": TrainSpec("S1", "A-to-B"), "b": TrainSpec("S2", "A-to-B")},
    )
    check(assembly)
    press(assembly, *power(OFF))
    wants(assembly, "a", "S3.A")
    wants(assembly, "b", "S3.A")
    press(assembly, *power(ON))
    ticks(assembly, 60)
    return assembly


def test_a_request_higher_in_the_list_gets_the_first_claim() -> None:
    """`a`'s request is first in the list: `a` takes S3, and `b` never
    starts."""
    assembly = one_track_for_two(None)

    assert completed(assembly) == {"a"}
    assert set(routes(assembly)) == {"a"}


def test_a_request_of_a_higher_priority_goes_in_above_and_gets_the_first_claim() -> (
    None
):
    """`b` has a priority, so its request goes in above `a`'s: `b` takes S3,
    and `a` never starts."""
    assembly = one_track_for_two(1)

    assert completed(assembly) == {"b"}
    assert set(routes(assembly)) == {"b"}
