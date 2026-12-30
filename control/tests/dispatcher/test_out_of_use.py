"""A block with an unknown sensor is out of use (#1152, GLOSSARY.md).

A block whose sensor has stopped reporting is treated as if it did not exist:
no train is sent into it or out of it and the rest of the railroad runs. A train
already on a route through it waits at its signal, and when the sensor returns
the block is back in use with no press. A request is sent around a disputed
block with no train in it, or waits for it, in the same way (difference 8 of
docs/dispatcher/RULES.md).

Driven at the bus where a request's fate is the question, on a live railroad
under each locking discipline, `state/unknown_sensors` published as `layout`
publishes it. Both railroads have the shape a case needs: `single-track-meet` has
one way through `w_main` and `e_main` and two round its loops, and
`crossover-yard` has parallel tracks for a train on free track.
"""

from collections.abc import Callable, Iterable
from dataclasses import replace
from typing import cast

import pytest
from bus.bus import Payload
from bus.clock import Clock
from bus.inventory import DRAINING, ON, Aspect, Refusal

from tc49.bench.runner import Assembly, assemble_live
from tc49.dispatcher import Dispatcher
from tc49.dispatcher.dispatch import State
from tc49.dispatcher.rules import (
    Route,
    Table,
    aspects,
    keeping,
    launching,
    placing,
)
from tc49.lib.layout import Layout, transit_ends
from tc49.lib.scenario import TrainSpec
from tc49.store import AssetStore
from tests.dispatcher.test_power import Reordering
from tests.harness import (
    ASSETS,
    actives,
    leaves,
    movings,
    out_of_use,
    power,
    press,
    retaining,
    settled,
    stock,
    ticks,
)
from tests.kept_track import crossings, kept_for, placed_in

UNKNOWN_SENSORS = "tc49/layout/state/unknown_sensors"
SET = "tc49/layout/state/set"
REQUEST_WANTED = "tc49/schedule/request_wanted"
PLACEMENT_WANTED = "tc49/dispatch/placement_wanted"
CANCEL_WANTED = "tc49/dispatch/cancel_wanted"
ALLOCATION = "tc49/dispatch/state/allocation"
MEET = "single-track-meet"
YARD = "crossover-yard"

WEST_1_TO_EAST_1 = Route(
    ("west_1", "w_main", "loop_up", "e_main", "east_1"),
    (
        "west_throat.from_1",
        "west_switch.to_up",
        "east_switch.from_up",
        "east_throat.to_1",
    ),
)
W_MAIN_TO_EAST_1 = Route(WEST_1_TO_EAST_1.blocks[1:], WEST_1_TO_EAST_1.transits[1:])
"""Two routes on `single-track-meet`."""


def drawing(name: str) -> Layout:
    layout = AssetStore(ASSETS).get(name)
    assert isinstance(layout, Layout)
    return layout


def railroad(name: str, **at: tuple[str, str]) -> Assembly:
    """`name` with each train of 600 stood at a `(block, facing)`, power on."""
    return assemble_live(
        drawing(name),
        stock(**{train: 600 for train in at}),
        {train: TrainSpec(*spec) for train, spec in at.items()},
    )


def runner_in_the_west() -> Assembly:
    return railroad(MEET, runner=("west_1", "A-to-B"))


def row(*sensors: str) -> Payload:
    return {
        "sensors": [
            {"sensor": sensor, "reason": "no report for 10 s", "reported": True}
            for sensor in sensors
        ]
    }


def lists(assembly: Assembly, *sensors: str) -> None:
    press(assembly, UNKNOWN_SENSORS, row(*sensors))


def wants(assembly: Assembly, train: str, *dest: str, via: str | None = None) -> None:
    """A request to `dest`, by way of the end `via` where it is given."""
    payload: Payload = {"train": train, "dest": list(dest)}
    if via is not None:
        payload["via"] = [[via]]
    press(assembly, REQUEST_WANTED, payload)


