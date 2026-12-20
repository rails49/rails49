"""What the detectors say about the placement a session came back up on (#153).

On power-up the detectors assert straight away, anonymously but at once, and
that is exactly the moment the restored placement is least trustworthy: the
steel has stood unwatched since the last session, long enough for a stalled
train to have been lifted out of a tunnel by hand (GLOSSARY.md, recovery). So
the dispatcher names each block that reads occupied with no train explaining it,
at every power value (#1154, #1164). A clear reading disputes nothing.

Every reading here is the first the dispatcher takes for its sensor, and every
train is one a restart adopted. Such a reading is explained by any train that
occupies the block, and by line 6 of the rule for what explains a reading
(`tc49.dispatcher.table.reading`, #1492): residue of a removal, and either end
of the transit a restored crossing names.

It resolves nothing: occupancy is anonymous, so the check only points and a
person ends every entry with a `placement_wanted`. And **silence is not a
clear reading** — a block the layout has said nothing about takes no part,
which is what keeps a binding that reports nothing from disputing the whole
railroad.

A block a train occupies can be disputed too (#1492). That train is then
granted no move out of it, as out of a block out of use, until the sensor
reads clear (#1496).
"""

from dataclasses import replace
from typing import Any, cast

import pytest
from bus.bus import InProcessBus, Payload
from bus.inventory import AT, DRAINING, OFF, ON, Refusal

from tc49.bench.runner import DEFAULT_K, Assembly, placement
from tc49.dispatcher import Dispatcher, FullRoute, Incremental
from tc49.dispatcher.dispatch import ALLOCATION
from tc49.lib.scenario import TrainSpec
from tests.dispatcher.test_aspects import granted, under_way
from tests.dispatcher.test_unexplained import run_in
from tests.harness import actives, events, load, power, retaining, settled, train
from tests.kept_track import placed_in

DISPUTED = "tc49/dispatch/state/disputed"
SETTLED = "tc49/layout/state/settled/sensor/dn_w.A"
PLACEMENT_WANTED = "tc49/dispatch/placement_wanted"

MOVED: dict[str, Any] = {
    "trains": {"express_2": "up_w", "freight_1": "dn_e"},
    "crossing": {},
    "kept": {},
    "requests": [],
}
"""Where the last run believed the two trains were standing."""


def restored(
    picture: dict[str, Any] | None = None,
    added: dict[str, str] | None = None,
) -> tuple[InProcessBus, Dispatcher]:
    """A dispatcher on a bus already holding that picture, and told nothing
    about the power yet: it comes up `off` (ADR-0078), which is the moment
    the check is for (#154).

    `added` is stock the scenario has gained since the picture was taken,
    train to starting block: the trains a collision is made of (#164).
    """
    kept = {} if picture is None else {ALLOCATION: picture}
    layout, roster, scenario = load("crossover-yard/meet")
    if added is not None:
        # Stock the scenario gained, which the railroad owns: on the roster,
        # and placed by the document (ADR-0039).
        roster = replace(
            roster,
            trains={
                **roster.trains,
                **{name: train(600) for name in added},
            },
        )
        scenario = replace(
            scenario,
            trains={
                **scenario.trains,
                **{
                    train: TrainSpec(at=at, facing="B-to-A")
                    for train, at in added.items()
                },
            },
        )
    bus = retaining(kept)
    dispatcher = Dispatcher(
        bus, layout, roster, placement(scenario.trains), FullRoute(layout, DEFAULT_K)
    )
    bus.drain()
    return bus, dispatcher


def reports(
    bus: InProcessBus, occupied: tuple[str, ...] = (), clear: tuple[str, ...] = ()
) -> None:
    """The detectors asserting, as a layout binding that reads them reports:
    a block it says nothing about is in neither list."""
    for block in occupied:
        bus.publish(*settled(f"{block}.A"))
    for block in clear:
        bus.publish(*settled(f"{block}.A", False))
    bus.drain()


