"""A route may end in or pass through a block shorter than the train while the
railroad's settings say `short_blocks` (#1287).

Driven at the bus on `crossover-yard/meet` with `dn_w` cut to 1000, shorter
than `freight_1`'s 1100, and the `tc49/layout/state/settings` row as a layout
binding states it. The tail of a train sent so stands over the transit it came
in by, and nothing new protects it: the transit is released only once the entry
sensor reads clear, which a tail that never leaves it does not do.
"""

from dataclasses import replace
from typing import Any

from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import ON

from tc49.bench.runner import Assembly, assemble_live
from tc49.dispatcher import Dispatcher
from tc49.dispatcher.dispatch import SETTINGS
from tc49.dispatcher.rules import broken
from tc49.lib.layout import Layout
from tc49.lib.scenario import TrainSpec
from tc49.store import AssetStore
from tests.dispatcher.test_lock_rules import SET, a_bus_dispatcher, every_transit
from tests.dispatcher.test_power import Reordering
from tests.harness import (
    ASSETS,
    POWER,
    events,
    load,
    press,
    retaining,
    settled,
    stock,
    ticks,
)
from tests.invariants import check
from tests.kept_track import kept_for, placed_in

REQUEST_SUBMITTED = "tc49/dispatch/request_submitted"
ALLOCATION = "tc49/dispatch/state/allocation"
SETTINGS_WANTED = "tc49/layout/settings_wanted"
T1 = "west_ladder.to_dn"


def short_dn_w(bus: InProcessBus) -> Dispatcher:
    """The dispatcher over the usual railroad with `dn_w` shorter than
    `freight_1`, `freight_1` in `yard_w` and `express_2` in `up_w`."""
    layout, roster, _ = load("crossover-yard/meet")
    layout = replace(layout, blocks={**layout.blocks, "dn_w": 1000})
    stood = {"freight_1": "yard_w", "express_2": "up_w"}
    return Dispatcher(bus, layout, roster, stood)


def deliver(bus: InProcessBus, topic: str, payload: Payload) -> None:
    bus.publish(topic, payload)
    bus.drain()


def said(short_blocks: object) -> Payload:
    return {"short_blocks": short_blocks}


def test_short_blocks_is_off_until_a_row_says_otherwise() -> None:
    bus = InProcessBus(Clock())
    dispatcher = short_dn_w(bus)
    bus.drain()

    assert not dispatcher.state.short_blocks


def test_a_row_already_held_is_adopted_at_construction() -> None:
    dispatcher = short_dn_w(retaining({SETTINGS: said(True)}))

    assert dispatcher.state.short_blocks


def test_each_row_heard_sets_it_and_an_unreadable_one_leaves_it() -> None:
    bus = InProcessBus(Clock())
    dispatcher = short_dn_w(bus)

    deliver(bus, SETTINGS, said(True))
    assert dispatcher.state.short_blocks
    deliver(bus, SETTINGS, said("yes"))
    assert dispatcher.state.short_blocks
    deliver(bus, SETTINGS, {"point_gap": 1.0})
    assert dispatcher.state.short_blocks
    deliver(bus, SETTINGS, said(False))
    assert not dispatcher.state.short_blocks


def test_a_row_older_than_the_one_held_changes_nothing() -> None:
    """`true` then `false`, delivered backwards: the stamp says `false` is
    the later, and the older `true` is ignored as `state/power`'s is."""
    clock = Clock()
    bus = Reordering(clock, SETTINGS)
    dispatcher = short_dn_w(bus)

    clock.advance(10.0)
    bus.publish(SETTINGS, said(True))
    clock.advance(20.0)
    bus.publish(SETTINGS, said(False))
    bus.drain()  # `false` first, then the `true` published before it

    assert not dispatcher.state.short_blocks


