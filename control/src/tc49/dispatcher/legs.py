"""The stopping places of a layout, and the legs a train can take from where
it is.

A leg runs from the block a train leaves, by the end it leaves by, to the next
stopping place, via or destination, its place. A route is a train's legs one
after the other, and it may pass a block more than once.
"""

from collections import deque
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from random import Random
from typing import NamedTuple

from tc49.dispatcher.rules import Route
from tc49.lib.layout import Layout, block_of, is_block, opposite_end
from tc49.lib.roster import LIGHT_ENGINE


def stopping_places(layout: Layout, max_train_length: int) -> frozenset[str]:
    """The blocks at least `max_train_length` mm long that other trains can
    get around, that are terminal, or that are one-way. A block others can get
    around is one without which the track plan still holds together."""
    joins = {
        block: [layout.end_connection.get(f"{block}.{end}") for end in "AB"]
        for block in layout.blocks
    }
    found: set[str] = set()
    for block, (a, b) in joins.items():
        if layout.blocks[block] < max_train_length:
            continue
        if a is None or b is None or block in layout.one_way:
            found.add(block)
            continue
        seen, todo = {a}, [a]
        while todo:
            here = todo.pop()
            for other, ends in joins.items():
                if other != block and here in ends:
                    todo += [c for c in ends if c is not None and c not in seen]
                    seen.update(c for c in ends if c is not None)
        if b in seen:
            found.add(block)
    return frozenset(found)


def moves_to_stand(
    layout: Layout, length: int, under: Sequence[str], ahead: Sequence[str]
) -> int:
    """How many moves of `ahead`, a transit and a block each in the order
    run, a train `length` mm long that covers `under`, tail first, makes
    before it stands across no transit that conflicts with another; all of
    them where it never does. A transit counts no length."""
    track, moves = list(under), len(ahead) // 2
    for n in range(1, moves + 1):
        track = _covered(layout, length, [*track, *ahead[2 * n - 2 : 2 * n]])
        if not any(_crossed(layout, piece) for piece in track):
            return n
    return moves


def _covered(layout: Layout, length: int, track: list[str]) -> list[str]:
    """The pieces at the head of `track` that a train `length` mm long covers
    with its nose at the far end of the last."""
    total = 0
    for i in range(len(track) - 1, -1, -1):
        if is_block(track[i]):
            total += layout.blocks[track[i]]
            if total >= length:
                return track[i:]
    return track


def _crossed(layout: Layout, piece: str) -> bool:
    """Whether `piece` is a transit that conflicts with another."""
    if is_block(piece):
        return False
    connection = piece.partition(".")[0]
    others = (
        f"{connection}.{name}" for name in layout.connections[connection].transits
    )
    return any(other != piece and layout.conflicts(piece, other) for other in others)


def place_of(layout: Layout, length: int, route: Route) -> frozenset[str]:
    """The blocks a train `length` mm long takes where `route` ends: the last,
    and the one before as well where the train is longer than the last."""
    last = route.arrival_block
    if len(route.blocks) > 1 and layout.blocks[last] < length:
        return frozenset({last, route.blocks[-2]})
    return frozenset({last})


@dataclass(frozen=True)
class Terms:
    """What the legs of a request depend on, fixed when it starts. `points`
    are the ends of each via in route order, and last the arrival ends.
    `closed` are the blocks the train does not take for its kind
    (`closed_to`). `chance` is the request's id, from which chance picks
    between equal legs. `detour` is how many blocks further from the
    destination than where it begins a leg may end; at 0 it leads along a
    shortest route."""

    points: tuple[frozenset[str], ...]
    length: int
    closed: frozenset[str]
    short_blocks: bool
    chance: str
    detour: int = 0

    @cached_property
    def shared(self) -> "Terms":
        """These terms without the request's id: what every request shares."""
        return replace(self, chance="")

    @cached_property
    def legs(self) -> dict[tuple[str, int], tuple["Leg", ...]]:
        """The legs found for these terms, by the end and the points passed
        (`Legs.at`). They go with the terms when the request ends."""
        return {}


