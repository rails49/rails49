"""A train runs from one stopping place to the next, at the bus.

Its route grows by one leg at a time, and a leg is given only where an order
remains in which every train under way arrives.
"""

from collections.abc import Callable
from typing import Any

from bus.inventory import OFF, ON, Refusal

from tc49.bench.runner import Assembly, assemble_live
from tc49.dispatcher import stands_still
from tc49.lib.layout import Layout
from tc49.lib.scenario import TrainSpec
from tests.dispatcher.test_deadlock_check import Railroad
from tests.dispatcher.test_lock_rules import deliver
from tests.dispatcher.test_out_of_use import lists
from tests.harness import events, power, press, stock, ticks
from tests.invariants import check

REQUEST_WANTED = "tc49/schedule/request_wanted"
PLACEMENT_WANTED = "tc49/dispatch/placement_wanted"
ALLOCATION = "tc49/dispatch/state/allocation"
SETTINGS = "tc49/layout/state/settings"


def passing_station() -> Layout:
    """Terminal tracks W1 and W2, a single line M1, a passing station of P1
    and P2, a single line M2, and terminal tracks E1 and E2."""
    return Layout.from_document(
        {
            "layout": "passing-station",
            "blocks": {
                b: {"length": 1000}
                for b in ("W1", "W2", "M1", "P1", "P2", "M2", "E1", "E2")
            },
            "connections": {
                "west": {"transits": {"w1": ["W1.B", "M1.A"], "w2": ["W2.B", "M1.A"]}},
                "pw": {"transits": {"p1": ["M1.B", "P1.A"], "p2": ["M1.B", "P2.A"]}},
                "pe": {"transits": {"p1": ["P1.B", "M2.A"], "p2": ["P2.B", "M2.A"]}},
                "east": {"transits": {"e1": ["M2.B", "E1.A"], "e2": ["M2.B", "E2.A"]}},
            },
        }
    )


def railroad(
    layout: Layout, stopwatch: Callable[[], float] = stands_still, /, **at: str | None
) -> Assembly:
    """`layout` with a train of 400 mm in each block of `at`, facing B, or off
    the layout where the block is None, under the invariants, its dispatcher
    on `stopwatch`."""
    assembly = assemble_live(
        layout,
        stock(**dict.fromkeys(at, 400)),
        {
            train: TrainSpec(block, "A-to-B")
            for train, block in at.items()
            if block is not None
        },
        stopwatch=stopwatch,
    )
    check(assembly)
    return assembly


def wants(assembly: Assembly, train: str, *dest: str) -> None:
    press(assembly, REQUEST_WANTED, {"train": train, "dest": list(dest)})


def routes(assembly: Assembly) -> dict[str, list[str]]:
    """Each train's latest route, by the request's train."""
    trains = {
        line["id"]: line["train"]
        for line in events(assembly.trace, "request_submitted")
    }
    return {
        trains[line["id"]]: line["route"]
        for line in events(assembly.trace, "route_chosen")
    }


def test_trains_from_both_ends_of_a_single_line_pass_at_the_passing_station() -> None:
    """`a` runs from W1 to E1 and `b` from E2 to W2. Both leave before either
    arrives, each takes a track of the passing station, not the same one, and
    both arrive."""
    assembly = railroad(passing_station(), a="W1", b="E2")
    wants(assembly, "a", "E1.A")
    wants(assembly, "b", "W2.B")

    granted = [line["train"] for line in events(assembly.trace, "move_granted")]
    assert set(granted) == {"a", "b"}

    ticks(assembly, 80)

    said = events(assembly.trace)
    completed = [
        at for at, line in enumerate(said) if line["event"] == "request_completed"
    ]
    assert len(completed) == 2
    route = routes(assembly)
    assert route["a"][:5] == ["W1", "west.w1", "M1", "pw.p1", "P1"]
    assert route["b"][:5] == ["E2", "east.e2", "M2", "pe.p2", "P2"]
    assert route["a"][-1] == "E1" and route["b"][-1] == "W2"
    assert Refusal.UNSAFE not in {
        line["reason"] for line in events(assembly.trace, "grant_refused")
    }


