"""Which trains start, which leg a train is given next, and the finishing
order the dispatcher keeps (`finishing.py`).

A train starts when the order kept can cover it: from then on every leg given
leaves an order in which it arrives too. Until its first leg it waits as
before.

A train gets a leg when all of these hold: rule 5 lets it be told; for a train
at rest, rule 1 opens the leg's first transit; the leg's first move does not
go back into the block the train stands in; no block of the leg is disputed or
has a sensor `unknown`; no other train has a claim on its place
(`rules.claimant`); no other train holds a piece of it in the check's sense; no
train under way comes the other way on it; and the check finds a finishing
order once it is given. Of the legs a train may take, the first that may be
given is offered; else the refusal of the first.

It reads the rules' table and what the dispatcher passes it, and keeps the
finishing order alone.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from itertools import combinations

from bus.inventory import Refusal

from tc49.dispatcher.finishing import (
    Board,
    Order,
    finishing,
    for_all,
    giving,
    in_the_way,
)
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
"""How many blocks more than a shortest route a longer way may enter."""


@dataclass(frozen=True)
class Now:
    """What the choice reads of the dispatcher at one moment: the rules'
    table, the trains a listed join names, each train whose route does not
    reach its destination yet and that no listed join names, the highest
    priority first and then the trains started with no leg, with where it is
    on its request, and each train with a request under way with the blocks it
    takes where its route ends."""

    table: Table
    named_by_join: frozenset[str]
    going: Mapping[str, Spot]
    places: Mapping[str, frozenset[str]]


@dataclass(frozen=True)
class Offer:
    """A leg `train` may be given, and the finishing order left once it is."""

    train: str
    leg: Leg
    order: Order


class GoingOn:
    """The legs of one layout with its stopping places, and the last finishing
    order. The trains it covers are those going."""

    def __init__(self, layout: Layout, longest: int) -> None:
        """`longest` is the maximum train length, which makes a block long
        enough to be a stopping place."""
        self._legs = Legs(layout, stopping_places(layout, longest))
        self._order: Order = ()

    def reaches(self, spot: Spot) -> bool:
        """Whether any route leads from `spot` to the destination."""
        return self._legs.reaches(spot)

    def keep(self, now: Now) -> None:
        """The order kept where it still holds, or found again for the trains
        going that it covers. A train it no longer covers waits as if it had
        not started."""
        covered = {train for train, _ in self._order}
        going = {t: where for t, where in now.going.items() if t in covered}
        kept = tuple(step for step in self._order if step[0] in going)
        self._order = finishing(self._legs, _board(now, going), kept)

    def start(self, now: Now, waiting: Mapping[str, Spot]) -> dict[str, Spot]:
        """The trains of `waiting`, each with where it stands on its request,
        that start: the order kept covers them from then on, and each is
        given with where it starts from. They are tried in the order of
        `waiting`: each alone, then together with the waiting trains that
        stand where it may go, then with those that stand where these may
        go. Where no train is under way and none of them starts, every
        combination of them is tried, the smaller first, by the shortest legs
        and then by legs up to `DETOUR` blocks longer."""
        covered = {train for train, _ in self._order}
        going = {t: where for t, where in now.going.items() if t in covered}
        held = _board(now, {}).held
        started: dict[str, Spot] = {}
        for train, spot in waiting.items():
            group = {train: spot}
            while train not in started:
                order = for_all(self._legs, _board(now, {**going, **started, **group}))
                if order is not None:
                    started |= group
                    self._order = order
                    break
                wanted = frozenset[str]().union(
                    *(
                        self._legs.ahead(s).union(*self._legs.last_places(s.terms))
                        for s in group.values()
                    )
                )
                more = {
                    other: where
                    for other, where in waiting.items()
                    if other not in group
                    and other not in started
                    and not held[other].isdisjoint(wanted)
                }
                if not more:
                    break
                group |= more
        under_way = any(chain.active for chain in now.table.chains.values())
        if started or now.going or under_way:
            return started
        for detour in (0, DETOUR):
            spots = {
                train: spot._replace(terms=replace(spot.terms, detour=detour))
                for train, spot in waiting.items()
            }
            for n in range(1, len(spots) + 1):
                for trains in combinations(spots, n):
                    group = {train: spots[train] for train in trains}
                    order = for_all(self._legs, _board(now, group))
                    if order is not None:
                        self._order = order
                        return group
        return started

    def offer(self, now: Now, train: str, spot: Spot) -> Offer | Refused | None:
        """The first leg of `train` from `spot` that may be given, with the
        order it leaves; else why the first leg may not be; None where no
        route leads on from there. A train on a longer way that the order
        covers takes its next leg in the order, so that it does not circle."""
        legs = self._legs.at(spot)
        if not legs:
            return None
        if spot.terms.detour:
            legs = self.expected(train)[:1] or legs
        covered = {each for each, _ in self._order}
        going = {
            t: where for t, where in now.going.items() if t != train and t in covered
        }
        board = _board(now, {**going, train: spot})
        first: Refused | None = None
        for leg in legs:
            refused = _closed(now.table, train, leg, board)
            if refused is None:
                order = giving(self._legs, board, train, leg, self._order)
                if order is not None:
                    return Offer(train, leg, order)
                standing = recorded_in(now.table)
                refused = Refused(
                    train,
                    Refusal.UNSAFE,
                    [
                        {"resource": standing[other], "holder": other}
                        for other in in_the_way(self._legs, board, train, leg)
                    ],
                )
            first = first or refused
        return first

    def give(self, offer: Offer) -> None:
        """The order `offer` leaves, kept once its leg is given."""
        self._order = offer.order

    def expected(self, train: str) -> tuple[Leg, ...]:
        """The legs of `train` in the order kept, () where it covers none."""
        return tuple(leg for each, leg in self._order if each == train)


def _board(now: Now, going: Mapping[str, Spot]) -> Board:
    """What the check is told now, with `going` the trains it brings to their
    destinations."""
    table, named = now.table, now.named_by_join
    return Board(
        {train: rule_6_told(table, train, named, now.places) for train in table.chains},
        going,
    )


def _closed(table: Table, train: str, leg: Leg, board: Board) -> Refused | None:
    """Why `leg` may not be given to `train` whatever the check says, or None:
    each condition of the module's but the check's. Each is `held` but rule
    1's, which gives its own reason."""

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
