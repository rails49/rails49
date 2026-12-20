"""The strategies: Strategy and the FullRoute baseline (ADR-0005), on the
rules' module.

A strategy answers three questions against the dispatcher's state:
``launch`` — a route for a pending request from the origin and departure end
the dispatcher hands it, with what its discipline asks to keep first;
``grant`` — an active train's next move; ``reach_ahead`` — its second block.
Each returns what to ask the rules' module for and writes nothing: the state
it is handed is ``ReadOnlyState``. It asks the module's rules on the table:
rules 1 and 4 for each piece it asks for, and rule 5 for the sensor a train
leaves by. It tells the deadlock check what rule 6 says. Rule numbers are
those of `docs/dispatcher/RULES.md`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from bus.inventory import Refusal

from tc49.dispatcher.routing import candidates
from tc49.dispatcher.rules import (
    Active,
    Chain,
    Move,
    Route,
    Table,
    disputed,
    rule_1_open,
    rule_4_clear,
    rule_5_may_leave,
)
from tc49.dispatcher.safety import finishable, safe
from tc49.lib.layout import Layout, block_of, is_block, transit_ends

if TYPE_CHECKING:
    from tc49.dispatcher.dispatch import Request


@dataclass(frozen=True)
class Launched:
    route: Route
    k_tried: int  # candidates examined up to and including the committed one
    to_keep: list[str]  # pieces to keep first, in crossing order


@dataclass(frozen=True)
class Refused:
    reason: str  # 'held' | 'transit_conflict' | 'unsafe'
    # One {resource, holder} per blocked candidate, or the one block that a
    # launch names where no candidate is left to try (#1152).
    obstacles: list[dict[str, str]]


class ReadOnlyState(Protocol):
    """What a strategy reads of the dispatcher's state, and nothing it could
    write: the rules' table, and five fields of the state's own."""

    @property
    def layout(self) -> Layout: ...

    @property
    def roster(self) -> Mapping[str, int]: ...

    @property
    def table(self) -> Table: ...

    @property
    def short_blocks(self) -> bool: ...

    @property
    def requested(self) -> AbstractSet[str]: ...

    @property
    def named_by_join(self) -> AbstractSet[str]: ...


class Strategy(Protocol):
    @property
    def k(self) -> int:
        """How many candidate routes a launch tries."""
        ...

    def launch(
        self, req: Request, origin: str, depart: str, state: ReadOnlyState
    ) -> Launched | Refused | None:
        """Try to launch; None means no candidate routes exist (unreachable).

        The departure end comes from the dispatcher rather than off the
        request: which end a train leaves by is admission's question and
        not the strategy's."""
        ...

    def grant(self, train: str, state: ReadOnlyState) -> Move | Refused:
        """The active train's next move, or why it must wait."""
        ...

    def reach_ahead(self, train: str, state: ReadOnlyState) -> list[str]:
        """What to keep beyond the block the train's outstanding move enters:
        its second block with the transit into it, or [] where it gets none."""
        ...


def _active(state: ReadOnlyState, train: str) -> Active:
    active = state.table.chains[train].active
    assert active is not None  # a grant and a reach ahead are for a request
    return active


def _kept_for(table: Table, piece: str) -> str | None:
    return next((t for t, c in table.chains.items() if piece in c.pieces), None)


def _leaves_by(layout: Layout, route: Route, i: int) -> str:
    """The sensor a move from `route.blocks[i]` over the next transit leaves
    by."""
    ends = transit_ends(layout, route.blocks[i], route.transits[i])
    assert ends is not None  # a route's transits reach its blocks
    return ends[0]


def _remaining(route: Route, i: int) -> list[str]:
    """The pieces of `route` after its block at index `i`: its transits
    between its blocks."""
    return route.crossing_order()[2 * i :]


def _still(state: ReadOnlyState) -> frozenset[str]:
    """The blocks no train is told into that no train's kept track accounts
    for: each block with a sensor `unknown`, and each disputed block kept for
    no train."""
    table = state.table
    kept = {piece for chain in table.chains.values() for piece in chain.pieces}
    return frozenset(block_of(s) for s in table.unknown_sensors) | (
        disputed(table) - kept
    )