def routes(assembly: Assembly) -> list[list[str]]:
    return [
        cast(list[str], chosen["route"]) for chosen in leaves(assembly, "route_chosen")
    ]


def entered(assembly: Assembly, train: str) -> list[str]:
    """The blocks `train` was told into, in order."""
    return [
        cast(str, granted["into"])
        for granted in leaves(assembly, "move_granted")
        if granted["train"] == train
    ]


def stands_in(assembly: Assembly, train: str) -> str:
    return assembly.bus.last_values[ALLOCATION]["trains"][train]


def last_refusal(assembly: Assembly) -> tuple[object, object]:
    refused = leaves(assembly, "grant_refused")[-1]
    return refused["reason"], refused["obstacles"]


def held(block: str, holder: str = "") -> tuple[object, object]:
    return Refusal.HELD, [{"resource": block, "holder": holder}]


# -- no grant in, and no route through ---------------------------------------


def reads_occupied(assembly: Assembly, sensor: str) -> None:
    press(assembly, *settled(sensor))


def reads_clear(assembly: Assembly, sensor: str) -> None:
    press(assembly, *settled(sensor, False))


def reports_again(assembly: Assembly, sensor: str) -> None:
    lists(assembly)


Failure = Callable[[Assembly, str], None]
FAILURES = ["unknown", "disputed"]


@pytest.mark.parametrize("fails", [lists, reads_occupied], ids=FAILURES)
def test_a_train_is_sent_around_the_block(fails: Failure) -> None:
    assembly = runner_in_the_west()
    fails(assembly, "loop_dn.A")
    wants(assembly, "runner", "east_1.A")
    ticks(assembly, 30)

    assert entered(assembly, "runner") == ["w_main", "loop_up", "e_main", "east_1"]


@pytest.mark.parametrize(
    ("fails", "recovers"),
    [(lists, reports_again), (reads_occupied, reads_clear)],
    ids=FAILURES,
)
def test_a_request_whose_only_way_crosses_the_block_waits_for_it(
    fails: Failure, recovers: Failure
) -> None:
    """It is not rejected `unreachable`: it waits `held`, naming the block and
    no holder. The block coming back is the whole of what sends the train."""
    assembly = runner_in_the_west()
    fails(assembly, "w_main.B")
    wants(assembly, "runner", "east_1.A")
    ticks(assembly, 5)

    assert leaves(assembly, "request_rejected") == []
    assert entered(assembly, "runner") == []
    assert last_refusal(assembly) == held("w_main")

    recovers(assembly, "w_main.B")
    ticks(assembly, 30)

    assert stands_in(assembly, "runner") == "east_1"


def test_a_request_whose_destination_is_the_block_waits_the_same_way() -> None:
    """It runs to the passing loop and waits there for the leg into the
    block."""
    assembly = runner_in_the_west()
    lists(assembly, "east_1.B")
    wants(assembly, "runner", "east_1.A")
    ticks(assembly, 30)

    assert routes(assembly)[-1][-1] == "loop_dn"
    assert stands_in(assembly, "runner") == "loop_dn"
    assert leaves(assembly, "request_rejected") == []
    assert last_refusal(assembly) == held("east_1")

    lists(assembly)

    assert routes(assembly)[-1][-1] == "east_1"


def test_with_every_route_barred_the_first_route_names_the_block() -> None:
    """Both loops listed: the refusal names the first such block on the route
    the unfiltered search puts first, and there is one obstacle."""
    assembly = runner_in_the_west()
    lists(assembly, "loop_dn.A", "loop_up.B")
    wants(assembly, "runner", "east_1.A")

    assert last_refusal(assembly) == held("loop_dn")


# -- no grant out ------------------------------------------------------------


