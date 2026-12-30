"""A request with vias is admitted, given one whole route through them and run
(#2102), with every app that has a say in it on one bus.

The railroad is a loop of four blocks with a station of two tracks: `home`,
`east`, then `s1` or `s2`, then `west` and back into `home`. The simulator is
the binding, and `tc49.lib.invariants` is held throughout. Where a test reads
what the train is written, `layout` drives it on a loop of the four blocks
`a` to `d` and the sensors are told what the steel would make them read, as
`test_following_on_one_bus.py` has them.
"""

import pytest

from tc49.bench.runner import Assembly, assemble_live
from tc49.lib.layout import Layout
from tc49.lib.scenario import TrainSpec
from tests.harness import events, kept_pieces, press, stock, ticks
from tests.invariants import check
from tests.system.test_far_sensor_stop import TRAIN as FREIGHT
from tests.system.test_far_sensor_stop import Railroad

REQUEST_SUBMITTED = "tc49/dispatch/request_submitted"
CANCEL_WANTED = "tc49/dispatch/cancel_wanted"
ASPECTS = "tc49/dispatch/state/aspects"
TRAIN = "t"


def station_loop() -> Layout:
    return Layout.from_document(
        {
            "layout": "station-loop",
            "blocks": {
                block: {"length": 1000}
                for block in ("home", "east", "s1", "s2", "west")
            },
            "connections": {
                "he": {"transits": {"t": ["home.B", "east.A"]}},
                "ej": {
                    "transits": {"s1": ["east.B", "s1.A"], "s2": ["east.B", "s2.A"]}
                },
                "wj": {
                    "transits": {"s1": ["s1.B", "west.A"], "s2": ["s2.B", "west.A"]}
                },
                "wh": {"transits": {"t": ["west.B", "home.A"]}},
            },
        }
    )


def railroad(**stood: TrainSpec) -> Assembly:
    """`t` standing in `home` nose to `home.B`, with the trains `stood` places
    beside it."""
    trains = {TRAIN: TrainSpec("home", "A-to-B"), **stood}
    assembly = assemble_live(
        station_loop(), stock(**dict.fromkeys(trains, 500)), trains
    )
    check(assembly)
    return assembly


def submit(
    assembly: Assembly, rid: str, dest: str, *via: list[str], after: str = ""
) -> None:
    """`t`'s request `rid`, departing by `home.B`, or chained `after` one."""
    press(
        assembly,
        REQUEST_SUBMITTED,
        {
            "id": rid,
            "train": TRAIN,
            "depart": None if after else "home.B",
            "dest": [dest],
            "via": list(via),
            **({"after": after} if after else {}),
        },
    )


def entered(assembly: Assembly) -> list[str]:
    """The blocks `t` was told into, in order."""
    return [line["into"] for line in events(assembly.trace, "move_granted")]


def loop() -> Layout:
    """The line `a` to `d`, closed from `d.B` back into `a.A`."""
    return Layout.from_document(
        {
            "layout": "loop",
            "blocks": {block: {"length": 1000} for block in "abcd"},
            "connections": {
                f"{at}{to}": {"transits": {"t": [f"{at}.B", f"{to}.A"]}}
                for at, to in ("ab", "bc", "cd", "da")
            },
        }
    )


ROUND_THE_LOOP = [
    ("a.B", "clear"),
    ("b.A", "occupied"),
    ("b.A", "clear"),
    ("b.B", "occupied"),
    ("b.B", "clear"),
    ("c.A", "occupied"),
    ("c.A", "clear"),
    ("c.B", "occupied"),
    ("c.B", "clear"),
    ("d.A", "occupied"),
    ("d.A", "clear"),
    ("d.B", "occupied"),
    ("d.B", "clear"),
    ("a.A", "occupied"),
]
"""A short train from `a` round to `a`, one sensor at a time."""


def test_a_train_is_granted_clear_into_the_via_and_never_stopped_there() -> None:
    """The signal at `b.B`, which the train passes into `c`, shows `clear` from
    the grant of the move into `c` until the head is in `c`, with `c` and `d`
    locked ahead."""
    railroad = Railroad(layout=loop())
    railroad.bus.publish(
        REQUEST_SUBMITTED,
        {
            "id": "f-1",
            "train": FREIGHT,
            "depart": "a.B",
            "dest": ["a.A"],
            "via": [["c.A"]],
        },
    )
    railroad.settle()
    into_c: list[str] = []

    for end, level in ROUND_THE_LOOP[:5]:
        railroad.read(end, level)
        assert railroad.stops() == 0, f"stopped at {end} {level}"
        if "c" in [payload["into"] for _topic, payload in railroad.granted]:
            into_c.append(railroad.bus.last_values[ASPECTS]["aspects"]["b.B"])

    assert into_c == ["clear"] * 4
    for end, level in ROUND_THE_LOOP[5:]:
        railroad.read(end, level)
        assert railroad.stops() == 0, f"stopped at {end} {level}"
    assert [payload["into"] for _topic, payload in railroad.granted] == [
        "b",
        "c",
        "d",
        "a",
    ]
    railroad.read("a.A", "clear")
    assert len(railroad.completed) == 1


