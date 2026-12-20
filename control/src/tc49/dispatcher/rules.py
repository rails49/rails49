"""The rules' module: the track kept for each train and what the readings
show, by the rules of `docs/dispatcher/RULES.md`.

It imports `tc49.lib` and nothing else of the dispatcher.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, NoReturn


def _refused(*_: Any, **__: Any) -> NoReturn:
    raise TypeError("a lock table is not changed in place")


class FrozenDict[K, V](dict[K, V]):
    """A dict that cannot be changed in place and hashes by its items. It
    compares equal to a dict with the same items."""

    def __hash__(self) -> int:  # pyright: ignore[reportIncompatibleVariableOverride]
        return hash(frozenset(self.items()))

    __setitem__ = __delitem__ = __ior__ = _refused
    clear = pop = popitem = setdefault = update = _refused


class FrozenList[T](list[T]):
    """A list that cannot be changed in place and hashes by its items. It
    compares equal to a list with the same items."""

    def __hash__(self) -> int:  # pyright: ignore[reportIncompatibleVariableOverride]
        return hash(tuple(self))

    __setitem__ = __delitem__ = __iadd__ = __imul__ = _refused
    append = extend = insert = pop = remove = reverse = sort = clear = _refused


@dataclass(frozen=True)
class Route:
    blocks: tuple[str, ...]  # origin .. arrival block
    transits: tuple[str, ...]  # qualified ids, one per block pair

    @property
    def arrival_block(self) -> str:
        return self.blocks[-1]

    def crossing_order(self) -> list[str]:
        """The resources beyond the origin, in the order crossed."""
        result: list[str] = []
        for transit, block in zip(self.transits, self.blocks[1:]):
            result += [transit, block]
        return result

    def interleaved(self) -> list[str]:
        """The alternating block/transit sequence, for the route_chosen event."""
        return [self.blocks[0], *self.crossing_order()]


@dataclass(frozen=True)
class Move:
    from_block: str
    transit: str
    into: str
    locked: Sequence[str]  # resources newly locked for this move; [] under FullRoute

    def __post_init__(self) -> None:
        object.__setattr__(self, "locked", frozen_list(self.locked))


def frozen_list[T](items: Sequence[T]) -> FrozenList[T]:
    return items if isinstance(items, FrozenList) else FrozenList(items)


def frozen_map[K, V](items: Mapping[K, V]) -> FrozenDict[K, V]:
    return items if isinstance(items, FrozenDict) else FrozenDict(items)


def frozen_lists[T](
    items: Mapping[str, Sequence[T]],
) -> Mapping[str, FrozenList[T]]:
    if isinstance(items, FrozenDict) and all(
        isinstance(listed, FrozenList) for listed in items.values()
    ):
        return items  # pyright: ignore[reportReturnType]
    return FrozenDict({key: frozen_list(listed) for key, listed in items.items()})


@dataclass(frozen=True)
class Disputed:
    """The blocks the sensors dispute once a reading is recorded
    (`Table.disputed_blocks`), for `state/disputed`."""

    blocks: frozenset[str]


@dataclass(frozen=True)
class MoveEnded:
    """The newest move of `train` has ended, at its entry sensor reading
    `clear` or its far sensor reading `occupied`. What its request does is the
    dispatcher's to decide."""

    train: str


@dataclass(frozen=True)
class Placed:
    """`train` stands in `block` and holds its lock, for `train_placed`: the
    ledger line for a placement. A `track_opened` and a `track_kept` would
    say a route gave a block up and took another, which is not what happened:
    a hand lifted a locomotive."""

    train: str
    block: str


@dataclass(frozen=True)
class Removed:
    """`train` is off the layout, for `train_removed`."""

    train: str
