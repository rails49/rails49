"""The stopping places of a layout, and the legs a train can take from where
it is (#2281, *Stopping places* and *Routes*).

A leg runs from the block a train leaves, by the end it leaves by, to the next
stopping place, via or destination, its place. A route is a train's legs one
after the other, and it may pass a block more than once.
"""

from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass
from typing import NamedTuple

from tc49.dispatcher.rules import Route
from tc49.lib.layout import Layout, block_of, opposite_end
from tc49.lib.roster import LIGHT_ENGINE


def stopping_places(layout: Layout, longest: int) -> frozenset[str]:
    """The blocks at least `longest` mm long that other trains can get
    around, that are terminal, or that are one-way. A block others can get
    around is one without which the track plan still holds together."""
    joins = {
        block: [layout.end_connection.get(f"{block}.{end}") for end in "AB"]
        for block in layout.blocks
    }
    found: set[str] = set()
    for block, (a, b) in joins.items():
        if layout.blocks[block] < longest:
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


@dataclass(frozen=True)
class Trip:
    """What the legs of a request depend on. `points` are the ends of each via
    in route order, and last the arrival ends. `closed` are the blocks the
    train does not take for its kind (`closed_to`)."""

    points: tuple[frozenset[str], ...]
    length: int
    closed: frozenset[str]
    short_blocks: bool


class Spot(NamedTuple):
    """Where a train is on its trip: the end it leaves its block by, and how
    many of the trip's points it has passed."""

    end: str
    passed: int


@dataclass(frozen=True)
class Leg:
    """A leg: `route` from the block left to the place, the vias passed at its
    end, and whether it ends at the destination."""

    route: Route
    passed: int
    arrives: bool
    entries: tuple[str, ...]  # the end it enters each block by after the first

    @property
    def place(self) -> str:
        return self.route.arrival_block

    @property
    def then(self) -> Spot:
        """Where the train is on its trip at the leg's end."""
        return Spot(opposite_end(self.entries[-1]), self.passed)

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


class Ways:
    """The legs of the trips on one layout with its stopping places. What it
    finds is kept, so each question is worked out once."""

    def __init__(self, layout: Layout, places: frozenset[str]) -> None:
        self.layout = layout
        self.places = places
        self._legs: dict[tuple[Trip, Spot], tuple[Leg, ...]] = {}
        self._distance: dict[tuple[Trip, Spot], int | None] = {}
        self._ahead: dict[tuple[Trip, Spot], frozenset[str]] = {}

    def legs(self, trip: Trip, spot: Spot) -> tuple[Leg, ...]:
        """The legs from `spot` that lie on a shortest way to the destination,
        the one with the smallest block names first."""
        key = trip, spot
        if key not in self._legs:
            total = self.distance(trip, spot)
            shortest = [
                leg
                for leg in self._every_leg(trip, spot)
                if total is not None and self._trip_by(trip, leg) == total
            ]
            self._legs[key] = tuple(sorted(shortest, key=lambda leg: leg.route.blocks))
        return self._legs[key]

    def _trip_by(self, trip: Trip, leg: Leg) -> int | None:
        """How many blocks the train enters to its destination by way of
        `leg`, or None where no way goes on from its end."""
        if leg.arrives:
            return len(leg.entries)
        rest = self.distance(trip, leg.then)
        return None if rest is None else len(leg.entries) + rest

    def reaches(self, trip: Trip, spot: Spot) -> bool:
        """Whether any way leads from `spot` to the destination."""
        return self.distance(trip, spot) is not None

    def ahead(self, trip: Trip, spot: Spot) -> frozenset[str]:
        """The blocks the train may take from `spot` before its destination,
        on any of its legs."""
        key = trip, spot
        if key not in self._ahead:
            blocks: set[str] = set()
            seen, todo = {spot}, [spot]
            while todo:
                for leg in self.legs(trip, todo.pop()):
                    line = (
                        leg.route.blocks[1:-1] if leg.arrives else leg.route.blocks[1:]
                    )
                    blocks.update(line)
                    if not leg.arrives and leg.then not in seen:
                        seen.add(leg.then)
                        todo.append(leg.then)
            self._ahead[key] = frozenset(blocks)
        return self._ahead[key]

    @staticmethod
    def last_places(trip: Trip) -> frozenset[str]:
        """The blocks the trip can end in."""
        return frozenset(block_of(end) for end in trip.points[-1])

    def distance(self, trip: Trip, spot: Spot) -> int | None:
        """How many blocks the train enters from `spot` to its destination on
        a shortest way, or None where no way leads there."""
        key = trip, spot
        if key not in self._distance:
            self._distance[key] = self._breadth_first(trip, spot)
        return self._distance[key]

    def _breadth_first(self, trip: Trip, spot: Spot) -> int | None:
        seen, todo = {spot}, deque([(spot, 0)])
        while todo:
            (end, passed), n = todo.popleft()
            for _, entry, after, arrives in self._next(trip, end, passed):
                if arrives:
                    return n + 1
                there = Spot(opposite_end(entry), after)
                if there not in seen:
                    seen.add(there)
                    todo.append((there, n + 1))
        return None

    def _next(
        self, trip: Trip, end: str, passed: int
    ) -> Iterator[tuple[str, str, int, bool]]:
        """For each block the train may enter after `end`: the transit, the end
        it enters by, the points passed then, and whether it arrives."""
        layout = self.layout
        point, last = trip.points[passed], passed + 1 == len(trip.points)
        for transit, entry in layout.transits_at(end):
            block = block_of(entry)
            if block in trip.closed or not layout.may_enter(entry):
                continue
            if not trip.short_blocks and layout.blocks[block] < trip.length:
                continue
            here = entry in point
            yield transit, entry, passed + (here and not last), here and last

    def _every_leg(self, trip: Trip, spot: Spot) -> Iterator[Leg]:
        """Each leg from `spot`: no block is entered twice by one end on it."""
        start = block_of(spot.end)
        todo: list[tuple[str, tuple[str, ...], tuple[str, ...], tuple[str, ...], int]]
        todo = [(spot.end, (start,), (), (), spot.passed)]
        while todo:
            end, blocks, transits, entries, passed = todo.pop()
            for transit, entry, after, arrives in self._next(trip, end, passed):
                if entry in entries:
                    continue
                route = Route((*blocks, block_of(entry)), (*transits, transit))
                into = (*entries, entry)
                if after != passed or arrives or block_of(entry) in self.places:
                    yield Leg(route, after, arrives, into)
                else:
                    todo.append(
                        (opposite_end(entry), route.blocks, route.transits, into, after)
                    )
