"""A train is sent around one that has no request, by a longer way where there
is one: a train with no request moves only when a person gives it one.

Where there is no way round, the refusal names that train:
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


def test_a_train_takes_a_longer_way_around_a_train_with_no_request() -> None:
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

    entered = [line["into"] for line in events(assembly.trace, "move_granted")]
    assert entered == ["a", "b", "dest"]
