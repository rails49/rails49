"""The lock table follows a train by what each sensor reads, against the move it
was granted (#1165, #1171).

Driven at the bus on `crossover-yard/meet`, with the row a layout binding
publishes. `freight_1` stands in `yard_w` and is sent to `yard_e` over `dn_w` and
`dn_e`, and the lock table breaks no rule after any delivery (ADR-0076).
"""

from collections.abc import Callable
from typing import Any

import pytest
from bus.bus import InProcessBus, Payload
from bus.inventory import ON

from tc49.bench.runner import DEFAULT_K, placement, reported
from tc49.dispatcher import Dispatcher, FullRoute, Incremental
from tc49.dispatcher.dispatch import ALLOCATION, Adopted, restored
from tc49.dispatcher.rules import Pictured, broken
from tests.dispatcher.test_lock_rules import (
    a_bus_dispatcher,
    deliver,
)
from tests.harness import POWER, load, occupying, retaining, settled
from tests.kept_track import crossings, kept, kept_for, occupied_by, placed, placed_in

STRATEGIES = [Incremental, FullRoute]
Strategy = type[Incremental | FullRoute]

REQUEST_SUBMITTED = "tc49/dispatch/request_submitted"
PLACEMENT_WANTED = "tc49/dispatch/placement_wanted"
CANCEL_WANTED = "tc49/dispatch/cancel_wanted"
MOVE_WITHDRAWN = "tc49/layout/move_withdrawn"
UNKNOWN_SENSORS = "tc49/layout/state/unknown_sensors"
MOVING = "tc49/dispatch/state/moving"
DISPUTED = "tc49/dispatch/state/disputed"

T1 = "west_ladder.to_dn"
T2 = "crossover.dn_straight"
T3 = "east_ladder.from_dn"
TRAIN = "freight_1"


