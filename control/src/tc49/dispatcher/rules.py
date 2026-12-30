"""The rules' module: the track kept for each train, in the order the train
runs, and what the readings show, by the rules of `docs/dispatcher/RULES.md`.

Each rule is one function, `rule_<n>_...`, and no other code decides what it
decides. Rule 2 has none: a train is told only onto pieces kept for it
(`telling`), and `in_order` puts a telling taken back before a piece
opened. A transition takes a table and returns a new table and its results,
in the order they go on the bus (`in_order`). A transition a rule refuses returns the table given and one
`Refused`. Which blocks are disputed is worked out from the table
(`disputed`) and stored nowhere, so a reading is judged for as long as it
stands.

It imports `tc49.lib` and nothing else of the dispatcher.
"""

from collections.abc import Callable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field, replace
from functools import wraps
from typing import Any, NoReturn

from bus.inventory import ON, Aspect, Refusal

from tc49.lib.layout import (
    Layout,
    block_of,
    departure_end,
    facing_ends,
    is_block,
    piece_ends,
    transit_ends,
)


def _unchangeable(*_: Any, **__: Any) -> NoReturn:
    raise TypeError("a table is not changed in place")


class FrozenDict[K, V](dict[K, V]):
    """A dict that cannot be changed in place and hashes by its items. It
    compares equal to a dict with the same items."""

    def __hash__(self) -> int:  # pyright: ignore[reportIncompatibleVariableOverride]
        return hash(frozenset(self.items()))

    __setitem__ = __delitem__ = __ior__ = _unchangeable
    clear = pop = popitem = setdefault = update = _unchangeable


class FrozenList[T](list[T]):
    """A list that cannot be changed in place and hashes by its items. It
    compares equal to a list with the same items."""

    def __hash__(self) -> int:  # pyright: ignore[reportIncompatibleVariableOverride]
        return hash(tuple(self))

    __setitem__ = __delitem__ = __iadd__ = __imul__ = _unchangeable
    append = extend = insert = pop = remove = reverse = sort = clear = _unchangeable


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

    def entries(self, layout: Layout) -> tuple[str, ...]:
        """The end it enters each block by after the first."""
        found: list[str] = []
        for transit, block in zip(self.transits, self.blocks[1:]):
            ends = transit_ends(layout, block, transit)
            assert ends is not None  # a route's transits reach its blocks
            found.append(ends[0])
        return tuple(found)


@dataclass(frozen=True)
class Move:
    from_block: str
    transit: str
    into: str
    kept: Sequence[str]  # pieces newly kept for this move

    def __post_init__(self) -> None:
        object.__setattr__(self, "kept", frozen_list(self.kept))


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
    """The blocks disputed, for `state/disputed`."""

    blocks: frozenset[str]


@dataclass(frozen=True)
class MoveEnded:
    """The newest move of `train` has ended, at its entry sensor reading
    `clear` or its far sensor reading `occupied`. What its request does is the
    dispatcher's to decide."""

    train: str


@dataclass(frozen=True)
class WithdrawWanted:
    """`layout` is to be asked to take back the move `train` was told, over
    `transit` into `into`, for `withdraw_wanted`: at a cancel or a restart
    (rules 7 and 19)."""

    train: str
    transit: str
    into: str


@dataclass(frozen=True)
class Placed:
    """`train` stands in `block`, kept for it, for `train_placed`: the
    ledger line for a placement."""

    train: str
    block: str


@dataclass(frozen=True)
class Removed:
    """`train` is off the layout, for `train_removed`."""

    train: str


# -- the state ------------------------------------------------------------------


@dataclass(frozen=True)
class Join:
    """A join's last move: over `transit` into `held`, the block kept for
    `standing`, the train joined."""

    transit: str
    held: str
    standing: str


@dataclass(frozen=True)
class Pictured:
    """A train as the picture of before a restart has it: the block it is
    in, its kept track in the order it runs, and how many of those pieces,
    from the tail, it was placed on or told onto."""

    block: str
    pieces: tuple[str, ...]
    told: int


@dataclass(frozen=True)
class Active:
    """The request a train runs: its id and its route so far, `whole` where
    it ends where the request ends. `at` is the index in `route.blocks` of the
    last block the train was told into on it. `join` is the join's last move,
    from the last block of the whole route, or None."""

    request_id: str
    route: Route
    at: int = 0
    join: Join | None = None
    whole: bool = True

    @property
    def at_last_block(self) -> bool:
        """Whether the last block the train was told into is its route's
        last."""
        return self.at == len(self.route.blocks) - 1


@dataclass(frozen=True)
class Chain:
    """The track kept for one train and what was shown of it. `sensors[i]` is
    behind `pieces[i]` and `sensors[i + 1]` ahead of it, the way the train
    runs."""

    pieces: tuple[str, ...]  # kept track, tail to head
    sensors: tuple[str, ...]
    told: int = 0  # the train was placed on or told onto pieces[:told]
    reached: int = 0  # the sensor its nose was last shown at
    void: bool = True  # nothing was shown of its nose since a placement or reversal
    under: frozenset[str] = frozenset()  # rule 16
    beyond: bool = False  # the whole train was shown beyond sensors[0]
    placed: bool = True  # placed, and told no move since
    # Its last telling has ended, or it was told none since a placement or a
    # reversal: it is at rest.
    ended: bool = True
    asked_back: bool = False  # its last telling, not ended, was asked back
    active: Active | None = None  # the request under way
    departure: str | None = None  # the end it leaves by after its last route
    # The block kept for a standing train that it was told into on a join's
    # last move (rule 17).
    joining: str | None = None
    # After a restart, the index of the block the picture had the train in,
    # until a reading shows its nose (rule 19).
    pictured_at: int | None = None

    @property
    def placed_alone(self) -> bool:
        """Placed, told no move since, and keeping its block alone."""
        return self.placed and len(self.pieces) == 1


@dataclass(frozen=True)
class Table:
    """The track kept for each train, the sensors' readings, the sensors not
    reporting and the transits set, frozen. Equal tables compare and hash
    equal."""

    layout: Layout = field(compare=False)
    chains: Mapping[str, Chain] = field(default_factory=dict[str, Chain])
    # The level each sensor last settled at. One not reporting keeps the level
    # it settled at last, and `levels` leaves it out.
    readings: Mapping[str, bool] = field(default_factory=dict[str, bool])
    # The sensors `state/unknown_sensors` lists: each reads `unknown`.
    unknown_sensors: frozenset[str] = frozenset()
    # The transits `state/set` lists: those whose points are set.
    set_transits: frozenset[str] = frozenset()
    # train -> the block it is marked "Split" in (rule 18).
    split: Mapping[str, str] = field(default_factory=dict[str, str])
    # The train names in use besides those of `chains`: the roster's. A
    # split's new train takes none of them.
    names: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        object.__setattr__(self, "chains", frozen_map(self.chains))
        object.__setattr__(self, "readings", frozen_map(self.readings))
        object.__setattr__(self, "split", frozen_map(self.split))


# -- what a transition returns -----------------------------------------------------


