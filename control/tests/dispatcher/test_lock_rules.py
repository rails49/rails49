"""The rules' table checked at every sweep (#761, ADR-0076).

The dispatcher at the bus, over a table broken by hand — no path the
railroad produces is known to break it (ADR-0077) — where the newly broken
rule asks `layout` for a drain once, and a person turning the power on again
is honoured (ADR-0078, #811).
"""

from dataclasses import replace

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import DRAINING, ON

from tc49.bench.runner import DEFAULT_K, placement
from tc49.dispatcher import Dispatcher, FullRoute, Incremental
from tc49.dispatcher.rules import Table as RulesTable
from tc49.dispatcher.rules import broken as rules_broken
from tc49.lib.layout import Layout
from tests.harness import POWER, POWER_WANTED, load
from tests.kept_track import crossing, crossings

REQUEST_SUBMITTED = "tc49/dispatch/request_submitted"
SET = "tc49/layout/state/set"
UNREADABLE_READING = "tc49/layout/state/settled/sensor/up_e.A"
"""With no sensor in the payload it changes nothing, and the check every event
ends in is what finds the table broken, ahead of the request behind it."""


def a_bus_dispatcher(
    strategy: type[Incremental | FullRoute] = Incremental,
) -> tuple[InProcessBus, Dispatcher, list[tuple[str, Payload]]]:
    """A dispatcher on a bus of its own over `crossover-yard/meet`, with the
    power on, every transit set as if no point ever moved (#1425), and
    everything it publishes: its own topics, and every drain it asks
    `layout` for."""
    layout, roster, scenario = load("crossover-yard/meet")
    bus = InProcessBus(Clock())
    said: list[tuple[str, Payload]] = []
    dispatcher = Dispatcher(
        bus,
        layout,
        roster,
        placement(scenario.trains),
        strategy(layout, DEFAULT_K),
    )
    for topic in ("tc49/dispatch/#", POWER_WANTED):
        bus.subscribe(topic, lambda topic, payload: said.append((topic, payload)))
    deliver(bus, POWER, {"power": ON})
    deliver(bus, SET, {"transits": every_transit(layout)})
    return bus, dispatcher, said


def every_transit(layout: Layout) -> list[str]:
    """Every transit of `layout`, as `state/set` lists them."""
    return sorted(
        f"{name}.{transit}"
        for name, connection in layout.connections.items()
        for transit in connection.transits
    )


def deliver(bus: InProcessBus, topic: str, payload: Payload) -> None:
    bus.publish(topic, payload)
    bus.drain()


def drains(said: list[tuple[str, Payload]]) -> list[object]:
    """The powers the dispatcher has asked `layout` for."""
    return [payload["power"] for topic, payload in said if topic == POWER_WANTED]


def doubled(table: RulesTable) -> RulesTable:
    """`table` broken by hand: `express_2` keeping `freight_1`'s track in
    place of its own, so `yard_w` is kept for both."""
    return replace(
        table, chains={**table.chains, "express_2": table.chains["freight_1"]}
    )