class Railroad:
    """The dispatcher with the power on, each frame's table checked."""

    def __init__(self, strategy: Strategy = Incremental) -> None:
        self.bus, self.dispatcher, self.said = a_bus_dispatcher(strategy)
        self.state = self.dispatcher.state
        self.bus.subscribe(
            "tc49/layout/withdraw_wanted",
            lambda topic, payload: self.said.append((topic, payload)),
        )

    def deliver(self, topic: str, payload: Payload) -> None:
        deliver(self.bus, topic, payload)
        assert broken(self.state.table) == []

    def read(self, sensor: str, occupied: bool = True) -> None:
        self.deliver(*settled(sensor, occupied))

    def clear(self, sensor: str) -> None:
        self.read(sensor, False)

    def request(self, rid: str, depart: str, dest: str, train: str = TRAIN) -> None:
        self.deliver(
            REQUEST_SUBMITTED,
            {"id": rid, "train": train, "depart": depart, "dest": [dest]},
        )

    def lists(self, *sensors: str) -> None:
        self.deliver(
            UNKNOWN_SENSORS,
            {
                "sensors": [
                    {"sensor": sensor, "reason": "no report", "reported": True}
                    for sensor in sensors
                ]
            },
        )

    def leaf(self, name: str) -> list[dict[str, Any]]:
        return [dict(p) for t, p in self.said if t.endswith(f"/{name}")]

    def granted(self) -> list[str]:
        return [p["into"] for p in self.leaf("move_granted")]

    def released(self) -> list[list[str]]:
        return [p["pieces"] for p in self.leaf("track_opened")]

    def completed(self) -> list[str]:
        return [p["id"] for p in self.leaf("request_completed")]

    def cancelled(self) -> list[str]:
        return [p["id"] for p in self.leaf("request_cancelled")]

    def on(self) -> list[str]:
        return occupied_by(self.dispatcher, TRAIN)

    def picture(self) -> dict[str, list[str]]:
        return dict(occupying(self.bus.last_values[ALLOCATION]))

    def disputed(self) -> list[str]:
        return list(self.bus.last_values[DISPUTED]["blocks"])

    def moving(self) -> bool:
        return bool(self.bus.last_values[MOVING]["moving"])

    def ends_on_its_far_sensor(self) -> None:
        """`freight_1` run to `dn_w`, the head in by `dn_w.B` with `dn_w.A`
        listed as it passed."""
        self.request("r-1", "yard_w.B", "dn_w.A")
        self.read("yard_w.B")
        self.lists("dn_w.A")
        self.read("dn_w.B")


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_each_reading_of_a_move_in_turn(strategy: Strategy) -> None:
    railroad = Railroad(strategy)
    railroad.request("r-1", "yard_w.B", "yard_e.A")

    # The move is granted: T is occupied.
    assert railroad.on() == ["yard_w", T1]
    assert crossings(railroad.dispatcher) == {TRAIN: T1}

    # The exit sensor occupied says nothing to the table.
    railroad.read("yard_w.B")
    assert railroad.on() == ["yard_w", T1]

    # The head in: Y is occupied, and the next move is granted.
    railroad.read("dn_w.A")
    assert railroad.on() == ["yard_w", T1, "dn_w", T2]
    assert placed_in(railroad.dispatcher, TRAIN) == "dn_w"
    assert railroad.granted() == ["dn_w", "dn_e"]
    assert railroad.released() == []

    # The tail out of X: X is released, naming X.
    railroad.clear("yard_w.B")
    assert railroad.on() == [T1, "dn_w", T2]
    assert railroad.released() == [["yard_w"]]

    # The whole train in Y: T is released.
    railroad.clear("dn_w.A")
    assert railroad.on() == ["dn_w", T2]
    assert railroad.released() == [["yard_w"], [T1]]
    assert railroad.picture()[TRAIN] == ["dn_w", T2]


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_a_long_train_is_granted_its_next_move_with_its_tail_behind_it(
    strategy: Strategy,
) -> None:
    railroad = Railroad(strategy)
    railroad.request("r-1", "yard_w.B", "yard_e.A")
    railroad.read("yard_w.B")
    assert railroad.picture()[TRAIN] == ["yard_w", T1]

    railroad.read("dn_w.A")

    assert railroad.granted() == ["dn_w", "dn_e"]
    assert railroad.picture()[TRAIN] == ["yard_w", T1, "dn_w", T2]

    railroad.clear("yard_w.B")
    assert railroad.picture()[TRAIN] == [T1, "dn_w", T2]

    railroad.clear("dn_w.A")
    assert railroad.picture()[TRAIN] == ["dn_w", T2]
    assert railroad.released() == [["yard_w"], [T1]]


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_a_short_train_keeps_its_block_until_its_head_is_in(strategy: Strategy) -> None:
    """The order of a move's sensors (#1492): X is released when its exit
    sensor has read occupied and then clear and the head is in Y, at
    whichever comes last. A train shorter than the run between the two
    sensors clears behind first, and the head in is what releases X."""
    railroad = Railroad(strategy)
    railroad.request("r-1", "yard_w.B", "dn_w.A")
    railroad.read("yard_w.B")

    railroad.clear("yard_w.B")

    assert railroad.released() == []
    assert kept_for(railroad.dispatcher, "yard_w") == TRAIN
    assert placed_in(railroad.dispatcher, TRAIN) == "yard_w"
    assert crossings(railroad.dispatcher) == {TRAIN: T1}
    assert railroad.on() == ["yard_w", T1]
    assert railroad.disputed() == []

    railroad.read("dn_w.A")
    assert railroad.released() == [["yard_w"]]
    assert placed_in(railroad.dispatcher, TRAIN) == "dn_w"
    assert railroad.on() == [T1, "dn_w"]
    assert kept_for(railroad.dispatcher, T1) == TRAIN

    railroad.clear("dn_w.A")
    assert railroad.on() == ["dn_w"]
    assert railroad.completed() == ["r-1"]
    assert railroad.disputed() == []