@dataclass(frozen=True)
class Kept:
    """`pieces` kept for `train`, in the order the train runs."""

    train: str
    pieces: tuple[str, ...]


@dataclass(frozen=True)
class Opened:
    """`pieces` kept for `train` that open, in the order the train runs."""

    train: str
    pieces: tuple[str, ...]


@dataclass(frozen=True)
class Refused:
    """What stands in the way of keeping a piece for `train` or telling it a
    move, as a refusal on `state/allocation` names it: the reason and the
    obstacles, each a piece and the train it is kept for, "" where that is
    `train` itself or no train. A transition refused returns the table as
    given and this alone."""

    train: str
    reason: str
    obstacles: list[dict[str, str]]


@dataclass(frozen=True)
class Align:
    """The points of `transit`, just kept for `train`, to be set, for
    `align`."""

    train: str
    transit: str


@dataclass(frozen=True)
class Told:
    """`train` told it may run over `transit` into `into` on request
    `request_id`, for `move_granted` with `aspect` and for `move` with
    `last`: whether the request ends with this move, `into` the last block
    of its whole route, a join's held block included."""

    train: str
    request_id: str
    transit: str
    into: str
    aspect: str
    last: bool


type Result = (
    Kept
    | Opened
    | Placed
    | Removed
    | Disputed
    | Refused
    | Align
    | Told
    | WithdrawWanted
    | MoveEnded
)


_ORDER: dict[type, int] = {
    WithdrawWanted: 0,
    Opened: 1,
    Removed: 1,
    Kept: 2,
    Placed: 2,
    Align: 3,
    Told: 4,
    MoveEnded: 5,
    Disputed: 6,
    Refused: 7,
}


def in_order(results: Sequence[Result]) -> list[Result]:
    """`results` in the order they go on the bus: a telling taken back, a
    piece opened or a train removed, a piece kept or a train placed, an
    `Align`, a telling, the end of a move, the blocks disputed. Results of
    one kind keep the order they came in."""
    return sorted(results, key=lambda result: _ORDER[type(result)])


def levels(table: Table) -> Mapping[str, bool]:
    """What each sensor reads, `occupied` true and `clear` false. A sensor
    of the railroad that has settled no level counts as `clear`. A sensor
    that is `unknown` is left out: one that does not report is on that
    list."""
    now = {f"{block}.{end}": False for block in table.layout.blocks for end in "AB"}
    now.update(table.readings)
    return {s: v for s, v in now.items() if s not in table.unknown_sensors}


def disputed(table: Table) -> frozenset[str]:
    """The blocks with an `occupied` reading no train explains (rule 20)."""
    return frozenset(
        block_of(sensor)
        for sensor, occupied in levels(table).items()
        if occupied and not rule_20_explained(table, sensor)
    )


def stuck(table: Table) -> frozenset[str]:
    """The blocks disputed or with a sensor `unknown`."""
    return disputed(table) | {block_of(s) for s in table.unknown_sensors}


def reads_occupied(table: Table, block: str) -> bool:
    """Whether either of the block's sensors reads `occupied`."""
    now = levels(table)
    return now.get(f"{block}.A") is True or now.get(f"{block}.B") is True


def free(table: Table, block: str, train: str | None = None) -> bool:
    """Whether nothing has a claim on `block` that a placement there must
    respect (property 10): no train but `train` has one (`claimant`). A
    placement of `train` ends its own requests, so its own claims do not
    count."""
    return claimant(table, block, train) is None


def claimant(table: Table, block: str, train: str | None = None) -> str | None:
    """The first train by name other than `train` with a claim on `block`: it
    is kept for that train, or on the remaining route of its request. None
    where no other train has one."""
    for other, chain in sorted(table.chains.items()):
        active = chain.active
        ahead = () if active is None else active.route.blocks[active.at :]
        if other != train and (block in chain.pieces or block in ahead):
            return other
    return None


def moving(table: Table, overdue: frozenset[str], held: frozenset[str]) -> bool:
    """Whether a power cut now would strand a train: one whose last telling
    has not ended, other than one on `state/overdue` (`overdue`), and one no
    throttle holds (`held`, the trains `state/taken` names) whose block told
    into has both sensors `unknown`, which `layout` has stopped (GLOSSARY.md,
    Moving). A train on a join's last move is not counted while the join
    is under way: a person drives it (BUS.md). Once the join is cancelled it
    counts until it is placed: no reading ends that telling (rule 17)."""
    for train, chain in table.chains.items():
        if chain.joining is None:
            into = _last_block(chain)
            sensors = set(chain.sensors[into : into + 2])
        else:
            sensors = {f"{chain.joining}.A", f"{chain.joining}.B"}
        blind = sensors <= table.unknown_sensors
        ended = chain.ended and (chain.joining is None or chain.active is not None)
        if not ended and train not in overdue and (train in held or not blind):
            return True
    return False


def broken(table: Table) -> list[str]:
    """What the table holds that the rules forbid, one line each and sorted:
    a piece kept for two trains or twice for one, and two kept transits that
    conflict, of two trains or of one (rule 1)."""
    lines: set[str] = set()
    owners: dict[str, list[str]] = {}
    for train, chain in sorted(table.chains.items()):
        for piece in chain.pieces:
            owners.setdefault(piece, []).append(train)
    for piece, trains in owners.items():
        if len(trains) > 1:
            lines.add(f"{piece} is kept for {' and '.join(trains)}")
    transits = sorted(p for p in owners if not is_block(p))
    for i, one in enumerate(transits):
        for other in transits[i + 1 :]:
            if table.layout.conflicts(one, other):
                lines.add(
                    f"{one} of {owners[one][0]} conflicts with {other} of {owners[other][0]}"
                )
    return sorted(lines)


# -- the rules ------------------------------------------------------------------


def rule_1_open(table: Table, train: str, piece: str) -> Refused | None:
    """Rule 1: a piece is kept for a train only while it is open, and a
    transit only while no transit it conflicts with is kept. This holds for
    the train's own track as for another's. Gives why `piece` is not kept
    for `train`, or None where it may be."""

    def refused(reason: str, at: str, holder: str) -> Refused:
        return Refused(
            train,
            reason,
            [{"resource": at, "holder": "" if holder == train else holder}],
        )

    for other, chain in sorted(table.chains.items()):
        if piece in chain.pieces:
            return refused(Refusal.HELD, piece, other)
    if not is_block(piece):
        for other, chain in sorted(table.chains.items()):
            for kept in chain.pieces:
                if not is_block(kept) and table.layout.conflicts(piece, kept):
                    return refused(Refusal.TRANSIT_CONFLICT, kept, other)
    return None


def rule_3_set(table: Table, transit: str) -> bool:
    """Rule 3: a point moves only to set a transit kept for a train, and only
    before that train is told onto it. A transit returns its `Align` when it
    is kept, and the train is told over it only once `state/set` lists
    it."""
    return transit in table.set_transits


def rule_4_clear(table: Table, block: str) -> bool:
    """Rule 4: a train is told into a block only while both its sensors read
    `clear`."""
    return all(levels(table).get(f"{block}.{end}") is False for end in "AB")


