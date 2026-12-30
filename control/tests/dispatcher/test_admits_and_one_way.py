"""A train keeps to the blocks that admit its kind and to the direction of a
one-way block (#2290).

Driven at the bus, with the invariants checked, on one small railroad. From
`west` to `east` there is a direct way over `short` and a longer one over
`long_1` and `long_2`. `start` lies behind `west`:

    start ── west ──┬──────── short ────────┬── east
                    └── long_1 ── long_2 ───┘

Each test gives the fields of the blocks it is about.
"""

from typing import Any

import pytest
from bus.bus import Payload

from tc49.bench.runner import Assembly, assemble_live
from tc49.lib.layout import Layout
from tc49.lib.roster import Car, Colour, Coupled, Roster, Train
from tc49.lib.scenario import TrainSpec
from tests.harness import Store, events, press, ticks
from tests.invariants import check

ALLOCATION = "tc49/dispatch/state/allocation"
ARRIVAL_WANTED = "tc49/dispatch/arrival_wanted"
PLACEMENT_WANTED = "tc49/dispatch/placement_wanted"
REQUESTS = "tc49/dispatch/request_submitted"
UNKNOWN_SENSORS = "tc49/layout/state/unknown_sensors"

DIRECT = ["short", "east"]
ROUND = ["long_1", "long_2", "east"]


def drawn(**fields: Payload) -> Layout:
    """The railroad, with `fields` of each block named."""
    blocks = ("start", "west", "short", "long_1", "long_2", "east")
    return Layout.from_document(
        {
            "layout": "two-ways",
            "blocks": {
                block: {"length": 1000, **fields.get(block, {})} for block in blocks
            },
            "connections": {
                "c0": {"transits": {"on": ["start.B", "west.A"]}},
                "c1": {
                    "transits": {
                        "to_short": ["west.B", "short.A"],
                        "to_long": ["west.B", "long_1.A"],
                    }
                },
                "c2": {"transits": {"on": ["long_1.B", "long_2.A"]}},
                "c3": {
                    "transits": {
                        "from_short": ["short.B", "east.A"],
                        "from_long": ["long_2.B", "east.A"],
                    }
                },
            },
        }
    )


def hauling(*kinds: str) -> Train:
    """A locomotive, and a car of each of `kinds` behind it."""
    cars = [Car(f"a-{kind}", kind, 200) for kind in ("locomotive", *kinds)]
    return Train(tuple(Coupled(car) for car in cars), colour=Colour.ORANGE)


def railroad(layout: Layout, at: dict[str, str], **trains: Train) -> Assembly:
    """The trains, each stood in its block of `at` with its nose at B."""
    assembly = assemble_live(
        layout,
        Roster("two-ways", trains),
        {train: TrainSpec(block, "A-to-B") for train, block in at.items()},
    )
    check(assembly)
    return assembly


def ask(assembly: Assembly, train: str, *dest: str, **stated: Any) -> None:
    """A request of `train` from `west.B`, or as `stated`, run to its end."""
    asked = {"id": f"{train}-1", "train": train, "depart": "west.B", "dest": list(dest)}
    press(assembly, REQUESTS, {**asked, **stated})
    ticks(assembly, 30)


def moves(assembly: Assembly, train: str) -> list[str]:
    """The blocks `train` was sent into, in order."""
    granted = events(assembly.trace, "move_granted")
    return [move["into"] for move in granted if move["train"] == train]


# -- the kinds a block admits ----------------------------------------------


def test_a_passenger_train_goes_round_a_freight_track_by_a_longer_way() -> None:
    layout = drawn(short={"admits": ["freight"]})
    assembly = railroad(layout, {"ic": "west"}, ic=hauling("passenger"))

    ask(assembly, "ic", "east.A")

    assert moves(assembly, "ic") == ROUND
    assert events(assembly.trace, "request_completed", rid="ic-1")