def congested(state: ReadOnlyState, train: str) -> frozenset[str]:
    """The congested blocks route selection steers around (#33): blocks
    kept for another train, idle trains included, blocks on the remaining
    route of another train's request, and the blocks `_still` gives. A
    deterministic function of state, so ordering stays reproducible."""
    blocks = set(_still(state))
    for other, chain in state.table.chains.items():
        if other == train:
            continue
        blocks.update(piece for piece in chain.pieces if is_block(piece))
        if chain.active is not None:
            blocks.update(chain.active.route.blocks[chain.active.at :])
    return frozenset(blocks)


def _parked(state: ReadOnlyState, train: str) -> frozenset[str]:
    """The blocks kept for a train other than `train` with no request."""
    return frozenset(
        piece
        for other, chain in state.table.chains.items()
        if other != train and other not in state.requested
        for piece in chain.pieces
        if is_block(piece)
    )


def _launchable(
    layout: Layout,
    k: int,
    req: Request,
    origin: str,
    depart: str,
    state: ReadOnlyState,
    no_repeat: bool = False,
) -> list[Route] | Refused | None:
    """The whole routes a launch may try through the request's vias, or what
    it answers without trying one. With `no_repeat`, only those that hold no
    block or transit twice.

    The search leaves out the blocks `_still` gives. None is unreachable,
    which the request is rejected for, and it is asked with those blocks left
    in: a request a sensor stands in the way of has to wait, and not be
    rejected (#1152). So a train whose departure end rule 5 refuses, and one
    every route of which crosses such a block, is refused `held`, naming the
    block, the first on the first route, and no holder (difference 8).

    The routes come first that cross no block kept for a train with no
    request: such a train moves only when a person gives it a request, so
    `k` is spent on routes that can run without it. Where none is left, the
    routes are those through it, and the refusal names it (#1684).
    """
    length = state.roster[req.train]
    busy = congested(state, req.train)
    avoided = _still(state)
    stuck = not rule_5_may_leave(state.table, depart)

    def routes_around(left_out: AbstractSet[str]) -> list[Route]:
        found = candidates(
            layout,
            origin,
            depart,
            req.arrivals,
            length,
            k,
            busy,
            left_out,
            vias=[frozenset(via) for via in req.vias],
            short_blocks=state.short_blocks,
            no_repeat=no_repeat,
        )
        return [Route(route.blocks, route.transits) for route in found]

    if not stuck:
        around = routes_around(avoided | _parked(state, req.train))
        if around:
            return around
    routes = routes_around(avoided)
    if routes and not stuck:
        return routes
    every = routes_around(frozenset())
    if not every:
        return None
    named = avoided | {origin} if stuck else avoided
    block = next(b for b in every[0].blocks if b in named)
    return Refused(Refusal.HELD, [{"resource": block, "holder": ""}])


def _standing_refusal(train: str, state: ReadOnlyState) -> Refused | None:
    """Why an active train may not leave the block it stands in: rule 5
    refuses the sensor its next move leaves by. Refused `held`, naming that
    block and no holder, whatever it keeps beyond (#1152, #1254)."""
    active = _active(state, train)
    sensor = _leaves_by(state.layout, active.route, active.at)
    if rule_5_may_leave(state.table, sensor):
        return None
    return Refused(
        Refusal.HELD, [{"resource": active.route.blocks[active.at], "holder": ""}]
    )


def _asked(chain: Chain, route: Route, i: int) -> list[str]:
    """The transit at position `i` of `route` and the block beyond it, less
    each already kept ahead of the train in that place."""
    ahead = chain.pieces[chain.told :]
    return [
        piece
        for k, piece in enumerate((route.transits[i], route.blocks[i + 1]))
        if ahead[k : k + 1] != (piece,)
    ]