def rule_5_may_be_told(table: Table, train: str) -> bool:
    """Rule 5: a train is told a move or a reversal only while no sensor on
    the track kept for it is `unknown` or has an unexplained reading: no
    block kept for it, told or not, is `stuck`."""
    return stuck(table).isdisjoint(table.chains[train].pieces)


def rule_6_told(
    table: Table,
    train: str,
    named_by_join: AbstractSet[str],
    places: Mapping[str, frozenset[str]],
) -> frozenset[str]:
    """Rule 6: what the deadlock check is told of `train`. While it is under
    way, its entry of `places`, the blocks it takes where its route ends; at
    rest, every piece kept for it, each transit with the transits it
    conflicts with. A train in `named_by_join`, which a listed join names,
    counts where it stands."""
    chain = table.chains[train]
    active = chain.active
    if (
        active is not None
        and train not in named_by_join
        and (not chain.ended or not active.at_last_block)
    ):
        return places[train]
    layout = table.layout
    told = set(chain.pieces)
    for piece in chain.pieces:
        if not is_block(piece):
            connection = piece.partition(".")[0]
            told.update(
                other
                for name in layout.connections[connection].transits
                if layout.conflicts(piece, other := f"{connection}.{name}")
            )
    return frozenset(told)


def rule_7_cancel(chain: Chain) -> tuple[Chain, tuple[str, ...]]:
    """Rule 7, first sentence: on a cancel, a piece the train was not yet
    told onto opens at once. Gives what stays kept and the pieces that
    open."""
    stays = replace(
        chain,
        pieces=chain.pieces[: chain.told],
        sensors=chain.sensors[: chain.told + 1],
    )
    return stays, chain.pieces[chain.told :]


def rule_7_taken_back(chain: Chain) -> tuple[Chain, tuple[str, ...]]:
    """Rule 7, second sentence: a piece the train was told onto opens only
    when `layout` says it took the move back with the train still in its
    block. Every piece beyond the block the last telling left opens, the
    pieces not told by the first sentence. Gives what stays kept and the
    pieces that open."""
    left = _last_block(chain) - 2
    stays = replace(
        chain,
        pieces=chain.pieces[: left + 1],
        sensors=chain.sensors[: left + 2],
        told=left + 1,
        ended=True,
        asked_back=False,
    )
    return stays, chain.pieces[left + 1 :]


def rule_8_placement(
    layout: Layout, chain: Chain | None, block: str | None, facing: str | None = None
) -> tuple[Chain | None, tuple[str, ...]]:
    """Rule 8: a placement keeps the named block for the train, its sensors
    in the order `facing` runs where it names the block, and A to B where it
    does not. A removal, `block` None, opens everything kept for it, and so
    does a placement in another block. Gives what is kept for the train
    after, None where nothing is, and the pieces that open."""
    had = () if chain is None else chain.pieces
    if block is None:
        return None, had
    if facing is not None and block_of(facing) == block:
        ends = facing_ends(facing)
    else:
        ends = piece_ends(layout, block, f"{block}.A")
        assert ends is not None
    return Chain((block,), ends, told=1), tuple(p for p in had if p != block)


def rule_8_join(layout: Layout, chain: Chain) -> Chain:
    """Rule 8, its sentence on a join: a block a join's last move is told
    into stays kept at the removal of the standing train, for the joining
    train. Gives `chain` with that block kept at its head and told."""
    assert chain.joining is not None
    ends = piece_ends(layout, chain.joining, chain.sensors[-1])
    assert ends is not None  # the join's transit reaches its held block
    pieces = (*chain.pieces, chain.joining)
    return replace(
        chain, pieces=pieces, sensors=(*chain.sensors, ends[1]), told=len(pieces)
    )


def rule_9_nose(chain: Chain, sensor: str, now: Mapping[str, bool]) -> int | None:
    """Rule 9: an `occupied` reading shows the nose at a sensor when it is the
    next sensor ahead of where the nose was last shown, on the track the
    train was told onto: up to the far sensor of the last block it was
    placed in or told into. A sensor between that already reads `occupied`,
    or is taken as under the train (rule 16), is passed over. `now` is what
    each sensor reads. Gives the index of the sensor in `chain.sensors`, or
    None where the reading shows no nose."""
    for i in range(chain.reached + 1, _last_block(chain) + 2):
        at = chain.sensors[i]
        if at == sensor and at not in chain.under:
            return i
        if not (now.get(at) is True or at in chain.under):
            return None
    return None


def rule_11_beyond(chain: Chain, i: int, readings: Mapping[str, bool]) -> bool:
    """Rule 11: the whole train is shown beyond `chain.sensors[i]` when it
    reads `clear` once a reading has shown the nose at a sensor further on."""
    return i < chain.reached and readings.get(chain.sensors[i]) is False


def rule_12_beyond_entry(chain: Chain, i: int, readings: Mapping[str, bool]) -> bool:
    """Rule 12: the whole train is shown beyond an entry sensor, the sensor
    behind a block, that reads `clear` after a reading showed the nose at it.
    No such rule holds for a far sensor."""
    return (
        i == chain.reached
        and i < len(chain.pieces)
        and is_block(chain.pieces[i])
        and readings.get(chain.sensors[i]) is False
    )


def rule_13_open(chain: Chain, i: int) -> tuple[Chain, tuple[str, ...]]:
    """Rule 13: the whole train is shown beyond `chain.sensors[i]`, and every
    piece kept for it behind that sensor opens. Gives what stays kept and the
    pieces that open."""
    stays = replace(
        chain,
        pieces=chain.pieces[i:],
        sensors=chain.sensors[i:],
        told=max(chain.told - i, 0),
        reached=chain.reached - i,
        beyond=True,
    )
    return stays, chain.pieces[:i]


def rule_14_may_reverse(table: Table, train: str) -> Refused | None:
    """Rule 14: a train is told to reverse only at rest, with its last request
    ended. Gives why `train` is not, or None where it may be."""
    chain = table.chains[train]
    if not chain.ended or chain.active is not None:
        return _held(train, chain.pieces[_last_block(chain)])
    return None


def rule_15_void(chain: Chain, readings: Mapping[str, bool]) -> Chain:
    """Rule 15: a reversal, and the first telling after a placement, void
    what was shown of the nose. The sensor behind the new tail,
    `chain.sensors[0]`, counts as passed."""
    return replace(
        chain,
        reached=0,
        void=True,
        beyond=False,
        under=rule_16_under(chain, readings),
        placed=False,
        pictured_at=None,
    )


def rule_16_under(chain: Chain, readings: Mapping[str, bool]) -> frozenset[str]:
    """Rule 16: the sensors on the kept track that read `occupied` in an
    unbroken run from the new tail are taken as under the train. The nose is
    due next at the first sensor beyond them (rule 9)."""
    under: set[str] = set()
    for sensor in chain.sensors[1:]:
        if readings.get(sensor) is not True:
            break
        under.add(sensor)
    return frozenset(under)