@pytest.mark.parametrize(
    ("dest", "via", "through"),
    [
        (["short.A", "short.B"], [], ["short"]),
        (["east.A"], [["short.A", "short.B"]], ["short", "east"]),
    ],
)
def test_a_passenger_train_goes_where_its_request_names_a_freight_track(
    dest: list[str], via: list[list[str]], through: list[str]
) -> None:
    layout = drawn(short={"admits": ["freight"]})
    assembly = railroad(layout, {"ic": "west"}, ic=hauling("passenger"))

    ask(assembly, "ic", *dest, via=via)

    assert moves(assembly, "ic") == through
    assert events(assembly.trace, "request_completed", rid="ic-1")


@pytest.mark.parametrize("kinds", [(), ("freight",)])
def test_a_locomotive_alone_and_a_freight_train_go_through_a_freight_track(
    kinds: tuple[str, ...],
) -> None:
    layout = drawn(short={"admits": ["freight"]})
    assembly = railroad(layout, {"loco": "west"}, loco=hauling(*kinds))

    ask(assembly, "loco", "east.A")

    assert moves(assembly, "loco") == DIRECT


def test_a_train_made_since_the_start_and_placed_goes_round_a_freight_track() -> None:
    """`ic` is on the store's roster and not on the one the run was built
    from: the dispatcher reads its kind when a person places it."""
    layout = drawn(short={"admits": ["freight"]})
    store = Store(Roster("two-ways", {"ic": hauling("passenger")}))
    assembly = assemble_live(layout, Roster("two-ways", {}), reread=store.reread)
    check(assembly)

    press(assembly, PLACEMENT_WANTED, {"train": "ic", "block": "west"})
    ask(assembly, "ic", "east.A")

    assert moves(assembly, "ic") == ROUND


def test_a_freight_train_a_join_makes_mixed_goes_round_a_freight_track() -> None:
    """`goods` joins `coaches` in `west`. Before the join it would run over
    `short`."""
    trains = {"goods": hauling("freight"), "coaches": hauling("passenger")}
    store = Store(Roster("two-ways", trains))
    assembly = assemble_live(
        drawn(short={"admits": ["freight"]}),
        store.roster,
        {"goods": TrainSpec("start", "A-to-B"), "coaches": TrainSpec("west", "A-to-B")},
        reread=store.reread,
        join=store.join,
    )
    check(assembly, reread=store.reread)
    ask(assembly, "goods", "west.A", depart="start.B", join="coaches")
    press(assembly, ARRIVAL_WANTED, {"id": "goods-1"})
    assert events(assembly.trace, "train_joined")

    ask(assembly, "goods", "east.A", id="goods-2")

    assert moves(assembly, "goods") == ["west", *ROUND]


def test_a_request_with_no_way_but_over_freight_tracks_is_rejected() -> None:
    freight = {"admits": ["freight"]}
    layout = drawn(short=freight, long_2=freight)
    assembly = railroad(layout, {"ic": "west"}, ic=hauling("passenger"))

    ask(assembly, "ic", "east.A")

    [rejected] = events(assembly.trace, "request_rejected", rid="ic-1")
    assert rejected["reason"] == "unreachable"


def test_an_end_that_is_pruned_still_names_its_block() -> None:
    """No route comes into `short` by its end B, so `short.B` is pruned. The
    request names `short` all the same, and the train passes through it."""
    freight = {"admits": ["freight"]}
    layout = drawn(short=freight, long_2=freight)
    assembly = railroad(layout, {"ic": "west"}, ic=hauling("passenger"))

    ask(assembly, "ic", "short.B", "east.A")

    [admitted] = events(assembly.trace, "request_admitted", rid="ic-1")
    assert admitted["pruned"] == [{"end": "short.B", "reason": "unreachable"}]
    assert moves(assembly, "ic") == DIRECT


def test_a_train_waits_for_its_way_round_a_freight_track() -> None:
    """A sensor of `long_1` does not report: `ic` waits, and is neither
    rejected nor sent over `short`."""
    layout = drawn(short={"admits": ["freight"]})
    assembly = railroad(layout, {"ic": "west"}, ic=hauling("passenger"))
    silent = {"sensor": "long_1.A", "reason": "no report for 10 s", "reported": True}
    press(assembly, UNKNOWN_SENSORS, {"sensors": [silent]})

    ask(assembly, "ic", "east.A")

    assert moves(assembly, "ic") == []
    assert not events(assembly.trace, "request_rejected")

    press(assembly, UNKNOWN_SENSORS, {"sensors": []})
    ticks(assembly, 30)

    assert moves(assembly, "ic") == ROUND