@pytest.mark.parametrize("sensor", ["w_main.B", "w_main.A"])
def test_an_idle_train_standing_in_the_block_launches_nothing(sensor: str) -> None:
    """And a person may still place it elsewhere. The sensor `unknown` is
    the one it leaves by, or the one behind it (rule 5)."""
    assembly = railroad(MEET, runner=("w_main", "A-to-B"))
    lists(assembly, sensor)
    wants(assembly, "runner", "east_1.A")

    assert routes(assembly) == []
    assert leaves(assembly, "request_rejected") == []
    assert last_refusal(assembly) == held("w_main")

    press(assembly, PLACEMENT_WANTED, {"train": "runner", "block": "loop_up"})

    assert leaves(assembly, "placement_refused") == []
    assert placed_in(assembly.dispatcher, "runner") == "loop_up"


def stopped_in_dn_w() -> Assembly:
    """`runner`, on its way from `yard_w` to `dn_e`, brought to a stand in
    `dn_w` by a drain, and `other` in `up_w`."""
    assembly = railroad(YARD, runner=("yard_w", "A-to-B"), other=("up_w", "A-to-B"))
    wants(assembly, "runner", "dn_e.A")
    press(assembly, *power(DRAINING))
    ticks(assembly, 8)
    assert entered(assembly, "runner") == ["dn_w"]
    return assembly


@pytest.mark.parametrize("sensor", ["dn_w.B", "dn_w.A"])
def test_a_train_on_its_way_standing_in_the_block_is_told_nothing(sensor: str) -> None:
    """The sensor `unknown` is the one it leaves by, or the one behind it
    (rule 5)."""
    assembly = stopped_in_dn_w()
    lists(assembly, sensor)
    press(assembly, *power(ON))
    ticks(assembly, 8)

    assert entered(assembly, "runner") == ["dn_w"]
    assert last_refusal(assembly) == held("dn_w")

    lists(assembly)
    ticks(assembly, 20)

    assert stands_in(assembly, "runner") == "dn_e"


def test_a_train_the_block_stops_does_not_stop_the_others() -> None:
    """`runner` cannot finish while `dn_e` is out of use. `other` needs none of
    its track."""
    assembly = stopped_in_dn_w()
    lists(assembly, "dn_e.B")
    press(assembly, *power(ON))
    wants(assembly, "other", "up_e.A")
    ticks(assembly, 20)

    assert stands_in(assembly, "other") == "up_e"
    assert stands_in(assembly, "runner") == "dn_w"


def test_a_committed_train_waits_with_its_route_and_others_run() -> None:
    """No reroute, and the train elsewhere is granted. The sensor returning
    carries the waiting train on with no press."""
    assembly = railroad(YARD, runner=("yard_w", "A-to-B"), other=("up_e", "B-to-A"))
    wants(assembly, "runner", "yard_e.A", via="dn_w.A")
    state = assembly.dispatcher.state
    route = actives(state)["runner"].route
    assert route.blocks == ("yard_w", "dn_w", "dn_e")

    lists(assembly, "dn_e.B")
    ticks(assembly, 8)

    assert actives(state)["runner"].route == route
    assert placed_in(assembly.dispatcher, "runner") == "dn_w"
    assert kept_for(assembly.dispatcher, "dn_w") == "runner"
    assert not crossings(assembly.dispatcher)
    assert assembly.dispatcher.requests[0].refused is not None

    wants(assembly, "other", "up_w.B")
    ticks(assembly, 8)

    assert any(chosen[-1] == "up_w" for chosen in routes(assembly))
    assert placed_in(assembly.dispatcher, "other") == "up_w"
    assert actives(state)["runner"].route == route

    lists(assembly)
    ticks(assembly, 12)

    assert placed_in(assembly.dispatcher, "runner") == "yard_e"
    assert "runner" not in actives(state)