def test_a_newly_broken_rule_drains_the_railroad_once(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The rules' table broken by hand — `yard_w` kept for `express_2` as
    well as `freight_1` — and an event delivered: the dispatcher asks
    `layout` for a drain, as a person's press would, grants nothing in the
    sweep that found it, and the line names the train."""
    bus, dispatcher, said = a_bus_dispatcher()
    capsys.readouterr()

    dispatcher.state.table = doubled(dispatcher.state.table)
    deliver(
        bus,
        REQUEST_SUBMITTED,
        {"id": "r-1", "train": "freight_1", "depart": "yard_w.B", "dest": ["dn_w.A"]},
    )

    assert drains(said) == [DRAINING]
    assert crossings(dispatcher) == {}
    errors = capsys.readouterr().err
    assert any(
        line.startswith("dispatcher: broken rule:") and "express_2" in line
        for line in errors.splitlines()
    ), errors

    power_on_is_honoured(bus, dispatcher, said)


def test_nothing_is_granted_between_asking_for_a_drain_and_the_answer() -> None:
    """The dispatcher reads `on` until `layout` answers the drain it asked
    for, and a request arriving in that window is not granted: the table it
    would be granted from is the one just found wrong (#1087). A person
    pressing `on` ends a drain nobody answered, which acknowledges the fault
    (ADR-0078, decision 7)."""
    bus, dispatcher, said = a_bus_dispatcher()
    dispatcher.state.table = doubled(dispatcher.state.table)
    request: Payload = {
        "id": "r-1",
        "train": "freight_1",
        "depart": "yard_w.B",
        "dest": ["dn_w.A"],
    }
    bus.publish(UNREADABLE_READING, {})
    bus.publish(REQUEST_SUBMITTED, request)
    bus.drain()

    assert drains(said) == [DRAINING]
    assert crossings(dispatcher) == {}

    deliver(bus, POWER_WANTED, {"power": ON})

    assert crossings(dispatcher) == {"freight_1": "west_ladder.to_dn"}


def power_on_is_honoured(
    bus: InProcessBus, dispatcher: Dispatcher, said: list[tuple[str, Payload]]
) -> None:
    """The drain answered, and power turned on again over the same broken
    rule: the dispatcher grants the request waiting since the drain in the
    next sweep, because a rule still broken from the last check does not
    drain again (#811)."""
    deliver(bus, POWER, {"power": DRAINING})
    deliver(bus, POWER, {"power": ON})
    assert rules_broken(dispatcher.state.table)  # still broken, not drained for it
    assert crossing(dispatcher, "freight_1") == "west_ladder.to_dn"
    assert rules_broken(dispatcher.state.table)
    assert drains(said) == [DRAINING]


BROKEN = "tc49/dispatch/state/broken"


def rules(said: list[tuple[str, Payload]]) -> list[object]:
    """Each `state/broken` row the dispatcher has published, its `rules`."""
    return [payload["rules"] for topic, payload in said if topic == BROKEN]


def test_the_broken_rules_are_published_and_cleared(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The rules found broken go on `state/broken`, the same lines stderr
    gets, so the run view can say why the railroad drained (#1118). A rule
    still broken from the last check publishes nothing new, and the tables
    agreeing again publishes `rules: []`."""
    bus, dispatcher, said = a_bus_dispatcher()
    assert rules(said) and all(each == [] for each in rules(said))
    del said[:]
    capsys.readouterr()

    own = dispatcher.state.table.chains["express_2"]
    dispatcher.state.table = doubled(dispatcher.state.table)
    deliver(
        bus,
        REQUEST_SUBMITTED,
        {"id": "r-1", "train": "freight_1", "depart": "yard_w.B", "dest": ["dn_w.A"]},
    )
    lines = rules_broken(dispatcher.state.table)
    assert lines and rules(said) == [lines]
    assert capsys.readouterr().err.splitlines() == [
        f"dispatcher: broken rule: {line}" for line in lines
    ]

    deliver(bus, POWER, {"power": DRAINING})
    assert rules(said) == [lines]

    table = dispatcher.state.table
    dispatcher.state.table = replace(table, chains={**table.chains, "express_2": own})
    deliver(bus, POWER, {"power": ON})
    assert rules(said) == [lines, []]


def test_the_dispatcher_opens_with_no_rule_broken() -> None:
    """`state/broken` is published from the constructor with `rules: []`, so
    a joining client is served a value and the last session's list does not
    stand (ADR-0032)."""
    layout, roster, scenario = load("crossover-yard/meet")
    bus = InProcessBus(Clock())
    Dispatcher(bus, layout, roster, placement(scenario.trains), Incremental(layout, 2))
    assert bus.last_values[BROKEN]["rules"] == []