def test_a_person_puts_a_train_where_its_kind_is_not_admitted() -> None:
    layout = drawn(short={"admits": ["freight"]})
    assembly = railroad(layout, {"ic": "west"}, ic=hauling("passenger"))

    press(assembly, PLACEMENT_WANTED, {"train": "ic", "block": "short"})

    assert not events(assembly.trace, "placement_refused")
    assert assembly.bus.last_values[ALLOCATION]["trains"] == {"ic": "short"}


# -- one-way blocks ----------------------------------------------------------


@pytest.mark.parametrize(
    ("one_way", "through"), [("A-to-B", DIRECT), ("B-to-A", ROUND)]
)
def test_a_train_goes_round_a_one_way_block_that_runs_towards_it(
    one_way: str, through: list[str]
) -> None:
    layout = drawn(short={"one_way": one_way})
    assembly = railroad(layout, {"t": "west"}, t=hauling("freight"))

    ask(assembly, "t", "east.A")

    assert moves(assembly, "t") == through


@pytest.mark.parametrize(
    ("dest", "via"),
    [
        (["short.A", "short.B"], []),
        (["east.A"], [["short.A"]]),
    ],
)
def test_a_request_that_needs_the_wrong_end_of_a_one_way_block_is_rejected(
    dest: list[str], via: list[list[str]]
) -> None:
    """Also where it names the block."""
    layout = drawn(short={"one_way": "B-to-A"})
    assembly = railroad(layout, {"t": "west"}, t=hauling("freight"))

    ask(assembly, "t", *dest, via=via)

    [rejected] = events(assembly.trace, "request_rejected", rid="t-1")
    assert rejected["reason"] == "unreachable"
    assert moves(assembly, "t") == []


def test_the_wrong_end_of_a_one_way_block_is_pruned() -> None:
    layout = drawn(short={"one_way": "B-to-A"})
    assembly = railroad(layout, {"t": "west"}, t=hauling("freight"))

    ask(assembly, "t", "short.A", "east.A")

    [admitted] = events(assembly.trace, "request_admitted", rid="t-1")
    assert admitted["dest"] == ["east.A"]
    assert admitted["pruned"] == [{"end": "short.A", "reason": "unreachable"}]
    assert moves(assembly, "t") == ROUND


def test_a_chained_request_that_needs_the_wrong_end_is_rejected_at_its_launch() -> None:
    layout = drawn(short={"one_way": "B-to-A"})
    assembly = railroad(layout, {"t": "start"}, t=hauling("freight"))

    ask(assembly, "t", "west.A", depart="start.B")
    ask(assembly, "t", "short.A", id="t-2", depart=None, after="t-1")

    [rejected] = events(assembly.trace, "request_rejected", rid="t-2")
    assert rejected["reason"] == "unreachable"
    assert moves(assembly, "t") == ["west"]


def test_a_train_placed_against_a_one_way_block_leaves_it() -> None:
    layout = drawn(short={"one_way": "B-to-A"})
    assembly = railroad(layout, {"t": "west"}, t=hauling("freight"))

    press(assembly, PLACEMENT_WANTED, {"train": "t", "block": "short"})
    assert not events(assembly.trace, "placement_refused")
    ask(assembly, "t", "east.A", depart="short.B")

    assert moves(assembly, "t") == ["east"]


@pytest.mark.parametrize("at", ["start", "west"])
def test_a_join_by_the_wrong_end_of_a_one_way_block_is_rejected(at: str) -> None:
    """`coaches` stand in `short`, and `goods` would meet them from `west`."""
    assembly = railroad(
        drawn(short={"one_way": "B-to-A"}),
        {"goods": at, "coaches": "short"},
        goods=hauling("freight"),
        coaches=hauling("passenger"),
    )

    ask(assembly, "goods", "short.A", "short.B", depart=f"{at}.B", join="coaches")

    [rejected] = events(assembly.trace, "request_rejected", rid="goods-1")
    assert rejected["reason"] == "unreachable"
    assert moves(assembly, "goods") == []