def test_a_train_stops_only_at_stopping_places_vias_and_its_destination() -> None:
    """`a` runs from W1 to E1 by way of M2. Its route grows to P1, a stopping
    place, to M2, the via, and to E1. Each next leg is given on the last move
    of the one before: it is told on before its nose reaches the far sensor,
    the signal behind it shows `clear`, and `last` is true only into E1."""
    assembly = railroad(passing_station(), a="W1")
    press(
        assembly,
        REQUEST_WANTED,
        {"train": "a", "dest": ["E1.A"], "via": [["M2.A"]]},
    )
    ticks(assembly, 40)

    assert [line["route"][-1] for line in events(assembly.trace, "route_chosen")] == [
        "P1",
        "M2",
        "E1",
    ]
    moves = events(assembly.trace, "move")
    assert [(move["into"], move["last"]) for move in moves] == [
        ("M1", False),
        ("P1", False),
        ("M2", False),
        ("E1", True),
    ]
    said = events(assembly.trace)

    def at(event: str, **fields: str) -> int:
        return next(
            i
            for i, line in enumerate(said)
            if line["event"] == event
            and all(line.get(k) == v for k, v in fields.items())
        )

    assert at("move", into="M2") < at(
        "settled/sensor", addr="P1.B", occupancy="occupied"
    )
    assert at("move", into="E1") < at(
        "settled/sensor", addr="M2.B", occupancy="occupied"
    )
    shown = [line["aspects"] for line in events(assembly.trace, "aspects")]
    assert any(aspects["M1.B"] == "clear" for aspects in shown)
    assert len(events(assembly.trace, "request_completed")) == 1


def one_track_each_end() -> Layout:
    """The passing station with one terminal track at each end, W1 and E1."""
    return Layout.from_document(
        {
            "layout": "one-track-each-end",
            "blocks": {
                b: {"length": 1000} for b in ("W1", "M1", "P1", "P2", "M2", "E1")
            },
            "connections": {
                "west": {"transits": {"w1": ["W1.B", "M1.A"]}},
                "pw": {"transits": {"p1": ["M1.B", "P1.A"], "p2": ["M1.B", "P2.A"]}},
                "pe": {"transits": {"p1": ["P1.B", "M2.A"], "p2": ["P2.B", "M2.A"]}},
                "east": {"transits": {"e1": ["M2.B", "E1.A"]}},
            },
        }
    )


def test_a_train_that_could_not_leave_the_station_it_goes_to_is_refused_unsafe() -> (
    None
):
    """`a` in W1 wants E1, where `b` stands with no request. Sent on to the
    passing station, `a` could go no further: it is refused `unsafe`, naming
    `b` in E1."""
    assembly = railroad(one_track_each_end(), a="W1", b="E1")
    wants(assembly, "a", "E1.A")

    [refused] = events(assembly.trace, "grant_refused")
    assert refused["reason"] == Refusal.UNSAFE
    assert refused["obstacles"] == [{"resource": "E1", "holder": "b"}]
    assert events(assembly.trace, "route_chosen") == []


def test_trains_at_the_two_ends_of_a_single_line_change_places() -> None:
    """`a` in W1 wants E1, where `b` stands, and `b` wants W1. They start
    together, pass at the passing station and both arrive."""
    assembly = railroad(one_track_each_end(), a="W1", b="E1")
    wants(assembly, "a", "E1.A")
    wants(assembly, "b", "W1.B")

    ticks(assembly, 80)

    assert len(events(assembly.trace, "request_completed")) == 2
    route = routes(assembly)
    assert route["a"][-1] == "E1" and route["b"][-1] == "W1"