def disputed(bus: InProcessBus) -> Payload:
    """The last value of the topic, which is what a client joining later is
    served — the panel that points a person at the railroad (ADR-0032).

    Without the stamp the binding put on it (#240): what is asserted here is
    which blocks the set names, and when the value was published
    is the ordering rule's business and `tests/lib/test_bus.py`'s."""
    return {key: value for key, value in bus.last_values[DISPUTED].items() if key != AT}


def press(bus: InProcessBus, topic: str, payload: Payload) -> None:
    bus.publish(topic, payload)
    bus.drain()


def test_a_train_moved_by_hand_disputes_the_block_it_sits_in() -> None:
    """The case the check exists for: the picture says `freight_1` is in
    `dn_e` and it is standing in `dn_w`. The block it sits in reads occupied
    with no train explaining it. The block it left reads clear, which says
    nothing (#1164)."""
    bus, _ = restored(MOVED)

    reports(bus, occupied=("dn_w",), clear=("dn_e",))

    assert disputed(bus) == {"blocks": ["dn_w"]}


def test_a_picture_the_detectors_agree_with_disputes_nothing() -> None:
    """The ordinary restart: nothing moved while the apps were down, and the
    person has a railroad to look at rather than a list."""
    bus, _ = restored(MOVED)

    reports(bus, occupied=("up_w", "dn_e"), clear=("up_e", "dn_w", "yard_w", "yard_e"))

    assert disputed(bus) == {"blocks": []}


def test_a_layout_reporting_no_occupancy_disputes_nothing() -> None:
    """**Silence is not a clear reading.** The simulator publishes
    sensors for moves alone and reports nothing at startup (SYSTEM.md), and
    reading every unreported block as clear would make the whole railroad a
    dispute on every restore."""
    bus, _ = restored(MOVED)

    assert disputed(bus) == {"blocks": []}


def test_a_block_the_layout_has_not_reported_takes_no_part() -> None:
    """The same rule, one detector at a time: a layout that watches part of
    its railroad disputes only what it watches. `express_2` stands in `up_w`
    and nothing has said whether `up_w` is occupied."""
    bus, _ = restored(MOVED)

    reports(bus, occupied=("dn_e",))

    assert disputed(bus) == {"blocks": []}


def test_placing_the_train_resolves_the_entry() -> None:
    """The set empties as the railroad is walked: a person who has looked
    says where the train stands, and a dispute ends when a train is placed in
    the block (#1492)."""
    bus, _ = restored(MOVED)
    reports(bus, occupied=("dn_w",), clear=("dn_e",))

    press(bus, PLACEMENT_WANTED, {"train": "freight_1", "block": "dn_w"})

    assert disputed(bus) == {"blocks": []}


def test_the_opening_statement_carries_the_set() -> None:
    """Stated from the constructor as `state/moving` and `state/allocation` are:
    a joining client is served the set rather than left to read one out of an
    absence, and a value the last session left is cleared rather than
    standing over this one's railroad (ADR-0032)."""
    stale = {"blocks": ["dn_w"]}
    layout, roster, scenario = load("crossover-yard/meet")
    bus = retaining({ALLOCATION: MOVED, DISPUTED: stale})
    Dispatcher(
        bus, layout, roster, placement(scenario.trains), FullRoute(layout, DEFAULT_K)
    )
    bus.drain()

    assert disputed(bus) == {"blocks": []}


def test_power_on_is_allowed_and_keeps_the_set() -> None:
    """A dispute never keeps the power off, and the power says nothing about
    the steel: what the detectors contradict is still contradicted with the
    power on, and a person is still told (#1154)."""
    bus, dispatcher = restored(MOVED)
    reports(bus, occupied=("dn_w",), clear=("dn_e",))

    press(bus, *power(ON))

    assert dispatcher.state.power == ON
    assert disputed(bus) == {"blocks": ["dn_w"]}


