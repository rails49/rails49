"""The three properties of ARCHITECTURE.md, over the real assembly.

Every generated case wires scheduler, dispatcher and simulator on
one in-process bus and interacts only by publishing and observing events, so
the bus contract gets thousands of adversarial runs for free. Properties 1 and
3 draw the layout too (`tests/cases.py`); the others draw the workload over the
fixed library of `tests/generate.py`. Each also checks the invariants over what
the bus shows (`tests/invariants.py`, ADR-0096).
"""

from collections.abc import Callable
from typing import Any

import pytest
import yaml
from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from hypothesis import given, note, settings
from hypothesis import strategies as st

from tc49.dispatcher import Dispatcher
from tc49.dispatcher.rules import broken
from tc49.lib.layout import block_of, end_letter, transit_ends
from tc49.lib.roster import LIGHT_ENGINE
from tc49.store import AssetStore
from tests.cases import KINDS, Case, cases
from tests.generate import fixture_yaml, scenarios
from tests.harness import ASSETS, Assembly, build, events, run
from tests.interleaving import InterleavingBus
from tests.invariants import check as check_invariants

TICK_LIMIT = 100  # a backstop against live-lock, never the normal stop
EVENT_LIMIT = 10_000  # the same, for a drawn case

EXAMPLES = settings(deadline=None, max_examples=200)
DRAWN = settings(deadline=None, max_examples=40)
"""For each kind of layout, on each bus."""


def assert_every_train_that_set_off_arrived(assembly: Assembly) -> None:
    """Property 1, read off what the bus said in a run that has come to rest. A
    request that never got a route is no fault: a train that stands for good
    can be in its way. That a route only grows, and where it ends, the
    invariants check."""
    chosen = {line["id"] for line in events(assembly.trace, "route_chosen")}
    completed = {line["id"] for line in events(assembly.trace, "request_completed")}
    assert chosen <= completed, f"at rest on the way: {sorted(chosen - completed)}"
    for picture in events(assembly.trace, "allocation"):
        keeper: dict[str, str] = {}
        for train, track in picture["kept"].items():
            for piece in track["pieces"]:
                other = keeper.setdefault(piece, train)
                assert other == train, f"{piece} is kept for {other} and {train}"


def assert_routes_keep_to_the_drawing(assembly: Assembly) -> None:
    """Property 1's other half: no route enters a block that does not admit the
    train's kind, unless the request names the block, nor a one-way block by
    the end its direction leaves by. A light engine goes anywhere."""
    layout, trains = assembly.layout, assembly.roster.trains
    asked = {line["id"]: line for line in events(assembly.trace, "request_submitted")}
    for line in events(assembly.trace, "route_chosen"):
        request, route = asked[line["id"]], line["route"]
        kind = trains[request["train"]].kind
        ends = [
            end for each in (request["dest"], *request.get("via", ())) for end in each
        ]
        named = {block_of(end) for end in ends}
        for transit, block in zip(route[1::2], route[2::2]):
            joined = transit_ends(layout, block, transit)
            assert joined is not None, f"{transit} does not reach {block}"
            admits = layout.admits.get(block)
            assert (
                admits is None or kind in (LIGHT_ENGINE, *admits) or block in named
            ), f"{request['train']}, {kind}, is routed through {block}: {route}"
            direction = layout.one_way.get(block)
            assert (
                direction is None or end_letter(joined[0]) == direction[0]
            ), f"{request['train']} is routed into {joined[0]}: {route}"


def run_drawn(case: Case, make_bus: Callable[[Clock], InProcessBus]) -> None:
    """A drawn case run until it comes to rest, with the invariants checked,
    and property 1 asserted."""
    note(case.text)
    assembly = build(case.layout, case.roster, case.scenario, make_bus=make_bus)
    check_invariants(assembly)
    assembly.simulator.run(EVENT_LIMIT)
    assert_every_train_that_set_off_arrived(assembly)
    assert_routes_keep_to_the_drawing(assembly)


@pytest.mark.parametrize("kind", KINDS)
@given(data=st.data())
@DRAWN
def test_every_train_that_sets_off_arrives(kind: str, data: st.DataObject) -> None:
    """Property 1."""
    run_drawn(data.draw(cases(kind)), InProcessBus)


@given(scenarios())
@EXAMPLES
def test_the_table_keeps_its_rules_after_every_event(
    case: tuple[dict[str, Any], Any, Any, Any],
) -> None:
    """The rules on kept track (#761) hold between events: the bus delivers
    one event at a time, so a subscriber to every topic reads the state each
    handler left behind, never one caught mid-handler."""
    doc, layout, roster, scenario = case
    note(fixture_yaml(doc))
    assembly = build(layout, roster, scenario)
    check_invariants(assembly)

    def check(topic: str, payload: Payload) -> None:
        assert broken(assembly.dispatcher.state.table) == [], f"after {topic} {payload}"

    assembly.bus.subscribe("#", check)
    assembly.simulator.run(TICK_LIMIT)
    assert broken(assembly.dispatcher.state.table) == []


@given(scenarios())
@EXAMPLES
def test_traces_are_byte_identical_across_runs(
    case: tuple[dict[str, Any], Any, Any, Any],
) -> None:
    """Property 2. Each case run twice, the two trace byte streams identical
    in memory — the tie-break, grant-order and canonical-serialization
    promises. No trace files are committed; the goldens are metrics numbers
    and scenario YAML. The second run checks the invariants, so it also shows
    that checking them changes nothing on the bus."""
    doc, layout, roster, scenario = case
    note(fixture_yaml(doc))
    first = run(layout, roster, scenario, TICK_LIMIT)
    checked = build(layout, roster, scenario)
    check_invariants(checked)
    checked.simulator.run(TICK_LIMIT)
    assert first == checked.trace


@pytest.mark.parametrize("kind", KINDS)
@given(data=st.data())
@DRAWN
def test_the_rules_hold_in_any_order_mqtt_delivers(
    kind: str, data: st.DataObject
) -> None:
    """Property 3. The assembly on a bus that keeps only the order BUS.md
    promises ("Order from one publisher") and draws every other: what one app
    sends on one topic to one subscriber stays in order, and nothing else
    does. The rules on kept track hold after every message the dispatcher is
    handed, the invariants hold, and property 1 does. The share of deliveries
    that need not be the oldest message is drawn, and shrinks to none
    (#1043)."""
    case = data.draw(cases(kind))
    # A generator and not a draw for each delivery: a run delivers more
    # messages than Hypothesis has draws for one example.
    drawn = data.draw(st.randoms(use_true_random=True))
    share = data.draw(st.floats(0, 1))

    def after(subscriber: object, topic: str, payload: Payload) -> None:
        # Here rather than on a subscriber: its copy of a message can arrive
        # several dispatcher steps late, and the table is a later one (#1047).
        if isinstance(subscriber, Dispatcher):
            assert broken(subscriber.state.table) == [], f"after {topic} {payload}"

    def choose(n: int) -> int:
        return drawn.randrange(n) if drawn.random() < share else 0

    run_drawn(case, lambda clock: InterleavingBus(clock, choose, after))


@given(scenarios())
@settings(deadline=None, max_examples=25)
def test_generated_documents_are_committable_fixtures(
    case: tuple[dict[str, Any], Any, Any, Any],
) -> None:
    """The shrink output is a scenario file: rendered as YAML text it passes
    the same asset-store validation a committed file gets, unchanged."""
    doc, _, _roster, scenario = case
    store = AssetStore(ASSETS)
    assert store.validate_scenario(yaml.safe_load(fixture_yaml(doc))) == scenario
