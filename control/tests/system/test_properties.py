"""The three properties of ARCHITECTURE.md, over the real assembly.

Every generated case wires scheduler, dispatcher and simulator on
one in-process bus and interacts only by publishing and observing events, so
the bus contract gets thousands of adversarial runs for free. The layouts are
the fixed library of `tests/generate.py`; what varies is the workload. Each
also checks the invariants over what the bus shows (`tests/invariants.py`,
ADR-0096).
"""

from typing import Any

import yaml
from bus.bus import Payload
from hypothesis import given, note, settings
from hypothesis import strategies as st

from tc49.dispatcher.rules import broken
from tc49.store import AssetStore
from tests.generate import fixture_yaml, scenarios
from tests.harness import ASSETS, Assembly, build, events, run
from tests.interleaving import InterleavingBus
from tests.invariants import check as check_invariants

TICK_LIMIT = 100  # a backstop against live-lock, never the normal stop

EXAMPLES = settings(deadline=None, max_examples=200)


def assert_every_train_that_set_off_arrived(assembly: Assembly) -> None:
    """Property 1, read off what the bus said in a run that has come to rest. A
    request that never got a route is no fault: a train that stands for good
    can be in its way."""
    chosen = {line["id"] for line in events(assembly.trace, "route_chosen")}
    completed = {line["id"] for line in events(assembly.trace, "request_completed")}
    assert chosen <= completed, f"at rest on the way: {sorted(chosen - completed)}"
    for picture in events(assembly.trace, "allocation"):
        keeper: dict[str, str] = {}
        for train, track in picture["kept"].items():
            for piece in track["pieces"]:
                other = keeper.setdefault(piece, train)
                assert other == train, f"{piece} is kept for {other} and {train}"


@given(scenarios())
@EXAMPLES
def test_every_train_that_sets_off_arrives(
    case: tuple[dict[str, Any], Any, Any, Any],
) -> None:
    """Property 1."""
    doc, layout, roster, scenario = case
    note(fixture_yaml(doc))
    assembly = build(layout, roster, scenario)
    check_invariants(assembly)
    assembly.simulator.run(TICK_LIMIT)
    assert_every_train_that_set_off_arrived(assembly)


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


@given(scenarios(), st.data())
@EXAMPLES
def test_the_rules_hold_in_any_order_mqtt_delivers(
    case: tuple[dict[str, Any], Any, Any, Any], data: st.DataObject
) -> None:
    """Property 3. The assembly on a bus that keeps only the order BUS.md
    promises ("Order from one publisher") and draws every other: what one app
    sends on one topic to one subscriber stays in order, and nothing else
    does. The rules on kept track hold after every message the dispatcher is
    handed, the invariants hold, and property 1 does. A drawn index of 0 is the
    oldest message, so a counterexample shrinks to the fewest delivered out of
    order (#1043)."""
    doc, layout, roster, scenario = case
    note(fixture_yaml(doc))
    built: list[Assembly] = []

    def after(subscriber: object, topic: str, payload: Payload) -> None:
        # Here rather than on a subscriber: its copy of a message can arrive
        # several dispatcher steps late, and the table is a later one (#1047).
        if built and subscriber is built[0].dispatcher:
            table = built[0].dispatcher.state.table
            assert broken(table) == [], f"after {topic} {payload}"

    def choose(n: int) -> int:
        return data.draw(st.integers(0, n - 1))

    assembly = build(
        layout,
        roster,
        scenario,
        make_bus=lambda clock: InterleavingBus(clock, choose, after),
    )
    built.append(assembly)
    check_invariants(assembly)
    assembly.simulator.run(TICK_LIMIT)
    assert broken(assembly.dispatcher.state.table) == []
    assert_every_train_that_set_off_arrived(assembly)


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
