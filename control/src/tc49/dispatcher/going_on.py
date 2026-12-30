"""Which trains the finishing order covers, which leg a train is given next,
and the order kept (`finishing.py`). The rules of both are in DISPATCH.md,
Route selection.

It reads the rules' table and what the dispatcher passes it, and writes
neither.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from itertools import combinations

from bus.inventory import Refusal

from tc49.dispatcher.finishing import Board, Check, Order, OutOfTime
from tc49.dispatcher.legs import Leg, Legs, Spot, stopping_places
from tc49.dispatcher.rules import (
    Refused,
    Table,
    claimant,
    recorded_in,
    rule_1_open,
    rule_5_may_be_told,
    rule_6_told,
    stuck,
    told_into,
)
from tc49.lib.layout import Layout, block_of, opposite_end

DETOUR = 4
"""How many blocks further from the destination a leg of a longer way may
end."""

SECONDS = 1.0
"""How long the searches of one sweep may take, together."""


def stands_still() -> float:
    """A stopwatch that stands still: the searches never run out of time."""
    return 0.0


@dataclass(frozen=True)
class Now:
    """What the choice reads of the dispatcher at one moment."""

    table: Table
    named_by_join: frozenset[str]
    going: Mapping[str, Spot]
    """Where each train is on its request that no listed join names and whose
    route does not reach its destination yet: those under way, the highest
    priority first, then those the order covers that have no leg yet."""
    places: Mapping[str, frozenset[str]]
    """The blocks each train under way takes where its route ends."""


@dataclass(frozen=True)
class Offer:
    """A leg a train may be given, and the finishing order left once it is."""

    leg: Leg
    order: Order


class GoingOn:
    """The legs of one layout with its stopping places, and the last finishing
    order. The trains it covers are those going."""

    def __init__(
        self, layout: Layout, max_train_length: int, stopwatch: Callable[[], float]
    ) -> None:
        """`max_train_length` makes a block long enough to be a stopping place.
        `stopwatch` gives seconds, read as differences alone."""
        self._legs = Legs(layout, stopping_places(layout, max_train_length))
        self._check = Check(self._legs, self._late)
        self._order: Order = ()
        self._stopwatch = stopwatch
        self._began = stopwatch()

    def reaches(self, spot: Spot) -> bool:
        """Whether any route leads from `spot` to the destination."""
        return self._legs.reaches(spot)

    def keep(self, now: Now) -> None:
        """The order kept tried again, or found again for the trains it
        covers, and `SECONDS` given to the searches from now. Called once a
        sweep, at its start. Where the time runs out first, the order stays as
        it was, so that it covers them at the next sweep."""
        self._began = self._stopwatch()
        going = self._covered(now)
        kept = tuple(step for step in self._order if step[0] in going)
        try:
            self._order = self._check.finishing(_board(now, going), kept)
        except OutOfTime:
            self._order = kept

    def cover(self, now: Now, waiting: Mapping[str, Spot]) -> dict[str, Spot]:
        """The trains of `waiting` that the order kept covers from now on, each
        with where it goes on from. `waiting` gives where each stands on its
        request, in the order they are tried, those under way that the order
        left out included. Where the time runs out, those covered so far."""
        covered: dict[str, Spot] = {}
        try:
            self._cover(now, waiting, covered)
        except OutOfTime:
            pass
        return covered

    def _cover(
        self, now: Now, waiting: Mapping[str, Spot], covered: dict[str, Spot]
    ) -> None:
        """`cover`, which puts each train in `covered` once the order kept
        covers it."""
        going = self._covered(now)
        held = _board(now, {}).held
        for train, spot in waiting.items():
            group = {train: spot}
            while train not in covered:
                order = self._check.search(_board(now, {**going, **covered, **group}))
                if order is not None:
                    covered |= group
                    self._order = order
                    break
                wanted = frozenset[str]().union(
                    *(self._legs.reach(where) for where in group.values())
                )
                more = {
                    other: where
                    for other, where in waiting.items()
                    if other not in group
                    and other not in covered
                    and not held[other].isdisjoint(wanted)
                }
                if not more:
                    break
                group |= more
        under_way = any(
            chain.active is not None and not (train in waiting and chain.ended)
            for train, chain in now.table.chains.items()
        )
        if covered or going or under_way:
            return
        for detour in (0, DETOUR):
            spots = {train: spot.within(detour) for train, spot in waiting.items()}
            for n in range(1, len(spots) + 1):
                for trains in combinations(spots, n):
                    group = {train: spots[train] for train in trains}
                    order = self._check.search(_board(now, group))
                    if order is not None:
                        self._order = order
                        covered |= group
                        return

    def offer(self, now: Now, train: str, spot: Spot) -> Offer | Refused | None:
        """The first leg of `train` from `spot` that may be given, with the
        order it leaves; else why the first leg may not be, `unsafe` with no
        obstacles where the time ran out; None where no route leads on from
        there."""
        legs = self._legs.at(spot)
        if not legs:
            return None
        if spot.terms.detour:
            # Its next leg in the order alone, so that it does not circle.
            legs = self.expected(train)[:1] or legs
        going = self._covered(now)
        going.pop(train, None)
        board = _board(now, {**going, train: spot})
        first: Refused | None = None
        out_of_time = False
        for leg in legs:
            refused = _closed(now.table, train, leg, board)
            if refused is None:
                try:
                    order = self._check.giving(board, train, leg, self._order)
                except OutOfTime:
                    out_of_time = True
                    continue
                if order is not None:
                    return Offer(leg, order)
                standing = recorded_in(now.table)
                refused = Refused(
                    train,
                    Refusal.UNSAFE,
                    [
                        {"resource": standing[other], "holder": other}
                        for other in self._check.in_the_way(board, train, leg)
                    ],
                )
            first = first or refused
        if out_of_time:
            return Refused(train, Refusal.UNSAFE, [])
        return first

    def give(self, offer: Offer) -> None:
        """The order `offer` leaves, kept once its leg is given."""
        self._order = offer.order

    def expected(self, train: str) -> tuple[Leg, ...]:
        """The legs of `train` in the order kept, () where it covers none."""
        return tuple(leg for each, leg in self._order if each == train)

    def _covered(self, now: Now) -> dict[str, Spot]:
        """The trains going that the order kept covers."""
        covered = {train for train, _ in self._order}
        return {t: where for t, where in now.going.items() if t in covered}

    def _late(self) -> bool:
        """Whether the searches of this pass have had their time."""
        return self._stopwatch() - self._began >= SECONDS


def _board(now: Now, going: Mapping[str, Spot]) -> Board:
    """What the check is told now, with `going` the trains it brings to their
    destinations."""
    table, named = now.table, now.named_by_join
    return Board(
        {train: rule_6_told(table, train, named, now.places) for train in table.chains},
        going,
    )


def _closed(table: Table, train: str, leg: Leg, board: Board) -> Refused | None:
    """Why `leg` may not be given to `train` whatever the check says, or
    None."""

    def held(piece: str, holder: str) -> Refused:
        return Refused(train, Refusal.HELD, [{"resource": piece, "holder": holder}])

    chain = table.chains[train]
    if not rule_5_may_be_told(table, train):
        return held(told_into(chain), "")
    first = leg.route.transits[0]
    if chain.active is None and first not in chain.pieces:
        refused = rule_1_open(table, train, first)
        if refused is not None:
            return refused
    if leg.route.blocks[1] == leg.route.blocks[0]:
        return held(leg.route.blocks[0], "")
    out_of_use = stuck(table)
    for block in leg.route.blocks:
        if block in out_of_use:
            return held(block, "")
    for block in sorted(leg.place):
        holder = claimant(table, block, train)
        if holder is not None:
            return held(block, holder)
    holder = board.holder(train, leg)
    if holder is not None:
        piece = next(p for p in leg.pieces if p in board.held[holder])
        return held(piece, holder)
    entries = leg.route.entries(table.layout)
    for other, each in table.chains.items():
        active = each.active
        if other == train or active is None:
            continue
        for end in active.route.entries(table.layout)[max(active.at, 1) - 1 :]:
            if opposite_end(end) in entries:
                return held(block_of(end), other)
    return None
