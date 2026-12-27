"""A request that names a train to join (#2132), its last move (#2134), and
"joined" (#2135).

A request may carry `join`, the train it is to join, with `dest` the ends of
the one block that train stands in. The dispatcher admits it where that train
stands there with no move outstanding and is not crossing, and routes the
joining train as far as the block before. Once the move that brought it there
has ended, the move into the held block is granted at `caution`, and a person
drives it: nothing is released behind the train and it does not count as
moving until "joined", a placement or a removal ends the request. "Joined"
asks the store to join the two trains, and on its answer the joining train
takes the held block and the other train is gone.

Driven at the bus on `crossover-yard`, with the invariants checked: `ore`
stands in the terminal block `yard_w`, the siding, and `goods` in `up_e`, two
blocks away. Its route runs by `dn_w`, the block before, and `yard_w` is
entered by its B end alone.
"""

from collections.abc import Callable
from collections.abc import Set as AbstractSet
from typing import Any

import pytest
from bus.bus import Payload

from tc49.bench.runner import Assembly, assemble_live
from tc49.dispatcher import FullRoute, Incremental
from tc49.dispatcher.safety import safe
from tc49.dispatcher.strategy import state_view
from tc49.lib.roster import Roster
from tc49.lib.scenario import TrainSpec
from tests.harness import (
    POWER,
    POWER_WANTED,
    events,
    kept_pieces,
    load,
    occupying,
    press,
    settled,
    stock,
    ticks,
    train,
)
from tests.invariants import check

REQUESTS = "tc49/dispatch/request_submitted"
ALLOCATION = "tc49/dispatch/state/allocation"
PLACEMENT_WANTED = "tc49/dispatch/placement_wanted"
CANCEL_WANTED = "tc49/dispatch/cancel_wanted"
ARRIVAL_WANTED = "tc49/dispatch/arrival_wanted"
ASPECTS = "tc49/dispatch/state/aspects"
MOVING = "tc49/dispatch/state/moving"
DISPUTED = "tc49/dispatch/state/disputed"
UNKNOWN_SENSORS = "tc49/layout/state/unknown_sensors"
SPLIT_WANTED = "tc49/dispatch/split_wanted"
LEADING_END_WANTED = "tc49/schedule/leading_end_wanted"

SIDING = ["yard_w.A", "yard_w.B"]
JOIN: Payload = {
    "id": "goods-1",
    "train": "goods",
    "depart": "up_e.A",
    "dest": SIDING,
    "join": "ore",
}
ROUTE = ["up_e", "crossover.dn_to_up", "dn_w", "west_ladder.to_dn", "yard_w"]
LAST = "west_ladder.to_dn"


def railroad(strategy: type[Incremental | FullRoute] = Incremental) -> Assembly:
    """`ore` in `yard_w` and `goods` in `up_e`, the invariants checked."""
    layout, _, _ = load("crossover-yard/meet")
    assembly = assemble_live(
        layout,
        stock(ore=600, goods=600),
        {
            "ore": TrainSpec("yard_w", "A-to-B"),
            "goods": TrainSpec("up_e", "B-to-A"),
        },
        strategy,
    )
    check(assembly, strategy)
    return assembly


def submit(assembly: Assembly, payload: Payload) -> None:
    press(assembly, REQUESTS, payload)


def reason(assembly: Assembly) -> str:
    [rejected] = events(assembly.trace, "request_rejected", rid="goods-1")
    return str(rejected["reason"])


def picture(assembly: Assembly) -> dict[str, Any]:
    return assembly.bus.last_values[ALLOCATION]


def granted(assembly: Assembly) -> list[str]:
    return [line["into"] for line in events(assembly.trace, "move_granted")]


def aspect(assembly: Assembly, end: str) -> str:
    return assembly.bus.last_values[ASPECTS]["aspects"][end]


def unknown(*sensors: str) -> Payload:
    """`state/unknown_sensors` listing `sensors`."""
    return {
        "sensors": [
            {"sensor": sensor, "reason": "no report for 10 s", "reported": True}
            for sensor in sensors
        ]
    }


def joining() -> Assembly:
    """`goods` on its join's last move: in `dn_w`, granted into `yard_w`."""
    assembly = railroad()
    submit(assembly, JOIN)
    ticks(assembly, 20)
    assert granted(assembly) == ["dn_w", "yard_w"]
    return assembly