def _obstacle(table: Table, train: str, piece: str) -> tuple[str, str, str] | None:
    """Why `piece` is not kept for `train`, as rule 1 answers, or, for a
    block, rule 4: (reason, piece named, holder), or None where it may be."""
    refused = rule_1_open(table, train, piece)
    if refused is not None:
        named = refused.obstacles[0]
        return (refused.reason, named["resource"], named["holder"])
    if is_block(piece) and not rule_4_clear(table, piece):
        return (Refusal.HELD, piece, "")
    return None


def _increment_obstacle(
    state: ReadOnlyState, train: str, route: Route, i: int
) -> tuple[str, str, str] | None:
    """Why `train` cannot keep the transit at position `i` of `route` and the
    block beyond it, as `_obstacle` answers for each it asks for, and as rule
    4 answers for the block where it keeps it already; None if it can."""
    table = state.table
    for piece in _asked(table.chains[train], route, i):
        found = _obstacle(table, train, piece)
        if found is not None:
            return found
    into = route.blocks[i + 1]
    if not rule_4_clear(table, into):
        return (Refusal.HELD, into, "")
    return None


class FullRoute:
    """The baseline: launch asks for the entire route or refuses; grant walks
    the route kept, asking only that the block it moves into reads `clear`
    (rule 4)."""

    def __init__(self, layout: Layout, k: int) -> None:
        self._layout = layout
        self._k = k

    @property
    def k(self) -> int:
        return self._k

    def launch(
        self, req: Request, origin: str, depart: str, state: ReadOnlyState
    ) -> Launched | Refused | None:
        routes = _launchable(
            self._layout, self._k, req, origin, depart, state, no_repeat=True
        )
        if routes is None or isinstance(routes, Refused):
            return routes
        reason = ""
        obstacles: list[dict[str, str]] = []
        for tried, route in enumerate(routes, start=1):
            blocking = next(
                (
                    found
                    for piece in route.crossing_order()
                    if (found := _obstacle(state.table, req.train, piece)) is not None
                ),
                None,
            )
            if blocking is None:
                return Launched(route, tried, route.crossing_order())
            reason = reason or blocking[0]
            obstacles.append({"resource": blocking[1], "holder": blocking[2]})
        return Refused(reason, obstacles)

    def grant(self, train: str, state: ReadOnlyState) -> Move | Refused:
        standing = _standing_refusal(train, state)
        if standing is not None:
            return standing
        active = _active(state, train)
        route, i = active.route, active.at
        blocking = _increment_obstacle(state, train, route, i)
        if blocking is not None:
            return Refused(
                blocking[0], [{"resource": blocking[1], "holder": blocking[2]}]
            )
        asked = _asked(state.table.chains[train], route, i)
        return Move(route.blocks[i], route.transits[i], route.blocks[i + 1], asked)

    def reach_ahead(self, train: str, state: ReadOnlyState) -> list[str]:
        """Nothing: the launch asked for the whole route."""
        return []


