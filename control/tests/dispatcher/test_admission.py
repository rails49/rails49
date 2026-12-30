"""Admission as the sole payload authority (ADR-0034, #107).

Anything at all can arrive on the topic requests are written to — the file
scheduler is one publisher, and after the relay is deleted nothing stands in
front of the dispatcher anyway. It therefore never raises on a bus payload:
what it can address it answers, what it cannot it drops to the trace, and the
railroad keeps ticking either way. A browser no longer reaches it: the panel
writes gestures and the scheduler composes (ADR-0036), which hardens the path
rather than replacing this.

Driven at the bus: `publish(REQUESTS, payload)` and nothing else.
"""

from collections.abc import Callable
from typing import cast

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock

from tc49.bench.runner import Assembly, assemble_live, placement
from tc49.dispatcher import Dispatcher
from tc49.lib.layout import Layout
from tc49.lib.roster import Colour, Roster, Train
from tc49.lib.scenario import Scenario, TrainSpec
from tests.harness import events, load, press, stock, train

REQUESTS = "tc49/dispatch/request_submitted"
PLACEMENT_WANTED = "tc49/dispatch/placement_wanted"
SETTINGS_WANTED = "tc49/layout/settings_wanted"
CANCEL_WANTED = "tc49/dispatch/cancel_wanted"

GOOD: Payload = {
    "id": "freight_1-1",
    "train": "freight_1",
    "depart": "yard_w.B",
    "dest": ["yard_e.A"],
}

# The shapes that used to end a live session, one of each (#107).
UNREADABLE: list[Payload] = [
    {**GOOD, "id": "bad-1", "train": "ghost"},  # a train the session lacks
    {**GOOD, "id": "bad-2", "dest": ["siding_9.A"]},  # a block the layout lacks
    {"id": "bad-3", "train": "freight_1", "dest": ["yard_e.A"]},  # no depart
    {**GOOD, "id": "bad-4", "dest": "yard_e.A"},  # dest a string, not ends
]


@pytest.fixture
def assembly() -> Assembly:
    layout, roster, scenario = load("crossover-yard/meet")
    return assemble_live(layout, roster, scenario.trains)


def submit(assembly: Assembly, payload: Payload) -> None:
    """A request as a publisher puts it on the bus, unchanged."""
    assembly.bus.publish(REQUESTS, payload)
    assembly.bus.drain()


def tick_until(assembly: Assembly, done: Callable[[], bool], limit: int = 50) -> None:
    """Run the live loop, no waiting, until `done` or the tick limit. The
    period outlasts every delay, so each turn reaches the next scheduled
    sensor event."""
    ticks = 0

    def stop() -> bool:
        nonlocal ticks
        ticks += 1
        return done() or ticks > limit

    assembly.simulator.run_live(3600.0, sleep=lambda _: None, stop=stop)


def reason(assembly: Assembly, rid: str) -> str:
    [rejected] = events(assembly.trace, "request_rejected", rid=rid)
    return cast(str, rejected["reason"])


def test_a_train_the_session_does_not_have_is_answered(assembly: Assembly) -> None:
    """Which trains are in the run is a fact only the dispatcher holds, so
    the answer is its own word rather than a crash off the roster."""
    submit(assembly, {**GOOD, "train": "ghost"})
    assert reason(assembly, "freight_1-1") == "unknown_train"


def test_an_arrival_block_the_layout_does_not_have_is_answered(
    assembly: Assembly,
) -> None:
    submit(assembly, {**GOOD, "dest": ["yard_e.A", "siding_9.A"]})
    assert reason(assembly, "freight_1-1") == "unknown_block"


def test_a_departure_block_the_layout_does_not_have_is_answered(
    assembly: Assembly,
) -> None:
    """Not `wrong_origin`: the train is not standing there, but neither is
    anything else — the request names track that does not exist."""
    submit(assembly, {**GOOD, "depart": "siding_9.B"})
    assert reason(assembly, "freight_1-1") == "unknown_block"


def test_a_payload_that_is_not_a_request_is_answered_malformed(
    assembly: Assembly,
) -> None:
    """A readable id and nothing else readable: the one structural reason,
    for a frame that can be addressed but not read."""
    payloads = {
        "bad-1": {"id": "bad-1"},  # the id and nothing else
        "bad-2": {**GOOD, "id": "bad-2", "depart": None},  # no departure end
        "bad-3": {**GOOD, "id": "bad-3", "dest": "yard_e.A"},  # a string, not ends
        "bad-4": {**GOOD, "id": "bad-4", "dest": ["yard_e.A", 7]},  # not all ends
    }
    for rid, payload in payloads.items():
        submit(assembly, cast(Payload, payload))
        assert reason(assembly, rid) == "malformed", payload