def test_a_join_is_admitted_and_its_route_ends_in_the_held_block() -> None:
    """`route_chosen` carries the route whole, into `yard_w`, which stays
    locked to `ore`. The request is listed with `join`."""
    assembly = railroad()
    submit(assembly, JOIN)

    [admitted] = events(assembly.trace, "request_admitted", rid="goods-1")
    assert admitted["dest"] == ["yard_w.B"]
    [chosen] = events(assembly.trace, "route_chosen", rid="goods-1")
    assert chosen["route"] == ROUTE
    assert kept_pieces(picture(assembly))["yard_w"] == "ore"
    [row] = picture(assembly)["requests"]
    assert row["join"] == "ore"
    assert row["route"] == chosen["route"]
    assert "join_granted" not in row


@pytest.mark.parametrize("turns", [0, 2])
def test_no_move_is_granted_into_the_held_block_while_the_move_before_runs(
    turns: int,
) -> None:
    """Its move into `dn_w` outstanding, then its head in `dn_w` and its tail
    on the crossover: the signal at `dn_w.A` shows `stop` and `goods` is
    granted nothing more. Its move into `dn_w` is not its last."""
    assembly = railroad()
    submit(assembly, JOIN)
    ticks(assembly, turns)

    assert granted(assembly) == ["dn_w"]
    assert aspect(assembly, "dn_w.A") == "stop"
    [move] = events(assembly.trace, "move")
    assert move["last"] is False
    [row] = picture(assembly)["requests"]
    assert "join_granted" not in row


def test_the_last_move_is_granted_into_the_held_block_at_caution() -> None:
    """Once the move into `dn_w` has ended, the last transit is locked to
    `goods` and aligned, and once it is on `state/set` the move into `yard_w`
    is granted at `caution`, `move` following with `join` and `last`.
    `yard_w` stays locked to `ore`."""
    assembly = joining()

    said = [
        (line["event"], line.get("into") or line.get("transits") or line.get("addr"))
        for line in events(assembly.trace)
        if line["event"] in ("settled/sensor", "set", "move_granted")
    ]
    assert said.index(("settled/sensor", "dn_w.B")) < said.index(
        ("set", ["crossover.dn_to_up", LAST])
    )
    assert said.index(("set", ["crossover.dn_to_up", LAST])) < said.index(
        ("move_granted", "yard_w")
    )
    last = events(assembly.trace, "move_granted")[-1]
    assert (last["id"], last["transit"], last["aspect"]) == ("goods-1", LAST, "caution")
    move = events(assembly.trace, "move")[-1]
    assert move == {
        **move,
        "train": "goods",
        "connection": "west_ladder",
        "transit": "to_dn",
        "into": "yard_w",
        "last": True,
        "join": True,
    }
    assert events(assembly.trace, "align")[-1]["transit"] == "to_dn"
    assert kept_pieces(picture(assembly)) == {
        "dn_w": "goods",
        LAST: "goods",
        "yard_w": "ore",
    }
    assert aspect(assembly, "dn_w.A") == "caution"


def test_the_row_after_the_grant_keeps_the_train_in_the_block_before() -> None:
    """The request is listed with `join_granted`, `goods` in `dn_w` and on
    the last transit."""
    assembly = joining()

    [row] = picture(assembly)["requests"]
    assert row["join_granted"] is True
    assert row["route"] == ROUTE
    assert row["standing"] == 2
    assert picture(assembly)["trains"]["goods"] == "dn_w"
    assert picture(assembly)["crossing"] == {"goods": LAST}
    assert occupying(picture(assembly))["goods"] == ["dn_w", LAST]


def test_the_check_is_safe_with_the_last_move_granted() -> None:
    assembly = joining()

    assert safe(*state_view(assembly.dispatcher.state))


def test_a_held_block_out_of_use_gets_no_grant() -> None:
    """A sensor of `yard_w` not reporting: `goods` stands in `dn_w` at
    `stop`. Reporting again, the move is granted."""
    assembly = railroad()
    press(assembly, UNKNOWN_SENSORS, unknown("yard_w.A"))
    submit(assembly, JOIN)
    ticks(assembly, 20)

    assert granted(assembly) == ["dn_w"]
    assert aspect(assembly, "dn_w.A") == "stop"

    press(assembly, UNKNOWN_SENSORS, unknown())

    assert granted(assembly) == ["dn_w", "yard_w"]


def test_no_last_move_is_granted_without_power() -> None:
    """The power is stated `off` while `goods` waits on a sensor of `yard_w`
    that does not report: the sensor returning grants nothing until the
    power is `on` again."""
    assembly = railroad()
    press(assembly, UNKNOWN_SENSORS, unknown("yard_w.A"))
    submit(assembly, JOIN)
    ticks(assembly, 20)
    press(assembly, POWER, {"power": "off"})
    press(assembly, UNKNOWN_SENSORS, unknown())

    assert granted(assembly) == ["dn_w"]

    press(assembly, POWER, {"power": "on"})

    assert granted(assembly) == ["dn_w", "yard_w"]