def test_a_passed_signal_shows_stop_when_the_head_is_in() -> None:
    """The train is recorded in the block it leaves until its head is in the
    next (#1492): its exit sensor reading clear before that changes no
    aspect."""
    railroad = Railroad()
    railroad.request("r-1", "yard_w.B", "dn_w.A")
    railroad.read("yard_w.B")
    railroad.clear("yard_w.B")
    aspects = railroad.bus.last_values["tc49/dispatch/state/aspects"]["aspects"]
    assert aspects["yard_w.B"] != "stop"

    railroad.read("dn_w.A")

    aspects = railroad.bus.last_values["tc49/dispatch/state/aspects"]["aspects"]
    assert aspects["yard_w.B"] == "stop"


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_both_sensors_clear_a_train_in_its_block_is_granted(
    strategy: Strategy,
) -> None:
    railroad = Railroad(strategy)
    railroad.clear("yard_w.A")
    railroad.clear("yard_w.B")

    railroad.request("r-1", "yard_w.B", "dn_w.A")

    assert railroad.granted() == ["dn_w"]
    assert railroad.disputed() == []


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_a_train_placed_beyond_its_exit_sensor_releases_x_and_t_together(
    strategy: Strategy,
) -> None:
    """The first reading is out of order: the nose is not shown, and the
    block stays kept until a person places the train again (difference
    12)."""
    railroad = Railroad(strategy)
    railroad.request("r-1", "yard_w.B", "dn_w.A")

    railroad.read("dn_w.A")
    assert railroad.on() == ["yard_w", T1]

    railroad.clear("dn_w.A")

    assert railroad.released() == []
    assert railroad.on() == ["yard_w", T1]


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_a_train_passing_an_unknown_entry_sensor_leaves_its_transit_occupied(
    strategy: Strategy,
) -> None:
    railroad = Railroad(strategy)
    railroad.ends_on_its_far_sensor()

    assert railroad.completed() == ["r-1"]
    assert placed_in(railroad.dispatcher, TRAIN) == "dn_w"
    assert kept_for(railroad.dispatcher, T1) == TRAIN
    assert T1 in railroad.on()
    assert railroad.moving() is False


def test_that_transit_goes_when_the_sensor_returns_clear() -> None:
    """`dn_w.A` returns at the level it settled at last, `clear`, and the
    transit passed over it opens (difference 3)."""
    railroad = Railroad()
    railroad.ends_on_its_far_sensor()
    railroad.lists()

    assert kept_for(railroad.dispatcher, T1) is None

    railroad.request("r-2", "dn_w.B", "dn_e.A")
    assert railroad.on()[-1] == T2
    railroad.read("dn_e.A")
    railroad.clear("dn_e.A")

    assert railroad.on() == ["dn_e"]


def test_that_transit_goes_at_a_placement() -> None:
    railroad = Railroad()
    railroad.ends_on_its_far_sensor()

    railroad.deliver(PLACEMENT_WANTED, {"train": TRAIN, "block": "up_w"})

    assert kept_for(railroad.dispatcher, T1) is None
    assert railroad.on() == ["up_w"]


def test_the_far_sensor_ends_the_request_and_the_entry_sensor_still_releases() -> None:
    railroad = Railroad()
    railroad.request("r-1", "yard_w.B", "dn_w.A")
    railroad.read("yard_w.B")
    railroad.read("dn_w.A")

    railroad.read("dn_w.B")
    assert railroad.completed() == ["r-1"]
    assert kept_for(railroad.dispatcher, T1) == TRAIN

    railroad.clear("dn_w.A")

    assert kept_for(railroad.dispatcher, T1) is None
    assert railroad.completed() == ["r-1"]


def test_a_far_sensor_reading_before_the_head_is_in_completes_no_request() -> None:
    """The order of a move's sensors (#1492): a hand over the far sensor of a
    train's last block, with the train still short of that block. The block
    is disputed, and the request completes at the far sensor only once that
    sensor has read clear and then occupied again with the head in."""
    railroad = Railroad()
    railroad.clear("dn_w.B")
    railroad.request("r-1", "yard_w.B", "dn_w.A")
    railroad.read("yard_w.B")

    railroad.read("dn_w.B")

    assert railroad.completed() == []
    assert placed_in(railroad.dispatcher, TRAIN) == "yard_w"
    assert railroad.disputed() == ["dn_w"]

    railroad.read("dn_w.A")

    assert railroad.completed() == []
    assert placed_in(railroad.dispatcher, TRAIN) == "dn_w"
    assert railroad.disputed() == ["dn_w"]

    railroad.clear("dn_w.B")
    assert railroad.disputed() == []
    railroad.read("dn_w.B")

    assert railroad.completed() == ["r-1"]