def rule_17_join(chain: Chain, join: Join) -> Chain:
    """Rule 17: for a join, the train is told into the block kept for the
    standing train, and a person drives it. The block stays kept for the
    standing train, and the readings the train makes on that block's sensors
    are explained (`rule_20_explained`). Gives `chain`, its kept track ending
    in the join's transit, told onto that transit and into `join.held`."""
    return replace(chain, told=chain.pieces.index(join.transit) + 1, joining=join.held)


def rule_18_split(table: Table, results: list[Result]) -> tuple[Table, list[Result]]:
    """Rule 18: where a block marked "Split" would open, it is kept for a new
    train instead. A marked block no longer kept for its train is kept for a
    new train placed there, by rule 8, and its train loses the mark. No
    `Opened` in `results` names the block, and the new train's `Placed`
    comes last. The new train is `<train> cars`, then `<train> cars (2)` and
    on, the first name not in use."""
    for train, block in sorted(table.split.items()):
        chain = table.chains.get(train)
        if chain is not None and block in chain.pieces:
            continue
        name, n = f"{train} cars", 1
        while name in table.names or name in table.chains:
            n += 1
            name = f"{train} cars ({n})"
        new, _ = rule_8_placement(table.layout, None, block)
        assert new is not None
        split = _unmarked(table, train)
        chains = {**table.chains, name: new}
        table = replace(table, chains=chains, split=split)
        results = [*_without(results, train, block), Placed(name, block)]
    return table, results


def _unmarked(table: Table, train: str) -> dict[str, str]:
    """The "Split" marks of `table`, that of `train` left out."""
    return {other: at for other, at in table.split.items() if other != train}


def _without(results: list[Result], train: str, block: str) -> list[Result]:
    """`results` with `block` left out of each `Opened` of `train`."""
    out: list[Result] = []
    for result in results:
        if isinstance(result, Opened) and result.train == train:
            result = replace(
                result, pieces=tuple(p for p in result.pieces if p != block)
            )
            if not result.pieces:
                continue
        out.append(result)
    return out


def rule_19_restart(table: Table, pictured: Pictured) -> Chain | None:
    """Rule 19: a restart cancels every request by rule 7 and voids what was
    shown of every nose, as rule 15 does at a placement, by the levels in
    `table`. Gives the track kept for the train: the pieces it was told
    onto, the rest opened. A train told onto more than its block has a told
    move that has not ended, which `restarting` asks back as a cancel does;
    told track that ends on a transit is a join's last move, a restored
    crossing (GLOSSARY.md, Moving). None where its pictured kept track
    has a piece the railroad lacks, or a told piece kept for another train
    in `table`: the train comes up in its block alone, as a placement by
    rule 8."""
    sensors = _sensors_of(table.layout, pictured.pieces)
    taken = {piece for chain in table.chains.values() for piece in chain.pieces}
    if sensors is None or taken & set(pictured.pieces[: pictured.told]):
        return None
    chain, _ = rule_7_cancel(Chain(pictured.pieces, sensors, told=pictured.told))
    chain = rule_15_void(chain, levels(table))
    at = (
        pictured.pieces.index(pictured.block)
        if pictured.block in chain.pieces
        else None
    )
    told = len(chain.pieces) > 1
    return replace(
        chain,
        pictured_at=at,
        placed=not told,
        ended=not told,
    )


def _sensors_of(layout: Layout, pieces: Sequence[str]) -> tuple[str, ...] | None:
    """The sensors of `pieces`, in the order a train runs over them, the
    first behind `pieces[0]`; None where they are not a chain of the
    railroad's pieces."""
    first = pieces[0]
    if is_block(first):
        starts = (f"{first}.A", f"{first}.B") if first in layout.blocks else ()
    else:
        ends = transit_ends(layout, pieces[1], first) if len(pieces) > 1 else None
        starts = () if ends is None else (ends[1],)
    for start in starts:
        sensors = [start]
        for piece in pieces:
            ends = piece_ends(layout, piece, sensors[-1])
            if ends is None:
                break
            sensors.append(ends[1])
        else:
            return tuple(sensors)
    return None


def rule_20_explained(table: Table, sensor: str) -> bool:
    """Rule 20: an `occupied` reading on `sensor` is explained when its sensor
    is one a train may be at: on track kept for that train, not ahead of where
    its nose was last shown, and not a sensor the whole train has been shown
    beyond. A reading that shows a nose is at the sensor the nose was last
    shown at. While what was shown of a train's nose is void, every sensor
    on the track it was told onto, up to the far sensor of the last block it
    was placed in or told into, is explained. A sensor of a block a train
    was told into on a join's last move is explained (rule 17)."""
    if any(chain.joining == block_of(sensor) for chain in table.chains.values()):
        return True
    return any(
        at == sensor
        and ((chain.void and i <= _last_block(chain) + 1) or i <= chain.reached)
        and not (i == 0 and chain.beyond and not chain.void)
        for chain in table.chains.values()
        for i, at in enumerate(chain.sensors)
    )


# -- the transitions --------------------------------------------------------------


def _returns_in_order[**P](
    transition: Callable[P, tuple[Table, list[Result]]],
) -> Callable[P, tuple[Table, list[Result]]]:
    """`transition`, its results put `in_order`."""

    @wraps(transition)
    def ordered(*args: P.args, **kwargs: P.kwargs) -> tuple[Table, list[Result]]:
        table, results = transition(*args, **kwargs)
        return table, in_order(results)

    return ordered


def _judged(
    table: Table, new: Table, results: list[Result]
) -> tuple[Table, list[Result]]:
    """`new` and `results`, with the splits they make (rule 18), and
    `Disputed` last where the blocks disputed differ from those of `table`."""
    new, results = rule_18_split(new, results)
    now = disputed(new)
    if now != disputed(table):
        results = [*results, Disputed(now)]
    return new, results


def _last_block(chain: Chain) -> int:
    """The index in `chain.pieces` of the last block the train was placed in
    or told into. Its far sensor, `chain.sensors[i + 1]`, is the one the
    train's next move leaves by."""
    return max((i for i in range(chain.told) if is_block(chain.pieces[i])), default=0)


def told_into(chain: Chain) -> str:
    """The last block the train was placed in or told into: the block its
    next move leaves from."""
    return chain.pieces[_last_block(chain)]


def nose_in(chain: Chain) -> bool:
    """Whether the readings showed the train's nose at the entry sensor of
    the last block it was told into, or further on, or its last telling has
    ended."""
    return chain.ended or (not chain.void and chain.reached >= _last_block(chain))


def _move_ended(chain: Chain) -> bool:
    """Whether the readings show the nose at the far sensor of the last block
    the train was told into, or the whole train beyond its entry sensor. A
    restored crossing, told track ending on a transit (`rule_19_restart`),
    is ended by no reading: the block it enters is not kept for the
    train."""
    block = _last_block(chain)
    if not is_block(chain.pieces[chain.told - 1]):
        return False
    return (not chain.void and chain.reached > block) or (block == 0 and chain.beyond)