def ore_driven_in() -> Assembly:
    """`ore` driven into `yard_w` from `up_w`, its tail seen in, and
    `goods` in `up_e`."""
    layout, _, _ = load("crossover-yard/meet")
    assembly = assemble_live(
        layout,
        stock(ore=600, goods=600),
        {
            "ore": TrainSpec("up_w", "B-to-A"),
            "goods": TrainSpec("up_e", "B-to-A"),
        },
    )
    check(assembly)
    submit(
        assembly, {"id": "ore-1", "train": "ore", "depart": "up_w.A", "dest": SIDING}
    )
    ticks(assembly, 20)
    assert events(assembly.trace, "request_completed", rid="ore-1")
    return assembly


def test_a_disputed_held_block_gets_no_grant() -> None:
    """`yard_w.B` reads occupied behind `ore`, which no train explains:
    `goods` stands in `dn_w` at `stop`. Once it reads clear, the move is
    granted."""
    assembly = ore_driven_in()
    press(assembly, *settled("yard_w.B"))
    assert assembly.bus.last_values[DISPUTED]["blocks"] == ["yard_w"]
    submit(assembly, JOIN)
    ticks(assembly, 20)

    assert granted(assembly) == ["yard_w", "dn_w"]
    assert aspect(assembly, "dn_w.A") == "stop"

    press(assembly, *settled("yard_w.B", False))

    assert granted(assembly) == ["yard_w", "dn_w", "yard_w"]


@pytest.mark.parametrize(
    "readings",
    [
        [("yard_w.B", True), ("yard_w.A", True), ("yard_w.B", False)],
        [("yard_w.A", True), ("yard_w.B", True), ("yard_w.A", False)],
        [("yard_w.B", True), ("yard_w.B", False), ("yard_w.A", True)],
        [("yard_w.A", True), ("yard_w.A", False), ("yard_w.B", True)],
    ],
)
def test_after_the_grant_readings_in_the_held_block_release_and_dispute_nothing(
    readings: list[tuple[str, bool]],
) -> None:
    """`goods` coupling: whatever `yard_w`'s sensors read, and `dn_w.A`
    clearing behind it, nothing is released and nothing disputed. `goods`
    stays in `dn_w` and on the last transit."""
    assembly = ore_driven_in()
    submit(assembly, JOIN)
    ticks(assembly, 20)
    assert granted(assembly)[-1] == "yard_w"
    released = len(events(assembly.trace, "track_opened"))

    for sensor, occupied in [*readings, ("dn_w.A", True), ("dn_w.A", False)]:
        press(assembly, *settled(sensor, occupied))

    assert len(events(assembly.trace, "track_opened")) == released
    assert assembly.bus.last_values[DISPUTED]["blocks"] == []
    assert picture(assembly)["trains"]["goods"] == "dn_w"
    assert picture(assembly)["crossing"] == {"goods": LAST}


def test_after_the_grant_nothing_is_moving_and_a_drain_ends() -> None:
    assembly = joining()

    assert assembly.bus.last_values[MOVING]["moving"] is False

    press(assembly, POWER_WANTED, {"power": "draining"})

    assert assembly.bus.last_values[POWER]["power"] == "off"


def test_after_the_grant_a_cancel_is_dropped() -> None:
    assembly = joining()
    before = picture(assembly)

    press(assembly, CANCEL_WANTED, {"id": "goods-1"})

    assert not events(assembly.trace, "request_cancelled")
    assert picture(assembly) == before


def test_after_the_grant_a_placement_in_the_block_before_ends_the_join() -> None:
    """The request ends `displaced`, and the last transit is released."""
    assembly = joining()

    press(assembly, PLACEMENT_WANTED, {"train": "goods", "block": "dn_w"})

    [cancelled] = events(assembly.trace, "request_cancelled", rid="goods-1")
    assert cancelled["reason"] == "displaced"
    assert LAST in events(assembly.trace, "track_opened")[-1]["pieces"]
    assert kept_pieces(picture(assembly)) == {"dn_w": "goods", "yard_w": "ore"}
    assert picture(assembly)["crossing"] == {}
    assert picture(assembly)["requests"] == []
    assert aspect(assembly, "dn_w.A") == "stop"


