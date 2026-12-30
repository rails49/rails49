"""The finishing order: legs from stopping place to stopping place, one after
the other, that bring every train under way to its destination; the search for
one; and whether a leg may be given (#2281, *The check*).

A train counts where its leg ends: once given a leg, it holds that leg's place
alone. A train at rest holds every piece kept for it (rule 6). Each train the
order does not cover stands for good where it holds.
"""

from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from tc49.dispatcher.legs import Leg, Spot, Trip, Ways
from tc49.dispatcher.rules import Table
from tc49.lib.layout import is_block

type Step = tuple[str, Leg]
type Order = tuple[Step, ...]


@dataclass(frozen=True)
class Board:
    """What the check is told: each train with the pieces it holds (`rule_6_told`),
    and each train under way that it brings to its destination, with its trip
    and where it is on it, in the order the trains are tried."""

    held: Mapping[str, frozenset[str]]
    going: Mapping[str, tuple[Trip, Spot]]

    def after(self, train: str, leg: Leg) -> "Board":
        """The board with `train` at the end of `leg`."""
        going = dict(self.going)
        if leg.arrives:
            going.pop(train, None)
        else:
            going[train] = (self.going[train][0], leg.then)
        return Board({**self.held, train: frozenset({leg.place})}, going)

    def holder(self, train: str, leg: Leg) -> str | None:
        """A train other than `train` that holds a piece of `leg` past its
        first block, or None where the leg is open."""
        for other, pieces in self.held.items():
            if other != train and not pieces.isdisjoint(leg.pieces):
                return other
        return None

    def key(self) -> tuple[frozenset[object], frozenset[object]]:
        return frozenset(self.held.items()), frozenset(self.going.items())


def rule_6_told(
    table: Table, train: str, named_by_join: AbstractSet[str]
) -> frozenset[str]:
    """What the check is told of `train` (rule 6): the place of the leg it is
    on while it is under way, and at rest every piece kept for it, each transit
    with the transits it conflicts with. A train in `named_by_join`, which a
    listed join names, counts where it stands."""
    chain = table.chains[train]
    active = chain.active
    if (
        active is not None
        and train not in named_by_join
        and (not chain.ended or active.at + 1 < len(active.route.blocks))
    ):
        return frozenset({active.route.arrival_block})
    layout = table.layout
    held = set(chain.pieces)
    for piece in chain.pieces:
        if not is_block(piece):
            connection = piece.partition(".")[0]
            held.update(
                other
                for name in layout.connections[connection].transits
                if layout.conflicts(piece, other := f"{connection}.{name}")
            )
    return frozenset(held)


def finishing(ways: Ways, board: Board, kept: Order) -> Order:
    """`kept` where it still holds on `board`; otherwise an order for every
    train going, or else for as many as can arrive, tried in board order. A
    train the order leaves out waits as if it had not started."""
    if _holds(ways, board, kept):
        return kept
    found = _search(ways, board, None)
    if found is not None:
        return found
    order: Order = ()
    covered: dict[str, tuple[Trip, Spot]] = {}
    for train, trip in board.going.items():
        trial = Board(board.held, {**covered, train: trip})
        found = _search(ways, trial, None)
        if found is not None:
            order, covered = found, dict(trial.going)
    return order


def giving(ways: Ways, board: Board, train: str, leg: Leg, kept: Order) -> Order | None:
    """The order left once `train`, going on `board`, is given `leg`, or None
    where the leg may not be given. For a train `kept` covers it is shorter
    than `kept`; the train's next leg in `kept` leaves `kept` less that leg
    where that still holds."""
    then = board.after(train, leg)
    mine = next((i for i, (t, _) in enumerate(kept) if t == train), None)
    if mine is None:
        return _search(ways, then, None)
    rest = kept[:mine] + kept[mine + 1 :]
    if kept[mine][1] == leg and _holds(ways, then, rest):
        return rest
    return _search(ways, then, len(kept))