def test_a_person_can_cancel_the_request_of_a_train_waiting_for_the_block() -> None:
    assembly = railroad(YARD, runner=("yard_w", "A-to-B"))
    wants(assembly, "runner", "yard_e.A", via="dn_e.A")
    lists(assembly, "dn_e.B")
    ticks(assembly, 8)
    request = assembly.dispatcher.requests[0]
    assert "runner" in actives(assembly.dispatcher.state)

    press(assembly, CANCEL_WANTED, {"id": request.id})

    assert [end["id"] for end in leaves(assembly, "request_cancelled")] == [request.id]
    assert "runner" not in actives(assembly.dispatcher.state)


# -- signals -----------------------------------------------------------------


def shown_along(route: Route, state: State) -> list[str]:
    """The aspect at the exit of each block of `route` but its last."""
    shown = aspects(state.table, state.power, frozenset())
    ends = [
        transit_ends(state.layout, block, transit)
        for block, transit in zip(route.blocks, route.transits)
    ]
    return [shown[end[0]] for end in ends if end is not None]


def held_all_along(layout: Layout, route: Route, listed: Iterable[str]) -> State:
    """`runner` standing at the head of `route`, its whole route kept and every
    transit set, with `listed` the sensors `unknown`."""
    table = Table(layout, set_transits=frozenset(route.transits))
    table, _ = placing(table, "runner", route.blocks[0])
    table, _ = launching(table, "runner", "runner-1", route, whole=True)
    for piece in route.crossing_order():
        table, _ = keeping(table, "runner", piece)
    table = replace(table, unknown_sensors=frozenset(listed))
    return State(layout, {"runner": 600}, table, power=ON)


def test_a_signal_at_the_entry_to_the_block_shows_stop() -> None:
    layout = drawing(MEET)
    route = WEST_1_TO_EAST_1

    assert (
        shown_along(route, held_all_along(layout, route, ["w_main.A"]))
        == [Aspect.STOP] * 4
    )


def test_a_block_out_of_use_anywhere_on_the_kept_route_stops_every_signal() -> None:
    """Rule 5: the train is told nothing while a block kept for it is out of
    use."""
    layout = drawing(MEET)
    route = WEST_1_TO_EAST_1

    assert shown_along(route, held_all_along(layout, route, [])) == [
        Aspect.CLEAR,
        Aspect.CLEAR,
        Aspect.CLEAR,
        Aspect.CAUTION,
    ]
    for sensor in ("e_main.A", "loop_up.B"):
        assert (
            shown_along(route, held_all_along(layout, route, [sensor]))
            == [Aspect.STOP] * 4
        )


def test_a_signal_over_a_train_that_will_not_be_let_out_shows_stop() -> None:
    """The aspect answers whether a train may leave by that end (ADR-0093), and
    out of a block out of use none may."""
    layout = drawing(MEET)
    route = W_MAIN_TO_EAST_1

    assert (
        shown_along(route, held_all_along(layout, route, ["w_main.B"]))
        == [Aspect.STOP] * 3
    )


# -- state/moving ------------------------------------------------------------


def crossing_into_dn_w() -> Assembly:
    """freight granted its move into `dn_w`, which it enters by `dn_w.A`."""
    assembly = railroad(YARD, freight=("yard_w", "A-to-B"))
    wants(assembly, "freight", "yard_e.A")
    assert movings(assembly) == [False, True]
    assert crossings(assembly.dispatcher)
    return assembly


def test_a_crossing_with_both_sensors_listed_is_not_moving() -> None:
    """`layout` has stopped that train, so a person's off press can finish its
    drain, and the crossing goes on being one."""
    assembly = crossing_into_dn_w()
    press(assembly, *power(DRAINING))
    lists(assembly, "dn_w.A", "dn_w.B")

    assert movings(assembly) == [False, True, False]
    assert crossings(assembly.dispatcher) == {"freight": "west_ladder.to_dn"}


def test_a_crossing_with_only_its_far_sensor_listed_still_moves() -> None:
    assembly = crossing_into_dn_w()
    lists(assembly, "dn_w.B")

    assert movings(assembly) == [False, True]