def test_after_the_grant_a_restart_revokes_the_join() -> None:
    """The restarted dispatcher cancels the request `revoked` and comes up
    with `goods` in `dn_w`, crossing the last transit."""
    kept = picture(joining())
    layout, _, _ = load("crossover-yard/meet")
    assembly = assemble_live(
        layout, stock(ore=600, goods=600), retained={ALLOCATION: kept}
    )
    assembly.bus.drain()
    check(assembly)

    [cancelled] = events(assembly.trace, "request_cancelled", rid="goods-1")
    assert cancelled["reason"] == "revoked"
    assert picture(assembly)["trains"] == {"goods": "dn_w", "ore": "yard_w"}
    assert picture(assembly)["crossing"] == {"goods": LAST}
    assert picture(assembly)["requests"] == []


def test_a_train_standing_in_the_block_before_is_granted_the_last_move() -> None:
    """`goods` already in `dn_w`, leaving by `dn_w.A`: the route is `dn_w`
    and the last transit into `yard_w`, and the last move is granted."""
    layout, _, _ = load("crossover-yard/meet")
    assembly = assemble_live(
        layout,
        stock(ore=600, goods=600),
        {
            "ore": TrainSpec("yard_w", "A-to-B"),
            "goods": TrainSpec("dn_w", "B-to-A"),
        },
    )
    check(assembly)
    submit(assembly, {**JOIN, "depart": "dn_w.A"})
    ticks(assembly, 5)

    [chosen] = events(assembly.trace, "route_chosen", rid="goods-1")
    assert chosen["route"] == ["dn_w", LAST, "yard_w"]
    assert granted(assembly) == ["yard_w"]
    [row] = picture(assembly)["requests"]
    assert (row["standing"], row["join_granted"]) == (0, True)


@pytest.mark.parametrize(
    "changed",
    [
        {"dest": ["up_w.A", "up_w.B"]},  # a block `ore` does not stand in
        {"join": "goods"},  # the request's own train
        {"join": "ghost"},  # a train the dispatcher does not know
    ],
)
def test_a_join_that_names_no_train_standing_there_is_rejected(
    changed: Payload,
) -> None:
    assembly = railroad()
    submit(assembly, {**JOIN, **changed})

    assert reason(assembly) == "no_join"


def test_a_join_of_a_crossing_train_is_rejected() -> None:
    """`ore` comes up listed crossing, as a restart leaves it (#1326). The
    picture states the track it was told onto (the picture's new form)."""
    layout, _, _ = load("crossover-yard/meet")
    assembly = assemble_live(
        layout,
        stock(ore=600, goods=600),
        retained={
            ALLOCATION: {
                "trains": {"ore": "yard_w", "goods": "up_e"},
                "crossing": {"ore": "west_ladder.to_dn"},
                "kept": {
                    "ore": {
                        "pieces": ["yard_w", "west_ladder.to_dn", "dn_w"],
                        "told": 3,
                    }
                },
                "requests": [],
            }
        },
    )
    assembly.bus.drain()
    check(assembly)
    assert picture(assembly)["trains"]["ore"] == "yard_w"
    assert picture(assembly)["crossing"] == {"ore": "west_ladder.to_dn"}
    submit(assembly, JOIN)

    assert reason(assembly) == "no_join"


def test_a_join_that_is_not_a_train_name_is_malformed() -> None:
    assembly = railroad()
    submit(assembly, {**JOIN, "join": 3})

    assert reason(assembly) == "malformed"


ORE: Payload = {"id": "ore-1", "train": "ore", "depart": "yard_w.B", "dest": ["up_e.A"]}


def test_the_train_named_waits_until_the_join_ends() -> None:
    """A request for `ore` is admitted while the join is listed, and nothing
    is published for it until a placement of `goods` ends the join."""
    assembly = railroad()
    submit(assembly, JOIN)
    submit(assembly, ORE)
    ticks(assembly, 20)

    assert events(assembly.trace, "request_admitted", rid="ore-1")
    assert not events(assembly.trace, "route_chosen", rid="ore-1")
    assert not events(assembly.trace, "grant_refused", rid="ore-1")

    press(assembly, PLACEMENT_WANTED, {"train": "goods", "block": "dn_w"})

    assert events(assembly.trace, "request_cancelled", rid="goods-1")
    assert events(assembly.trace, "route_chosen", rid="ore-1")


@pytest.mark.parametrize("block", ["up_w", None])
def test_the_train_named_moved_by_hand_cancels_the_join(block: str | None) -> None:
    """`ore` placed in another block, or removed: the join is cancelled
    `no_join`, after the placement."""
    assembly = railroad()
    submit(assembly, JOIN)
    ticks(assembly, 20)
    press(assembly, PLACEMENT_WANTED, {"train": "ore", "block": block})

    [cancelled] = events(assembly.trace, "request_cancelled", rid="goods-1")
    assert cancelled["reason"] == "no_join"
    assert picture(assembly)["requests"] == []
    said = [line["event"] for line in events(assembly.trace)]
    placed = "train_placed" if block else "train_removed"
    assert said.index(placed) < said.index("request_cancelled")


