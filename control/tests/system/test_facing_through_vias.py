"""A train's facing followed along a route with vias, with every app that has
a say in it on one bus (#2104).

The railroad is a reversing loop: `home`, then `stem`, then round `la` and
`lb` and back into `stem` by its other end, and so back into `home` by the end
the train left by. `yard` is beyond `home.A`. `t` stands in `home` nose to
`home.B`. The requests are gestures to the scheduler, which composes them.
"""

from tc49.bench.runner import Assembly, assemble_live
from tc49.lib.layout import Layout
from tc49.lib.scenario import TrainSpec
from tc49.scheduler.scheduler import FACING
from tests.harness import events, press, stock, ticks
from tests.invariants import check

REQUEST_WANTED = "tc49/schedule/request_wanted"
TRAIN = "t"


def reversing_loop() -> Layout:
    return Layout.from_document(
        {
            "layout": "reversing-loop",
            "blocks": {
                block: {"length": 1000}
                for block in ("yard", "home", "stem", "la", "lb")
            },
            "connections": {
                "yh": {"transits": {"t": ["yard.B", "home.A"]}},
                "hs": {"transits": {"t": ["home.B", "stem.A"]}},
                "loop": {
                    "transits": {"a": ["stem.B", "la.A"], "b": ["lb.B", "stem.B"]}
                },
                "ll": {"transits": {"t": ["la.B", "lb.A"]}},
            },
        }
    )


def railroad() -> Assembly:
    assembly = assemble_live(
        reversing_loop(), stock(t=500), {TRAIN: TrainSpec("home", "A-to-B")}
    )
    check(assembly)
    return assembly


def facing(assembly: Assembly) -> str:
    return assembly.bus.last_values[FACING]["facing"][TRAIN]


def test_a_loop_back_into_the_trains_own_block_leaves_it_turned() -> None:
    assembly = railroad()

    press(assembly, REQUEST_WANTED, {"train": TRAIN, "dest": ["home"], "via": ["la"]})
    ticks(assembly, 40)

    blocks = events(assembly.trace, "route_chosen")[-1]["route"][::2]
    assert blocks[:2] == ["home", "stem"] and blocks[4:] == ["stem", "home"]
    assert blocks[2:4] in (["la", "lb"], ["lb", "la"])  # round the loop either way
    assert len(events(assembly.trace, "request_completed")) == 1
    assert facing(assembly) == "home.B-to-A"


def test_a_request_chained_after_the_loop_departs_by_the_end_the_train_faces() -> None:
    assembly = railroad()

    press(assembly, REQUEST_WANTED, {"train": TRAIN, "dest": ["home"], "via": ["la"]})
    press(assembly, REQUEST_WANTED, {"train": TRAIN, "dest": ["yard"]})
    ticks(assembly, 60)

    routes = {line["id"]: line for line in events(assembly.trace, "route_chosen")}
    first, second = routes.values()
    assert second["id"] != first["id"]
    assert second["route"][::2] == ["home", "yard"]
    assert len(events(assembly.trace, "request_completed")) == 2
    assert facing(assembly) == "yard.B-to-A"


def test_a_drag_after_the_loop_departs_by_the_end_the_train_faces() -> None:
    assembly = railroad()

    press(assembly, REQUEST_WANTED, {"train": TRAIN, "dest": ["home"], "via": ["la"]})
    ticks(assembly, 40)
    press(assembly, REQUEST_WANTED, {"train": TRAIN, "dest": ["yard"]})
    ticks(assembly, 20)

    submitted = events(assembly.trace, "request_submitted")
    assert submitted[-1]["depart"] == "home.A"
    assert len(events(assembly.trace, "request_completed")) == 2
    assert facing(assembly) == "yard.B-to-A"


def test_a_train_sent_twice_through_a_block_in_one_request_ends_facing_right() -> None:
    """Through `stem` and `home` twice each, on to `yard`."""
    assembly = railroad()

    press(assembly, REQUEST_WANTED, {"train": TRAIN, "dest": ["yard"], "via": ["la"]})
    ticks(assembly, 50)

    blocks = events(assembly.trace, "route_chosen")[-1]["route"][::2]
    assert blocks[:2] == ["home", "stem"] and blocks[4:] == ["stem", "home", "yard"]
    assert blocks[2:4] in (["la", "lb"], ["lb", "la"])  # round the loop either way
    assert len(events(assembly.trace, "request_completed")) == 1
    assert facing(assembly) == "yard.B-to-A"