def test_an_unsafe_refusal_names_a_train_whose_kept_transit_crosses_the_way() -> None:
    """`a` is told from W into S1 over j.a1, which crosses j.b2, the only way
    into S2, and its request is cancelled while it moves. `b` asks for S2 by
    way of M. It is refused `unsafe`, naming `a` in W."""
    layout = Layout.from_document(
        {
            "layout": "one-junction",
            "blocks": {b: {"length": 2000} for b in ("V", "M", "W", "S1", "S2")},
            "connections": {
                "c": {"transits": {"vm": ["V.B", "M.A"]}},
                "j": {"transits": {"b2": ["M.B", "S2.A"], "a1": ["W.B", "S1.A"]}},
            },
        }
    )
    railroad = Railroad(layout, {"a": "W", "b": "V"}, {"a": 500, "b": 500})
    railroad.wants("a", "W.B", "S1.A")
    railroad.reads("W.B occupied")
    assert railroad.told("a") == ["S1"]
    deliver(railroad.bus, "tc49/dispatch/cancel_wanted", {"id": "a-1"})

    railroad.wants("b", "V.B", "S2.A", "M.A")

    assert railroad.told("b") == []
    assert railroad.refusals("b") == [
        (Refusal.UNSAFE, [{"resource": "W", "holder": "a"}])
    ]


def test_a_leg_refused_during_the_last_move_publishes_nothing_until_the_train_is_at_rest() -> (
    None
):
    """`a` runs from V to S by way of M, and `b` is told from S into T but has
    not moved. While `a`'s move into M runs, its leg on to S is refused and
    nothing is published. Once the move has ended, the refusal is published:
    `held`, naming S and `b`."""
    layout = Layout.from_document(
        {
            "layout": "line",
            "blocks": {b: {"length": 2000} for b in ("V", "M", "S", "T")},
            "connections": {
                "c": {"transits": {"vm": ["V.B", "M.A"]}},
                "d": {"transits": {"ms": ["M.B", "S.A"]}},
                "e": {"transits": {"st": ["S.B", "T.A"]}},
            },
        }
    )
    railroad = Railroad(layout, {"a": "V", "b": "S"}, {"a": 500, "b": 500})
    railroad.wants("b", "S.B", "T.A")
    railroad.wants("a", "V.B", "S.A", "M.A")
    railroad.reads("V.B occupied", "M.A occupied")

    assert railroad.told("a") == ["M"]
    assert railroad.refusals("a") == []

    railroad.reads("V.B clear", "M.A clear")

    assert railroad.refusals("a")[-1] == (
        Refusal.HELD,
        [{"resource": "S", "holder": "b"}],
    )


def test_short_blocks_switched_off_on_the_way_leaves_the_request_as_it_began() -> None:
    """`a`, 900 mm, is sent from W1 to E1 with `short_blocks` on, over M2 of
    700 mm. With its route to P1, `short_blocks` goes off. `a` goes on over
    M2 and arrives."""
    blocks: dict[str, dict[str, int]] = {
        b: {"length": 1000} for b in ("W1", "M1", "P1", "P2", "E1")
    }
    blocks["M2"] = {"length": 700}
    layout = Layout.from_document(
        {
            "layout": "short-line",
            "blocks": blocks,
            "connections": {
                "west": {"transits": {"w1": ["W1.B", "M1.A"]}},
                "pw": {"transits": {"p1": ["M1.B", "P1.A"], "p2": ["M1.B", "P2.A"]}},
                "pe": {"transits": {"p1": ["P1.B", "M2.A"], "p2": ["P2.B", "M2.A"]}},
                "east": {"transits": {"e1": ["M2.B", "E1.A"]}},
            },
        }
    )
    assembly = assemble_live(layout, stock(a=900), {"a": TrainSpec("W1", "A-to-B")})
    check(assembly)
    press(assembly, SETTINGS, {"short_blocks": True})
    wants(assembly, "a", "E1.A")
    assert routes(assembly)["a"][-1] == "P1"

    press(assembly, SETTINGS, {"short_blocks": False})
    ticks(assembly, 60)

    assert routes(assembly)["a"][-3:] == ["M2", "east.e1", "E1"]
    assert len(events(assembly.trace, "request_completed")) == 1