@pytest.mark.parametrize("value", [ON, DRAINING, OFF])
def test_the_set_is_the_same_at_every_power_value(value: str) -> None:
    bus, _ = restored(MOVED)
    press(bus, *power(ON))
    reports(bus, occupied=("dn_w",), clear=("dn_e",))

    press(bus, *power(value))

    assert disputed(bus) == {"blocks": ["dn_w"]}


def test_a_crossing_train_leaves_no_dispute_behind_it() -> None:
    """A train the picture says is between two blocks stands in none: the
    block `trains` still names is one it has left, so a clear reading there
    agrees with the picture rather than contradicting it. That train is
    already the one a person is sent to — the panel draws it on the
    connection (#154) — and saying it twice would say it wrongly."""
    crossing = {**MOVED, "crossing": {"freight_1": "crossover.dn_straight"}}
    bus, _ = restored(crossing)
    press(bus, *power(ON))

    reports(bus, clear=("dn_e",))

    assert disputed(bus) == {"blocks": []}


@pytest.mark.parametrize("block", ["dn_w", "dn_e"])
def test_a_restored_crossing_explains_either_end_of_its_transit(block: str) -> None:
    """`freight_1` came back up crossing from `dn_e` to `dn_w`, with no move
    behind it. The picture keeps that transit and `dn_w` for it, told onto
    them (the picture's new form), so a reading at either end is that train
    (#1164, #1492)."""
    crossing = {
        **MOVED,
        "crossing": {"freight_1": "crossover.dn_straight"},
        "kept": {
            "freight_1": {
                "pieces": ["dn_e", "crossover.dn_straight", "dn_w"],
                "told": 3,
            }
        },
    }
    bus, _ = restored(crossing)

    reports(bus, occupied=(block,))

    assert disputed(bus) == {"blocks": []}


def test_a_crossing_hint_the_drawing_lacks_explains_nothing() -> None:
    """A picture is kept through a rebuild (ADR-0071), and the transit it names
    may be gone. The reading is heard all the same."""
    crossing = {**MOVED, "crossing": {"freight_1": "gone.nowhere"}}
    bus, _ = restored(crossing)

    reports(bus, occupied=("dn_w",))

    assert disputed(bus) == {"blocks": ["dn_w"]}


def test_a_train_adoption_placed_nowhere_is_disputed_as_a_block() -> None:
    """The other side of the per-train adoption of #164.

    `freight_1` had both its answers taken, so it is placed nowhere. The steel
    is still somewhere, though, and wherever it reads occupied no train explains
    it — so it comes out as the stray *block* it is, which is exactly where a
    person is sent.
    """
    parked = {**MOVED, "trains": {"express_2": "yard_w", "freight_1": "dn_e"}}
    bus, dispatcher = restored(parked, added={"local_3": "dn_e"})
    assert placed_in(dispatcher, "freight_1") is None

    reports(bus, occupied=("dn_e", "dn_w"), clear=("up_e", "up_w"))

    assert disputed(bus) == {"blocks": ["dn_w"]}


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {},
        {"addr": "dn_w.A"},
        {"addr": None, "occupancy": "occupied"},
        {"addr": 42, "occupancy": "occupied"},
        {"addr": "dn_w", "occupancy": "occupied"},
        {"addr": "dn_w.A", "occupancy": "unknown"},
        "dn_w",
        ["dn_w"],
    ],
    ids=[
        "no payload",
        "no field",
        "no level",
        "null",
        "not a name",
        "not a sensor",
        "not a level of the row",
        "not an object",
        "a list of fields",
    ],
)
def test_an_occupancy_frame_that_cannot_be_read_is_dropped(payload: object) -> None:
    """Nothing the layout role publishes takes the dispatcher down, which is
    what BUS.md already promises of every bus payload (#181).

    Once the bus is not in-process a binding's bug can put anything on these
    leaves, and a bare subscript would have raised on some of these and
    written a key that is not a sensor for `{"addr": 42}`. The frame is
    dropped instead, leaving the block one the layout has said nothing
    about — what such a block is worth to the check is GLOSSARY.md,
    *disputed* (#153).
    """
    bus, dispatcher = restored(MOVED)
    readings = dict(dispatcher.state.table.readings)

    press(bus, SETTLED, cast(Payload, payload))

    assert dispatcher.state.table.readings == readings
    assert disputed(bus) == {"blocks": []}