def in_the_way(ways: Ways, board: Board, train: str, leg: Leg) -> list[str]:
    """The trains in the way once `train` is given `leg`: each that holds a
    piece `train` may take on to its destination, and each going that may take
    the block `train` would hold or a piece `train` may take."""
    then = board.after(train, leg)

    def reach(each: str) -> frozenset[str]:
        if each not in then.going:
            return frozenset()
        trip, spot = then.going[each]
        return ways.ahead(trip, spot) | ways.last_places(trip)

    mine = reach(train)
    return sorted(
        other
        for other, pieces in then.held.items()
        if other != train
        and (
            not (pieces | reach(other)).isdisjoint(mine)
            or not then.held[train].isdisjoint(reach(other))
        )
    )


def _holds(ways: Ways, board: Board, order: Order) -> bool:
    """Whether `order` brings every train going on `board` to its destination."""
    for train, leg in order:
        if train not in board.going or leg not in ways.legs(*board.going[train]):
            return False
        if board.holder(train, leg) is not None:
            return False
        board = board.after(train, leg)
    return not board.going


def _search(ways: Ways, board: Board, limit: int | None) -> Order | None:
    """An order for every train going on `board`, shorter than `limit` where
    it is given, or None."""
    seen: dict[object, int] = {}
    todo: list[tuple[Board, Order]] = [(board, ())]
    while todo:
        board, order = todo.pop()
        if not _last_places_suffice(ways, board):
            continue
        board, order = _home(ways, board, order)
        if limit is not None and len(order) + len(board.going) >= limit:
            continue
        if not board.going:
            return order
        steps = [
            (train, leg)
            for train, trip in board.going.items()
            for leg in ways.legs(*trip)
            if board.holder(train, leg) is None
        ]
        # The last one is tried first: a train that arrives stands in the way
        # from then on, so it goes later.
        for train, leg in sorted(steps, key=lambda step: not step[1].arrives):
            then, n = board.after(train, leg), len(order) + 1
            key = then.key()
            if key in seen and (limit is None or seen[key] <= n):
                continue
            seen[key] = n
            todo.append((then, (*order, (train, leg))))
    return None


def _home(ways: Ways, board: Board, order: Order) -> tuple[Board, Order]:
    """Each train that can go straight to its destination, in nobody's way
    there, sent there first: it is not searched over."""
    going = True
    while going:
        going = False
        for train in board.going:
            legs = _straight_home(ways, board, train)
            if legs is not None:
                for leg in legs:
                    board, order = board.after(train, leg), (*order, (train, leg))
                going = True
                break
    return board, order


def _straight_home(ways: Ways, board: Board, train: str) -> tuple[Leg, ...] | None:
    """The legs by which `train` goes to its destination while nobody else
    moves and ends where no other train going may pass, or None."""
    trip = board.going[train][0]
    others = [t for t in board.going if t != train]
    seen: set[Spot] = set()
    todo: list[tuple[Board, tuple[Leg, ...]]] = [(board, ())]
    while todo:
        here, taken = todo.pop()
        for leg in ways.legs(trip, here.going[train][1]):
            if here.holder(train, leg) is not None:
                continue
            then = here.after(train, leg)
            if not leg.arrives:
                if leg.then not in seen:
                    seen.add(leg.then)
                    todo.append((then, (*taken, leg)))
                continue
            in_the_way = any(
                leg.place in ways.ahead(*board.going[other]) for other in others
            )
            if not in_the_way and _last_places_suffice(ways, then):
                return (*taken, leg)
    return None


def _last_places_suffice(ways: Ways, board: Board) -> bool:
    """Whether each train going can have a last place of its own on which no
    train stands for good. If not, no order works."""
    choices = sorted(
        (
            [
                place
                for place in ways.last_places(trip)
                if all(
                    other == train or other in board.going
                    for other, pieces in board.held.items()
                    if place in pieces
                )
            ]
            for train, (trip, _) in board.going.items()
        ),
        key=len,
    )

    def give(n: int, taken: frozenset[str]) -> bool:
        return n == len(choices) or any(
            place not in taken and give(n + 1, taken | {place}) for place in choices[n]
        )

    return give(0, frozenset())