def test_a_via_that_is_not_a_list_of_lists_of_ends_is_answered_malformed(
    assembly: Assembly,
) -> None:
    payloads = {
        "bad-1": {**GOOD, "id": "bad-1", "via": "up_w.A"},  # a string
        "bad-2": {**GOOD, "id": "bad-2", "via": ["up_w.A"]},  # a list of strings
        "bad-3": {**GOOD, "id": "bad-3", "via": [["up_w.A"], []]},  # an empty via
        "bad-4": {**GOOD, "id": "bad-4", "via": [["up_w.A", 7]]},  # not all ends
    }
    for rid, payload in payloads.items():
        submit(assembly, cast(Payload, payload))
        assert reason(assembly, rid) == "malformed", payload


def test_a_via_block_the_layout_does_not_have_is_answered(
    assembly: Assembly,
) -> None:
    submit(assembly, {**GOOD, "via": [["up_w.A"], ["siding_9.A"]]})
    assert reason(assembly, "freight_1-1") == "unknown_block"


def test_a_request_with_a_via_is_admitted(assembly: Assembly) -> None:
    submit(assembly, {**GOOD, "via": [["up_w.A"]]})

    assert events(assembly.trace, "request_admitted", rid="freight_1-1")
    assert not events(assembly.trace, "request_rejected", rid="freight_1-1")


def test_request_admitted_and_the_allocation_carry_the_via(
    assembly: Assembly,
) -> None:
    """As submitted, and `[]` for a request with none."""
    submit(assembly, {**GOOD, "via": [["up_w.A", "dn_w.A"]]})
    submit(
        assembly,
        {
            "id": "express_2-1",
            "train": "express_2",
            "depart": "up_e.A",
            "dest": ["up_w.B"],
        },
    )

    [admitted] = events(assembly.trace, "request_admitted", rid="freight_1-1")
    [plain] = events(assembly.trace, "request_admitted", rid="express_2-1")
    assert admitted["via"] == [["up_w.A", "dn_w.A"]]
    assert plain["via"] == []
    picture = assembly.bus.last_values["tc49/dispatch/state/allocation"]
    vias = {request["id"]: request["via"] for request in picture["requests"]}
    assert vias == {"freight_1-1": [["up_w.A", "dn_w.A"]], "express_2-1": []}


def station(**stood: TrainSpec) -> Assembly:
    """`t`, 500 long, standing in `home` nose to `home.B`, with the trains
    `stood` places beside it, each 500 long, on a loop of
    `home`, `east`, one of the station tracks `s1`, `s2` and `short` (300
    long), then `west` and back into `home`. `yard` is a terminal block off
    `east.B`, entered by `yard.A`. `neck` is off `east.B` too, entered by
    `neck.A`, and leads into `stub`, a terminal block."""
    layout = Layout.from_document(
        {
            "layout": "station",
            "blocks": {
                **{
                    block: {"length": 1000}
                    for block in (
                        *("home", "east", "s1", "s2", "west", "yard"),
                        *("neck", "stub"),
                    )
                },
                "short": {"length": 300},
            },
            "connections": {
                "he": {"transits": {"t": ["home.B", "east.A"]}},
                "ej": {
                    "transits": {
                        track: ["east.B", f"{track}.A"]
                        for track in ("s1", "s2", "short", "yard", "neck")
                    }
                },
                "wj": {
                    "transits": {
                        track: [f"{track}.B", "west.A"]
                        for track in ("s1", "s2", "short")
                    }
                },
                "wh": {"transits": {"t": ["west.B", "home.A"]}},
                "ns": {"transits": {"t": ["neck.B", "stub.A"]}},
            },
        }
    )
    trains = {"t": TrainSpec("home", "A-to-B"), **stood}
    return assemble_live(layout, stock(**dict.fromkeys(trains, 500)), trains)


