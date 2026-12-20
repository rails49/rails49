"""A person marks a standing train "Split" (#2127).

`tc49/dispatch/split_wanted` sets or clears the mark. The dispatcher keeps it
with the train in the block it stands in and lists the marked trains on
`state/allocation` as `split`. Wherever the train gives that block up, the
block passes to a new train with no cars and the mark is cleared (#2128).
"""

import queue
import threading
from collections.abc import Callable
from typing import Any

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import OFF

from tc49.bench.runner import DEFAULT_K, Assembly, assemble_live, reported
from tc49.dispatcher import Dispatcher, FullRoute, Incremental
from tc49.lib.scenario import TrainSpec
from tests.harness import events, kept_pieces, load, power, press, settled, stock, ticks
from tests.invariants import check

SPLIT_WANTED = "tc49/dispatch/split_wanted"
PLACEMENT_WANTED = "tc49/dispatch/placement_wanted"
REQUEST_WANTED = "tc49/schedule/request_wanted"

STOCK = stock(freight_1=1100, leviathan=2000, shunter=600)


def standing() -> dict[str, TrainSpec]:
    return {
        "freight_1": TrainSpec("yard_w", "A-to-B"),
        "leviathan": TrainSpec("dn_e", "B-to-A"),
    }


@pytest.fixture
def off() -> Assembly:
    layout, _roster, _ = load("crossover-yard/meet")
    assembly = assemble_live(layout, STOCK, standing())
    check(assembly)
    press(assembly, *power(OFF))
    return assembly


def on() -> Assembly:
    layout, _roster, _ = load("crossover-yard/meet")
    assembly = assemble_live(layout, STOCK, standing(), FullRoute)
    check(assembly, FullRoute)
    return assembly


def mark(assembly: Assembly, train: str, split: object = True) -> None:
    press(assembly, SPLIT_WANTED, {"train": train, "split": split})


def picture(assembly: Assembly) -> dict[str, Any]:
    return events(assembly.trace, "allocation")[-1]


def next_line(assembly: Assembly, line: dict[str, Any], leaf: str) -> dict[str, Any]:
    """The first trace line of `leaf` after `line`."""
    lines = events(assembly.trace)
    return next(
        each for each in lines[lines.index(line) + 1 :] if each["event"] == leaf
    )


def rows(assembly: Assembly) -> int:
    return len(events(assembly.trace, "allocation"))


def test_a_mark_set_on_a_standing_train_is_listed_and_cleared(off: Assembly) -> None:
    assert picture(off)["split"] == []

    mark(off, "freight_1")
    assert picture(off)["split"] == ["freight_1"]

    mark(off, "leviathan")
    assert picture(off)["split"] == ["freight_1", "leviathan"]

    mark(off, "freight_1", False)
    assert picture(off)["split"] == ["leviathan"]


def test_setting_a_set_mark_or_clearing_a_clear_one_changes_nothing(
    off: Assembly,
) -> None:
    mark(off, "freight_1", False)
    mark(off, "freight_1")
    before = rows(off)

    mark(off, "freight_1")

    assert rows(off) == before
    assert picture(off)["split"] == ["freight_1"]


def test_a_train_with_a_waiting_request_is_marked(off: Assembly) -> None:
    press(off, REQUEST_WANTED, {"train": "freight_1", "dest": ["yard_e.A"]})
    assert picture(off)["requests"], "the request is not waiting"

    mark(off, "freight_1")

    assert picture(off)["split"] == ["freight_1"]


def test_a_train_with_a_started_request_and_no_move_granted_is_marked() -> None:
    assembly = on()
    press(assembly, REQUEST_WANTED, {"train": "freight_1", "dest": ["yard_e.A"]})
    press(assembly, *power(OFF))
    ticks(assembly, 8)
    [request] = picture(assembly)["requests"]
    assert "route" in request, "the request has not started"
    assert picture(assembly)["crossing"] == {}, "a move is outstanding"

    mark(assembly, "freight_1")

    assert picture(assembly)["split"] == ["freight_1"]


@pytest.mark.parametrize(
    "payload",
    [
        {"train": "freight_1", "split": "yes"},
        {"train": "freight_1"},
        {"train": "ghost", "split": True},
        {"train": "shunter", "split": True},  # off the layout
        "freight_1",
    ],
    ids=["not-a-boolean", "no-split", "unknown", "off-the-layout", "no-object"],
)
def test_a_mark_the_dispatcher_cannot_take_changes_no_row(
    off: Assembly, payload: Payload
) -> None:
    before = rows(off)

    press(off, SPLIT_WANTED, payload)

    assert rows(off) == before