def test_a_dropped_frame_leaves_the_next_reading_readable() -> None:
    """The drop is one frame's and not the topic's: the detector that speaks
    again is heard, and the dispute it makes is the one it would have made
    had the bad frame never arrived."""
    bus, _ = restored(MOVED)

    press(bus, SETTLED, cast(Payload, {"addr": 42, "occupancy": "occupied"}))
    reports(bus, occupied=("dn_w",), clear=("dn_e",))

    assert disputed(bus) == {"blocks": ["dn_w"]}


# -- a train in a disputed block -----------------------------------------------


REQUEST_WANTED = "tc49/schedule/request_wanted"


def refused(assembly: Assembly) -> tuple[object, object]:
    """The reason and the obstacles of the last `grant_refused`."""
    last = events(assembly.trace, "grant_refused")[-1]
    return last["reason"], last["obstacles"]


def held_in(block: str) -> tuple[object, object]:
    return Refusal.HELD, [{"resource": block, "holder": ""}]


def standing_in_dn_w(strategy: type[Incremental | FullRoute]) -> Assembly:
    """`freight_1` on its way to `yard_e` by `dn_w` and `dn_e`, holding `dn_e`,
    and standing in `dn_w` with its tail seen in: a hand on `dn_e` held it
    there. Then its entry sensor reads occupied again, a train driven in
    behind it (#1441), and `dn_w` is disputed."""
    assembly = under_way(strategy)
    press(assembly.bus, *settled("dn_e.A"))
    press(assembly.bus, *settled("dn_w.A"))
    press(assembly.bus, *settled("yard_w.B", False))  # difference 12
    press(assembly.bus, *settled("dn_w.A", False))
    assert granted(assembly) == ["dn_w"]
    press(assembly.bus, *settled("dn_w.A"))
    assert disputed(assembly.bus) == {"blocks": ["dn_e", "dn_w"]}
    return assembly


@pytest.mark.parametrize("strategy", [Incremental, FullRoute])
def test_a_train_in_a_block_disputed_behind_it_is_told_out_the_other_end(
    strategy: type[Incremental | FullRoute],
) -> None:
    """`dn_w` is disputed by its entry sensor, behind the train. The hand
    leaves `dn_e`, and the train is told out by `dn_w.B`, the other end,
    with its route, while `dn_w` stays disputed (difference 5)."""
    assembly = standing_in_dn_w(strategy)
    state = assembly.dispatcher.state
    route = actives(state)["freight_1"].route

    press(assembly.bus, *settled("dn_e.A", False))

    assert disputed(assembly.bus) == {"blocks": ["dn_w"]}
    assert granted(assembly) == ["dn_w", "dn_e"]
    assert actives(state)["freight_1"].route == route


def test_a_request_for_a_train_in_a_block_disputed_behind_it_is_launched() -> None:
    """The reading on `dn_w.A` is behind the train, so the train is told out
    by `dn_w.B` at once (difference 5)."""
    assembly = run_in()
    press(assembly.bus, *settled("dn_w.A"))
    assert disputed(assembly.bus) == {"blocks": ["dn_w"]}

    press(assembly.bus, REQUEST_WANTED, {"train": "freight_1", "dest": ["yard_e.A"]})

    assert "freight_1" in actives(assembly.dispatcher.state)
    assert events(assembly.trace, "move_granted")[-1]["into"] == "dn_e"