def _was_refused(results: Sequence[Result]) -> bool:
    """Whether a transition returned a refusal: then it returned that alone."""
    return bool(results) and isinstance(results[0], Refused)


def _held(train: str, block: str) -> Refused:
    """`held`, naming `block` and no train: a sensor stands in the way."""
    return Refused(train, Refusal.HELD, [{"resource": block, "holder": ""}])


def _with(table: Table, train: str, chain: Chain) -> Table:
    return replace(table, chains={**table.chains, train: chain})


@_returns_in_order
def placing(
    table: Table, train: str, block: str, facing: str | None = None
) -> tuple[Table, list[Result]]:
    """`train` placed in `block` by a person, facing as `facing` says where
    it names the block (rule 8). Its request has ended, and it keeps the end
    it leaves by after its last route."""
    had = table.chains.get(train)
    chain, opened = rule_8_placement(table.layout, had, block, facing)
    assert chain is not None
    departure = None if had is None else had.departure
    chain = replace(chain, departure=departure)
    results: list[Result] = [Opened(train, opened)] if opened else []
    return _judged(table, _with(table, train, chain), [*results, Placed(train, block)])


def faced(table: Table, train: str, facing: str) -> tuple[Table, list[Result]]:
    """The scheduler's `facing` for `train`, which comes after its placement.
    A placed train nothing was shown of, standing in the block `facing`
    names, takes its sensors in the order `facing` runs (rule 8). Any other
    train is left as it is."""
    chain = table.chains.get(train)
    if (
        chain is None
        or not (chain.placed_alone and chain.void)
        or chain.pieces[0] != block_of(facing)
        or chain.sensors == facing_ends(facing)
    ):
        return table, []
    return _with(table, train, replace(chain, sensors=facing_ends(facing))), []


@_returns_in_order
def removing(table: Table, train: str) -> tuple[Table, list[Result]]:
    """`train` taken off the layout by a person. A block a join's last move
    is told into, kept for `train`, passes to the joining train
    (`rule_8_join`). It opens where two trains are told into it, and rule 18
    keeps it for the cars where `train` is marked "Split" there."""
    had = table.chains[train]
    kept, opened = rule_8_placement(table.layout, had, None)
    chains = {t: chain for t, chain in table.chains.items() if t != train}
    if kept is not None:  # only with rule 8 deleted, as the search deletes it
        chains[train] = kept
    joining = [chain.joining for t, chain in table.chains.items() if t != train]
    handed: list[Kept] = []
    for other, chain in table.chains.items():
        block = chain.joining
        if (
            other == train
            or block not in had.pieces
            or joining.count(block) > 1
            or table.split.get(train) == block
        ):
            continue
        chains[other] = rule_8_join(table.layout, chain)
        passed = chains[other].pieces[len(chain.pieces) :]
        if passed:
            handed.append(Kept(other, passed))
    gone = {p for each in handed for p in each.pieces}
    opened = tuple(p for p in opened if p not in gone)
    new = replace(table, chains=chains)
    return _judged(table, new, [Opened(train, opened), Removed(train), *handed])


@_returns_in_order
def keeping(table: Table, train: str, piece: str) -> tuple[Table, list[Result]]:
    """`piece` kept at the head of the track kept for `train`, where rule 1
    allows it. A transit kept returns its `Align` (rule 3). The first piece
    kept after a placement turns the placed block the way the train runs,
    and voids what was shown of its nose as a reversal does (rule 15). A
    piece rule 1 allows that does not join the head raises `ValueError`."""
    refused = rule_1_open(table, train, piece)
    if refused is not None:
        return table, [refused]
    chain = table.chains[train]
    sensors = chain.sensors
    ends = piece_ends(table.layout, piece, sensors[-1])
    turned = ends is None and chain.placed_alone
    if turned:
        sensors = sensors[::-1]
        ends = piece_ends(table.layout, piece, sensors[-1])
    if ends is None:
        raise ValueError(f"{piece} does not join the head of the track of {train}")
    kept = replace(chain, pieces=(*chain.pieces, piece), sensors=(*sensors, ends[1]))
    if turned:
        kept = replace(rule_15_void(kept, levels(table)), placed=True)
    results: list[Result] = [Kept(train, (piece,))]
    if not is_block(piece):
        results.append(Align(train, piece))
    return _judged(table, _with(table, train, kept), results)


@_returns_in_order
def telling(table: Table, train: str, upto: str) -> tuple[Table, list[Result]]:
    """`train` told it may run onto its kept track up to `upto`, where rules
    4 and 5 allow it. The first telling after a placement voids what was
    shown of its nose. A piece not kept for it raises `ValueError` (rule
    2)."""
    chain = table.chains[train]
    at = chain.pieces.index(upto)
    for block in filter(is_block, chain.pieces[chain.told : at + 1]):
        if not rule_4_clear(table, block):
            return table, [_held(train, block)]
    if not rule_5_may_be_told(table, train):
        return table, [_held(train, chain.pieces[_last_block(chain)])]
    told = replace(chain, told=at + 1, ended=False, asked_back=False)
    if chain.placed:
        told = rule_15_void(told, levels(table))
    return _judged(table, _with(table, train, told), [])


@_returns_in_order
def cancelling(table: Table, train: str) -> tuple[Table, list[Result]]:
    """The request of `train` cancelled: it ends at once, the pieces the
    train was not told onto open (rule 7), and a telling that has not ended
    is asked back (`asking_back`)."""
    asked, results = asking_back(table, train)
    chain, opened = rule_7_cancel(asked.chains[train])
    out = [*results, Opened(train, opened)] if opened else results
    return _judged(table, _with(asked, train, replace(chain, active=None)), out)


@_returns_in_order
def withdrawing(
    table: Table, train: str, transit: str, into: str
) -> tuple[Table, list[Result]]:
    """`layout` took back the move of `train` over `transit` into `into`, with
    the train still in the block it left (`move_withdrawn`). Taken only for
    the last telling of the train, asked back and not ended, from a block
    still kept for it; anything else comes back as the table given, with no
    result."""
    chain = table.chains[train]
    at = _last_block(chain)
    if (
        chain.ended
        or not chain.asked_back
        or at < 2
        or chain.pieces[at - 1 : at + 1] != (transit, into)
    ):
        return table, []
    back, opened = rule_7_taken_back(chain)
    return _judged(table, _with(table, train, back), [Opened(train, opened)])


@_returns_in_order
def asking_back(table: Table, train: str) -> tuple[Table, list[Result]]:
    """`layout` asked to take back the last telling of `train`, where it has
    not ended, was not asked back already, and told the train into a block
    beyond its first piece. A restored crossing is not asked back."""
    chain = table.chains[train]
    into = _last_block(chain)
    if chain.ended or chain.asked_back or into == 0:
        return table, []
    wanted = WithdrawWanted(train, chain.pieces[into - 1], chain.pieces[into])
    return _with(table, train, replace(chain, asked_back=True)), [wanted]