def submit_t(
    assembly: Assembly, rid: str, *via: list[str], dest: tuple[str, ...] = ("west.A",)
) -> None:
    """`t`'s request `rid`, departing by `home.B`, through `via`."""
    submit(
        assembly,
        {
            "id": rid,
            "train": "t",
            "depart": "home.B",
            "dest": list(dest),
            "via": list(via),
        },
    )


def admitted(assembly: Assembly, rid: str) -> dict[str, object]:
    [answer] = events(assembly.trace, "request_admitted", rid=rid)
    return answer


def test_a_via_end_in_a_block_the_train_does_not_fit_is_pruned() -> None:
    """Pruned `no_fit`, carrying the via's index; with `short_blocks` the
    same request has nothing pruned."""
    assembly = station()

    submit_t(assembly, "t-1", ["s1.A", "short.A"])
    press(assembly, SETTINGS_WANTED, {"short_blocks": True})
    submit_t(assembly, "t-2", ["s1.A", "short.A"])

    first = admitted(assembly, "t-1")
    assert first["via"] == [["s1.A"]]
    assert first["pruned"] == [{"end": "short.A", "reason": "no_fit", "via": 0}]
    second = admitted(assembly, "t-2")
    assert second["via"] == [["s1.A", "short.A"]]
    assert second["pruned"] == []
    picture = assembly.bus.last_values["tc49/dispatch/state/allocation"]
    vias = {request["id"]: request["via"] for request in picture["requests"]}
    assert vias == {"t-1": [["s1.A"]], "t-2": [["s1.A", "short.A"]]}


@pytest.mark.parametrize(
    ("end", "cause"),
    [("yard.B", "no_entry"), ("s2.B", "unreachable")],
)
def test_a_via_end_nothing_connects_at_or_no_route_goes_through_is_pruned(
    end: str, cause: str
) -> None:
    """`yard.B` is the buffer end; `s2.B` would be entered against the one
    way a train goes round the loop."""
    assembly = station()

    submit_t(assembly, "t-1", ["s1.A", end])

    answer = admitted(assembly, "t-1")
    assert answer["via"] == [["s1.A"]]
    assert answer["pruned"] == [{"end": end, "reason": cause, "via": 0}]


@pytest.mark.parametrize("via", ["yard.A", "neck.A"])
def test_a_via_a_train_cannot_go_on_from_rejects_the_request(via: str) -> None:
    """Entered by `yard.A`, the via is left by `yard.B`, the buffer. Beyond
    `neck.B` lies only `stub`. `home.B` is reached from either only by the end
    the train came in by."""
    assembly = station()

    submit_t(assembly, "t-1", [via], dest=("home.B",))

    assert reason(assembly, "t-1") == "unreachable"


def test_a_second_vias_pruned_end_carries_its_index_and_an_arrival_end_none() -> None:
    assembly = station()

    submit_t(assembly, "t-1", ["s1.A"], ["s2.A", "short.A"], dest=("west.A", "yard.B"))

    answer = admitted(assembly, "t-1")
    assert answer["via"] == [["s1.A"], ["s2.A"]]
    assert answer["pruned"] == [
        {"end": "yard.B", "reason": "no_entry"},
        {"end": "short.A", "reason": "no_fit", "via": 1},
    ]


@pytest.mark.parametrize(
    ("via", "cause"),
    [
        (["short.A", "yard.B"], "no_fit"),
        (["yard.B"], "no_entry"),
        (["s2.B"], "unreachable"),
    ],
)
def test_a_via_left_with_no_end_rejects_the_request(via: list[str], cause: str) -> None:
    """As a request left with no arrival end is rejected: `no_fit` where any
    end did not fit, otherwise `no_entry`, and `unreachable` where no whole
    route goes through any end."""
    assembly = station()

    submit_t(assembly, "t-1", ["s1.A"], via)

    assert reason(assembly, "t-1") == cause
    assert events(assembly.trace, "request_admitted", rid="t-1") == []


def test_behind_a_pending_request_a_via_is_judged_at_the_first_start_attempt() -> None:
    """`u` stands in `east`, so `t-1` waits. Its train's next request is
    admitted with its via whole, though no route leaves `yard`; once `t-1` is
    cancelled, `t-2`'s first start attempt rejects it `unreachable`."""
    assembly = station(u=TrainSpec("east", "A-to-B"))

    submit_t(assembly, "t-1", dest=("s1.A",))
    submit_t(assembly, "t-2", ["yard.A"])

    assert events(assembly.trace, "grant_refused", rid="t-1")
    answer = admitted(assembly, "t-2")
    assert answer["via"] == [["yard.A"]]
    assert answer["pruned"] == []

    press(assembly, CANCEL_WANTED, {"id": "t-1"})

    assert reason(assembly, "t-2") == "unreachable"
    assert events(assembly.trace, "route_chosen", rid="t-2") == []


