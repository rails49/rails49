"""The finishing order: legs from stopping place to stopping place, one after
the other, that bring every train under way to its destination; the search for
one; and whether one is left once a train is given a leg.

A train counts where its leg ends: once given a leg, it holds that leg's place
alone. A train at rest holds every piece kept for it (rule 6). Each train the
order does not cover stands for good where it holds.

Each search is handed `late`, which says whether its time is up. It looks
before each board it takes up, and raises `OutOfTime` once it is: a search cut
off is not one that found nothing.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from tc49.dispatcher.legs import Leg, Legs, Spot

type Step = tuple[str, Leg]
type Order = tuple[Step, ...]


class OutOfTime(Exception):
    """A search was cut off because its time was up."""


@dataclass(frozen=True)
class Board:
    """What the check is told: each train with the pieces it holds (rule 6),
    and each train under way that it brings to its destination, with where it
    is on its request, in the order the trains are tried."""

    held: Mapping[str, frozenset[str]]
    going: Mapping[str, Spot]

    def after(self, train: str, leg: Leg) -> "Board":
        """The board with `train` at the end of `leg`."""
        going = dict(self.going)
        if leg.arrives:
            going.pop(train, None)
        else:
            going[train] = leg.then
        return Board({**self.held, train: leg.place}, going)

    def holder(self, train: str, leg: Leg) -> str | None:
        """A train other than `train` that holds a piece of `leg` past its
        first block, or None where the leg is open."""
        for other, pieces in self.held.items():
            if other != train and not pieces.isdisjoint(leg.pieces):
                return other
        return None

    def key(self) -> tuple[frozenset[object], frozenset[object]]:
        return frozenset(self.held.items()), frozenset(self.going.items())


def finishing(legs: Legs, board: Board, kept: Order, late: Callable[[], bool]) -> Order:
    """`kept` where it still holds on `board`; otherwise an order for every
    train going, or else for as many as can arrive, tried in board order. A
    train the order leaves out waits as if it had not started."""
    if _holds(legs, board, kept):
        return kept
    found = _search(legs, board, None, late)
    if found is not None:
        return found
    order: Order = ()
    covered: dict[str, Spot] = {}
    for train, spot in board.going.items():
        trial = Board(board.held, {**covered, train: spot})
        found = _search(legs, trial, None, late)
        if found is not None:
            order, covered = found, dict(trial.going)
    return order


def for_all(legs: Legs, board: Board, late: Callable[[], bool]) -> Order | None:
    """An order for every train going on `board`, or None."""
    return _search(legs, board, None, late)


def giving(
    legs: Legs,
    board: Board,
    train: str,
    leg: Leg,
    kept: Order,
    late: Callable[[], bool],
) -> Order | None:
    """The order left once `train`, going on `board`, is given `leg`, or None
    where the leg may not be given. For a train `kept` covers it is shorter
    than `kept`; the train's next leg in `kept` leaves `kept` less that leg
    where that still holds, with no search."""
    moved = board.after(train, leg)
    mine = next((i for i, (t, _) in enumerate(kept) if t == train), None)
    if mine is None:
        return _search(legs, moved, None, late)
    rest = kept[:mine] + kept[mine + 1 :]
    if kept[mine][1] == leg and _holds(legs, moved, rest):
        return rest
    return _search(legs, moved, len(kept), late)


def in_the_way(legs: Legs, board: Board, train: str, leg: Leg) -> list[str]:
    """The trains in the way once `train` is given `leg`: each that holds a
    piece `train` may take on to its destination, and each going that may take
    the block `train` would hold or a piece `train` may take."""
    moved = board.after(train, leg)

    def reach(each: str) -> frozenset[str]:
        if each not in moved.going:
            return frozenset()
        spot = moved.going[each]
        return legs.ahead(spot).union(*legs.last_places(spot.terms))

    mine = reach(train)
    return sorted(
        other
        for other, pieces in moved.held.items()
        if other != train
        and (
            not (pieces | reach(other)).isdisjoint(mine)
            or not moved.held[train].isdisjoint(reach(other))
        )
    )


def _holds(legs: Legs, board: Board, order: Order) -> bool:
    """Whether `order` brings every train going on `board` to its destination."""
    for train, leg in order:
        if train not in board.going or leg not in legs.at(board.going[train]):
            return False
        if board.holder(train, leg) is not None:
            return False
        board = board.after(train, leg)
    return not board.going


def _search(
    legs: Legs, board: Board, limit: int | None, late: Callable[[], bool]
) -> Order | None:
    """An order for every train going on `board`, shorter than `limit` where
    it is given, or None."""
    seen: dict[object, int] = {}
    todo: list[tuple[Board, Order]] = [(board, ())]
    while todo:
        if late():
            raise OutOfTime
        board, order = todo.pop()
        if not _last_places_suffice(legs, board):
            continue
        board, order = _home(legs, board, order)
        if limit is not None and len(order) + len(board.going) >= limit:
            continue
        if not board.going:
            return order
        steps = [
            (train, leg)
            for train, spot in board.going.items()
            for leg in legs.at(spot)
            if board.holder(train, leg) is None
        ]
        # The last one is tried first: a train that arrives stands in the way
        # from then on, so it goes later.
        for train, leg in sorted(steps, key=lambda step: not step[1].arrives):
            moved, n = board.after(train, leg), len(order) + 1
            key = moved.key()
            if key in seen and (limit is None or seen[key] <= n):
                continue
            seen[key] = n
            todo.append((moved, (*order, (train, leg))))
    return None


def _home(legs: Legs, board: Board, order: Order) -> tuple[Board, Order]:
    """Each train that can go straight to its destination, in nobody's way
    there, sent there first: it is not searched over."""
    sent = True
    while sent:
        sent = False
        for train in board.going:
            home = _straight_home(legs, board, train)
            if home is not None:
                for leg in home:
                    board, order = board.after(train, leg), (*order, (train, leg))
                sent = True
                break
    return board, order


def _straight_home(legs: Legs, board: Board, train: str) -> tuple[Leg, ...] | None:
    """The legs by which `train` goes to its destination while nobody else
    moves and ends where no other train going may pass, or None."""
    others = [t for t in board.going if t != train]
    seen: set[Spot] = set()
    todo: list[tuple[Board, tuple[Leg, ...]]] = [(board, ())]
    while todo:
        here, taken = todo.pop()
        for leg in legs.at(here.going[train]):
            if here.holder(train, leg) is not None:
                continue
            moved = here.after(train, leg)
            if not leg.arrives:
                if leg.then not in seen:
                    seen.add(leg.then)
                    todo.append((moved, (*taken, leg)))
                continue
            in_their_way = any(
                not leg.place.isdisjoint(legs.ahead(board.going[o])) for o in others
            )
            if not in_their_way and _last_places_suffice(legs, moved):
                return (*taken, leg)
    return None


def _last_places_suffice(legs: Legs, board: Board) -> bool:
    """Whether each train going can have a last place of its own on which no
    train stands for good. If not, no order works."""
    choices = sorted(
        (
            [
                place
                for place in legs.last_places(spot.terms)
                if all(
                    other == train or other in board.going
                    for other, pieces in board.held.items()
                    if not place.isdisjoint(pieces)
                )
            ]
            for train, spot in board.going.items()
        ),
        key=len,
    )

    def give(n: int, taken: frozenset[str]) -> bool:
        return n == len(choices) or any(
            place.isdisjoint(taken) and give(n + 1, taken | place)
            for place in choices[n]
        )

    return give(0, frozenset())