def test_a_loop_through_a_via_back_to_the_trains_own_block_runs_once() -> None:
    assembly = railroad()

    submit(assembly, "t-1", "home.A", ["s1.A"])
    ticks(assembly, 30)

    chosen = events(assembly.trace, "route_chosen", rid="t-1")[-1]
    assert chosen["route"][::2] == ["home", "east", "s1", "west", "home"]
    assert [line["into"] for line in events(assembly.trace, "move_granted")] == [
        "east",
        "s1",
        "west",
        "home",
    ]
    assert len(events(assembly.trace, "request_completed", rid="t-1")) == 1


@pytest.mark.parametrize("tracks", [["s1", "s2"], ["s2", "s1"]])
def test_vias_are_passed_in_the_order_given(tracks: list[str]) -> None:
    assembly = railroad()

    submit(assembly, "t-1", "home.A", *([f"{track}.A"] for track in tracks))
    ticks(assembly, 60)

    first, second = tracks
    assert entered(assembly) == [
        *("east", first, "west", "home"),
        *("east", second, "west", "home"),
    ]
    assert events(assembly.trace, "request_completed", rid="t-1")


@pytest.mark.parametrize(
    ("via", "blocks"),
    [("m.A", ["m", "n", "home"]), ("m.B", ["n", "m", "home"])],
)
def test_a_via_is_entered_by_the_end_named(via: str, blocks: list[str]) -> None:
    """`home` leads into a loop of `m` and `n`, which a train runs round
    either way."""
    layout = Layout.from_document(
        {
            "layout": "loop-of-two",
            "blocks": {block: {"length": 1000} for block in ("home", "m", "n")},
            "connections": {
                "j": {"transits": {"m": ["home.B", "m.A"], "n": ["home.B", "n.A"]}},
                "mn": {"transits": {"t": ["m.B", "n.B"]}},
            },
        }
    )
    assembly = assemble_live(layout, stock(t=500), {TRAIN: TrainSpec("home", "A-to-B")})
    check(assembly)

    submit(assembly, "t-1", "home.B", [via])
    ticks(assembly, 30)

    assert entered(assembly) == blocks
    assert events(assembly.trace, "request_completed", rid="t-1")


def test_nothing_is_published_for_the_request_as_the_train_passes_the_via() -> None:
    assembly = railroad()

    submit(assembly, "t-1", "home.A", ["s1.A"])
    ticks(assembly, 30)

    about = [line["event"] for line in events(assembly.trace, rid="t-1")]
    chosen, completed = about.index("route_chosen"), about.index("request_completed")
    assert set(about[chosen + 1 : completed]) <= {"move_granted", "route_chosen"}
    assert about[completed + 1 :] == []


def test_a_request_with_no_via_to_the_trains_own_block_ends_at_once() -> None:
    assembly = railroad()

    submit(assembly, "t-1", "home.A")

    [chosen] = events(assembly.trace, "route_chosen", rid="t-1")
    assert chosen["route"] == ["home"]
    assert events(assembly.trace, "request_completed", rid="t-1")
    assert events(assembly.trace, "move_granted") == []


def test_a_route_back_onto_the_trains_own_tail_waits_for_the_tail() -> None:
    """On a loop of two blocks the move back into `a` is asked for as the head
    comes into `b`, with the tail still in `a`."""
    layout = Layout.from_document(
        {
            "layout": "two-loop",
            "blocks": {"a": {"length": 1000}, "b": {"length": 1000}},
            "connections": {
                "ab": {"transits": {"t": ["a.B", "b.A"]}},
                "ba": {"transits": {"t": ["b.B", "a.A"]}},
            },
        }
    )
    assembly = assemble_live(layout, stock(t=500), {TRAIN: TrainSpec("a", "A-to-B")})
    check(assembly)
    press(
        assembly,
        REQUEST_SUBMITTED,
        {
            "id": "t-1",
            "train": TRAIN,
            "depart": "a.B",
            "dest": ["a.A"],
            "via": [["b.A"]],
        },
    )

    ticks(assembly, 30)

    refused = events(assembly.trace, "grant_refused", rid="t-1")
    assert refused
    assert {(line["reason"], str(line["obstacles"])) for line in refused} == {
        ("held", str([{"resource": "a", "holder": ""}]))
    }
    [tail_out] = [
        line
        for line in events(assembly.trace, "settled/sensor")
        if line["addr"] == "a.B" and line["occupancy"] == "clear"
    ]
    granted = events(assembly.trace, "move_granted", rid="t-1")
    assert [line["into"] for line in granted] == ["b", "a"]
    assert granted[1]["time"] >= tail_out["time"] > refused[0]["time"]
    assert len(events(assembly.trace, "request_completed", rid="t-1")) == 1