def test_a_reading_no_move_expects_changes_nothing() -> None:
    """A person backing a train at a platform, and a clear under a train."""
    railroad = Railroad()
    railroad.request("r-1", "yard_w.B", "dn_w.A")
    railroad.read("yard_w.B")
    railroad.clear("yard_w.B")
    railroad.read("dn_w.A")
    railroad.clear("dn_w.A")
    assert railroad.completed() == ["r-1"]
    on, locks = list(railroad.on()), kept(railroad.dispatcher)

    railroad.read("dn_w.B")
    railroad.clear("dn_w.B")
    railroad.read("dn_w.B")
    railroad.clear("dn_w.B")
    railroad.clear("dn_w.A")

    assert railroad.on() == on
    assert kept(railroad.dispatcher) == locks
    assert placed_in(railroad.dispatcher, TRAIN) == "dn_w"
    assert railroad.disputed() == []


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_an_occupied_reading_on_a_block_only_held_ahead_disputes_it(
    strategy: Strategy,
) -> None:
    railroad = Railroad(strategy)
    railroad.request("r-1", "yard_w.B", "yard_e.A")
    assert kept_for(railroad.dispatcher, "dn_e") == TRAIN
    railroad.read("yard_w.B")

    railroad.read("dn_e.B")

    assert railroad.disputed() == ["dn_e"]

    railroad.read("dn_w.A")

    assert railroad.granted() == ["dn_w"]
    assert railroad.leaf("grant_refused")[-1]["obstacles"] == [
        {"resource": "dn_e", "holder": ""}
    ]


def test_a_block_a_train_occupies_or_its_move_enters_is_not_disputed() -> None:
    railroad = Railroad()
    railroad.request("r-1", "yard_w.B", "dn_w.A")

    railroad.read("yard_w.A")
    railroad.read("dn_w.B")

    assert railroad.disputed() == []


def reversal(strategy: Strategy = Incremental) -> Railroad:
    """`freight_1` placed in `dn_e`, sent into the terminal track `yard_e`, and
    asked to come back out by the end it goes in by."""
    railroad = Railroad(strategy)
    railroad.deliver(POWER, {"power": "off"})
    railroad.deliver(PLACEMENT_WANTED, {"train": TRAIN, "block": "dn_e"})
    railroad.deliver(POWER, {"power": ON})
    railroad.request("r-1", "dn_e.B", "yard_e.A")
    railroad.request("r-2", "yard_e.A", "dn_e.B")
    assert railroad.granted() == ["yard_e"]
    return railroad


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_a_reversal_starts_only_when_the_last_request_has_ended(
    strategy: Strategy,
) -> None:
    railroad = reversal(strategy)

    railroad.read("dn_e.B")
    railroad.read("yard_e.A")
    railroad.clear("dn_e.B")
    assert railroad.granted() == ["yard_e"]
    assert railroad.completed() == []

    railroad.clear("yard_e.A")

    assert railroad.completed() == ["r-1"]
    assert railroad.granted() == ["yard_e", "dn_e"]
    assert railroad.on() == ["yard_e", T3]

    # Its entry sensor is this move's exit sensor.
    railroad.read("yard_e.A")
    railroad.clear("yard_e.A")

    # The block left goes once the head is in the next (#1492).
    assert railroad.on() == ["yard_e", T3]
    assert placed_in(railroad.dispatcher, TRAIN) == "yard_e"

    railroad.read("dn_e.B")

    assert railroad.on() == [T3, "dn_e"]
    assert placed_in(railroad.dispatcher, TRAIN) == "dn_e"
    assert railroad.released()[-1] == ["yard_e"]


def test_a_reversal_past_an_unknown_entry_sensor_waits_for_the_far_sensor() -> None:
    railroad = reversal()
    railroad.read("dn_e.B")
    railroad.lists("yard_e.A")
    railroad.read("yard_e.B")
    railroad.clear("dn_e.B")
    assert railroad.completed() == ["r-1"]
    # The train's block is out of use until the sensor returns.
    assert railroad.granted() == ["yard_e"]

    railroad.lists()
    # The sensor returns at the level it settled at last, `clear`, so the
    # transit passed over it opens (difference 3), and only then is the way
    # back kept (difference 11).
    assert railroad.granted() == ["yard_e", "dn_e"]
    assert railroad.on() == ["yard_e", T3]

    # The nose is shown in order from the sensors under the train
    # (difference 13).
    railroad.read("yard_e.A")
    railroad.clear("yard_e.B")
    railroad.clear("yard_e.A")
    railroad.read("dn_e.B")
    railroad.clear("dn_e.B")

    assert railroad.on() == ["dn_e"]
    assert kept_for(railroad.dispatcher, T3) is None
    assert kept_for(railroad.dispatcher, "yard_e") is None