class Incremental:
    """Each grant asks for the next transit plus block, gated by the
    route-aware banker's safety check. A launch tries up to `k` candidates
    and takes the first whose state after the launch is safe.

    The second increment is asked for separately, while the move runs
    (`reach_ahead`), and not required (ADR-0029): a train that gets it keeps
    two blocks beyond where it stands and its signal shows `clear`, one that
    does not `caution`."""

    def __init__(self, layout: Layout, k: int) -> None:
        self._layout = layout
        self._k = k

    @property
    def k(self) -> int:
        return self._k

    def launch(
        self, req: Request, origin: str, depart: str, state: ReadOnlyState
    ) -> Launched | Refused | None:
        routes = _launchable(self._layout, self._k, req, origin, depart, state)
        if routes is None or isinstance(routes, Refused):
            return routes
        chain = state.table.chains[req.train]
        reason = ""
        obstacles: list[dict[str, str]] = []
        for tried, route in enumerate(routes, start=1):
            increment = [route.transits[0], route.blocks[1]]
            blocking = _increment_obstacle(state, req.train, route, 0)
            if blocking is None:
                # The first move follows the launch once its transit is set
                # (#1425), so the state to check is the one after its grant.
                cur, rem, idle, held = safety_view(state, skip=req.train)
                cur[req.train] = route.blocks[1]
                rem[req.train] = _remaining(route, 1)
                held[req.train] = rule_6_told(
                    state.layout, (*chain.pieces, *increment), route.blocks[1]
                )
                if safe(cur, rem, idle, held):
                    return Launched(route, tried, increment)
                blocking = (
                    Refusal.UNSAFE,
                    *_unsafe_obstacle(route.blocks[1:], state, req.train),
                )
            reason = reason or blocking[0]
            obstacles.append({"resource": blocking[1], "holder": blocking[2]})
        return Refused(reason, obstacles)

    def grant(self, train: str, state: ReadOnlyState) -> Move | Refused:
        standing = _standing_refusal(train, state)
        if standing is not None:
            return standing
        chain = state.table.chains[train]
        active = _active(state, train)
        route, i = active.route, active.at
        transit, into = route.transits[i], route.blocks[i + 1]
        blocking = _increment_obstacle(state, train, route, i)
        if blocking is None:
            asked = _asked(chain, route, i)
            cur, rem, idle, held = safety_view(state, skip=train)
            cur[train] = into
            rem[train] = _remaining(route, i + 1)
            held[train] = rule_6_told(state.layout, (*chain.pieces, *asked), into)
            if safe(cur, rem, idle, held):
                return Move(route.blocks[i], transit, into, asked)
            blocking = (
                Refusal.UNSAFE,
                *_unsafe_obstacle(route.blocks[i + 1 :], state, train),
            )
        return Refused(blocking[0], [{"resource": blocking[1], "holder": blocking[2]}])

    def reach_ahead(self, train: str, state: ReadOnlyState) -> list[str]:
        """The second increment of a train with a move outstanding: the transit
        and block after the block that move enters. [] where the train keeps
        them already, the route ends in that block, or they are obstructed or
        unsafe. Never a refusal: an empty answer is what the `caution` aspect
        reports.

        The safety check is the one the move passed, with the train at the far
        block and keeping the increment beyond it: an ordinary grant made early
        (ADR-0026), so an ordinary check."""
        chain = state.table.chains[train]
        active = _active(state, train)
        route, i = active.route, active.at
        if i + 1 >= len(route.blocks):
            return []  # the route ends in the block the move enters
        transit, into = route.transits[i], route.blocks[i + 1]
        if chain.pieces[chain.told : chain.told + 1] == (transit,):
            return []
        if _increment_obstacle(state, train, route, i) is not None:
            return []
        cur, rem, idle, held = safety_view(state, skip=train)
        cur[train] = route.blocks[i]
        rem[train] = _remaining(route, i)
        held[train] = rule_6_told(
            state.layout, (*chain.pieces, transit, into), route.blocks[i]
        )
        if not safe(cur, rem, idle, held):
            return []
        return [transit, into]


def rule_6_told(layout: Layout, kept: Sequence[str], at: str | None) -> list[str]:
    """Rule 6: the deadlock check is told every piece kept for each train.
    Gives what it is told of a train in block `at`, or of one with no request
    where `at` is None, whose kept track, with the pieces it asks for, is
    `kept`: every piece besides `at`, blocks and transits, ahead or behind,
    and each transit with the transits it conflicts with."""
    told: list[str] = []
    for piece in kept:
        if piece == at:
            continue
        told.append(piece)
        if not is_block(piece):
            connection = piece.partition(".")[0]
            told += [
                other
                for name in layout.connections[connection].transits
                if (other := f"{connection}.{name}") != piece
                and layout.conflicts(piece, other)
            ]
    return told