def test_a_payload_with_no_readable_id_publishes_nothing(assembly: Assembly) -> None:
    """Every rejection is addressed by id, and a broadcast one that names no
    request is uncorrelatable by construction (ADR-0034)."""
    assembly.bus.drain()  # the startup cascade, so what follows is the answer
    before = len(events(assembly.trace))
    submit(assembly, {"train": "freight_1", "depart": "yard_w.B", "dest": ["yard_e.A"]})
    submit(assembly, {"id": None, "train": "freight_1", "dest": ["yard_e.A"]})
    assert events(assembly.trace, "request_rejected") == []
    assert len(events(assembly.trace)) == before + 2  # the two frames, no answer


def test_a_payload_that_is_not_an_object_at_all_is_dropped() -> None:
    """Read rather than trusted, to the bottom: nothing in admission
    subscripts a payload it has not read first. Driven without the trace tap,
    which holds the apps to the inventory and would refuse this line — an
    honest publisher cannot produce it, and the one that can is a client, on
    the topic the tap records verbatim."""
    layout, roster, scenario = load("crossover-yard/meet")
    bus = InProcessBus(Clock())
    seen: list[Payload] = []
    bus.subscribe("tc49/dispatch/request_rejected", lambda _, p: seen.append(p))
    Dispatcher(bus, layout, roster, placement(scenario.trains))
    bus.publish(REQUESTS, cast(Payload, "freight_1 to yard_e"))
    bus.drain()
    assert seen == []


def test_the_session_survives_every_unreadable_payload(assembly: Assembly) -> None:
    """The whole of #107 in one run: each shape in turn, then an honest
    request that runs to completion — the railroad ticked through all of it."""
    for payload in UNREADABLE:
        submit(assembly, payload)
    submit(assembly, GOOD)
    tick_until(
        assembly,
        lambda: bool(events(assembly.trace, "request_completed", rid="freight_1-1")),
    )
    assert events(assembly.trace, "request_completed", rid="freight_1-1")


def test_a_request_for_a_train_off_the_layout_is_answered() -> None:
    """A known train that stands nowhere has no origin to depart from, so the
    request is answered rather than indexed for (ADR-0039, #175).

    Adoption takes the picture a train at a time (#164), so a train whose
    picture block *and* whose starting block are both taken comes up off the
    layout. That is the first state in which a known train has no block, and
    every launch lookup reads `block_of` expecting one — so without this the
    answer is a `KeyError` on a payload a browser can send, which is the one
    thing this module exists to rule out.

    `leviathan` was added to the roster since the picture was taken and
    stands where the picture left `freight_1`; `railcar_3` sits in
    `freight_1`'s own starting block.
    """
    kept: dict[str, Payload] = {
        "tc49/dispatch/state/allocation": {
            "trains": {"freight_1": "dn_e", "railcar_3": "yard_w"},
            "crossing": {},
            "kept": {},
            "requests": [],
        }
    }
    layout, _roster, _ = load("crossover-yard/meet")
    scenario = Scenario(
        name="unplaced",
        layout="crossover-yard",
        trains={
            "freight_1": TrainSpec("yard_w", "A-to-B"),
            "railcar_3": TrainSpec("dn_w", "B-to-A"),
            "leviathan": TrainSpec("dn_e", "B-to-A"),
        },
        requests=(),
    )
    assembly = assemble_live(
        layout,
        stock(freight_1=1100, railcar_3=600, leviathan=2000),
        scenario.trains,
        retained=kept,
    )
    assembly.bus.drain()

    submit(assembly, GOOD)

    assert reason(assembly, "freight_1-1") == "no_origin"