def test_a_cancel_with_the_head_not_in_asks_for_the_move_back() -> None:
    """The request ends at the cancel, and the track told stays kept until
    `layout` takes the move back (difference 19)."""
    railroad = Railroad()
    railroad.request("r-1", "yard_w.B", "yard_e.A")

    railroad.deliver(CANCEL_WANTED, {"id": "r-1"})

    assert [t for t, _ in railroad.said if t.endswith("/withdraw_wanted")]
    assert railroad.cancelled() == ["r-1"]
    assert railroad.on() == ["yard_w", T1]

    railroad.deliver(MOVE_WITHDRAWN, {"train": TRAIN, "transit": T1, "into": "dn_w"})

    assert railroad.cancelled() == ["r-1"]
    assert railroad.on() == ["yard_w"]
    assert kept(railroad.dispatcher) == {"yard_w": TRAIN, "up_e": "express_2"}


@pytest.mark.parametrize("ending", ["dn_w.A", "dn_w.B"])
@pytest.mark.parametrize("strategy", STRATEGIES)
def test_a_cancel_with_the_head_in_and_the_tail_behind_retires_at_the_end(
    strategy: Strategy, ending: str
) -> None:
    railroad = Railroad(strategy)
    railroad.deliver(POWER, {"power": "draining"})
    railroad.deliver(POWER, {"power": ON})
    railroad.request("r-1", "yard_w.B", "yard_e.A")
    railroad.deliver(POWER, {"power": "draining"})
    railroad.read("yard_w.B")
    railroad.read("dn_w.A")
    said = len(railroad.said)

    railroad.deliver(CANCEL_WANTED, {"id": "r-1"})

    # The request ends at once, and the telling not ended is asked back
    # (difference 19).
    assert [t for t, _ in railroad.said[said:] if t.endswith("/withdraw_wanted")]
    assert railroad.cancelled() == ["r-1"]
    assert railroad.bus.last_values[ALLOCATION]["requests"] == []

    if ending == "dn_w.A":
        railroad.clear(ending)
        behind: list[str] = ["dn_w"]
        assert kept_for(railroad.dispatcher, "yard_w") is None
    else:
        railroad.read(ending)
        behind = ["yard_w", T1, "dn_w"]

    assert railroad.cancelled() == ["r-1"]
    assert railroad.on() == behind
    assert {r for r, by in kept(railroad.dispatcher).items() if by == TRAIN} == set(
        behind
    )


def test_a_cancel_with_nothing_outstanding_retires_at_once() -> None:
    railroad = Railroad()
    railroad.request("r-1", "yard_w.B", "yard_e.A")
    railroad.deliver(POWER, {"power": "draining"})
    railroad.read("yard_w.B")
    railroad.clear("yard_w.B")
    railroad.read("dn_w.A")
    railroad.clear("dn_w.A")

    railroad.deliver(CANCEL_WANTED, {"id": "r-1"})

    assert railroad.cancelled() == ["r-1"]
    assert {r for r, by in kept(railroad.dispatcher).items() if by == TRAIN} == {"dn_w"}


def adopted(rows: dict[str, Payload]) -> tuple[InProcessBus, Dispatcher]:
    """A dispatcher come back up on a bus holding `rows`."""
    layout, roster, scenario = load("crossover-yard/meet")
    bus = reported(retaining(rows), layout)
    dispatcher = Dispatcher(
        bus, layout, roster, placement(scenario.trains), Incremental(layout, DEFAULT_K)
    )
    bus.drain()
    return bus, dispatcher


PICTURE: dict[str, Any] = {
    "trains": {"freight_1": "dn_w", "express_2": "up_e"},
    "crossing": {},
    "kept": {
        "freight_1": {"pieces": [T1, "dn_w"], "told": 2},
        "express_2": {"pieces": ["up_e"], "told": 1},
    },
    "requests": [],
}