@_returns_in_order
def reading(table: Table, sensor: str, occupied: bool) -> tuple[Table, list[Result]]:
    """A sensor's settled reading. A reading that repeats the one held comes
    back as the table given, with no result. The reading of a sensor that is
    `unknown` is held, and judged when the sensor reports again."""
    if table.readings.get(sensor) == occupied:
        return table, []
    new = replace(table, readings={**table.readings, sensor: occupied})
    return _sensed(table, new, frozenset({sensor}) - table.unknown_sensors)


@_returns_in_order
def not_reporting(table: Table, sensors: frozenset[str]) -> tuple[Table, list[Result]]:
    """The sensors `layout` lists as not reporting (`state/unknown_sensors`).
    A sensor that reports again is judged at the level it last settled at. A
    list equal to the one held comes back as the table given, with no
    result."""
    if sensors == table.unknown_sensors:
        return table, []
    new = replace(table, unknown_sensors=sensors)
    return _sensed(table, new, sensors ^ table.unknown_sensors)


def _sensed(
    table: Table, new: Table, changed: frozenset[str]
) -> tuple[Table, list[Result]]:
    """`new`, whose `changed` sensors read other than in `table`, with what
    the readings now show for each train."""
    now = levels(new)
    chains: dict[str, Chain] = {}
    results: list[Result] = []
    for train, chain in new.chains.items():
        for sensor in sorted(changed):
            at = rule_9_nose(chain, sensor, now) if now.get(sensor) else None
            if at is not None:
                chain = replace(chain, reached=at, void=False, under=frozenset())
        for i in reversed(range(len(chain.sensors))):
            if rule_11_beyond(chain, i, now) or rule_12_beyond_entry(chain, i, now):
                chain, opened = rule_13_open(chain, i)
                if opened:
                    results.append(Opened(train, opened))
                break
        if not chain.ended and _move_ended(chain):
            chain = replace(chain, ended=True)
            results.append(MoveEnded(train))
        chains[train] = chain
    return _judged(table, replace(new, chains=chains), results)


@_returns_in_order
def turning(table: Table, train: str) -> tuple[Table, list[Result]]:
    """`train` told to reverse, where rules 14 and 5 allow it: its kept track
    is turned the new way, and what was shown of its nose is void. It is next
    told from the last block it was told into, and every piece kept for it
    stays kept."""
    refused = rule_14_may_reverse(table, train)
    if refused is not None:
        return table, [refused]
    chain = table.chains[train]
    if not rule_5_may_be_told(table, train):
        return table, [_held(train, chain.pieces[_last_block(chain)])]
    turned = replace(chain, pieces=chain.pieces[::-1], sensors=chain.sensors[::-1])
    turned = rule_15_void(turned, levels(table))
    return _judged(table, _with(table, train, turned), [])


@_returns_in_order
def set_listed(table: Table, transits: frozenset[str]) -> tuple[Table, list[Result]]:
    """The transits `layout` lists as set (`state/set`). A train waiting for
    one is told at its next grant (`granting`). A list equal to the one held
    comes back as the table given, with no result."""
    if transits == table.set_transits:
        return table, []
    return replace(table, set_transits=transits), []


@_returns_in_order
def launching(
    table: Table,
    train: str,
    request_id: str,
    route: Route,
    join: Join | None = None,
    whole: bool = True,
) -> tuple[Table, list[Result]]:
    """The request `request_id` of `train` under way on `route`, from the
    last block the train was placed in or told into, with `join` its join's
    last move after the route, or None. `whole` says whether the route ends
    where the request ends; `extending` gives the rest. A route that leaves
    that block the other way turns the train first (`turning`), and is
    refused where rule 14 or rule 5 refuses the turn, or where the route does
    not run on beyond the track kept for the train (`_along`). A join with no
    route before its last move turns the train where that move leaves the
    other way. The end the train leaves by after the route, or after the
    join, is settled here. A train with a request under way, or a route from
    another block, raises `ValueError`."""
    chain = table.chains[train]
    if chain.active is not None:
        raise ValueError(f"{train} has a request under way")
    if chain.pieces[_last_block(chain)] != route.blocks[0]:
        raise ValueError(f"{route.blocks[0]} is not where {train} stands")
    new, at = table, 0
    # The first move: the route's, or with none the join's last move.
    first = route
    if not route.transits and join is not None:
        first = Route((route.blocks[0], join.held), (join.transit,))
    if first.transits and _reverses(table, chain, first):
        new, results = turning(table, train)
        if _was_refused(results):
            return table, results
        chain = new.chains[train]
        along = _along(train, chain, first)
        if isinstance(along, Refused):
            return table, [along]
        at = along
    active = Active(request_id, route, at, join, whole)
    return _judged(table, _with(new, train, _on_route(table, chain, active)), [])


def _on_route(table: Table, chain: Chain, active: Active) -> Chain:
    """`chain` with `active` under way, and the end the train leaves by after
    its route, or after its join, settled. A route of one block and no join
    leaves that end as it is."""
    departure = chain.departure
    route, join = active.route, active.join
    if route.transits:
        ends = transit_ends(table.layout, route.arrival_block, route.transits[-1])
        assert ends is not None  # a route's transits reach its blocks
        departure = departure_end(table.layout, ends[0])
    if join is not None:
        ends = transit_ends(table.layout, join.held, join.transit)
        assert ends is not None  # a join's transit reaches its held block
        departure = departure_end(table.layout, ends[0])
    return replace(chain, active=active, departure=departure)


@_returns_in_order
def extending(
    table: Table, train: str, more: Route, whole: bool, join: Join | None = None
) -> tuple[Table, list[Result]]:
    """`more` added to the route of the request of `train` under way, from the
    last block of the route so far, with the train at rest in that block or
    on its last move into it. `whole` says whether the route now ends where
    the request ends, and `join` is then its join's last move, or None. The
    end the train leaves by is settled again. A train with no request under
    way, a route that is whole already, or a `more` from another block raises
    `ValueError`."""
    chain = table.chains[train]
    active = chain.active
    if active is None:
        raise ValueError(f"{train} has no request under way")
    if active.whole:
        raise ValueError(f"the route of {train} is whole")
    if more.blocks[0] != active.route.arrival_block:
        raise ValueError(f"{more.blocks[0]} is not where the route of {train} ends")
    route = Route(
        (*active.route.blocks, *more.blocks[1:]),
        (*active.route.transits, *more.transits),
    )
    grown = replace(active, route=route, join=join, whole=whole)
    return _with(table, train, _on_route(table, chain, grown)), []


def _along(train: str, chain: Chain, route: Route) -> int | Refused:
    """For `train` turned: the index in `route.blocks` of the kept block
    furthest the way it now runs, where `route` runs along its kept track to
    that block and on beyond it. Otherwise `held` on the first kept piece
    the route does not take, or on that block where the route ends on the
    kept track."""
    kept = chain.pieces[chain.pieces.index(route.blocks[0]) :]
    last = max(i for i, piece in enumerate(kept) if is_block(piece))
    taken = route.interleaved()
    for i, piece in enumerate(kept[: last + 1]):
        if taken[i : i + 1] != [piece]:
            return _held(train, piece)
    if len(taken) == last + 1:
        return _held(train, kept[last])
    return last // 2


