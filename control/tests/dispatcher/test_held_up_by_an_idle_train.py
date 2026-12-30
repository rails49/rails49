"""A train with no request on the shortest route of another holds it up: the
other train takes the shortest routes alone, and none round the idle train.

Where there is no route round, the refusal names that train:
`tests/system/test_safety_conditions.py`, boundary condition 1.
"""

from tc49.bench.runner import assemble_live
from tc49.lib.layout import Layout
from tc49.lib.scenario import TrainSpec
from tests.harness import events, press, stock, ticks
from tests.invariants import check


def bypass() -> Layout:
    """`home` to `dest` by `short` in two transits, or by `a` and `b` in three."""
    return Layout.from_document(
        {
            "layout": "bypass",
            "blocks": {
                block: {"length": 1000} for block in ("home", "short", "a", "b", "dest")
            },
            "connections": {
                "j1": {
                    "transits": {"s": ["home.B", "short.A"], "l": ["home.B", "a.A"]}
                },
                "j2": {"transits": {"t": ["a.B", "b.A"]}},
                "j3": {
                    "transits": {"s": ["short.B", "dest.A"], "l": ["b.B", "dest.A"]}
                },
            },
        }
    )


def test_a_train_with_no_request_on_the_shortest_route_holds_up_the_other() -> None:
    """`runner` waits, refused `held` on `short`, where `parked` stands, and
    does not go round by `a` and `b`."""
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

    assert events(assembly.trace, "move_granted") == []
    refused = events(assembly.trace, "grant_refused")[-1]
    assert (refused["reason"], refused["obstacles"]) == (
        "held",
        [{"resource": "short", "holder": "parked"}],
    )