def test_a_route_back_into_the_trains_block_over_one_transit_waits_for_it() -> None:
    """On a balloon of one block, joined end to end by one transit, the route
    comes back into `x` while the train stands in it. The leg is given, its
    first move is refused `held`, naming `x` and no holder, and nothing
    moves."""
    layout = Layout.from_document(
        {
            "layout": "balloon",
            "blocks": {"x": {"length": 1000}},
            "connections": {"loop": {"transits": {"t": ["x.B", "x.A"]}}},
        }
    )
    assembly = assemble_live(layout, stock(t=500), {TRAIN: TrainSpec("x", "A-to-B")})
    check(assembly)
    press(
        assembly,
        REQUEST_SUBMITTED,
        {
            "id": "t-1",
            "train": TRAIN,
            "depart": "x.B",
            "dest": ["x.A"],
            "via": [["x.A"]],
        },
    )

    ticks(assembly, 5)

    refused = events(assembly.trace, "grant_refused", rid="t-1")
    assert refused
    assert {(line["reason"], str(line["obstacles"])) for line in refused} == {
        ("held", str([{"resource": "x", "holder": ""}]))
    }
    assert [line["route"] for line in events(assembly.trace, "route_chosen")] == [
        ["x", "loop.t", "x"]
    ]
    assert events(assembly.trace, "move_granted") == []


def test_a_via_of_two_tracks_goes_through_the_one_no_idle_train_stands_on() -> None:
    assembly = railroad(p=TrainSpec("s1", "A-to-B"))

    submit(assembly, "t-1", "home.A", ["s1.A", "s2.A"])
    ticks(assembly, 30)

    assert entered(assembly) == ["east", "s2", "west", "home"]
    assert len(events(assembly.trace, "request_completed", rid="t-1")) == 1


def test_a_request_with_a_via_chains_after_one_and_before_another() -> None:
    """`t` goes to `east`, then round the loop back into `east`, then on into
    `s2`, each request starting as the one before it ends."""
    assembly = railroad()

    submit(assembly, "t-1", "east.A")
    submit(assembly, "t-2", "east.A", ["west.A"], after="t-1")
    submit(assembly, "t-3", "s2.A", after="t-2")
    ticks(assembly, 60)

    chosen = {line["id"]: line for line in events(assembly.trace, "route_chosen")}
    completed = {
        line["id"]: line for line in events(assembly.trace, "request_completed")
    }
    assert chosen["t-2"]["route"][::2] == ["east", "s1", "west", "home", "east"]
    assert chosen["t-3"]["route"][::2] == ["east", "s2"]
    assert completed["t-1"]["time"] <= chosen["t-2"]["time"]
    assert completed["t-2"]["time"] <= chosen["t-3"]["time"]
    assert set(completed) == {"t-1", "t-2", "t-3"}


def test_a_cancel_ends_a_request_with_a_via_underway() -> None:
    """Cancelled as the train runs into `s1`, the via: the move ends, the
    request is cancelled `revoked`, and the train keeps only what it stands on."""
    assembly = railroad()

    submit(assembly, "t-1", "home.A", ["s1.A"])
    ticks(assembly, 30, at={1: (CANCEL_WANTED, {"id": "t-1"})})

    assert [line["into"] for line in events(assembly.trace, "move_granted")] == [
        "east",
        "s1",
    ]
    [cancelled] = events(assembly.trace, "request_cancelled", rid="t-1")
    assert cancelled["reason"] == "revoked"
    assert events(assembly.trace, "request_completed") == []
    picture = assembly.bus.last_values["tc49/dispatch/state/allocation"]
    assert picture["requests"] == []
    assert picture["trains"] == {TRAIN: "s1"}
    assert kept_pieces(picture) == {"s1": TRAIN}


def test_an_arrival_end_is_pruned_where_no_whole_route_through_the_vias_reaches_it() -> (
    None
):
    """With a via, an end of the train's own block is looked for like any
    other: `home.A` is reached round the loop, and `home.B` never is."""
    assembly = railroad()

    press(
        assembly,
        REQUEST_SUBMITTED,
        {
            "id": "t-1",
            "train": TRAIN,
            "depart": "home.B",
            "dest": ["home.A", "home.B"],
            "via": [["s1.A"]],
        },
    )

    [admitted] = events(assembly.trace, "request_admitted", rid="t-1")
    assert admitted["dest"] == ["home.A"]
    assert admitted["pruned"] == [{"end": "home.B", "reason": "unreachable"}]