def _going_nowhere(state: ReadOnlyState, train: str, chain: Chain) -> bool:
    """Whether `train`, on a request, is told to the deadlock check as going
    nowhere: a listed join names it; its next move leaves by a sensor rule 5
    refuses; or its told move has not ended and a sensor the move reads, the
    one it left by or one of the block it was told into, is `unknown`, which
    stops it (difference 7)."""
    if train in state.named_by_join:
        return True
    active = chain.active
    assert active is not None
    route, i = active.route, active.at
    table = state.table
    if i + 1 < len(route.blocks) and not rule_5_may_leave(
        table, _leaves_by(state.layout, route, i)
    ):
        return True
    if chain.ended or i == 0:
        return False
    into = route.blocks[i]
    read = {_leaves_by(state.layout, route, i - 1), f"{into}.A", f"{into}.B"}
    return bool(read & table.unknown_sensors)


def state_view(
    state: ReadOnlyState, skip: str | None = None
) -> tuple[dict[str, str], dict[str, list[str]], list[str], dict[str, list[str]]]:
    """The safe() inputs for the current state with every train on a request
    in them, excluding `skip`, if any.

    A train on a request is in the block it was last told into, `cur`, with
    the rest of its route, transits between its blocks, as `rem`, and what
    rule 6 tells of it as `held`. A train with no request is an idle
    obstacle with every piece rule 6 tells of it, and so is a train told as
    going nowhere (`_going_nowhere`) with its block: it is no train a
    finishing order can count on. The blocks `_still` gives are idle
    obstacles too."""
    cur: dict[str, str] = {}
    rem: dict[str, list[str]] = {}
    held: dict[str, list[str]] = {}
    idle: list[str] = []
    for train, chain in sorted(state.table.chains.items()):
        if train == skip:
            continue
        active = chain.active
        if active is None:
            idle += rule_6_told(state.layout, chain.pieces, None)
            continue
        at = active.route.blocks[active.at]
        told = rule_6_told(state.layout, chain.pieces, at)
        if _going_nowhere(state, train, chain):
            idle += [at, *told]
        else:
            cur[train], rem[train] = at, _remaining(active.route, active.at)
            held[train] = told
    idle += sorted(_still(state))
    return cur, rem, idle, held


def safety_view(
    state: ReadOnlyState, skip: str | None = None
) -> tuple[dict[str, str], dict[str, list[str]], list[str], dict[str, list[str]]]:
    """What a grant is checked against, excluding `skip` (the train whose
    tentative position the caller supplies), if any.

    The largest set of trains that can all finish is judged on the current
    state, with no train skipped. Any other train, unless it is the one asking,
    leaves the check and its pieces are idle obstacles: one stuck train stops
    only itself and those that need its track (#1150). The one asking is
    judged as ever, against that set and these obstacles.

    With every train on a request able to finish this is `state_view`, so
    `safe(*safety_view(state))` always holds. To ask whether a state is safe,
    use `state_view`."""
    able = finishable(*state_view(state))
    cur, rem, idle, held = state_view(state, skip)
    for train in sorted(set(cur) - able):
        idle += [cur.pop(train), *held.pop(train)]
        del rem[train]
    return cur, rem, idle, held


def _unsafe_obstacle(
    remaining: Sequence[str], state: ReadOnlyState, train: str
) -> tuple[str, str]:
    """Name the obstacle behind an unsafe verdict: the first remaining
    block kept for another train, or — the shared-destination case, where
    nothing is kept yet — the block another train's request ends in, or the
    first remaining block `_still` gives, holder "" where no train keeps it.
    A block `_still` gives names no holder, and neither does `train`'s own
    piece (#1254)."""
    table = state.table
    still = _still(state)
    for block in remaining:
        holder = _kept_for(table, block)
        if holder is not None and holder != train:
            return (block, "" if block in still else holder)
    for other, chain in sorted(table.chains.items()):
        if other != train and chain.active is not None:
            dest = chain.active.route.arrival_block
            if dest in remaining:
                return (dest, other)
    for block in remaining:
        if block in still:
            return (block, "")
    holder = _kept_for(table, remaining[-1]) or ""
    return (remaining[-1], "" if holder == train else holder)