def test_a_sensor_returning_moves_it_again() -> None:
    assembly = crossing_into_dn_w()
    lists(assembly, "dn_w.A", "dn_w.B")
    lists(assembly, "dn_w.B")

    assert movings(assembly) == [False, True, False, True]


# -- the row ----------------------------------------------------------------


def test_a_list_that_has_not_changed_sweeps_nothing() -> None:
    """A `sensors: []` is no row at all: the bench's fixed scenarios go on
    running the same, and a sweep there would stamp admissions differently. A
    sweep is seen by what a waiting request says each time one runs."""
    assembly = runner_in_the_west()
    lists(assembly)
    lists(assembly, "e_main.B")
    wants(assembly, "runner", "east_1.A")
    ticks(assembly, 30)
    refusals = len(leaves(assembly, "grant_refused"))

    lists(assembly, "e_main.B")
    assert len(leaves(assembly, "grant_refused")) == refusals

    lists(assembly, "e_main.A", "e_main.B")
    assert len(leaves(assembly, "grant_refused")) == refusals + 1


def test_a_set_row_that_has_not_changed_sweeps_nothing() -> None:
    """The same `state/set` row again changes nothing, so no sweep runs: the
    waiting request says nothing more."""
    assembly = runner_in_the_west()
    lists(assembly, "e_main.B")
    wants(assembly, "runner", "east_1.A")
    refusals = len(leaves(assembly, "grant_refused"))

    press(assembly, SET, assembly.bus.last_values[SET])

    assert len(leaves(assembly, "grant_refused")) == refusals


@pytest.mark.parametrize("unreadable", [{}, {"sensors": None}, {"sensors": 7}])
def test_an_unreadable_row_is_dropped_and_the_last_value_stands(
    unreadable: Payload,
) -> None:
    assembly = runner_in_the_west()
    lists(assembly, "e_main.A")
    press(assembly, UNKNOWN_SENSORS, unreadable)

    assert out_of_use(assembly.dispatcher.state) == {"e_main"}


def test_either_sensor_takes_its_block_out_of_use() -> None:
    assembly = runner_in_the_west()
    lists(assembly, "e_main.A", "w_main.B", "w_main.A")

    assert out_of_use(assembly.dispatcher.state) == {"e_main", "w_main"}


def test_a_row_the_bus_already_holds_counts_from_the_first_event() -> None:
    """Read where the power is, in the constructor: a request arriving before
    the drain that delivers the subscription is not sent into the block."""
    layout = drawing(MEET)
    bus = retaining({UNKNOWN_SENSORS: row("w_main.A")})
    dispatcher = Dispatcher(bus, layout, stock(), {})

    assert out_of_use(dispatcher.state) == {"w_main"}


def test_a_stale_row_loses_to_the_later_one() -> None:
    """A state topic like the power, and a pair delivered backwards (#240)
    would otherwise leave a block out of use that has come back, or the other
    way about."""
    clock = Clock()
    layout = drawing(MEET)
    bus = Reordering(clock, UNKNOWN_SENSORS)
    dispatcher = Dispatcher(bus, layout, stock(), {})

    clock.advance(10.0)
    bus.publish(UNKNOWN_SENSORS, row("e_main.A"))
    clock.advance(20.0)
    bus.publish(UNKNOWN_SENSORS, row("w_main.A"))
    bus.drain()

    assert out_of_use(dispatcher.state) == {"w_main"}


# -- placing is untouched ----------------------------------------------------


def test_a_placement_on_the_block_is_accepted() -> None:
    assembly = railroad(MEET, runner=("west_1", "A-to-B"))
    lists(assembly, "loop_up.A")
    press(assembly, PLACEMENT_WANTED, {"train": "runner", "block": "loop_up"})

    assert leaves(assembly, "placement_refused") == []
    assert placed_in(assembly.dispatcher, "runner") == "loop_up"