class Spot(NamedTuple):
    """Where a train is on a request with `terms`: the end it leaves its block
    by, and how many of the points it has passed."""

    terms: Terms
    end: str
    passed: int

    def within(self, detour: int) -> "Spot":
        """This spot with the legs of `detour` (`Terms`)."""
        return self._replace(terms=replace(self.terms, detour=detour))


@dataclass(frozen=True)
class Leg:
    """A leg: `route` from the block left to the place, whether it ends at the
    destination, where the train is on its request at its end, and the blocks
    it takes there (`place_of`)."""

    route: Route
    arrives: bool
    then: Spot
    place: frozenset[str]

    @property
    def pieces(self) -> tuple[str, ...]:
        """Its transits and blocks after the first block, in the order run."""
        return tuple(self.route.crossing_order())


def closed_to(
    layout: Layout, kind: str | None, named: frozenset[str]
) -> frozenset[str]:
    """The blocks a train of `kind` is not routed over: those that do not admit
    it, but for the ones its request has `named`. A light engine goes
    anywhere."""
    if kind == LIGHT_ENGINE:
        return frozenset()
    return frozenset(
        block
        for block, kinds in layout.admits.items()
        if kind not in kinds and block not in named
    )


class Legs:
    """The legs on one layout with its stopping places. A route's length is
    the number of blocks it enters, and a shortest route to the destination
    is one that enters the fewest. What it finds is kept, so each question is
    worked out once. It is kept without the request's id (`Terms.chance`),
    so it does not grow with the number of requests; the order chance gives
    is kept on the request's terms and goes with them."""

    def __init__(self, layout: Layout, places: frozenset[str]) -> None:
        self.layout = layout
        self.places = places
        # Each leg with the blocks the train enters to its destination by
        # way of it, the leg's `then` without the request's id.
        self._at: dict[Spot, tuple[tuple[Leg, int], ...]] = {}
        self._distance: dict[Spot, int | None] = {}
        self._ahead: dict[Spot, frozenset[str]] = {}
        self._last_places: dict[Terms, frozenset[frozenset[str]]] = {}

    def at(self, spot: Spot) -> tuple[Leg, ...]:
        """The legs from `spot` within its `detour`, those on a shorter route
        to the destination first. Between equal ones chance decides, drawn
        from `chance` and the spot, so the same request at the same spot
        takes the same leg."""
        found = spot.terms.legs.get((spot.end, spot.passed))
        if found is None:
            found = self._order(spot)
            spot.terms.legs[spot.end, spot.passed] = found
        return found

    def _order(self, spot: Spot) -> tuple[Leg, ...]:
        """The legs of `at`, put in order."""
        shared = _shared(spot)
        if shared not in self._at:
            total = self.distance(shared)
            self._at[shared] = tuple(
                (leg, self._blocks_to_go(leg))
                for leg in (
                    []
                    if total is None
                    else sorted(
                        self._every_leg(shared, total),
                        key=lambda leg: leg.route.blocks,
                    )
                )
            )
        found = list(self._at[shared])
        Random(f"{spot.terms.chance} {spot.end} {spot.passed}").shuffle(found)
        found.sort(key=lambda each: each[1])
        terms = spot.terms
        return tuple(
            Leg(leg.route, leg.arrives, leg.then._replace(terms=terms), leg.place)
            for leg, _ in found
        )

    def _blocks_to_go(self, leg: Leg) -> int:
        """How many blocks the train enters to its destination by way of
        `leg` and a shortest route on from its end."""
        rest = 0 if leg.arrives else self.distance(leg.then)
        assert rest is not None  # `_every_leg` gives no leg that ends nowhere
        return len(leg.route.transits) + rest

    def reaches(self, spot: Spot) -> bool:
        """Whether any route leads from `spot` to the destination."""
        return self.distance(spot) is not None

    def ahead(self, spot: Spot) -> frozenset[str]:
        """The blocks and transits the train may take from `spot` before its
        destination, on any of its legs."""
        spot = _shared(spot)
        if spot not in self._ahead:
            pieces: set[str] = set()
            seen, todo = {spot}, [spot]
            while todo:
                for leg in self.at(todo.pop()):
                    pieces.update(leg.pieces[:-1] if leg.arrives else leg.pieces)
                    if not leg.arrives and leg.then not in seen:
                        seen.add(leg.then)
                        todo.append(leg.then)
            self._ahead[spot] = frozenset(pieces)
        return self._ahead[spot]

    def last_places(self, terms: Terms) -> frozenset[frozenset[str]]:
        """The blocks the train takes at each place a request with `terms`
        can end at, entered from each block it can come from."""
        terms = terms.shared
        if terms not in self._last_places:
            self._last_places[terms] = frozenset(
                place_of(
                    self.layout,
                    terms.length,
                    Route((block_of(behind), block_of(end)), (transit,)),
                )
                for end in terms.points[-1]
                for transit, behind in self.layout.transits_at(end)
            )
        return self._last_places[terms]

    def distance(self, spot: Spot) -> int | None:
        """How many blocks the train enters from `spot` to its destination on
        a shortest route, or None where no route leads there."""
        spot = _shared(spot)
        if spot not in self._distance:
            self._distance[spot] = self._breadth_first(spot)
        return self._distance[spot]

    def _breadth_first(self, spot: Spot) -> int | None:
        seen, todo = {spot}, deque([(spot, 0)])
        while todo:
            here, n = todo.popleft()
            for _, entry, after, arrives in self._next(
                here.terms, here.end, here.passed
            ):
                if arrives:
                    return n + 1
                there = Spot(here.terms, opposite_end(entry), after)
                if there not in seen:
                    seen.add(there)
                    todo.append((there, n + 1))
        return None

    def _next(
        self, terms: Terms, end: str, passed: int
    ) -> Iterator[tuple[str, str, int, bool]]:
        """For each block the train may enter after `end`: the transit, the end
        it enters by, the points passed then, and whether it arrives."""
        layout = self.layout
        point, last = terms.points[passed], passed + 1 == len(terms.points)
        for transit, entry in layout.transits_at(end):
            block = block_of(entry)
            if block in terms.closed or not layout.may_enter(entry):
                continue
            if not terms.short_blocks and layout.blocks[block] < terms.length:
                continue
            here = entry in point
            yield transit, entry, passed + (here and not last), here and last

    def _every_leg(self, spot: Spot, distance: int) -> Iterator[Leg]:
        """Each leg from `spot`, which is `distance` from the destination,
        within its `detour`: no block is entered twice by one end on it."""
        terms, start = spot.terms, block_of(spot.end)
        todo: list[tuple[str, tuple[str, ...], tuple[str, ...], tuple[str, ...], int]]
        todo = [(spot.end, (start,), (), (), spot.passed)]
        while todo:
            end, blocks, transits, entries, passed = todo.pop()
            for transit, entry, after, arrives in self._next(terms, end, passed):
                if entry in entries:
                    continue
                route = Route((*blocks, block_of(entry)), (*transits, transit))
                then = Spot(terms, opposite_end(entry), after)
                rest = 0 if arrives else self.distance(then)
                if rest is None:
                    continue
                if not terms.detour and len(route.transits) + rest > distance:
                    continue
                if after != passed or arrives or block_of(entry) in self.places:
                    if rest <= distance + terms.detour:
                        place = place_of(self.layout, terms.length, route)
                        yield Leg(route, arrives, then, place)
                else:
                    todo.append(
                        (
                            then.end,
                            route.blocks,
                            route.transits,
                            (*entries, entry),
                            after,
                        )
                    )


def _shared(spot: Spot) -> Spot:
    """`spot` without the request's id: what every request shares."""
    return spot._replace(terms=spot.terms.shared)
