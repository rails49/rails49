"""The finishing order: legs from stopping place to stopping place, one after
the other, that bring every train under way to its destination; the search for
one; and whether one is left once a train is given a leg.

A train counts where its leg ends: once given a leg, it holds that leg's place
alone. A train at rest holds every piece kept for it (rule 6). Each train the
order does not cover stands for good where it holds.

A search looks again and again whether its time is up, and raises `OutOfTime`
once it is: a search cut off is not one that found nothing.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import cache

from tc49.dispatcher.legs import Leg, Legs, Spot

type Step = tuple[str, Leg]
type Order = tuple[Step, ...]
type Key = tuple[frozenset[str] | Spot | None, ...]
type Unfinished = tuple[dict[Key, int], list[tuple[Board, Order]]]
"""How far a search has come: the fewest legs that led to each board it has
seen, and the boards still to take up, the last first, each with the legs that
led to it."""

REMEMBERED = 100_000
"""How many boards the check remembers from one search to the next, before it
forgets them all."""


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

    def key(self) -> Key:
        """What decides whether the board has an order: for each train the
        pieces it holds, and where it is on its request."""
        return tuple(
            each
            for train, pieces in self.held.items()
            for each in (pieces, self.going.get(train))
        )


class Check:
    """The check on the legs of one layout. `late` says whether the time of a
    search is up."""

    def __init__(self, legs: Legs, late: Callable[[], bool]) -> None:
        self._legs = legs
        self._late = late
        self._without_order: set[Key] = set()
        # By the board and the limit asked for.
        self._cut_off: dict[tuple[Key, int | None], Unfinished] = {}

    def finishing(self, board: Board, kept: Order) -> Order:
        """`kept` where it still holds on `board`; otherwise an order for
        every train going, or else for as many as can arrive, tried in board
        order. A train the order leaves out waits as if it had not
        started."""
        if self._holds(board, kept):
            return kept
        found = self.search(board)
        if found is not None:
            return found
        order: Order = ()
        covered: dict[str, Spot] = {}
        for train, spot in board.going.items():
            trial = Board(board.held, {**covered, train: spot})
            found = self.search(trial)
            if found is not None:
                order, covered = found, dict(trial.going)
        return order

    def giving(self, board: Board, train: str, leg: Leg, kept: Order) -> Order | None:
        """The order left once `train`, going on `board`, is given `leg`, or
        None where the leg may not be given. For a train `kept` covers it is
        shorter than `kept`; the train's next leg in `kept` leaves `kept` less
        that leg where that still holds, with no search."""
        moved = board.after(train, leg)
        mine = next((i for i, (t, _) in enumerate(kept) if t == train), None)
        if mine is None:
            return self.search(moved)
        rest = kept[:mine] + kept[mine + 1 :]
        if kept[mine][1] == leg and self._holds(moved, rest):
            return rest
        return self.search(moved, len(kept))

    def in_the_way(self, board: Board, train: str, leg: Leg) -> list[str]:
        """The trains in the way once `train` is given `leg`: each that holds
        a piece `train` may take on to its destination, and each going that
        may take the block `train` would hold or a piece `train` may take."""
        moved = board.after(train, leg)

        def reach(each: str) -> frozenset[str]:
            if each not in moved.going:
                return frozenset()
            spot = moved.going[each]
            return self._legs.ahead(spot).union(*self._legs.last_places(spot.terms))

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

    def search(self, board: Board, limit: int | None = None) -> Order | None:
        """An order for every train going on `board`, shorter than `limit`
        where it is given, or None. A board found to have none is remembered,
        with every board the search saw, and a search the time cut off goes on
        where it stopped when it is asked for again."""
        key = board.key()
        if key in self._without_order:
            return None
        cut_off = sum(len(seen) for seen, _ in self._cut_off.values())
        if len(self._without_order) + cut_off > REMEMBERED:
            self._without_order.clear()
            self._cut_off.clear()
        unfinished = self._cut_off.pop((key, limit), ({key: 0}, [(board, ())]))
        try:
            order = self._go_through(unfinished, limit)
        except OutOfTime:
            self._cut_off[key, limit] = unfinished
            raise
        if order is None and limit is None:
            self._without_order.update(unfinished[0])
        return order

    def _go_through(self, unfinished: Unfinished, limit: int | None) -> Order | None:
        """`search` from where `unfinished` has come to."""
        seen, todo = unfinished
        while todo:
            if self._late():
                raise OutOfTime
            board, order = todo[-1]
            home = (
                self._home(board, order) if self._last_places_suffice(board) else None
            )
            # Not before: a search cut off above takes this board up again.
            todo.pop()
            if home is None:
                continue
            board, order = home
            if limit is not None and len(order) + len(board.going) >= limit:
                continue
            if not board.going:
                return order
            steps = [
                (train, leg)
                for train, spot in board.going.items()
                for leg in self._legs.at(spot)
                if board.holder(train, leg) is None
            ]
            # The last one is tried first: a train that arrives stands in the
            # way from then on, so it goes later.
            for train, leg in sorted(steps, key=lambda step: not step[1].arrives):
                moved, n = board.after(train, leg), len(order) + 1
                key = moved.key()
                if key in self._without_order:
                    continue
                if key in seen and (limit is None or seen[key] <= n):
                    continue
                seen[key] = n
                todo.append((moved, (*order, (train, leg))))
        return None

    def _holds(self, board: Board, order: Order) -> bool:
        """Whether `order` brings every train going on `board` to its
        destination."""
        for train, leg in order:
            if train not in board.going or leg not in self._legs.at(board.going[train]):
                return False
            if board.holder(train, leg) is not None:
                return False
            board = board.after(train, leg)
        return not board.going

    def _home(self, board: Board, order: Order) -> tuple[Board, Order]:
        """Each train that can go straight to its destination, in nobody's
        way there, sent there first: it is not searched over."""
        sent = True
        while sent:
            sent = False
            for train in board.going:
                home = self._straight_home(board, train)
                if home is not None:
                    for leg in home:
                        board, order = board.after(train, leg), (*order, (train, leg))
                    sent = True
                    break
        return board, order

    def _straight_home(self, board: Board, train: str) -> tuple[Leg, ...] | None:
        """The legs by which `train` goes to its destination while nobody else
        moves and ends where no other train going may pass, or None."""
        others = [t for t in board.going if t != train]
        seen: set[Spot] = set()
        todo: list[tuple[Board, tuple[Leg, ...]]] = [(board, ())]
        while todo:
            here, taken = todo.pop()
            for leg in self._legs.at(here.going[train]):
                if here.holder(train, leg) is not None:
                    continue
                moved = here.after(train, leg)
                if not leg.arrives:
                    if leg.then not in seen:
                        seen.add(leg.then)
                        todo.append((moved, (*taken, leg)))
                    continue
                in_their_way = any(
                    not leg.place.isdisjoint(self._legs.ahead(board.going[o]))
                    for o in others
                )
                if not in_their_way and self._last_places_suffice(moved):
                    return (*taken, leg)
        return None

    def _last_places_suffice(self, board: Board) -> bool:
        """Whether each train going can have a last place of its own on which
        no train stands for good. If not, no order works."""
        choices = sorted(
            (
                [
                    place
                    for place in self._legs.last_places(spot.terms)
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

        @cache
        def give(n: int, taken: frozenset[str]) -> bool:
            if self._late():
                raise OutOfTime
            return n == len(choices) or any(
                place.isdisjoint(taken) and give(n + 1, taken | place)
                for place in choices[n]
            )

        return give(0, frozenset[str]())
