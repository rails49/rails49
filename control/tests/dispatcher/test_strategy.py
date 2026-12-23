"""The strategies on the rules' module (`tc49.dispatcher.strategy`).

Each test builds a rules' table and a small stand-in for the dispatcher's
state, and asks a strategy, or the deadlock check through it, directly.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import combinations, pairwise

import pytest
from bus.inventory import ON, Refusal

from tc49.dispatcher.dispatch import Request
from tc49.dispatcher.routing import candidates
from tc49.dispatcher.rules import (
    Active,
    Move,
    Refused,
    Route,
    Table,
    Told,
    aspects,
    disputed,
    granting,
    keeping,
    launching,
    placing,
    reading,
)
from tc49.dispatcher.safety import finishable, safe
from tc49.dispatcher.strategy import (
    FullRoute,
    Incremental,
    Launched,
    safety_view,
    state_view,
)
from tc49.lib.layout import Layout, is_block
from tc49.store import AssetStore
from tests.harness import ASSETS, load


@dataclass
class Stand:
    """What a strategy reads of the dispatcher's state. `requested` is the
    trains with a request under way unless given."""

    table: Table
    roster: Mapping[str, int]
    short_blocks: bool = False
    given: frozenset[str] | None = None
    named_by_join: frozenset[str] = field(default_factory=frozenset[str])

    @property
    def layout(self) -> Layout:
        return self.table.layout

    @property
    def requested(self) -> frozenset[str]:
        if self.given is not None:
            return self.given
        return frozenset(t for t, c in self.table.chains.items() if c.active)


def sensors(layout: Layout) -> list[str]:
    return [f"{block}.{end}" for block in sorted(layout.blocks) for end in "AB"]


def all_clear(table: Table, *occupied: str) -> Table:
    """`table` with every sensor of its railroad read: `occupied` true and the
    rest `clear`."""
    return replace(table, readings={s: s in occupied for s in sensors(table.layout)})


def keep(table: Table, train: str, *pieces: str) -> Table:
    """`train` placed in `pieces[0]` and keeping the rest after it."""
    table, _ = placing(table, train, pieces[0])
    for piece in pieces[1:]:
        table, results = keeping(table, train, piece)
        assert results and not hasattr(results[0], "reason"), results
    return table


def on_request(table: Table, train: str, route: Route, at: int = 0) -> Table:
    """`train` on a request under way on `route`, last told into the block at
    index `at` of it."""
    chain = replace(table.chains[train], active=Active(f"{train}-1", route, at))
    return replace(table, chains={**table.chains, train: chain})


def as_rules(route: Route) -> Route:
    return Route(tuple(route.blocks), tuple(route.transits))


# -- restated from test_incremental.py ----------------------------------------


def a_route(layout: Layout) -> Route:
    """The first candidate route of at least three blocks that `layout`
    offers, so there is a second increment to reach for at all."""
    for block in sorted(layout.blocks):
        for end in ("A", "B"):
            for arrival in sorted(layout.blocks):
                if arrival == block:
                    continue
                for route in candidates(
                    layout, block, f"{block}.{end}", (f"{arrival}.A",), 500, 4
                ):
                    if len(route.blocks) >= 3:
                        return as_rules(route)
    raise AssertionError("no route of three blocks in this layout")


def a_state(layout: Layout, route: Route, **others: Route) -> Stand:
    """`t` standing at the head of `route` on a request, every transit set
    and every sensor `clear`; each of `others` likewise at the head of the
    route given."""
    table = Table(layout)
    for train, each in {"t": route, **others}.items():
        table = on_request(keep(table, train, each.blocks[0]), train, each)
    table = replace(table, set_transits=frozenset(route.transits))
    return Stand(all_clear(table), {"t": 500, **dict.fromkeys(others, 500)})


def granted(state: Stand) -> Stand:
    """`state` with the next move of `t` kept and told."""
    state.table, _ = granting(state.table, "t")
    return state


def test_a_train_with_a_move_outstanding_reaches_one_increment_further() -> None:
    """Restates `test_incremental.py`: the grant asks for the increment the
    move needs, and while the move runs the train asks for the one after it."""
    layout, _, _ = load("reversing-loops-v0/saturation")
    route = a_route(layout)
    state = a_state(layout, route)
    strategy = Incremental(layout, 2)

    move = strategy.grant("t", state)
    assert isinstance(move, Move)
    assert move.kept == [route.transits[0], route.blocks[1]]
    assert strategy.reach_ahead("t", granted(state)) == [
        route.transits[1],
        route.blocks[2],
    ]


def test_an_unavailable_second_increment_refuses_nothing() -> None:
    """Restates `test_incremental.py`: with the second increment's block kept
    for another train the move is granted as before, and nothing is reached
    for ahead. The other train stands there on a request that leaves the
    route, so it is no idle obstacle."""
    layout, _, _ = load("reversing-loops-v0/saturation")
    route = a_route(layout)
    away = Route(
        (route.blocks[2], "station_a_3"), ("station_a.line_yellow_A__station_a_3_A",)
    )
    state = a_state(layout, route, other=away)
    strategy = Incremental(layout, 2)

    move = strategy.grant("t", state)
    assert isinstance(move, Move)
    assert move.kept == [route.transits[0], route.blocks[1]]
    assert strategy.reach_ahead("t", granted(state)) == []
    assert state.table.chains["other"].pieces == (route.blocks[2],)


def test_a_route_with_nothing_two_blocks_ahead_reaches_for_nothing() -> None:
    """Restates `test_incremental.py`: the last move of a route has no second
    increment to ask for."""
    layout, _, _ = load("reversing-loops-v0/saturation")
    route = a_route(layout)
    short = Route(route.blocks[:2], route.transits[:1])
    state = a_state(layout, short)
    strategy = Incremental(layout, 2)

    move = strategy.grant("t", state)
    assert isinstance(move, Move)
    assert strategy.reach_ahead("t", granted(state)) == []


# -- restated from test_lock_rules.py -----------------------------------------


@pytest.mark.parametrize("strategy", [Incremental, FullRoute])
def test_a_strategy_writes_nothing(strategy: type[Incremental | FullRoute]) -> None:
    """Restates `test_lock_rules.py`: the dispatcher keeps what a strategy
    returns; the strategy keeps nothing itself (#761)."""
    layout, _, _ = load("crossover-yard/meet")
    route = as_rules(candidates(layout, "yard_w", "yard_w.B", ("yard_e.A",), 500, 4)[0])
    assert route.blocks == ("yard_w", "dn_w", "dn_e", "yard_e")
    request = Request("t-1", "t", "yard_w.B", ("yard_e.A",), 0)
    state = Stand(all_clear(keep(Table(layout), "t", "yard_w")), {"t": 500})
    before = state.table

    launched = strategy(layout, 2).launch(request, "yard_w", "yard_w.B", state)
    assert isinstance(launched, Launched)
    assert state.table == before

    state.table = on_request(state.table, "t", route)
    before = state.table
    assert isinstance(strategy(layout, 2).grant("t", state), Move)
    assert state.table == before


# -- restated from test_routes_around_idle_trains.py --------------------------

Strategy = type[Incremental | FullRoute]
STRATEGIES: list[Strategy] = [Incremental, FullRoute]


def bypass() -> Layout:
    """`home` to `dest` by `short` in two transits, or by `a` and `b` in three."""
    return Layout.from_document(
        {
            "layout": "bypass",
            "blocks": {
                block: {"length": 1000} for block in ("home", "short", "a", "b", "dest")
            },
            "connections": {
                "j1": {
                    "transits": {"s": ["home.B", "short.A"], "l": ["home.B", "a.A"]}
                },
                "j2": {"transits": {"t": ["a.B", "b.A"]}},
                "j3": {
                    "transits": {"s": ["short.B", "dest.A"], "l": ["b.B", "dest.A"]}
                },
            },
        }
    )


def launch_around(
    strategy: Strategy, parked: str, requested: frozenset[str] = frozenset()
) -> Launched | Refused | None:
    """`runner` in `home` asks for `dest`, with `parked` standing in `parked`;
    `requested` are the trains with a request."""
    layout = bypass()
    table = keep(keep(Table(layout), "runner", "home"), "parked", parked)
    state = Stand(all_clear(table), {"runner": 600, "parked": 600}, given=requested)
    request = Request("r-1", "runner", "home.B", ("dest.A",), 0)
    return strategy(layout, 1).launch(request, "home", "home.B", state)


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_a_longer_route_around_a_train_with_no_request_is_launched(
    strategy: Strategy,
) -> None:
    """Restates `test_routes_around_idle_trains.py`."""
    launched = launch_around(strategy, "short")

    assert isinstance(launched, Launched)
    assert launched.route.blocks == ("home", "a", "b", "dest")


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_with_no_route_around_it_the_refusal_names_the_train(
    strategy: Strategy,
) -> None:
    """Restates `test_routes_around_idle_trains.py`."""
    refused = launch_around(strategy, "dest")

    assert isinstance(refused, Refused)
    assert {"resource": "dest", "holder": "parked"} in refused.obstacles


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_a_train_with_a_request_of_its_own_is_not_steered_around(
    strategy: Strategy,
) -> None:
    """Restates `test_routes_around_idle_trains.py`: it moves on by itself,
    so the shortest route is tried and waits for it."""
    refused = launch_around(strategy, "short", frozenset({"runner", "parked"}))

    assert isinstance(refused, Refused)
    assert refused.obstacles == [{"resource": "short", "holder": "parked"}]


# -- restated from test_stuck_trains.py ---------------------------------------

STUCK = ("X", "Y", "STILL", "Z")
"""T's route: its next block is free, and STILL further on reads occupied with
no train to explain it."""

FREE = ("M", "N", "O")
"""A route on track nobody else wants."""


def drawn(routes: Mapping[str, tuple[str, ...]]) -> Layout:
    """The railroad the routes run on: each pair of blocks one after the
    other joined from the first's B end to the second's A end by `c.<a>_<b>`.
    Transits that share no end may be set at once."""
    transits = {
        f"{a}_{b}": [f"{a}.B", f"{b}.A"]
        for blocks in routes.values()
        for a, b in pairwise(blocks)
    }
    return Layout.from_document(
        {
            "layout": "drawn",
            "blocks": {
                block: {"length": 1000}
                for blocks in routes.values()
                for block in blocks
            },
            "connections": {
                "c": {
                    "transits": transits,
                    "concurrent": [
                        [one, other]
                        for one, other in combinations(sorted(transits), 2)
                        if not set(transits[one]) & set(transits[other])
                    ],
                }
            },
        }
    )


def railroad(
    routes: Mapping[str, tuple[str, ...]],
    holding: Mapping[str, tuple[str, ...]] | None = None,
    reading: tuple[str, ...] = (),
) -> Stand:
    """Each train on a request at the start of its route, keeping the block
    it stands in, and the pieces `holding` says after it. Every sensor reads
    `clear` but the A sensor of each block of `reading`."""
    layout = drawn(routes)
    table = Table(layout)
    for train, blocks in routes.items():
        route = Route(blocks, tuple(f"c.{a}_{b}" for a, b in pairwise(blocks)))
        kept = (blocks[0], *(holding or {}).get(train, ()))
        table = on_request(keep(table, train, *kept), train, route)
    table = all_clear(table, *(f"{block}.A" for block in reading))
    return Stand(table, dict.fromkeys(routes, 500))


def asks(train: str, state: Stand) -> Move | Refused:
    return Incremental(state.layout, 2).grant(train, state)


def refused_unsafe(answer: Move | Refused, resource: str, holder: str) -> bool:
    return isinstance(answer, Refused) and (answer.reason, answer.obstacles) == (
        Refusal.UNSAFE,
        [{"resource": resource, "holder": holder}],
    )


def test_a_train_on_free_track_runs_past_one_that_cannot_finish() -> None:
    """Restates `test_stuck_trains.py`."""
    state = railroad({"T": STUCK, "U": FREE}, reading=("STILL",))
    assert isinstance(asks("U", state), Move)
    assert refused_unsafe(asks("T", state), "STILL", "")


def test_a_train_needing_what_a_stuck_train_holds_waits_and_the_rest_run() -> None:
    """Restates `test_stuck_trains.py`. T keeps Y with the transit into it."""
    state = railroad(
        {"T": STUCK, "U": ("P", "Q", "Y", "R"), "V": FREE},
        holding={"T": ("c.X_Y", "Y")},
        reading=("STILL",),
    )
    assert refused_unsafe(asks("U", state), "Y", "T")
    assert isinstance(asks("V", state), Move)
    assert refused_unsafe(asks("T", state), "STILL", "")


def test_a_train_needing_the_block_a_stuck_train_stands_in_waits() -> None:
    """Restates `test_stuck_trains.py`."""
    state = railroad(
        {"T": STUCK, "U": ("P", "Q", "X", "R"), "V": FREE}, reading=("STILL",)
    )
    assert refused_unsafe(asks("U", state), "X", "T")
    assert isinstance(asks("V", state), Move)


def test_two_trains_placed_in_a_deadlock_leave_the_third_running() -> None:
    """Restates `test_stuck_trains.py`."""
    state = railroad({"T": ("A", "C", "B", "D"), "U": ("B", "E", "A", "F"), "V": FREE})
    assert refused_unsafe(asks("T", state), "B", "U")
    assert refused_unsafe(asks("U", state), "A", "T")
    assert isinstance(asks("V", state), Move)


def test_with_no_failure_a_grant_that_would_deadlock_is_still_refused() -> None:
    """Restates `test_stuck_trains.py`: either can finish first as they
    stand, but T stepping into M leaves each needing where the other stands.
    U going first is fine."""
    state = railroad({"T": ("A", "M", "Q", "Z"), "U": ("Q", "M", "R")})
    assert safe(*safety_view(state))
    assert refused_unsafe(asks("T", state), "Q", "U")
    assert isinstance(asks("U", state), Move)


def test_a_train_outside_the_set_leaves_the_view_and_its_blocks_are_idle() -> None:
    """Restates `test_stuck_trains.py`. The remaining route lists its
    transits, and the transit T keeps is idle with its blocks (rule 6)."""
    state = railroad(
        {"T": STUCK, "U": FREE}, holding={"T": ("c.X_Y", "Y")}, reading=("STILL",)
    )
    cur, rem, idle, held = safety_view(state)
    assert cur == {"U": "M"}
    assert rem == {"U": ["c.M_N", "N", "c.N_O", "O"]}
    assert held == {"U": []}
    assert sorted(idle) == ["STILL", "X", "Y", "c.X_Y"]


def test_the_train_asking_is_left_for_the_caller_to_supply() -> None:
    """Restates `test_stuck_trains.py`: the set is judged with T in it, so
    asking for T does not change who leaves. T's own blocks are not idle."""
    state = railroad({"T": STUCK, "U": FREE}, reading=("STILL",))
    cur, _rem, idle, _held = safety_view(state, skip="T")
    assert cur == {"U": "M"}
    assert idle == ["STILL"]


def test_a_train_inside_the_set_is_not_given_up_for_the_one_asking() -> None:
    """Restates `test_stuck_trains.py`: T and U both end on D, and only one
    can. The tie goes to T, so U asks against T still running and is
    refused, naming T."""
    state = railroad({"T": ("A", "C", "D"), "U": ("B", "E", "D")})
    assert isinstance(asks("T", state), Move)
    assert refused_unsafe(asks("U", state), "D", "T")


# -- restated from test_out_of_use.py and test_disputes.py --------------------


def drawing(name: str) -> Layout:
    layout = AssetStore(ASSETS).get(name)
    assert isinstance(layout, Layout)
    return layout


def route_through(layout: Layout, *blocks: str) -> Route:
    """The route running through `blocks`."""
    origin, arrival = blocks[0], blocks[-1]
    for depart in (f"{origin}.A", f"{origin}.B"):
        for end in (f"{arrival}.A", f"{arrival}.B"):
            for route in candidates(layout, origin, depart, (end,), 600, 8):
                if route.blocks == blocks:
                    return as_rules(route)
    raise AssertionError(f"no route through {blocks}")


def under_way(
    layout: Layout,
    routes: Mapping[str, Route],
    unknown: frozenset[str] = frozenset(),
    ahead: Mapping[str, tuple[str, ...]] | None = None,
) -> Stand:
    """Each train on a request at the head of its route, keeping its block
    and the pieces `ahead` gives after it. Every sensor reads `clear`, and
    `unknown` are not reporting."""
    table = Table(layout)
    for train, route in routes.items():
        kept = (route.blocks[0], *(ahead or {}).get(train, ()))
        table = on_request(keep(table, train, *kept), train, route)
    table = replace(all_clear(table), unknown_sensors=unknown)
    return Stand(table, dict.fromkeys(routes, 600))


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_a_request_no_route_serves_is_still_unreachable(strategy: Strategy) -> None:
    """Restates `test_out_of_use.py`: a request no route serves whatever the
    sensors say is rejected, from a block with a sensor `unknown` too."""
    layout = drawing("single-track-meet")
    table = keep(Table(layout), "runner", "west_1")
    state = Stand(
        replace(all_clear(table), unknown_sensors=frozenset({"west_1.A"})),
        {"runner": 600},
    )
    request = Request("r-1", "runner", "west_1.A", ("east_1.A",), 0)
    assert strategy(layout, 2).launch(request, "west_1", "west_1.A", state) is None


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_an_active_train_standing_in_the_block_is_granted_nothing(
    strategy: Strategy,
) -> None:
    """Restates `test_out_of_use.py`. `w_main.B` is the sensor the move
    leaves by (rule 5)."""
    layout = drawing("single-track-meet")
    route = route_through(layout, "w_main", "loop_up", "e_main")
    state = under_way(layout, {"runner": route}, frozenset({"w_main.B"}))

    assert strategy(layout, 2).grant("runner", state) == Refused(
        "runner", Refusal.HELD, [{"resource": "w_main", "holder": ""}]
    )


def test_an_unsafe_verdict_names_no_holder_for_a_block_out_of_use() -> None:
    """Restates `test_out_of_use.py`: `runner`'s route ends through `e_main`,
    where `parked` stands with a sensor that is `unknown`."""
    layout = drawing("single-track-meet")
    route = route_through(layout, "west_1", "w_main", "loop_up", "e_main", "east_1")
    state = under_way(layout, {"runner": route}, frozenset({"e_main.A"}))
    state.table = keep(state.table, "parked", "e_main")
    state.roster = {**state.roster, "parked": 600}

    assert Incremental(layout, 2).grant("runner", state) == Refused(
        "runner", Refusal.UNSAFE, [{"resource": "e_main", "holder": ""}]
    )


def three_in_the_yard(unknown: frozenset[str] = frozenset()) -> Stand:
    """`stuck` in `dn_w` on its way to `yard_e`, keeping `dn_e` ahead;
    `behind` in `yard_w` on a route that needs `dn_e` after `up_w`; `free` in
    `up_e` on its way to `yard_e`."""
    layout = drawing("crossover-yard")
    return under_way(
        layout,
        {
            "stuck": route_through(layout, "dn_w", "dn_e", "yard_e"),
            "behind": route_through(layout, "yard_w", "up_w", "dn_e", "yard_e"),
            "free": route_through(layout, "up_e", "yard_e"),
        },
        unknown,
        {"stuck": ("crossover.dn_straight", "dn_e")},
    )


def a_train_that_goes_nowhere_is_frozen_for_every_other_train(state: Stand) -> None:
    """What `stuck` stands in and keeps are idle obstacles. So one needing
    what it keeps waits and one on free track runs."""
    cur, _rem, idle, _held = safety_view(state)
    assert "stuck" not in cur
    assert {"dn_w", "dn_e"} <= set(idle)
    assert finishable(*safety_view(state)) == frozenset(cur)
    answer = Incremental(state.layout, 2).grant("behind", state)
    assert isinstance(answer, Refused)
    assert answer.obstacles[0]["resource"] == "dn_e"
    assert isinstance(Incremental(state.layout, 2).grant("free", state), Move)


def test_a_train_standing_in_the_block_is_frozen_for_every_other_train() -> None:
    """Restates `test_out_of_use.py`. The sensor not reporting is the one
    `stuck` leaves by (difference 6), and `behind` comes to `dn_e` after
    `up_w`: the transit into `dn_e` from `up_w` conflicts with the one
    `stuck` keeps (rule 1)."""
    a_train_that_goes_nowhere_is_frozen_for_every_other_train(
        three_in_the_yard(frozenset({"dn_w.B"}))
    )


def test_a_train_in_a_disputed_block_is_frozen_for_every_other_train() -> None:
    """Restates `test_disputes.py`. `stuck` is wholly in `dn_w` short of its
    exit, and the unexplained reading is on the sensor it leaves by
    (difference 5)."""
    state = three_in_the_yard()
    chain = replace(
        state.table.chains["stuck"],
        reached=0,
        void=False,
        beyond=True,
        placed=False,
    )
    state.table = replace(
        state.table,
        chains={**state.table.chains, "stuck": chain},
        readings={**state.table.readings, "dn_w.B": True},
    )
    assert disputed(state.table) == {"dn_w"}

    a_train_that_goes_nowhere_is_frozen_for_every_other_train(state)


# -- restated from test_repeating_route.py ------------------------------------

OUT = "j1.A1_A__CE1_B"
UP = "j5.C2_A__CE1_A"
DOWN = "j4.C2_B__CW_B"
BACK = "j1.A1_B__CW_A"

LOOP = Route(("A1", "CE1", "C2", "CW", "A1", "CE1"), (OUT, UP, DOWN, BACK, OUT))


def test_a_block_held_from_the_first_time_is_not_kept_ahead() -> None:
    """Restates `test_repeating_route.py`: `t` stands in C2, its nose shown
    at C2's exit, with its tail still in A1, the second block ahead. The
    move into CW asks for nothing beyond CW, and is told at `caution`. A1
    is not asked for while it is kept behind the train (rule 1)."""
    layout, _, _ = load("reversing-loops/positions")
    table = keep(Table(layout), "t", "A1", OUT, "CE1", UP, "C2")
    chain = replace(
        table.chains["t"],
        told=5,
        reached=5,
        void=False,
        placed=False,
        active=Active("t-1", LOOP, 2),
    )
    table = replace(
        all_clear(table),
        chains={"t": chain},
        set_transits=frozenset(LOOP.transits),
    )
    state = Stand(table, {"t": 250})
    strategy = Incremental(layout, 2)

    move = strategy.grant("t", state)

    assert move == Move("C2", DOWN, "CW", [DOWN, "CW"])
    granted(state)
    assert strategy.reach_ahead("t", state) == []
    assert BACK not in state.table.chains["t"].pieces
    assert aspects(state.table, ON, frozenset())["C2.B"] == "caution"


# -- rule 6: scenarios 1 and 2 of #2174 ---------------------------------------


def blocks_ahead(layout: Layout, kept: Sequence[str], at: str | None) -> list[str]:
    """Rule 6 deleted: what the check was told before it, the blocks kept
    ahead of the block the train is in, and every block of a train with no
    request."""
    ahead = kept if at is None else kept[kept.index(at) + 1 :]
    return [piece for piece in ahead if is_block(piece)]


def read(table: Table, *readings: str) -> Table:
    """Each reading `<sensor> occupied` or `<sensor> clear` in turn."""
    for line in readings:
        sensor, level = line.split()
        table, _ = reading(table, sensor, level == "occupied")
    return table


def launched(table: Table, train: str, route: Route) -> Table:
    table, results = launching(table, train, f"{train}-1", route)
    assert results == []
    return table


def told(table: Table, train: str) -> Table:
    table, results = granting(table, train)
    assert isinstance(results[-1], Told), results
    return table


def refused_by_rule_1(table: Table, train: str) -> bool:
    _, results = granting(table, train)
    return isinstance(results[0], Refused)


def a_block_behind() -> Stand:
    """Scenario 1 of #2174. `a`, longer than Y, has the route X, Y, Z, P and
    stands at Y's far sensor with its tail in X. `b` stands in W and has the
    route W, Z, X, Q."""
    layout = Layout.from_document(
        {
            "layout": "a-block-behind",
            "blocks": {b: {"length": 1000} for b in ("X", "Y", "Z", "P", "W", "Q")},
            "connections": {
                "j": {
                    "transits": {
                        "xy": ["X.B", "Y.A"],
                        "xz": ["X.B", "Z.A"],
                        "yz": ["Y.B", "Z.A"],
                    },
                    "concurrent": [["xy", "yz"]],
                },
                "k": {"transits": {"zp": ["Z.B", "P.A"], "wz": ["W.B", "Z.B"]}},
                "q": {"transits": {"qx": ["X.A", "Q.B"]}},
            },
        }
    )
    a = Route(("X", "Y", "Z", "P"), ("j.xy", "j.yz", "k.zp"))
    b = Route(("W", "Z", "X", "Q"), ("k.wz", "j.xz", "q.qx"))
    table = keep(keep(Table(layout), "a", "X"), "b", "W")
    table = replace(all_clear(table), set_transits=frozenset(a.transits + b.transits))
    table = told(launched(launched(table, "a", a), "b", b), "a")
    table = read(table, "X.B occupied", "Y.A occupied", "Y.B occupied")
    assert table.chains["a"].pieces == ("X", "j.xy", "Y")
    return Stand(table, {"a": 1500, "b": 500})


def test_a_long_train_at_rest_with_its_tail_in_the_block_behind_keeps_it() -> None:
    """Scenario 1: told that `a` keeps X, the check refuses `b` Z."""
    state = a_block_behind()

    assert Incremental(state.layout, 2).grant("b", state) == Refused(
        "b", Refusal.UNSAFE, [{"resource": "X", "holder": "a"}]
    )


def test_without_rule_6_the_block_behind_lets_a_grant_lead_to_a_wait(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Scenario 1 with rule 6 deleted: the check passes `b` into Z. Then `a`
    waits for Z and `b` for X."""
    monkeypatch.setattr("tc49.dispatcher.strategy.rule_6_told", blocks_ahead)
    state = a_block_behind()

    assert isinstance(Incremental(state.layout, 2).grant("b", state), Move)
    table = told(state.table, "b")
    assert refused_by_rule_1(table, "a")
    assert refused_by_rule_1(table, "b")


def a_transit_behind() -> Layout:
    """X and Y on one side of a crossing of `c.xy` and `c.wv`, which
    conflict. Y and R lead into W, which leads over the crossing to V. S
    leads into R."""
    return Layout.from_document(
        {
            "layout": "a-transit-behind",
            "blocks": {b: {"length": 1000} for b in ("X", "Y", "W", "V", "R", "S")},
            "connections": {
                "c": {"transits": {"xy": ["X.B", "Y.A"], "wv": ["W.B", "V.A"]}},
                "w": {"transits": {"yw": ["Y.B", "W.A"], "rw": ["R.B", "W.A"]}},
                "s": {"transits": {"sr": ["S.B", "R.A"]}},
            },
        }
    )


A = Route(("X", "Y", "W"), ("c.xy", "w.yw"))


def tail_on_the_transit(b: Route) -> Table:
    """Scenario 2 of #2174. `a` has the route X, Y, W and stands at Y's far
    sensor with its tail on `c.xy`; `b` stands at the head of `b`."""
    table = keep(keep(Table(a_transit_behind()), "a", "X"), "b", b.blocks[0])
    table = replace(all_clear(table), set_transits=frozenset(A.transits + b.transits))
    table = told(launched(launched(table, "a", A), "b", b), "a")
    table = read(table, "X.B occupied", "Y.A occupied", "Y.B occupied", "X.B clear")
    assert table.chains["a"].pieces == ("c.xy", "Y")
    return table


def test_a_long_train_at_rest_with_its_tail_on_a_transit_orders_the_trains() -> None:
    """Scenario 2: `b`'s route leaves W over `c.wv`, which conflicts with the
    transit `a` keeps, and `a`'s route ends in W. Told the transit and the
    transits it conflicts with, the check refuses `b` W."""
    state = Stand(tail_on_the_transit(Route(("R", "W", "V"), ("w.rw", "c.wv"))), {})

    assert Incremental(state.layout, 2).grant("b", state) == Refused(
        "b", Refusal.UNSAFE, [{"resource": "W", "holder": "a"}]
    )


def test_without_rule_6_the_transit_behind_lets_a_grant_lead_to_a_wait(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Scenario 2 with rule 6 deleted: the check passes `b` into W. Then `b`
    is never told over `c.wv`, and `a` waits for W."""
    monkeypatch.setattr("tc49.dispatcher.strategy.rule_6_told", blocks_ahead)
    state = Stand(tail_on_the_transit(Route(("R", "W", "V"), ("w.rw", "c.wv"))), {})

    assert isinstance(Incremental(state.layout, 2).grant("b", state), Move)
    table = told(state.table, "b")
    assert refused_by_rule_1(table, "a")
    assert refused_by_rule_1(table, "b")


def test_a_kept_transit_orders_the_trains_that_need_a_conflicting_one() -> None:
    """Difference 10: `a` keeps `c.xy` behind it and its route ends in W.
    `b`, on a move into R, is refused W as its second block, and in R its
    grant into W is put off: W and the transit into it are free, but `b`
    would wait in W for `c.wv`, and `a` for W."""
    b = Route(("S", "R", "W", "V"), ("s.sr", "w.rw", "c.wv"))
    table = told(tail_on_the_transit(b), "b")
    state = Stand(table, {})
    strategy = Incremental(state.layout, 2)

    assert strategy.reach_ahead("b", state) == []

    state.table = read(table, "S.B occupied", "R.A occupied", "R.B occupied")

    assert strategy.grant("b", state) == Refused(
        "b", Refusal.UNSAFE, [{"resource": "W", "holder": "a"}]
    )


def test_a_kept_transit_puts_nothing_off_once_it_opens() -> None:
    """Difference 10: with `a`'s tail off `c.xy` the transit opens, and `b`
    is granted W."""
    b = Route(("S", "R", "W", "V"), ("s.sr", "w.rw", "c.wv"))
    table = told(tail_on_the_transit(b), "b")
    table = read(table, "S.B occupied", "R.A occupied", "R.B occupied", "Y.A clear")
    state = Stand(table, {})

    assert table.chains["a"].pieces == ("Y",)
    assert isinstance(Incremental(state.layout, 2).grant("b", state), Move)


# -- differences 8 and 9 ------------------------------------------------------


def on_a_move() -> Table:
    """`a`, on its way from X over Y to V, told into Y with its nose at Y's
    entry sensor and its tail still in X. `b` stands in S and has the route
    S, V, X."""
    layout = Layout.from_document(
        {
            "layout": "on-a-move",
            "blocks": {b: {"length": 1000} for b in ("X", "Y", "V", "S")},
            "connections": {
                "xy": {"transits": {"t": ["X.B", "Y.A"]}},
                "v": {"transits": {"yv": ["Y.B", "V.A"], "sv": ["S.B", "V.A"]}},
                "vx": {"transits": {"t": ["V.B", "X.A"]}},
            },
        }
    )
    a = Route(("X", "Y", "V"), ("xy.t", "v.yv"))
    b = Route(("S", "V", "X"), ("v.sv", "vx.t"))
    table = keep(keep(Table(layout), "a", "X"), "b", "S")
    table = replace(all_clear(table), set_transits=frozenset(a.transits + b.transits))
    table = told(launched(launched(table, "a", a), "b", b), "a")
    return read(table, "X.B occupied", "Y.A occupied")


def test_the_block_behind_a_train_on_a_move_is_told_until_it_opens() -> None:
    """Difference 9: `b`'s grant into V is put off while X is kept behind
    `a`, and granted once X opens at X.B's `clear` with the nose in Y."""
    table = on_a_move()
    state = Stand(table, {})
    strategy = Incremental(state.layout, 2)

    assert strategy.grant("b", state) == Refused(
        "b", Refusal.UNSAFE, [{"resource": "X", "holder": "a"}]
    )

    state.table = read(table, "X.B clear")

    assert state.table.chains["a"].pieces == ("xy.t", "Y")
    assert isinstance(strategy.grant("b", state), Move)


def launch_past(*occupied: str) -> Launched | Refused | None:
    """`runner` in `home`, wholly in it short of `home.B`, asks for `dest`
    with a budget of one route. Each sensor of `occupied` reads `occupied`
    and the rest `clear`."""
    layout = bypass()
    table = keep(Table(layout), "runner", "home")
    chain = replace(table.chains["runner"], void=False, beyond=True, placed=False)
    table = all_clear(replace(table, chains={"runner": chain}), *occupied)
    request = Request("r-1", "runner", "home.B", ("dest.A",), 0)
    state = Stand(table, {"runner": 600})
    return Incremental(layout, 1).launch(request, "home", "home.B", state)


def test_the_route_search_leaves_out_a_disputed_block_with_no_train_in_it() -> None:
    """Difference 8: `short` is disputed, so the one route tried goes round
    it by `a` and `b`, though it has a transit more."""
    launched = launch_past("short.A")

    assert isinstance(launched, Launched)
    assert launched.route.blocks == ("home", "a", "b", "dest")


def test_a_request_whose_every_route_crosses_a_disputed_block_waits_held() -> None:
    """Difference 8: with `short` and `b` disputed the request waits `held`,
    naming the first such block on the first route."""
    assert launch_past("short.A", "b.B") == Refused(
        "runner", Refusal.HELD, [{"resource": "short", "holder": ""}]
    )


def test_a_stuck_origin_is_judged_by_the_sensor_the_train_leaves_by() -> None:
    """Rule 5: an unexplained reading behind the train holds nothing up
    (difference 5); one on the sensor it leaves by holds the request,
    naming its block."""
    assert launch_past("home.A") == Launched(
        Route(("home", "short", "dest"), ("j1.s", "j3.s")), 1, ["j1.s", "short"]
    )
    assert launch_past("home.B") == Refused(
        "runner", Refusal.HELD, [{"resource": "home", "holder": ""}]
    )


# -- a train told as going nowhere --------------------------------------------


def stands(table: Table, sensor: str) -> Table:
    """`table` with `sensor` reading `occupied`, a reading that showed no
    nose."""
    return replace(table, readings={**table.readings, sensor: True})


def goes_nowhere(state: Stand, train: str) -> bool:
    """Whether the check is told `train` as going nowhere: not in it as a
    train that can finish, its block and what it keeps idle obstacles."""
    cur, _rem, idle, _held = state_view(state)
    return train not in cur and set(state.table.chains[train].pieces) <= set(idle)


def test_a_train_whose_next_move_leaves_by_an_unknown_sensor_goes_nowhere() -> None:
    """The first case: `a`, at rest in Y, leaves by Y.B. With Y.A `unknown`
    behind it, it is told as any other train (difference 6)."""
    table = read(on_a_move(), "Y.B occupied")
    assert table.chains["a"].ended

    ahead = Stand(replace(table, unknown_sensors=frozenset({"Y.B"})), {})
    behind = Stand(replace(table, unknown_sensors=frozenset({"Y.A"})), {})

    assert goes_nowhere(ahead, "a")
    assert not goes_nowhere(behind, "a")


def test_a_train_whose_next_move_leaves_by_an_unexplained_reading_goes_nowhere() -> (
    None
):
    """The first case: `a`, wholly in Y short of Y.B, leaves by Y.B, which
    reads `occupied` with no nose shown there. With an unexplained reading on
    Y.A behind it instead, it is told as any other train (difference 5)."""
    table = read(on_a_move(), "X.B clear", "Y.A clear")
    assert table.chains["a"].pieces == ("Y",)

    ahead = Stand(stands(table, "Y.B"), {})
    behind = Stand(read(table, "Y.A occupied"), {})

    assert disputed(ahead.table) == disputed(behind.table) == {"Y"}
    assert goes_nowhere(ahead, "a")
    assert not goes_nowhere(behind, "a")


def test_a_train_whose_move_reads_a_sensor_gone_unknown_goes_nowhere() -> None:
    """The second case: `a` is on its move into Y and Y.A goes `unknown`.
    `layout` stops it (difference 7). Once the move has ended, Y.A
    `unknown` behind it stops nothing."""
    table = on_a_move()
    ended = read(table, "Y.B occupied")
    unknown = frozenset({"Y.A"})

    assert goes_nowhere(Stand(replace(table, unknown_sensors=unknown), {}), "a")
    assert not goes_nowhere(Stand(replace(ended, unknown_sensors=unknown), {}), "a")


def test_a_train_a_listed_join_names_goes_nowhere() -> None:
    """The third case: no move is told to a train a join names until the
    join ends."""
    table = on_a_move()

    assert goes_nowhere(Stand(table, {}, named_by_join=frozenset({"a"})), "a")
    assert not goes_nowhere(Stand(table, {}), "a")