def test_the_train_named_removed_on_the_last_move_leaves_its_block_kept() -> None:
    """Rule 8: `ore` removed while `goods` is on the last move, its nose on
    `yard_w.B`. `yard_w` stays kept, now for `goods`, said by `track_kept`
    after `train_removed`, and the join is cancelled `no_join`. `goods`
    counts as moving until a person places it."""
    assembly = joining()
    press(assembly, *settled("yard_w.B"))
    start = len(events(assembly.trace))

    press(assembly, PLACEMENT_WANTED, {"train": "ore", "block": None})

    said = [line["event"] for line in events(assembly.trace)[start:]]
    kept = events(assembly.trace, "track_kept")[-1]
    [cancelled] = events(assembly.trace, "request_cancelled", rid="goods-1")
    assert said[:5] == [
        "placement_wanted",
        "track_opened",
        "train_removed",
        "track_kept",
        "request_cancelled",
    ]
    assert (kept["train"], kept["pieces"]) == ("goods", ["yard_w"])
    assert cancelled["reason"] == "no_join"
    assert kept_pieces(picture(assembly)) == {
        "dn_w": "goods",
        LAST: "goods",
        "yard_w": "goods",
    }
    assert picture(assembly)["crossing"] == {"goods": LAST}
    assert assembly.bus.last_values[MOVING]["moving"] is True

    press(assembly, PLACEMENT_WANTED, {"train": "goods", "block": "yard_w"})

    assert kept_pieces(picture(assembly)) == {"yard_w": "goods"}
    assert assembly.bus.last_values[MOVING]["moving"] is False


def test_a_join_cancelled_at_the_removal_takes_no_request_until_a_placement() -> None:
    """`ore` removed on the last move, and `goods` driven on into `yard_w`
    until its nose is shown there: it is no longer crossing, and a request
    is still rejected `crossing` until a person places it."""
    assembly = joining()
    press(assembly, PLACEMENT_WANTED, {"train": "ore", "block": None})
    press(assembly, *settled("yard_w.B"))
    assert picture(assembly)["crossing"] == {}
    onward = {"id": "goods-2", "train": "goods", "depart": "yard_w.B"}

    submit(assembly, {**onward, "dest": ["dn_w.A", "dn_w.B"]})
    press(assembly, PLACEMENT_WANTED, {"train": "goods", "block": "yard_w"})
    submit(assembly, {**onward, "id": "goods-3", "dest": ["dn_w.A", "dn_w.B"]})

    [rejected] = events(assembly.trace, "request_rejected", rid="goods-2")
    assert rejected["reason"] == "crossing"
    assert not events(assembly.trace, "request_rejected", rid="goods-3")


def test_the_train_named_placed_in_its_own_block_leaves_the_join() -> None:
    assembly = railroad()
    submit(assembly, JOIN)
    ticks(assembly, 20)
    press(assembly, PLACEMENT_WANTED, {"train": "ore", "block": "yard_w"})

    assert not events(assembly.trace, "request_cancelled")
    [row] = picture(assembly)["requests"]
    assert row["id"] == "goods-1"


def test_a_cancel_before_the_grant_ends_the_join_as_any_request() -> None:
    """Asked with the head of `goods` in `dn_w`, the cancel ends the join
    `revoked` as its move ends, and no move into `yard_w` is granted.
    `goods` keeps `dn_w` and `ore` keeps `yard_w`."""
    assembly = railroad()
    submit(assembly, JOIN)
    ticks(assembly, 2)
    press(assembly, CANCEL_WANTED, {"id": "goods-1"})
    ticks(assembly, 20)

    [cancelled] = events(assembly.trace, "request_cancelled", rid="goods-1")
    assert cancelled["reason"] == "revoked"
    assert picture(assembly)["requests"] == []
    assert kept_pieces(picture(assembly)) == {"dn_w": "goods", "yard_w": "ore"}
    assert granted(assembly) == ["dn_w"]


# -- "joined" ------------------------------------------------------------

STOCK = stock(ore=600, goods=600)
NOSE_FIRST = TrainSpec("up_e", "B-to-A")
ENDED = (
    "track_opened",
    "request_completed",
    "request_cancelled",
    "train_removed",
    "train_joined",
    "train_placed",
)