def test_a_restart_holds_and_publishes_what_the_picture_says_a_train_occupies() -> None:
    bus, dispatcher = adopted({ALLOCATION: PICTURE})

    state = dispatcher.state
    occupied = {train: occupied_by(dispatcher, train) for train in placed(dispatcher)}
    assert occupied == {"freight_1": [T1, "dn_w"], "express_2": ["up_e"]}
    assert kept(dispatcher) == {T1: TRAIN, "dn_w": TRAIN, "up_e": "express_2"}
    assert occupying(bus.last_values[ALLOCATION]) == occupied
    assert broken(state.table) == []


def test_a_restart_reads_the_field_an_entry_at_a_time() -> None:
    layout, roster, _ = load("crossover-yard/meet")
    """A train whose kept track cannot be read comes up in its block alone,
    and no other train does (the picture's new form)."""
    picture = {
        **PICTURE,
        "kept": {
            "freight_1": {"pieces": [T1, 42, "dn_w"], "told": 3},
            "express_2": {"pieces": ["up_e"], "told": 1},
        },
    }

    found: Adopted = restored(picture, layout, roster, {})

    assert found.pictured == {
        "freight_1": Pictured("dn_w", ("dn_w",), 1),
        "express_2": Pictured("up_e", ("up_e",), 1),
    }


def test_a_restart_gives_an_entry_to_the_train_that_took_it_first() -> None:
    """A pictured kept track that holds a piece another train already has
    comes up as the block alone (difference 15, rule 19)."""
    picture = {
        **PICTURE,
        "kept": {
            "freight_1": {"pieces": [T2, "dn_w"], "told": 2},
            "express_2": {"pieces": [T2, "up_e"], "told": 2},
        },
    }

    _, dispatcher = adopted({ALLOCATION: picture})

    assert kept(dispatcher) == {T2: TRAIN, "dn_w": TRAIN, "up_e": "express_2"}


def test_a_train_that_did_not_keep_its_place_adopts_none() -> None:
    layout, roster, _ = load("crossover-yard/meet")
    picture = {
        **PICTURE,
        "trains": {"express_2": "up_e", "freight_1": "up_e"},
        "kept": {
            "freight_1": {"pieces": [T1, "up_e"], "told": 2},
            "express_2": {"pieces": ["up_e"], "told": 1},
        },
    }

    found = restored(picture, layout, roster, {"express_2": "up_e", TRAIN: "yard_w"})

    assert found.pictured[TRAIN] == Pictured("yard_w", ("yard_w",), 1)


def test_moving_runs_from_the_grant_to_the_end_of_the_move() -> None:
    railroad = Railroad()
    assert railroad.moving() is False

    railroad.request("r-1", "yard_w.B", "dn_w.A")
    assert railroad.moving() is True

    railroad.read("yard_w.B")
    railroad.read("dn_w.A")
    assert crossings(railroad.dispatcher) == {}
    assert railroad.moving() is True

    railroad.clear("dn_w.A")
    assert railroad.moving() is False


def test_moving_goes_false_at_the_far_sensor() -> None:
    railroad = Railroad()
    railroad.request("r-1", "yard_w.B", "dn_w.A")
    railroad.read("yard_w.B")
    railroad.read("dn_w.A")

    railroad.read("dn_w.B")

    assert railroad.moving() is False


def test_moving_with_one_sensor_listed_and_with_both() -> None:
    railroad = Railroad()
    railroad.request("r-1", "yard_w.B", "dn_w.A")

    railroad.lists("dn_w.A")
    assert railroad.moving() is True

    railroad.lists("dn_w.A", "dn_w.B")
    assert railroad.moving() is False


def steps() -> list[Callable[[Railroad], None]]:
    """Every state a reading leaves, for `broken`."""
    return [
        lambda r: r.request("r-1", "yard_w.B", "yard_e.A"),
        lambda r: r.read("yard_w.B"),
        lambda r: r.clear("yard_w.B"),
        lambda r: r.read("dn_w.A"),
        lambda r: r.read("dn_w.B"),
        lambda r: r.clear("dn_w.A"),
        lambda r: r.clear("dn_w.B"),
        lambda r: r.read("dn_e.A"),
        lambda r: r.clear("dn_e.A"),
    ]


def test_the_lock_table_breaks_no_rule_along_a_move() -> None:
    railroad = Railroad()
    for step in steps():
        step(railroad)  # `Railroad.deliver` asserts it
    assert broken(railroad.state.table) == []