def test_a_train_with_a_move_outstanding_is_not_marked() -> None:
    assembly = on()
    press(assembly, REQUEST_WANTED, {"train": "freight_1", "dest": ["yard_e.A"]})
    press(assembly, *power(OFF))
    assert picture(assembly)["crossing"]["freight_1"], "no move is outstanding"
    before = rows(assembly)

    mark(assembly, "freight_1")

    assert rows(assembly) == before


def placed_and_removed(assembly: Assembly) -> list[dict[str, Any]]:
    return [
        line
        for line in events(assembly.trace)
        if line["event"] in ("train_placed", "train_removed")
    ]


def test_a_marked_train_placed_in_another_block_leaves_a_new_train(
    off: Assembly,
) -> None:
    mark(off, "freight_1")
    before = len(placed_and_removed(off))

    press(off, PLACEMENT_WANTED, {"train": "freight_1", "block": "up_w"})

    assert [
        (line["event"], line["train"], line.get("block"))
        for line in placed_and_removed(off)[before:]
    ] == [
        ("train_placed", "freight_1", "up_w"),
        ("train_placed", "freight_1 cars", "yard_w"),
    ]
    assert picture(off)["split"] == []
    assert kept_pieces(picture(off)) == {
        "dn_e": "leviathan",
        "up_w": "freight_1",
        "yard_w": "freight_1 cars",
    }


def test_a_marked_train_placed_in_its_own_block_keeps_the_mark(
    off: Assembly,
) -> None:
    mark(off, "freight_1")

    press(off, PLACEMENT_WANTED, {"train": "freight_1", "block": "yard_w"})

    assert events(off.trace, "train_placed")
    assert picture(off)["split"] == ["freight_1"]


@pytest.mark.parametrize("cars", [False, True], ids=["clear", "occupied"])
def test_a_marked_train_removed_leaves_a_new_train(off: Assembly, cars: bool) -> None:
    press(off, *settled("yard_w.A", cars))
    mark(off, "freight_1")
    before = len(placed_and_removed(off))

    press(off, PLACEMENT_WANTED, {"train": "freight_1", "block": None})

    assert [
        (line["event"], line["train"], line.get("block"))
        for line in placed_and_removed(off)[before:]
    ] == [
        ("train_removed", "freight_1", None),
        ("train_placed", "freight_1 cars", "yard_w"),
    ]
    assert not [
        line for line in events(off.trace, "track_opened") if "yard_w" in line["pieces"]
    ]
    assert picture(off)["split"] == []
    assert picture(off)["trains"] == {"freight_1 cars": "yard_w", "leviathan": "dn_e"}
    assert kept_pieces(picture(off)) == {
        "dn_e": "leviathan",
        "yard_w": "freight_1 cars",
    }


def run_out() -> Assembly:
    """`on()` with `freight_1` marked and run out of `yard_w` to `yard_e`."""
    assembly = on()
    mark(assembly, "freight_1")
    press(assembly, REQUEST_WANTED, {"train": "freight_1", "dest": ["yard_e.A"]})
    assert picture(assembly)["split"] == ["freight_1"], "lost at the grant"
    ticks(assembly, 12)
    return assembly


def test_the_block_released_behind_a_marked_train_passes_to_a_new_train() -> None:
    assembly = run_out()

    assert not [
        line
        for line in events(assembly.trace, "track_opened")
        if "yard_w" in line["pieces"]
    ]
    [placed] = [
        line
        for line in events(assembly.trace, "train_placed")
        if line["block"] == "yard_w"
    ]
    assert placed["train"] == "freight_1 cars"
    after = next_line(assembly, placed, "allocation")
    assert after["trains"]["freight_1 cars"] == "yard_w"
    assert kept_pieces(after)["yard_w"] == "freight_1 cars"
    assert after["split"] == []


def test_no_train_is_sent_into_the_new_train() -> None:
    assembly = run_out()
    press(assembly, PLACEMENT_WANTED, {"train": "shunter", "block": "up_w"})

    press(assembly, REQUEST_WANTED, {"train": "shunter", "dest": ["yard_w.B"]})

    [refused] = events(assembly.trace, "grant_refused")
    assert {"resource": "yard_w", "holder": "freight_1 cars"} in refused["obstacles"]


def test_a_request_for_the_new_train_is_rejected_no_cars() -> None:
    assembly = run_out()

    press(assembly, REQUEST_WANTED, {"train": "freight_1 cars", "dest": ["up_w.A"]})

    [rejected] = events(assembly.trace, "request_rejected")
    assert rejected["reason"] == "no_cars"