class Store:
    """The dispatcher's calls to a store: the join, answered `answers`, each
    one asked kept in `asked`; the roster read again, `roster`; and the add
    of a split's train, kept in `adds` with what says it is still wanted."""

    def __init__(self, answers: bool = True, roster: Roster | None = None) -> None:
        self.answers = answers
        self.roster = roster
        self.asked: list[tuple[str, str, str, str]] = []
        self.adds: dict[str, Callable[[], bool]] = {}

    def join(self, train: str, joined: str, end: str, joined_end: str) -> bool:
        self.asked.append((train, joined, end, joined_end))
        return self.answers

    def reread(self) -> Roster | None:
        return self.roster

    def add_train(self, name: str, wanted: Callable[[], bool]) -> None:
        self.adds[name] = wanted


def stored(
    store: Store,
    ore: str = "B-to-A",
    goods: TrainSpec = NOSE_FIRST,
    without: AbstractSet[str] = frozenset(),
) -> Assembly:
    """`ore` in `yard_w` facing `ore`, its nose away from the end `goods`
    comes in by unless `ore` says otherwise, and `goods` standing as `goods`
    says, with a store; the invariants checked but those `without` names."""
    layout, _, _ = load("crossover-yard/meet")
    assembly = assemble_live(
        layout,
        STOCK,
        {"ore": TrainSpec("yard_w", ore), "goods": goods},
        reread=store.reread,
        add_train=store.add_train,
        join=store.join,
    )
    check(assembly, without=without)
    return assembly


def granted_last(store: Store, without: AbstractSet[str] = frozenset()) -> Assembly:
    """`goods` on its join's last move into `yard_w`, with a store."""
    assembly = stored(store, without=without)
    submit(assembly, JOIN)
    ticks(assembly, 20)
    assert granted(assembly)[-1] == "yard_w"
    return assembly


def say_joined(assembly: Assembly) -> list[dict[str, Any]]:
    """`arrival_wanted` for the join, and the trace lines it brought."""
    before = len(events(assembly.trace))
    press(assembly, ARRIVAL_WANTED, {"id": "goods-1"})
    return events(assembly.trace)[before:]