def _reverses(table: Table, chain: Chain, route: Route) -> bool:
    """Whether `route` leaves its first block by the end behind the train."""
    if chain.placed_alone:
        return False
    ends = transit_ends(table.layout, route.blocks[0], route.transits[0])
    assert ends is not None  # a route's transits reach its blocks
    return ends[0] != chain.sensors[_last_block(chain) + 1]


@_returns_in_order
def reaching(table: Table, train: str) -> tuple[Table, list[Result]]:
    """The next move of `train` on the route of its request kept ahead of it
    and not told: the transit and the block after the last block it was told
    into, each kept where it is not kept for it already (`keeping`). Refused
    where rule 1 refuses either, or rule 4 the block. A train told to the end
    of its route has no next move and raises `ValueError`."""
    new, out = _next_kept(table, train)
    if _was_refused(out):
        return table, out
    return _judged(table, new, out)


@_returns_in_order
def granting(table: Table, train: str, moves: int = 1) -> tuple[Table, list[Result]]:
    """The next move of `train` on the route of its request, and the `moves`
    - 1 moves after it: each kept as `reaching` keeps a move, and the train
    told over the first transit into the first block once `state/set` lists
    that transit (rule 3). Refused where rule 1, 4 or 5 refuses."""
    new, out = _next_kept(table, train, moves)
    if _was_refused(out):
        return table, out
    chain = table.chains[train]
    active = chain.active
    assert active is not None  # `_next_kept` asks
    transit, into = active.route.transits[active.at], active.route.blocks[active.at + 1]
    standing = _last_block(chain)
    told, results = telling(new, train, into)
    if _was_refused(results):
        return table, results
    if not rule_3_set(table, transit):
        return _judged(table, new, out)
    moved = replace(told.chains[train], active=replace(active, at=active.at + 1))
    depth = _depth(told, moved, standing)
    aspect = _aspect(max(depth, 1))
    ends = active.whole and active.join is None
    last = ends and active.at + 2 == len(active.route.blocks)
    out.append(Told(train, active.request_id, transit, into, aspect, last))
    return _judged(table, _with(told, train, moved), out)


def _next_kept(table: Table, train: str, moves: int = 1) -> tuple[Table, list[Result]]:
    """The table with the next `moves` moves of `train` kept, and the `Kept`
    and `Align` for what it newly keeps; or the table given and a
    `Refused`."""
    chain = table.chains[train]
    active = chain.active
    if active is None:
        raise ValueError(f"{train} has no request under way")
    if active.at + moves >= len(active.route.blocks):
        raise ValueError(f"{train} has no next move")
    wanted = active.route.crossing_order()[2 * active.at : 2 * (active.at + moves)]
    ahead = chain.pieces[_last_block(chain) + 1 :]
    new, kept = table, list[str]()
    for i, piece in enumerate(wanted):
        if ahead[i : i + 1] != (piece,):
            new, results = keeping(new, train, piece)
            if _was_refused(results):
                return table, results
            kept.append(piece)
        if is_block(piece) and not rule_4_clear(table, piece):
            return table, [_held(train, piece)]
    out: list[Result] = [Kept(train, tuple(kept))] if kept else []
    return new, out + [Align(train, piece) for piece in kept if not is_block(piece)]


@_returns_in_order
def completing(table: Table, train: str) -> tuple[Table, list[Result]]:
    """The request of `train` ended by arrival: its last move has ended in the
    last block of its whole route (property 9). It keeps the end it leaves by.
    A train whose request has not arrived raises `ValueError`."""
    chain = table.chains[train]
    active = chain.active
    if (
        active is None
        or not active.whole
        or not chain.ended
        or active.at + 1 != len(active.route.blocks)
    ):
        raise ValueError(f"the request of {train} has not arrived")
    return _with(table, train, replace(chain, active=None)), []


def _depth(table: Table, chain: Chain, standing: int) -> int:
    """How many blocks of `chain` past `chain.pieces[standing]` are kept with
    the transit into them set, counted until the first that is not."""
    depth = 0
    for i in range(standing + 1, len(chain.pieces) - 1, 2):
        if chain.pieces[i] not in table.set_transits:
            break
        depth += 1
    return depth


@_returns_in_order
def joining(table: Table, train: str) -> tuple[Table, list[Result]]:
    """The last move of the join of the request of `train`, once the train's
    move into the last block of its whole route has ended: the join's transit
    kept where rule 1 allows it, and the train told over it into the held
    block at `caution` (rule 17) once `state/set` lists the transit (rule 3).
    Refused where rule 5 refuses it, naming the block before, or where the
    held block is disputed or out of use. A train not yet there, or already
    on the last move, comes back as the table given, with no result. A
    request with no join raises `ValueError`."""
    chain = table.chains[train]
    active = chain.active
    if active is None or active.join is None:
        raise ValueError(f"{train} has no join under way")
    join = active.join
    if (
        chain.joining is not None
        or not active.whole
        or not chain.ended
        or active.at + 1 != len(active.route.blocks)
    ):
        return table, []
    if not rule_5_may_be_told(table, train):
        return table, [_held(train, active.route.arrival_block)]
    if join.held in stuck(table):
        return table, [_held(train, join.held)]
    new, out = table, list[Result]()
    if join.transit not in chain.pieces:
        new, results = keeping(table, train, join.transit)
        if _was_refused(results):
            return table, results
        out += [Kept(train, (join.transit,)), Align(train, join.transit)]
    if not rule_3_set(table, join.transit):
        return _judged(table, new, out)
    told = rule_17_join(new.chains[train], join)
    out.append(
        Told(train, active.request_id, join.transit, join.held, Aspect.CAUTION, True)
    )
    return _judged(table, _with(new, train, told), out)


@_returns_in_order
def joined(table: Table, train: str) -> tuple[Table, list[Result]]:
    """ "Joined": the standing train removed, and `train`, on the last move
    of its join, placed in the held block, in one step, by rule 8.
    The held block stays kept, for `train`, and no `Opened` names it. The
    train joined loses its "Split" mark. A train on no join's last move
    raises `ValueError`. A block `train` is marked split in passes to a new
    train (rule 18), placed before `train` is, in BUS.md's order."""
    chain = table.chains[train]
    active = chain.active
    if chain.joining is None or active is None or active.join is None:
        raise ValueError(f"{train} is on no join's last move")
    standing, held = active.join.standing, active.join.held
    _, gone = rule_8_placement(table.layout, table.chains[standing], None)
    placed, opened = rule_8_placement(table.layout, chain, held)
    assert placed is not None
    placed = replace(placed, departure=chain.departure)
    given_up = replace(table, chains={**table.chains, train: placed})
    given_up, results = rule_18_split(
        given_up, [Opened(train, opened)] if opened else []
    )
    chains = {t: each for t, each in given_up.chains.items() if t != standing}
    rest = tuple(piece for piece in gone if piece != held)
    if rest:
        results.append(Opened(standing, rest))
    results.append(Removed(standing))
    results.append(Placed(train, held))
    split = _unmarked(given_up, standing)
    new = replace(given_up, chains=chains, split=split)
    return _judged(table, new, results)