def test_a_request_for_a_train_a_restart_left_crossing_is_answered() -> None:
    """A restart keeps the crossing hint and no request (#123): the train may
    stand anywhere on that transit, so by sensors a request for it is
    answered `crossing` and nothing is granted. A placement ends the entry,
    and a request after it is admitted and granted (#1326)."""
    kept: dict[str, Payload] = {
        "tc49/dispatch/state/allocation": {
            "trains": {"freight_1": "yard_w", "leviathan": "dn_e"},
            "crossing": {"freight_1": "west_ladder.to_dn"},
            "kept": {
                "freight_1": {
                    "pieces": ["yard_w", "west_ladder.to_dn", "dn_w"],
                    "told": 3,
                }
            },
            "requests": [],
        }
    }
    layout, _roster, _ = load("crossover-yard/meet")
    assembly = assemble_live(
        layout,
        stock(freight_1=1100, leviathan=2000),
        {
            "freight_1": TrainSpec("yard_w", "A-to-B"),
            "leviathan": TrainSpec("dn_e", "B-to-A"),
        },
        retained=kept,
    )
    assembly.bus.drain()

    submit(assembly, GOOD)

    assert reason(assembly, "freight_1-1") == "crossing"
    assert events(assembly.trace, "move_granted") == []

    press(assembly, PLACEMENT_WANTED, {"train": "freight_1", "block": "up_w"})
    submit(
        assembly,
        {**GOOD, "id": "freight_1-2", "depart": "up_w.B", "dest": ["up_e.A"]},
    )

    assert events(assembly.trace, "request_rejected", rid="freight_1-2") == []
    assert events(assembly.trace, "move_granted", rid="freight_1-2")


def carless(**stood: TrainSpec) -> Assembly:
    """`crossover-yard` with `freight_1` and `ore`, a train that lists no
    cars, standing where `stood` puts them."""
    layout, _roster, _ = load("crossover-yard/meet")
    return assemble_live(layout, with_ore(), stood)


def with_ore() -> Roster:
    """`freight_1`, 1100 long, and `ore`, which lists no cars."""
    return Roster(
        "test", {"freight_1": train(1100), "ore": Train((), colour=Colour.ORANGE)}
    )


ORE: Payload = {
    "id": "ore-1",
    "train": "ore",
    "depart": "yard_w.B",
    "dest": ["yard_e.A"],
}


def listed(assembly: Assembly) -> list[object]:
    picture = assembly.bus.last_values["tc49/dispatch/state/allocation"]
    return [request["train"] for request in picture["requests"]]


def test_a_request_for_a_train_with_no_cars_is_answered() -> None:
    """A train that lists no cars holds a block and cannot move, so its
    request is rejected `no_cars` and the list holds none for it (#2126)."""
    assembly = carless(ore=TrainSpec("yard_w", "A-to-B"))

    submit(assembly, ORE)

    assert reason(assembly, "ore-1") == "no_cars"
    assert listed(assembly) == []


def test_a_request_chained_after_a_no_cars_rejection_ends() -> None:
    """The request chained after it names the same train, so admission
    answers it `no_cars` too before it reads `after`: nothing waits."""
    assembly = carless(ore=TrainSpec("yard_w", "A-to-B"))

    submit(assembly, ORE)
    submit(
        assembly,
        {"id": "ore-2", "train": "ore", "after": "ore-1", "dest": ["dn_w.A"]},
    )

    assert reason(assembly, "ore-2") == "no_cars"
    assert listed(assembly) == []


def test_no_cars_is_answered_for_a_train_learned_from_the_store() -> None:
    """`ore` was made after the build: its placement reads the store's
    roster, and its request is answered as for a train built with it."""
    layout, _roster, _ = load("crossover-yard/meet")
    built = stock(freight_1=1100)
    store = with_ore()
    bus = InProcessBus(Clock())
    rejected: list[Payload] = []
    bus.subscribe(
        "tc49/dispatch/request_rejected", lambda _, payload: rejected.append(payload)
    )
    Dispatcher(bus, layout, built, {}, reread=lambda: store)
    bus.publish(PLACEMENT_WANTED, {"train": "ore", "block": "yard_w"})
    bus.publish(REQUESTS, ORE)
    bus.drain()

    assert rejected == [{"id": "ore-1", "reason": "no_cars"}]
    picture = bus.last_values["tc49/dispatch/state/allocation"]
    assert picture["requests"] == []


def test_a_train_with_cars_and_no_address_is_admitted() -> None:
    """`freight_1`'s one car is hauled stock with no decoder: it is admitted
    as before (#2126)."""
    assembly = carless(freight_1=TrainSpec("yard_w", "A-to-B"))

    submit(assembly, GOOD)

    assert events(assembly.trace, "request_admitted", rid="freight_1-1")