def test_a_train_a_listed_join_names_counts_where_it_stands() -> None:
    """`b` runs from W1 to E2 and stops in M1 with its route to P1 when the
    power goes off. `a` in W2 is to join it there. With the power on, `d` in
    E1 asks for M1, where `b` stands for good while the join is listed. No
    leg is given, and the refusal names `b`."""
    assembly = railroad(passing_station(), b="W1", a="W2", d="E1")
    wants(assembly, "b", "E2.A")
    press(assembly, *power(OFF))
    ticks(assembly, 10)
    assert routes(assembly)["b"][-1] == "P1"
    assert assembly.bus.last_values[ALLOCATION]["trains"]["b"] == "M1"
    press(assembly, REQUEST_WANTED, {"train": "a", "dest": ["M1.A"], "join": "b"})
    press(assembly, *power(ON))

    wants(assembly, "d", "M1.B")

    assert "d" not in routes(assembly)
    refused = events(assembly.trace, "grant_refused", "d-bench-1")[-1]
    assert {each["holder"] for each in refused["obstacles"]} == {"b"}


def test_no_leg_is_given_over_a_block_out_of_use_and_the_train_goes_on_once_it_clears() -> (
    None
):
    """With M2.A `unknown`, `a` runs from W1 to the passing station and waits
    there, refused `held` on M2. `b` runs from W2 to P2 meanwhile. When M2.A
    reports again, `a` goes on by itself and arrives."""
    assembly = railroad(passing_station(), a="W1", b="W2")
    lists(assembly, "M2.A")
    wants(assembly, "a", "E1.A")
    ticks(assembly, 20)
    wants(assembly, "b", "P2.A")
    ticks(assembly, 40)

    assert [line["id"] for line in events(assembly.trace, "request_completed")] == [
        "b-bench-1"
    ]
    assert routes(assembly)["a"][-1] == "P1"
    refused = events(assembly.trace, "grant_refused", "a-bench-1")[-1]
    assert (refused["reason"], refused["obstacles"]) == (
        Refusal.HELD,
        [{"resource": "M2", "holder": ""}],
    )

    lists(assembly)
    ticks(assembly, 40)

    assert routes(assembly)["a"][-1] == "E1"
    assert len(events(assembly.trace, "request_completed")) == 2


def reversing_loop() -> Layout:
    """Terminal tracks T1 and T2 joined to a line L, and a reversing loop of
    one track R beyond it."""
    return Layout.from_document(
        {
            "layout": "reversing-loop",
            "blocks": {b: {"length": 1000} for b in ("T1", "T2", "L", "R")},
            "connections": {
                "west": {"transits": {"t1": ["T1.B", "L.A"], "t2": ["T2.B", "L.A"]}},
                "loop": {"transits": {"ra": ["L.B", "R.A"], "rb": ["L.B", "R.B"]}},
            },
        }
    )


def test_a_train_turns_in_a_reversing_loop_with_one_request_and_no_via() -> None:
    """`a` in T1 wants T2: it runs through L, round the loop either way and
    back through L, and arrives."""
    assembly = railroad(reversing_loop(), a="T1")
    wants(assembly, "a", "T2.B")
    ticks(assembly, 40)

    route = routes(assembly)["a"]
    assert route[:3] == ["T1", "west.t1", "L"]
    assert route[3:6] in (["loop.ra", "R", "loop.rb"], ["loop.rb", "R", "loop.ra"])
    assert route[6:] == ["L", "west.t2", "T2"]
    assert len(events(assembly.trace, "request_completed")) == 1


def test_a_chained_request_learns_where_it_starts_when_the_one_before_gets_its_last_leg() -> (
    None
):
    """While `a` runs to E1 with a route to P1, a request from E1 to P1 by
    either end keeps both ends. Once `a` has its last leg, the same request
    loses P1.A, which no way from E1 reaches."""
    assembly = railroad(passing_station(), a="W1")
    wants(assembly, "a", "E1.A")

    def chained(rid: str) -> dict[str, object]:
        press(
            assembly,
            "tc49/dispatch/request_submitted",
            {
                "id": rid,
                "train": "a",
                "depart": "E1.A",
                "dest": ["P1.A", "P1.B"],
                "via": [],
            },
        )
        return events(assembly.trace, "request_admitted", rid)[0]

    assert routes(assembly)["a"][-1] == "P1"
    assert chained("early")["pruned"] == []
    press(assembly, "tc49/dispatch/cancel_wanted", {"id": "early"})

    ticks(assembly, 2)

    assert routes(assembly)["a"][-1] == "E1"
    assert chained("late")["pruned"] == [{"end": "P1.A", "reason": "unreachable"}]