def ending(said: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The lines of `said` that end a join."""
    return [line for line in said if line["event"] in ENDED]


def test_joined_asks_the_store_once_and_publishes_the_end_in_order() -> None:
    store = Store()
    assembly = granted_last(store)

    said = ending(say_joined(assembly))

    assert len(store.asked) == 1
    assert [line["event"] for line in said] == [
        "track_opened",
        "request_completed",
        "train_removed",
        "train_joined",
        "train_placed",
    ]
    released, completed, removed, joined, placed = said
    assert (released["train"], released["pieces"]) == ("goods", ["dn_w", LAST])
    assert completed["id"] == "goods-1"
    assert removed["train"] == "ore"
    assert (joined["train"], joined["joined"], joined["block"]) == (
        "goods",
        "ore",
        "yard_w",
    )
    assert (placed["train"], placed["block"]) == ("goods", "yard_w")


def test_after_joined_goods_alone_stands_in_the_held_block() -> None:
    assembly = granted_last(Store())

    say_joined(assembly)

    row = picture(assembly)
    assert row["trains"] == {"goods": "yard_w"}
    assert kept_pieces(row) == {"yard_w": "goods"}
    assert occupying(row) == {"goods": ["yard_w"]}
    assert row["crossing"] == {}
    assert row["requests"] == []
    assert aspect(assembly, "dn_w.A") == "stop"


@pytest.mark.parametrize(
    ("goods", "turned", "ore", "ends"),
    [
        (NOSE_FIRST, (), "B-to-A", ("head", "rear")),
        (NOSE_FIRST, (), "A-to-B", ("head", "head")),
        (NOSE_FIRST, ("goods",), "B-to-A", ("rear", "rear")),
        (NOSE_FIRST, ("goods", "ore"), "B-to-A", ("rear", "head")),
        (TrainSpec("up_e", "A-to-B"), (), "B-to-A", ("rear", "rear")),
    ],
    ids=["head-rear", "head-head", "rear-rear", "rear-head", "propelled"],
)
def test_the_store_is_told_the_end_of_each_train_that_met_the_other(
    goods: TrainSpec, turned: tuple[str, ...], ore: str, ends: tuple[str, str]
) -> None:
    """`goods` nose-first out of `up_e`, or propelled, and `ore` with its
    nose away from `yard_w.B` or at it; `turned` gets the other leading end
    first."""
    store = Store()
    assembly = stored(store, ore, goods)
    for name in turned:
        press(assembly, LEADING_END_WANTED, {"train": name})
    submit(assembly, JOIN)
    ticks(assembly, 20)
    assert granted(assembly)[-1] == "yard_w"

    say_joined(assembly)

    assert store.asked == [("goods", "ore", *ends)]


def test_a_store_that_does_not_join_changes_nothing_and_joined_is_said_again() -> None:
    """`join` answers false for a store that does not answer and for one
    that refuses (`joining_trains`). The request stays under way; said again
    with the store answering, the join ends."""
    store = Store(answers=False)
    assembly = granted_last(store)
    before = picture(assembly)

    said = say_joined(assembly)

    assert [line["event"] for line in said] == ["arrival_wanted"]
    assert picture(assembly) == before
    store.answers = True

    said = say_joined(assembly)

    assert len(store.asked) == 2
    assert [line["event"] for line in ending(said)][-1] == "train_placed"
    assert picture(assembly)["trains"] == {"goods": "yard_w"}


def test_a_train_with_no_facing_row_is_not_joined() -> None:
    """A `state/facing` row that names `goods` and not `ore`: the store is
    not asked and nothing is published."""
    store = Store()
    assembly = granted_last(store)
    press(
        assembly,
        "tc49/schedule/state/facing",
        {"facing": {"goods": "dn_w.B-to-A"}, "leading": {"goods": "head"}},
    )

    said = say_joined(assembly)

    assert store.asked == []
    assert [line["event"] for line in said] == ["arrival_wanted"]


@pytest.mark.parametrize("unled", ["goods", "ore"])
def test_a_train_with_no_leading_end_is_not_joined(unled: str) -> None:
    """A `state/facing` row that faces both trains and gives `unled` no
    leading end: the store is not asked and nothing is published."""
    store = Store()
    assembly = granted_last(
        store, without={"adr_0019_facing_and_leading_name_the_same_trains"}
    )
    leading = {"goods": "head", "ore": "head"}
    del leading[unled]
    press(
        assembly,
        "tc49/schedule/state/facing",
        {
            "facing": {"goods": "dn_w.B-to-A", "ore": "yard_w.B-to-A"},
            "leading": leading,
        },
    )

    said = say_joined(assembly)

    assert store.asked == []
    assert [line["event"] for line in said] == ["arrival_wanted"]


def test_joined_before_the_last_move_is_granted_is_dropped() -> None:
    """The move into `dn_w` outstanding: nothing is asked or published."""
    store = Store()
    assembly = stored(store)
    submit(assembly, JOIN)
    before = picture(assembly)

    said = say_joined(assembly)

    assert store.asked == []
    assert [line["event"] for line in said] == ["arrival_wanted"]
    assert picture(assembly) == before


def test_a_request_of_the_train_joined_is_cancelled_removed_before_it_goes() -> None:
    store = Store()
    assembly = stored(store)
    submit(assembly, JOIN)
    submit(assembly, ORE)
    ticks(assembly, 20)

    said = ending(say_joined(assembly))

    events_said = [line["event"] for line in said]
    assert events_said.index("request_cancelled") < events_said.index("train_removed")
    [cancelled] = [line for line in said if line["event"] == "request_cancelled"]
    assert (cancelled["id"], cancelled["reason"]) == ("ore-1", "removed")


def standing_before(store: Store) -> Assembly:
    """`goods` standing in `dn_w`, the block before, with a store."""
    return stored(store, goods=TrainSpec("dn_w", "B-to-A"))


def test_a_joining_train_marked_split_leaves_its_cars_in_the_block_before() -> None:
    assembly = standing_before(Store())
    press(assembly, SPLIT_WANTED, {"train": "goods", "split": True})
    submit(assembly, {**JOIN, "depart": "dn_w.A"})
    assert granted(assembly) == ["yard_w"]

    said = ending(say_joined(assembly))

    placed = [line for line in said if line["event"] == "train_placed"]
    assert [(line["train"], line["block"]) for line in placed] == [
        ("goods cars", "dn_w"),
        ("goods", "yard_w"),
    ]
    assert picture(assembly)["trains"] == {"goods": "yard_w", "goods cars": "dn_w"}
    assert picture(assembly)["split"] == []


def test_a_train_joined_marked_split_leaves_no_train() -> None:
    assembly = stored(Store())
    press(assembly, SPLIT_WANTED, {"train": "ore", "split": True})
    assert picture(assembly)["split"] == ["ore"]
    submit(assembly, JOIN)
    ticks(assembly, 20)

    said = ending(say_joined(assembly))

    placed = [line for line in said if line["event"] == "train_placed"]
    assert [(line["train"], line["block"]) for line in placed] == [("goods", "yard_w")]
    assert picture(assembly)["split"] == []
    assert picture(assembly)["trains"] == {"goods": "yard_w"}


def test_the_store_add_of_a_train_joined_is_no_longer_wanted() -> None:
    """`ore` marked and placed in `up_w` leaves `ore cars` in `yard_w`, whose
    add the store has not answered. `goods` joins `ore cars`."""
    store = Store()
    assembly = stored(store)
    press(assembly, SPLIT_WANTED, {"train": "ore", "split": True})
    press(assembly, PLACEMENT_WANTED, {"train": "ore", "block": "up_w"})
    wanted = store.adds["ore cars"]
    assert wanted()
    submit(assembly, {**JOIN, "join": "ore cars"})
    ticks(assembly, 20)
    assert granted(assembly)[-1] == "yard_w"

    said = ending(say_joined(assembly))

    assert said[-1]["train"] == "goods"
    assert not wanted()


@pytest.mark.parametrize(
    ("depart", "dest", "answer"),
    [
        ("yard_w.B", "up_w.B", "request_rejected"),
        ("dn_w.A", "yard_e.A", "request_admitted"),
    ],
)
def test_a_request_behind_the_join_is_admitted_from_the_held_block(
    depart: str, dest: str, answer: str
) -> None:
    """The join ends in `yard_w`, whichever block the request states. No
    route from there enters `up_w` by B, and one reaches `yard_e`."""
    assembly = railroad()
    submit(assembly, JOIN)

    submit(
        assembly, {"id": "goods-2", "train": "goods", "depart": depart, "dest": [dest]}
    )

    assert [line["event"] for line in events(assembly.trace, rid="goods-2")] == [
        "request_submitted",
        answer,
    ]


def test_a_request_chained_after_the_join_is_launched_from_the_held_block() -> None:
    assembly = granted_last(Store())
    submit(
        assembly,
        {
            "id": "goods-2",
            "train": "goods",
            "depart": None,
            "dest": ["dn_w.A", "dn_w.B"],
            "after": "goods-1",
        },
    )

    say_joined(assembly)

    [chosen] = events(assembly.trace, "route_chosen", rid="goods-2")
    assert chosen["route"][0] == "yard_w"


@pytest.mark.parametrize(("length", "reason"), [(1600, "no_fit"), (None, None)])
def test_after_joined_a_request_is_planned_with_the_joined_length(
    length: int | None, reason: str | None
) -> None:
    """The store's roster read again gives `goods` 1600 mm, longer than
    `yard_e`: a request for it there is rejected `no_fit`. With no roster
    read again, the length it had is kept and the request is admitted. A
    request for `ore`, which is gone, names a train the dispatcher does not
    know."""
    joined = None if length is None else Roster("test", {"goods": train(length)})
    assembly = granted_last(Store(roster=joined))
    say_joined(assembly)

    submit(
        assembly,
        {"id": "goods-2", "train": "goods", "depart": "yard_w.B", "dest": ["yard_e.A"]},
    )
    submit(assembly, {**ORE, "id": "ore-2"})

    rejected = events(assembly.trace, "request_rejected", rid="goods-2")
    assert [line["reason"] for line in rejected] == ([reason] if reason else [])
    [unknown_ore] = events(assembly.trace, "request_rejected", rid="ore-2")
    assert unknown_ore["reason"] == "unknown_train"


def test_a_join_to_a_train_that_is_joined_away_is_cancelled() -> None:
    """`coal` joins `ore` in `dn_e` and stands in `dn_w` on its last move
    when `goods` is sent to join it there. "Joined" places `coal` in `dn_e`:
    the join of `goods` is cancelled `no_join`, and `goods` is told nothing
    into `dn_w`."""
    store = Store()
    layout, _, _ = load("crossover-yard/meet")
    assembly = assemble_live(
        layout,
        stock(ore=600, goods=600, coal=600),
        {
            "ore": TrainSpec("dn_e", "B-to-A"),
            "coal": TrainSpec("yard_w", "B-to-A"),
            "goods": NOSE_FIRST,
        },
        reread=store.reread,
        add_train=store.add_train,
        join=store.join,
    )
    check(assembly)
    submit(
        assembly,
        {
            "id": "coal-1",
            "train": "coal",
            "depart": "yard_w.B",
            "dest": ["dn_e.A", "dn_e.B"],
            "join": "ore",
        },
    )
    ticks(assembly, 20)
    assert granted(assembly)[-1] == "dn_e"
    submit(
        assembly,
        {
            "id": "goods-1",
            "train": "goods",
            "depart": "up_e.A",
            "dest": ["dn_w.A", "dn_w.B"],
            "join": "coal",
        },
    )
    ticks(assembly, 3)

    press(assembly, ARRIVAL_WANTED, {"id": "coal-1"})
    ticks(assembly, 20)

    [cancelled] = events(assembly.trace, "request_cancelled", rid="goods-1")
    assert cancelled["reason"] == "no_join"
    told = events(assembly.trace, "move_granted", rid="goods-1")
    assert "dn_w" not in [line["into"] for line in told]