@_returns_in_order
def marking(table: Table, train: str, wanted: bool) -> tuple[Table, list[Result]]:
    """A person setting or clearing the "Split" mark of `train`
    (`split_wanted`): set to the last block it was placed in or told into
    where `wanted` is true, cleared where it is false. Only a train at rest
    is marked or cleared; any other comes back as the table given. There are
    no results."""
    chain = table.chains.get(train)
    if chain is None or not chain.ended:
        return table, []
    split = _unmarked(table, train)
    if wanted:
        split[train] = chain.pieces[_last_block(chain)]
    return replace(table, split=split), []


@_returns_in_order
def restarting(
    table: Table, pictured: Mapping[str, Pictured]
) -> tuple[Table, list[Result]]:
    """A restart: each train of `pictured`, in the order given, comes up on
    the track kept for it before, as rule 19 keeps it, with no request, and
    each told move is asked back (`asking_back`). A train rule 19 gives no
    track comes up in its block alone, placed by rule 8."""
    new, results = table, list[Result]()
    for train, each in pictured.items():
        chain = rule_19_restart(new, each)
        if chain is None:
            chain, _ = rule_8_placement(new.layout, None, each.block)
            assert chain is not None
            new = _with(new, train, chain)
            results.append(Placed(train, each.block))
            continue
        new, asked = asking_back(_with(new, train, chain), train)
        results += [Kept(train, chain.pieces), *asked]
    return _judged(table, new, results)


# -- what the bus is told of the table ---------------------------------------------


def aspects(table: Table, power: str, refused: AbstractSet[str]) -> dict[str, str]:
    """Every signalled block end's aspect: whether a train that reaches the
    end may leave by it. An end nothing ever leaves does not appear. Every
    end shows `stop` unless `power` is `on`. A train with a request under
    way, not in `refused`, the trains whose request was last refused, and
    that rule 5 lets be told, lights the exit of the block it is recorded in
    and of each block kept ahead of it: `clear` where two blocks or more
    past it are kept with the transit into them set (`_depth`), `caution`
    where one is, and `stop` where none is (ADR-0093). A join's last move
    shows `caution` at the exit of the block before while `state/set` lists
    its transit."""
    shown: dict[str, str] = {
        end: Aspect.STOP for end in sorted(table.layout.end_connection)
    }
    if power != ON:
        return shown
    for train, chain in table.chains.items():
        if (
            chain.active is None
            or train in refused
            or not rule_5_may_be_told(table, train)
        ):
            continue
        for i in range(_recorded(chain), len(chain.pieces) - 1, 2):
            ends = transit_ends(table.layout, chain.pieces[i], chain.pieces[i + 1])
            assert ends is not None  # a kept transit leaves the block before it
            shown[ends[0]] = _aspect(_depth(table, chain, i))
    for chain in table.chains.values():
        active = chain.active
        if chain.joining is None or active is None or active.join is None:
            continue
        if active.join.transit in table.set_transits:
            block = active.route.arrival_block
            ends = transit_ends(table.layout, block, active.join.transit)
            assert ends is not None  # a join's transit leaves the block before
            shown[ends[0]] = Aspect.CAUTION
    return shown


def _aspect(depth: int) -> str:
    """The aspect for `depth` blocks kept ahead."""
    if depth >= 2:
        return Aspect.CLEAR
    return Aspect.CAUTION if depth else Aspect.STOP


def picture(table: Table) -> dict[str, Any]:
    """The parts of `tc49/dispatch/state/allocation` the table owns, each map
    sorted: `kept`, train to its kept track in the order it runs and how many
    of those pieces, from the tail, it was placed on or told onto; `trains`,
    train to the block it is recorded in; `crossing`, train to the transit it
    is crossing; `split`, the trains marked "Split"; and `requests`, the id
    of each request under way to its `route` so far, a join's last transit and
    held block included, `standing`, the index in `route` of the block
    `trains` names, and `join_granted`, present from the telling of a join's
    last move."""
    chains = sorted(table.chains.items())
    requests: dict[str, dict[str, Any]] = {}
    for _, chain in chains:
        active = chain.active
        if active is None:
            continue
        route = active.route
        if active.join is not None:
            join = active.join
            route = Route((*route.blocks, join.held), (*route.transits, join.transit))
        standing = active.at - (_crossing(chain) and chain.joining is None)
        requests[active.request_id] = {
            "route": route.interleaved(),
            "standing": 2 * standing,
            **({} if chain.joining is None else {"join_granted": True}),
        }
    return {
        "kept": {
            train: {"pieces": list(chain.pieces), "told": chain.told}
            for train, chain in chains
        },
        "trains": recorded_in(table),
        "crossing": crossing(table),
        "split": sorted(table.split),
        "requests": dict(sorted(requests.items())),
    }


def recorded_in(table: Table) -> dict[str, str]:
    """Train to the block it is recorded in, sorted: the picture's
    `trains`."""
    return {
        train: chain.pieces[_recorded(chain)]
        for train, chain in sorted(table.chains.items())
    }


def crossing(table: Table) -> dict[str, str]:
    """Train to the transit it is crossing, sorted: the picture's
    `crossing`."""
    return {
        train: chain.pieces[_recorded(chain) + 1]
        for train, chain in sorted(table.chains.items())
        if _crossing(chain)
    }


def cancelled_joins(table: Table) -> frozenset[str]:
    """The trains whose join was cancelled on its last move and that a
    person has not placed or removed since."""
    return frozenset(
        train
        for train, chain in table.chains.items()
        if chain.joining is not None and chain.active is None
    )


def _recorded(chain: Chain) -> int:
    """The index in `chain.pieces` of the block the train is recorded in: the
    last block at or behind the piece its nose was last shown on, or its first
    block where there is none. After a restart, until a reading shows the
    nose, it is the block the picture had the train in."""
    if chain.void and chain.pictured_at is not None:
        return chain.pictured_at
    blocks = [i for i, piece in enumerate(chain.pieces) if is_block(piece)]
    return max((i for i in blocks if i <= chain.reached), default=blocks[0])


def _crossing(chain: Chain) -> bool:
    """Whether the train is crossing the transit ahead of the block it is
    recorded in: it was told onto it and its nose was not shown in the next
    block. A telling that ended counts only on a join's last move. A train
    turned with its tail over the transit behind it was told nothing over
    it."""
    told = not chain.ended or chain.joining is not None
    return told and _recorded(chain) + 1 < chain.told


def claimed_transits(table: Table) -> frozenset[str]:
    """The transits a throw is dropped for: those kept for a train, and those
    of each route ahead of its train's kept track."""
    transits: set[str] = set()
    for chain in table.chains.values():
        transits.update(piece for piece in chain.pieces if not is_block(piece))
        if chain.active is not None:
            transits.update(chain.active.route.transits[chain.active.at :])
    return frozenset(transits)
