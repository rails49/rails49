"""A train with no request on the shortest route of another holds it up while
any other train can move. When nothing moves otherwise, the other train goes
round it by a longer way.

Where there is no way round, the refusal names that train:
`tests/system/test_safety_conditions.py`, boundary condition 1.
"""

from tc49.bench.runner import assemble_live
from tc49.lib.layout import Layout
from tc49.lib.scenario import TrainSpec
from tests.harness import events, press, stock, ticks
from tests.invariants import check


def bypass() -> Layout:
    """`home` to `dest` by `short` in two transits, or by `a` and `b` in three;
    and apart from them a line of `m1` and `m2`."""
    return Layout.from_document(
        {
            "layout": "bypass",
            "blocks": {
                block: {"length": 1000}
                for block in ("home", "short", "a", "b", "dest", "m1", "m2")
            },
            "connections": {
                "j1": {
                    "transits": {"s": ["home.B", "short.A"], "l": ["home.B", "a.A"]}
                },
                "j2": {"transits": {"t": ["a.B", "b.A"]}},
                "j3": {
                    "transits": {"s": ["short.B", "dest.A"], "l": ["b.B", "dest.A"]}
                },
                "m": {"transits": {"t": ["m1.B", "m2.A"]}},
            },
        }
    )


def test_a_train_goes_round_a_train_with_no_request_when_nothing_moves_otherwise() -> (
    None
):
    """`runner` cannot pass `parked` on `short`. Nothing else moves, so it
    goes round by `a` and `b`, and arrives."""
    assembly = assemble_live(
        bypass(),
        stock(runner=600, parked=600),
        {
            "runner": TrainSpec("home", "A-to-B"),
            "parked": TrainSpec("short", "A-to-B"),
        },
    )
    check(assembly)

    press(
        assembly,
        "tc49/schedule/request_wanted",
        {"train": "runner", "dest": ["dest.A"]},
    )
    ticks(assembly, 20)

    assert events(assembly.trace, "route_chosen")[-1]["route"] == [
        "home",
        "j1.l",
        "a",
        "j2.t",
        "b",
        "j3.l",
        "dest",
    ]
    assert len(events(assembly.trace, "request_completed")) == 1


def test_a_train_does_not_go_round_while_another_train_can_move() -> None:
    """`mover` runs from `m1` to `m2`. While it is under way, `runner` waits,
    refused `held` on `short`, where `parked` stands. Once `mover` has
    arrived, `runner` goes round by `a` and `b`."""
    assembly = assemble_live(
        bypass(),
        stock(runner=600, parked=600, mover=600),
        {
            "runner": TrainSpec("home", "A-to-B"),
            "parked": TrainSpec("short", "A-to-B"),
            "mover": TrainSpec("m1", "A-to-B"),
        },
    )
    check(assembly)

    press(
        assembly,
        "tc49/schedule/request_wanted",
        {"train": "mover", "dest": ["m2.A"]},
    )
    press(
        assembly,
        "tc49/schedule/request_wanted",
        {"train": "runner", "dest": ["dest.A"]},
    )

    assert [line["train"] for line in events(assembly.trace, "move_granted")] == [
        "mover"
    ]
    refused = events(assembly.trace, "grant_refused")[-1]
    assert (refused["reason"], refused["obstacles"]) == (
        "held",
        [{"resource": "short", "holder": "parked"}],
    )

    ticks(assembly, 30)

    said = events(assembly.trace)
    arrived = next(
        n
        for n, line in enumerate(said)
        if line["event"] == "request_completed" and line["id"].startswith("mover")
    )
    granted = [
        n
        for n, line in enumerate(said)
        if line["event"] == "move_granted" and line["train"] == "runner"
    ]
    assert granted and granted[0] > arrived
    route = [line["route"] for line in events(assembly.trace, "route_chosen")]
    assert route[-1] == ["home", "j1.l", "a", "j2.t", "b", "j3.l", "dest"]
    assert len(events(assembly.trace, "request_completed")) == 2