def test_a_change_of_the_row_leaves_every_listed_request_listed() -> None:
    """`r-1` underway and `r-2` chained after it: neither ends as the row
    turns `true` and back."""
    bus, _, heard = a_bus_dispatcher()
    deliver(
        bus,
        REQUEST_SUBMITTED,
        {"id": "r-1", "train": "freight_1", "depart": "yard_w.B", "dest": ["dn_w.A"]},
    )
    deliver(
        bus,
        REQUEST_SUBMITTED,
        {"id": "r-2", "train": "freight_1", "after": "r-1", "dest": ["yard_w.B"]},
    )

    deliver(bus, SETTINGS, said(True))
    deliver(bus, SETTINGS, said(False))

    listed = [request["id"] for request in bus.last_values[ALLOCATION]["requests"]]
    assert listed == ["r-1", "r-2"]
    assert not [topic for topic, _ in heard if topic.endswith("/request_cancelled")]


def through_the_loop(short_blocks: bool) -> Assembly:
    """`t`, 2000 long, sent from `w_main` to `e_main`, 2400 each, over one of
    the two loop tracks between them, 1600 each."""
    layout = AssetStore(ASSETS).get("single-track-meet")
    assert isinstance(layout, Layout)
    assembly = assemble_live(
        layout, stock(t=2000), {"t": TrainSpec("w_main", "A-to-B")}
    )
    check(assembly)
    press(assembly, SETTINGS_WANTED, said(short_blocks))
    press(
        assembly,
        REQUEST_SUBMITTED,
        {"id": "t-1", "train": "t", "depart": "w_main.B", "dest": ["e_main.A"]},
    )
    ticks(assembly, 20)
    return assembly


def test_a_train_is_not_sent_through_a_block_shorter_than_itself() -> None:
    assembly = through_the_loop(short_blocks=False)

    [rejected] = events(assembly.trace, "request_rejected", rid="t-1")
    assert rejected["reason"] == "unreachable"
    assert events(assembly.trace, "move_granted") == []


def test_with_short_blocks_a_train_is_sent_through_a_shorter_block() -> None:
    assembly = through_the_loop(short_blocks=True)

    through, arrival = [line["into"] for line in events(assembly.trace, "move_granted")]
    assert through in ("loop_dn", "loop_up")
    assert arrival == "e_main"
    assert events(assembly.trace, "request_completed", rid="t-1")


def test_a_tail_that_never_clears_the_entry_sensor_keeps_its_transit() -> None:
    """`freight_1` sent into `dn_w`, 100 shorter than itself: its head is in
    and its tail never clears `dn_w.A`, so it keeps `west_ladder.to_dn`, and
    `express_2`'s move from `up_w` into `yard_w` over the west ladder is not
    granted. `dn_w.A` reading clear releases the transit, and the move is
    granted."""
    bus = InProcessBus(Clock())
    dispatcher = short_dn_w(bus)
    state = dispatcher.state
    granted: list[dict[str, Any]] = []
    bus.subscribe(
        "tc49/dispatch/move_granted", lambda topic, payload: granted.append(payload)
    )
    deliver(bus, POWER, {"power": ON})
    deliver(bus, SET, {"transits": every_transit(state.layout)})
    deliver(bus, SETTINGS, said(True))

    deliver(
        bus,
        REQUEST_SUBMITTED,
        {"id": "f-1", "train": "freight_1", "depart": "yard_w.B", "dest": ["dn_w.A"]},
    )
    for sensor, occupied in (
        ("yard_w.B", True),
        ("dn_w.A", True),
        ("yard_w.B", False),
        ("dn_w.B", True),
    ):
        deliver(bus, *settled(sensor, occupied))
    assert placed_in(dispatcher, "freight_1") == "dn_w"
    assert kept_for(dispatcher, T1) == "freight_1"

    deliver(
        bus,
        REQUEST_SUBMITTED,
        {"id": "e-1", "train": "express_2", "depart": "up_w.A", "dest": ["yard_w.B"]},
    )
    assert [p["id"] for p in granted] == ["f-1"]
    assert kept_for(dispatcher, T1) == "freight_1"
    assert broken(state.table) == []

    deliver(bus, *settled("dn_w.A", False))

    assert kept_for(dispatcher, T1) is None
    assert [p["id"] for p in granted] == ["f-1", "e-1"]
    assert granted[-1]["into"] == "yard_w"
    assert broken(state.table) == []