def test_the_new_train_is_removed_like_any_train() -> None:
    assembly = run_out()

    press(assembly, PLACEMENT_WANTED, {"train": "freight_1 cars", "block": None})

    assert events(assembly.trace, "train_removed")[-1]["train"] == "freight_1 cars"
    assert "freight_1 cars" not in picture(assembly)["trains"]
    assert "yard_w" not in kept_pieces(picture(assembly))


def test_the_new_train_takes_the_first_name_no_train_has() -> None:
    layout, _roster, _ = load("crossover-yard/meet")
    roster = stock(freight_1=1100, leviathan=2000, **{"freight_1 cars": 600})
    assembly = assemble_live(layout, roster, standing())
    mark(assembly, "freight_1")

    press(assembly, PLACEMENT_WANTED, {"train": "freight_1", "block": None})

    assert kept_pieces(picture(assembly))["yard_w"] == "freight_1 cars (2)"


def with_store(
    add_train: Callable[[str, Callable[[], bool]], None],
) -> tuple[InProcessBus, list[Payload]]:
    """A dispatcher on `crossover-yard` with `freight_1` placed in `yard_w`
    and marked, that asks the store to add a train through `add_train`; and
    every `train_placed` it publishes from then on."""
    layout, _roster, _ = load("crossover-yard/meet")
    bus = reported(InProcessBus(Clock()), layout)
    Dispatcher(
        bus,
        layout,
        stock(freight_1=1100),
        {"freight_1": "yard_w"},
        Incremental(layout, DEFAULT_K),
        add_train=add_train,
    )
    bus.publish(SPLIT_WANTED, {"train": "freight_1", "split": True})
    bus.drain()
    placed: list[Payload] = []
    bus.subscribe(
        "tc49/dispatch/train_placed", lambda _, payload: placed.append(payload)
    )
    return bus, placed


def test_the_store_is_asked_to_add_the_new_train_once_for_each_split() -> None:
    asked: queue.SimpleQueue[str] = queue.SimpleQueue()
    bus, _placed = with_store(lambda name, _wanted: asked.put(name))

    bus.publish(PLACEMENT_WANTED, {"train": "freight_1", "block": "up_w"})
    bus.publish(SPLIT_WANTED, {"train": "freight_1", "split": True})
    bus.publish(PLACEMENT_WANTED, {"train": "freight_1", "block": None})
    bus.drain()

    assert sorted([asked.get(timeout=5), asked.get(timeout=5)]) == [
        "freight_1 cars",
        "freight_1 cars (2)",
    ]
    assert asked.empty()


def test_a_store_that_does_not_answer_holds_up_no_split() -> None:
    asked = threading.Event()
    answer = threading.Event()

    def add_train(_name: str, _wanted: Callable[[], bool]) -> None:
        asked.set()
        answer.wait()

    bus, placed = with_store(add_train)
    try:
        bus.publish(PLACEMENT_WANTED, {"train": "freight_1", "block": "up_w"})
        bus.drain()

        assert asked.wait(timeout=5)
        assert placed == [
            {"train": "freight_1", "block": "up_w"},
            {"train": "freight_1 cars", "block": "yard_w"},
        ]
    finally:
        answer.set()


def test_cars_on_the_sensors_of_the_block_are_never_disputed() -> None:
    assembly = on()
    press(assembly, *settled("yard_w.A"))
    mark(assembly, "freight_1")
    press(assembly, REQUEST_WANTED, {"train": "freight_1", "dest": ["yard_e.A"]})
    ticks(assembly, 12)
    assert kept_pieces(picture(assembly))["yard_w"] == "freight_1 cars"

    press(assembly, *settled("yard_w.B"))

    assert {
        line["addr"]: line["occupancy"]
        for line in events(assembly.trace, "settled/sensor")
        if line["addr"].startswith("yard_w.")
    } == {"yard_w.A": "occupied", "yard_w.B": "occupied"}
    assert all(
        "yard_w" not in line["blocks"] for line in events(assembly.trace, "disputed")
    )


def test_turning_a_marked_train_or_its_leading_end_keeps_the_mark(
    off: Assembly,
) -> None:
    mark(off, "freight_1")

    press(off, "tc49/schedule/reversal_wanted", {"train": "freight_1"})
    press(off, "tc49/schedule/leading_end_wanted", {"train": "freight_1"})

    assert picture(off)["split"] == ["freight_1"]