def test_a_train_driven_by_hand_holds_up_only_the_trains_that_need_its_track() -> None:
    """`h`, held by a throttle, stands in P1 with no request. `a` runs from W1
    to E1 by P2 and arrives; `b`, sent to P1, waits however long it takes,
    and goes once `h` is placed in E2."""
    assembly = railroad(passing_station(), a="W1", b="W2", h="P1")
    press(assembly, "tc49/layout/state/taken", {"taken": {"h": "throttle-1"}})
    wants(assembly, "a", "E1.A")
    wants(assembly, "b", "P1.A")
    ticks(assembly, 200)

    assert [line["id"] for line in events(assembly.trace, "request_completed")] == [
        "a-bench-1"
    ]
    assert "P2" in routes(assembly)["a"]
    assert "b" not in routes(assembly)

    press(assembly, PLACEMENT_WANTED, {"train": "h", "block": "E2"})
    ticks(assembly, 40)

    assert len(events(assembly.trace, "request_completed")) == 2


def test_after_a_placement_in_the_way_of_one_train_the_others_arrive() -> None:
    """`a` runs from W1 to E1. Once it has a route to P1, a placement of `c`
    in E1, in its `expected`, is accepted. `a` waits in P1 with no order
    known, and `b` runs from W2 to E2 past it and arrives. With `c` removed,
    `a` goes on and arrives. That a placement on a route ahead is refused is
    in `test_placement.py`."""
    assembly = railroad(passing_station(), a="W1", b="W2", c=None)
    wants(assembly, "a", "E1.A")
    assert routes(assembly)["a"][-1] == "P1"

    press(assembly, PLACEMENT_WANTED, {"train": "c", "block": "E1"})
    placed = events(assembly.trace, "train_placed")[-1]
    assert (placed["train"], placed["block"]) == ("c", "E1")

    wants(assembly, "b", "E2.A")
    ticks(assembly, 80)

    assert [line["id"] for line in events(assembly.trace, "request_completed")] == [
        "b-bench-1"
    ]
    request = next(
        each
        for each in assembly.bus.last_values[ALLOCATION]["requests"]
        if each["id"] == "a-bench-1"
    )
    assert (request["route"][-1], request["expected"]) == ("P1", [])

    press(assembly, PLACEMENT_WANTED, {"train": "c", "block": None})
    ticks(assembly, 40)

    assert len(events(assembly.trace, "request_completed")) == 2


def test_power_off_and_on_keeps_every_request_and_the_trains_finish() -> None:
    """Trains from both ends of the single line, the power cut while they run
    and turned on again: both arrive."""
    assembly = railroad(passing_station(), a="W1", b="E2")
    wants(assembly, "a", "E1.A")
    wants(assembly, "b", "W2.B")
    ticks(assembly, 3)
    press(assembly, *power(OFF))
    ticks(assembly, 40)
    press(assembly, *power(ON))
    ticks(assembly, 80)

    assert events(assembly.trace, "request_cancelled") == []
    assert len(events(assembly.trace, "request_completed")) == 2


def test_expected_follows_the_route_up_to_the_destination() -> None:
    """With a route to P1, `expected` holds the rest of the way to E1. It is
    gone once the route reaches E1."""
    assembly = railroad(passing_station(), a="W1")
    wants(assembly, "a", "E1.A")

    def listed() -> dict[str, Any]:
        return assembly.bus.last_values[ALLOCATION]["requests"][0]

    assert listed()["route"] == ["W1", "west.w1", "M1", "pw.p1", "P1"]
    assert listed()["expected"] == ["pe.p1", "M2", "east.e1", "E1"]

    ticks(assembly, 2)

    assert listed()["route"][-1] == "E1"
    assert "expected" not in listed()
