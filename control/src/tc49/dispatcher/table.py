"""The lock table, the questions asked of it and the transitions that change
it (#1315).

`Table` holds where each train is recorded, what it occupies and holds, the
route it runs, the moves whose readings are still expected, each sensor's
latest reading, the sensors not reporting, the transits whose points are
set, the readings no train explained when they came, the blocks a move
brought each train into and the trains marked split. The questions read it
and write nothing. A transition takes a table and an event and returns a new
table and the effects to publish, in order. A table is a value: it is frozen,
none of its maps or lists changes in place, and equal tables compare and hash
equal.
The dispatcher holds the current table and replaces it with each one a
transition returns, so this module is the only code that changes it (#761);
the locking strategies read it through `locking.ReadOnlyState`.

It imports `tc49.lib` and nothing else of the dispatcher.
"""

from collections.abc import Collection, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field, replace
from typing import Any, NoReturn

from bus.inventory import ON, Aspect, Refusal

from tc49.lib.following import Facts, Seen, follow
from tc49.lib.layout import (
    Layout,
    block_of,
    departure_end,
    opposite_end,
    transit_ends,
)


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
        object.__setattr__(self, "locked", _frozen_list(self.locked))


@dataclass(frozen=True)
class Active:
    """A train's committed route: the route record."""

    request_id: str  # the request it runs, which the dispatcher keeps
    route: Route
    cur_index: int  # index into route.blocks of cur(t)
    outstanding: Move | None  # granted move whose head is not yet in its block


@dataclass(frozen=True)
class Following(Seen):
    """A move whose readings are still expected (#1171). It outlives the
    request, since a reading can arrive after the request has ended. For a move
    out of block X through end `e`, over transit T, into block Y through end
    `f`: `exit` is `X.e`, `entry` is `Y.f` and `far` is the end of Y opposite
    `f`. What has been read of it is `Seen`'s (`tc49.lib.following`);
    `exit_read` holds from the grant where `exit` read occupied then, unless
    a move the train was still followed on entered X by `e` (#1336). Each
    reading is taken in the order the train reaches the three sensors
    (`_taken`, #1492)."""

    move: Move
    exit: str
    entry: str
    far: str


@dataclass(frozen=True)
class ByMove:
    """A block a train occupies that a move brought it into: the move's
    `entry` and `far` sensors, which name the block; whether the train's
    tail has been seen in, which is `entry` reading `clear` after the head
    came in; and whether `far` has read `occupied` as the head came in or
    since, whatever made the reading. Until it has, the head is known to be
    short of `far` (`_short_of_exit`)."""

    entry: str
    far: str
    tail_in: bool = False
    far_read: bool = False


def transit_blocks(layout: Layout, transit: str) -> set[str]:
    """The two blocks a transit (as 'connection.transit') joins, or none where
    the drawing has no such transit: a crossing hint is restored from a picture
    that may be older than the drawing (ADR-0071)."""
    connection, _, name = transit.partition(".")
    held = layout.connections.get(connection)
    if held is None or name not in held.transits:
        return set()
    return {block_of(end) for end in held.transits[name]}


def _frozen_list[T](items: Sequence[T]) -> FrozenList[T]:
    return items if isinstance(items, FrozenList) else FrozenList(items)


def _frozen_map[K, V](items: Mapping[K, V]) -> FrozenDict[K, V]:
    return items if isinstance(items, FrozenDict) else FrozenDict(items)


def _frozen_lists[T](
    items: Mapping[str, Sequence[T]],
) -> Mapping[str, FrozenList[T]]:
    if isinstance(items, FrozenDict) and all(
        isinstance(listed, FrozenList) for listed in items.values()
    ):
        return items  # pyright: ignore[reportReturnType]
    return FrozenDict({key: _frozen_list(listed) for key, listed in items.items()})


# The fields of a table that are maps, and those that are maps of lists. A
# `Table` holds them frozen, and a `_Draft` holds its own copy of each.
_MAPS = (
    "locks",
    "block_of",
    "active",
    "departure",
    "crossing",
    "readings",
    "joining",
    "split",
)
_LISTS = ("occupied", "following", "by_move")


@dataclass(frozen=True)
class Table:
    """The lock table, frozen. It is built from plain dicts, lists and sets,
    and holds them as `FrozenDict`, `FrozenList` and `frozenset`, so equal
    tables compare and hash equal and an attempt to change one in place
    raises."""

    # Read by `obstacle` for the conflict matrix and by `transit_blocks`. Left
    # out of equality and hashing.
    layout: Layout = field(compare=False)
    locks: Mapping[str, str]  # resource -> holding train
    block_of: Mapping[str, str]  # train -> block it stands in (or last parked)
    active: Mapping[str, Active]
    # train -> the end it will leave by once the last route committed for it
    # is done. Written when a route is chosen, since a route is fixed from
    # then on (ADR-0002), and so already true of a train still running one.
    departure: Mapping[str, str] = field(default_factory=dict[str, str])
    # train -> the transit it is crossing: written at the grant, dropped when
    # the head is in, and so exactly the trains with an outstanding move.
    # `block_of` goes on naming the block the train left until its head is in
    # the next, so this is the whole of what says a train is between two
    # blocks rather than standing in one (#123). It restores across a restart
    # with no route behind it, which is what makes it a placement hint and not
    # a resumed move.
    crossing: Mapping[str, str] = field(default_factory=dict[str, str])
    # sensor `<block>.<end>` -> whether it last read occupied: the level each
    # one last settled at (`state/settled/sensor`), which is what makes an
    # at-least-once repeat a no-op (ADR-0047), and a reading that changes it
    # to occupied is the one judged (`reading`, #1492). Only sensors a row has
    # spoken for are keys — silence is not a clear reading, and a binding that
    # reports nothing disputes nothing rather than the whole railroad.
    readings: Mapping[str, bool] = field(default_factory=dict[str, bool])
    # train -> the blocks and transits it occupies, tail to head, for each
    # placed train. A lock on no list is held ahead. A placed train's list holds
    # `block_of[train]`: the block a train leaves is released only once its
    # head is in the next (#1492).
    occupied: Mapping[str, Sequence[str]] = field(
        default_factory=dict[str, Sequence[str]]
    )
    # train -> the moves whose readings are still expected, oldest first.
    following: Mapping[str, Sequence[Following]] = field(
        default_factory=dict[str, Sequence[Following]]
    )
    # What a train taken off the layout still holds, because a sensor last read
    # occupied (ADR-0069): each block, and each transit on its `occupied` list
    # while either of that transit's blocks is here. The lock table names the
    # holder; this is what says the lock waits for a clear reading rather
    # than for a move, so that reading is explained (#1164).
    residue: AbstractSet[str] = frozenset()
    # The sensors `layout` last listed as not reporting, `<block>.<end>`
    # (`state/unknown_sensors`). Empty until a row says otherwise: no row means
    # none, and a binding with no sensors lists none. Written only by that row,
    # so a sensor returning takes its block straight back into use, with no press.
    unknown_sensors: frozenset[str] = frozenset()
    # The transits `layout` last listed on `state/set`: those whose points
    # are set (#1425). Empty until a row says otherwise: no row means none.
    # An aspect's depth counts only through them (`locked_ahead`), and a move
    # is granted only over one.
    set_transits: frozenset[str] = frozenset()
    # The sensors, `<block>.<end>`, whose reading no train explained when it
    # changed to `occupied` (`reading`). A sensor leaves when it reads
    # `clear`, and when a train is placed in its block. Not kept across a
    # restart.
    unexplained: frozenset[str] = frozenset()
    # train -> the blocks it occupies that a move brought it into, oldest
    # first. A block it occupies with no entry here is one it was placed in:
    # by a placement or by a restart's adoption. Not kept across a restart.
    by_move: Mapping[str, Sequence[ByMove]] = field(
        default_factory=dict[str, Sequence[ByMove]]
    )
    # train -> the held block its join's last move enters, from the grant of
    # that move (`joining`) until the train's request ends. The train
    # stays recorded in the block before and crossing the last transit, and
    # nothing it holds is released.
    joining: Mapping[str, str] = field(default_factory=dict[str, str])
    # train -> the block it was marked split in (`marking`), until it gives the
    # block up and the block passes to a new train (`splitting`), or it is the
    # train joined at "joined" (`removing`).
    split: Mapping[str, str] = field(default_factory=dict[str, str])

    def __post_init__(self) -> None:
        freeze = object.__setattr__
        for name in _MAPS:
            freeze(self, name, _frozen_map(getattr(self, name)))
        for name in _LISTS:
            freeze(self, name, _frozen_lists(getattr(self, name)))
        freeze(self, "residue", frozenset(self.residue))

    @property
    def out_of_use(self) -> frozenset[str]:
        """The blocks either of whose sensors is listed (#1152). The dispatcher
        grants nothing into, out of or through one, and a train already on a
        route through one waits at its signal, keeping its route (ADR-0002).
        Placing does not ask: `free` and `_judged` answer as they did, and a
        placement on a block out of use is accepted. This covers the sensor
        cause; GLOSSARY.md, **Out of use**, lists every cause."""
        return frozenset(block_of(sensor) for sensor in self.unknown_sensors)

    def reads_occupied(self, block: str) -> bool:
        """Whether either of the block's sensors last read occupied."""
        return (
            self.readings.get(f"{block}.A") is True
            or self.readings.get(f"{block}.B") is True
        )

    @property
    def disputed_blocks(self) -> frozenset[str]:
        """The blocks of the sensors in `unexplained` (`disputed`, #1492). A
        block a train occupies can be one. So is a block that reads occupied
        where no train occupies it, no move enters it, and no removal or
        restored crossing holds it (`_accounted`): whatever explained the
        reading has ended, the train having left the block or been placed
        elsewhere."""
        return frozenset(block_of(sensor) for sensor in self.unexplained) | {
            block_of(sensor)
            for sensor, occupied in self.readings.items()
            if occupied and not _accounted(self, block_of(sensor))
        }

    def obstacle(self, resource: str, train: str) -> tuple[str, str, str] | None:
        """Why `train` cannot lock `resource`: (reason, resource, holder),
        or None if it can. Transits also require no conflicting locked
        transit at their connection (instantaneous admissibility).

        A block that reads occupied is not entered, whoever holds it, the
        train's own residue included (ADR-0077): a cut of cars would be hit,
        and a stuck detector takes the block out of use until it reads clear.
        A block out of use by a sensor not reporting answers the same (#1152).
        The holder is "" for a disputed block or a block out of use, whoever
        holds its lock, since what stops the train is a sensor and not a
        train (#1164, #1254); "" for `train`'s own residue; and otherwise
        whoever holds it, "" where nobody does.

        A transit that conflicts with one `train` occupies is refused while
        the train's tail is on the sensor at that one's end in a block behind
        it (`_tail_block`, #1504): the answer is `held`, naming that block,
        with holder ""."""
        if self.reads_occupied(resource) or resource in self.out_of_use:
            holder = self.locks.get(resource, "")
            if (
                holder == train
                or resource in self.disputed_blocks
                or resource in self.out_of_use
            ):
                holder = ""
            return (Refusal.HELD, resource, holder)
        holder = self.locks.get(resource)
        if holder is not None and holder != train:
            return (Refusal.HELD, resource, holder)
        if "." in resource:  # a transit: check the conflict matrix
            for locked, by in sorted(self.locks.items()):
                if (
                    by != train
                    and "." in locked
                    and self.layout.conflicts(resource, locked)
                ):
                    return (Refusal.TRANSIT_CONFLICT, locked, by)
            behind = self._tail_block(resource, train)
            if behind is not None:
                return (Refusal.HELD, behind, "")
        return None

    def _tail_block(self, transit: str, train: str) -> str | None:
        """The block behind `train` that refuses it `transit` (#1504), or
        None.

        It is a block B on the train's `occupied` list, other than the one
        the train stands in, with a transit T on that list that is not
        `transit` and conflicts with it, and the sensor at T's end in B
        reading occupied. The first found is given, the list read tail to
        head."""
        occupying = self.occupied.get(train, ())
        standing = self.block_of.get(train)
        for entry in occupying:
            if (
                "." not in entry
                or entry == transit
                or not self.layout.conflicts(transit, entry)
            ):
                continue
            connection, _, name = entry.partition(".")
            for end in self.layout.connections[connection].transits[name]:
                block = block_of(end)
                if block != standing and block in occupying and self.readings.get(end):
                    return block
        return None

    def free(self, block: str, train: str | None = None) -> bool:
        """Whether nothing has a claim on `block` that a placement there
        must respect.

        Both claims a route carries, not just the stronger one: a resource is
        **committed** when it is on a route the dispatcher has chosen and not
        yet locked, and that is a claim (GLOSSARY.md). Under `FullRoute` the
        two sets coincide, since a launch locks the whole route; under
        `Incremental` a fixed route runs on ahead of its locks, and reading
        the lock table alone would call those blocks free.

        Placing a train into one strands the request that owns it: the route
        is fixed (ADR-0002), and the placed train is idle, so its standing
        lock is a permanent obstacle (SAFETY.md) and the committed train is
        refused `unsafe` at every sweep for the rest of the session.

        `train` asking, the block is judged as its placement will leave the
        railroad: its own requests cancelled (ADR-0049), which happens only
        once the placement is accepted (#1062). So no lock it holds is a
        claim: not its route, and not the block it stands in, where placing
        it ends its requests and leaves it standing (#1440). A block it still
        holds as residue of its own removal is free to it too (ADR-0069):
        putting it back there is the person saying the loco never left.
        Another train's residue is free as well (#2153). What is left is
        another train's claim, which a placement may not walk into.
        """
        holder = self.locks.get(block)
        if holder is not None and holder != train and block not in self.residue:
            return False
        return not any(
            block in active.route.blocks[active.cur_index :]
            for owner, active in self.active.items()
            if owner != train
        )

    def standing_still(self) -> list[str]:
        """The blocks that read occupied and that nobody holds or that are
        residue, since nothing is granted into them until they read clear
        (ADR-0077), and the blocks out of use, until their sensors return (#1152):
        obstacles as permanent as an idle train's block."""
        occupied = {block_of(s) for s, reading in self.readings.items() if reading}
        return sorted(
            self.out_of_use
            | {
                block
                for block in occupied
                if block not in self.locks or block in self.residue
            }
        )

    def moving(self, overdue: frozenset[str], held: frozenset[str]) -> bool:
        """Whether a power cut now would strand something: any train with a
        move between its grant and its entry sensor clearing or its far sensor
        reading occupied (#1171), other than one no throttle holds with both
        those sensors unknown: `layout` has stopped it, and a person's off
        press has to be able to drain past it (#1152, GLOSSARY.md,
        **Moving**). A train `state/taken` names (`held`) counts with both
        unknown, since `layout` leaves it running under its throttle, and the
        drain waits until the person lets go of it or presses the stop sign
        (#1187). A train standing in a block loses
        nothing when the supply goes, whether or not it is active: one a drain
        stopped at a signal partway along its route keeps that route and its
        locks, and carries on once power reads `on` again (ADR-0078). A
        **crossing** train counts with no request behind it: a restored hint
        is a train the dispatcher believes is between two blocks, and a drain
        that ended over one would have `layout` cut the supply under it.
        A train on `state/overdue` (`overdue`) does not count, by any move or
        hint: `layout` has stopped it for not arriving within its allowance,
        and it stands until it arrives, a throttle takes it, or it is placed or
        removed (#1191, GLOSSARY.md, **Moving**).

        Nor is a train on a join's last move (`joining`): a person drives it.
        """
        listed = self.unknown_sensors
        return any(
            not each.at_far
            and (train in held or not (each.entry in listed and each.far in listed))
            for train, following in self.following.items()
            if train not in overdue
            for each in following
        ) or any(
            not self.following.get(train)
            for train in self.crossing
            if train not in overdue and train not in self.joining
        )

    def at_rest(self, train: str) -> str | None:
        """The block `train` is placed in, where it is not crossing and has
        no move outstanding; None otherwise."""
        block = self.block_of.get(train)
        active = self.active.get(train)
        if (
            block is None
            or train in self.crossing
            or (active is not None and active.outstanding is not None)
        ):
            return None
        return block

    def kept(self, train: str) -> set[str]:
        """What a removal of `train` leaves held: each block it holds with a
        sensor last read occupied, and each transit on its `occupied` list with
        either of its blocks among them (ADR-0069, #1171); and the block it is
        marked split in, which passes on after the removal (`splitting`)."""
        kept = {
            resource
            for resource, holder in self.locks.items()
            if holder == train and self.reads_occupied(resource)
        }
        kept.update(
            [
                entry
                for entry in self.occupied.get(train, ())
                if kept & transit_blocks(self.layout, entry)
            ]
        )
        if train in self.split:
            kept.add(self.split[train])
        return kept

    def newest(self, train: str) -> Following | None:
        """The train's newest move whose readings are still expected."""
        following = self.following.get(train)
        return following[-1] if following else None


def held_from_earlier(
    resource: str, earlier: Sequence[str], occupying: Collection[str]
) -> bool:
    """Whether a train holds `resource` from an earlier visit: the route came
    to it at a position in `earlier`, and it is still on `occupying`, the
    train's `occupied` list."""
    return resource in earlier and resource in occupying


def locked_ahead(
    state: Table,
    train: str,
    route: Route,
    standing: int,
    set_transits: AbstractSet[str],
) -> int:
    """How many blocks of `route` past index `standing` are locked to `train`
    with the transit into them and may be entered, counted until the first
    that is not locked with its transit, whose transit is not in
    `set_transits`, or that is out of use or disputed, and none at all where
    `standing` is out of use or disputed, since no train is let out of one
    (#1152, #1160, #1164, #1496). A block locked without its transit is one
    the train occupies, not one it holds ahead (#1230). So is a block the
    route came to at an earlier position that is still on the train's
    `occupied` list: it is held from that time. `set_transits` is what
    `tc49/layout/state/set` lists: the transits whose points are set
    (#1425)."""
    out = state.out_of_use
    disputes = state.disputed_blocks
    if route.blocks[standing] in out or route.blocks[standing] in disputes:
        return 0
    occupying = state.occupied.get(train, ())
    depth = 0
    for at in range(standing + 1, len(route.blocks)):
        block, transit = route.blocks[at], route.transits[at - 1]
        if (
            state.locks.get(block) != train
            or state.locks.get(transit) != train
            or transit not in set_transits
            or block in out
            or block in disputes
            or held_from_earlier(block, route.blocks[:at], occupying)
        ):
            break
        depth += 1
    return depth


def standing_index(active: Active) -> int:
    """The index into `active.route.blocks` of the block its train is
    recorded in: one back from `cur_index` while a move is outstanding, since
    `cur_index` advances at the grant and the train is recorded in the next
    block only once its head is in."""
    return active.cur_index - (active.outstanding is not None)


def aspect_of(depth: int) -> str:
    """The aspect a signal shows for a locked-ahead depth (ADR-0025)."""
    if depth >= 2:
        return Aspect.CLEAR
    return Aspect.CAUTION if depth else Aspect.STOP


def aspects(table: Table, power: str, refused: AbstractSet[str]) -> dict[str, str]:
    """Every signalled block end's aspect. An end nothing ever leaves carries
    no signal and does not appear; an end no train is authorised to leave by
    shows `stop`, which falls out of there being nothing locked beyond it
    rather than being a rule of its own. `power` is what the layout last said
    of the power (`on`, `draining` or `off`), and `refused` names the trains
    whose request was last refused.

    **An aspect answers "may a train that reaches this end leave by it"**
    (ADR-0093). For each train, the exit of every block on its route from the
    one the dispatcher records it in (`block_of`) through its last locked
    block shows the depth counted from that block, so a train holding two
    ahead shows `clear`, then `caution`, then `stop`. The block it is recorded
    in is the origin of an outstanding move until the head is in the entered
    block (#1492), and the entered block from then on: the signal it has
    passed shows `stop` from that moment, not once the move ends. The ends of
    blocks behind it show `stop`, and a block has one holder, so no end is
    set by two trains.

    **Power not `on` puts every signal to stop.** While `draining` or `off`
    the answer is no at every end: nothing is granted, so a train standing at
    a signal goes nowhere, and a drain stops each moving train in the block
    it is entering (ADR-0078). Reading the locks instead would show `clear`
    over a railroad that is going nowhere, and on the physical layout would
    leave a lineside signal green over a train that will not be let past it,
    or over dead track. It qualifies ADR-0025 rather than superseding it: the
    depth still decides which of the other two shows.

    **Nor is a train let into or out of a block out of use**, so a signal over
    such a move shows `stop` and depth counts only up to that block
    (`locked_ahead`, #1152). Nor out of a disputed block (#1496).

    **A reading that refuses the next move shows the same** (#1160). A train
    refused its next move has just been told so, so every end along its route
    shows `stop`, and it keeps its locks. Its signals return in the sweep that
    grants it. A disputed block is not entered (ADR-0077), so depth counts only
    up to it (#1164).

    **A join's last move shows `caution`** at the exit of the block before
    while it is granted (`Table.joining`), whatever holds the block
    it enters, and while `state/set` lists its transit.

    **Nor is a train sent over points that are not set**, so depth counts
    only through the transits `tc49/layout/state/set` lists
    (`Table.set_transits`), and the exit of a block whose transit ahead is
    locked and not yet set shows `stop` (#1425). The ends lit are still those
    of the blocks the train holds, so an exit past a transit not yet set shows
    its own depth.
    """
    shown: dict[str, str] = {
        end: Aspect.STOP for end in sorted(table.layout.end_connection)
    }
    if power != ON:
        return shown
    for train, active in table.active.items():
        if train in refused:
            continue
        route = active.route
        standing = standing_index(active)
        # The blocks it holds, whether or not their transits are set: a
        # transit not yet set stops the depth of the ends before it, and not
        # the aspect of an end past it.
        last = standing + locked_ahead(
            table, train, route, standing, frozenset(route.transits)
        )
        for i in range(standing, min(last + 1, len(route.transits))):
            ends = transit_ends(table.layout, route.blocks[i], route.transits[i])
            assert ends is not None  # a route's transits reach its blocks
            depth = locked_ahead(table, train, route, i, table.set_transits)
            shown[ends[0]] = aspect_of(depth)
    for train in table.joining:
        if table.crossing[train] not in table.set_transits:
            continue
        ends = transit_ends(table.layout, table.block_of[train], table.crossing[train])
        assert ends is not None  # the last transit leaves the block before
        shown[ends[0]] = Aspect.CAUTION
    return shown


def broken(state: Table) -> list[str]:
    """The lock table's rules that `state` breaks, one line each and sorted,
    so equal states give equal lists (#761). Reads and writes nothing else.

    The rules are what the maps — `locks`, `block_of`, `crossing`, `occupied`
    and `residue` — keep between them at the end of an event: a placed train
    holds the lock on its block; every lock is a placed train's or residue;
    every entry on a train's `occupied` list is locked to it; an idle train
    holds its block, its residue and its `occupied` list and nothing more;
    residue is locked, and a block in it has a sensor reading occupied or
    listed, with nobody standing there; an active train is placed, and holds
    and is crossing what its outstanding move took, or is crossing only on a
    join's last move; a crossing train is placed;
    and no two trains' locked transits conflict (ADR-0006).

    The dispatcher drains the railroad on a rule newly broken (ADR-0076,
    ADR-0078). `safe()`
    is not among them: its cost grows exponentially with the active trains
    (ADR-0003).
    """
    lines: list[str] = []
    placed = state.block_of
    out_of_use = state.out_of_use
    for train, block in placed.items():
        holder = state.locks.get(block)
        if holder != train:
            lines.append(
                f"{train} stands in {block}, which is locked to {holder or 'nobody'}"
            )
    for resource, holder in state.locks.items():
        if holder not in placed and resource not in state.residue:
            lines.append(f"{resource} is locked to {holder}, which is not placed")
    for train, listed in state.occupied.items():
        for entry in listed:
            holder = state.locks.get(entry)
            if holder != train:
                lines.append(
                    f"{train} occupies {entry}, which is locked to {holder or 'nobody'}"
                )
    for resource, holder in state.locks.items():
        if (
            holder in placed
            and holder not in state.active
            and resource != placed[holder]
            and resource not in state.residue
            and resource not in state.occupied.get(holder, ())
        ):
            lines.append(f"{holder} is idle and holds {resource}")
    for resource in state.residue:
        holder = state.locks.get(resource)
        if holder is None:
            lines.append(f"{resource} is residue and not locked")
        elif resource in state.layout.blocks:
            if not state.reads_occupied(resource) and resource not in out_of_use:
                lines.append(f"{resource} is {holder}'s residue and not read occupied")
            if placed.get(holder) == resource:
                lines.append(f"{resource} is {holder}'s residue and it stands there")
        elif not any(
            block in state.residue and state.locks.get(block) == holder
            for block in transit_blocks(state.layout, resource)
        ):
            lines.append(f"{resource} is {holder}'s residue with neither block kept")
    for train, active in state.active.items():
        if train not in placed:
            lines.append(f"{train} is active and not placed")
        move = active.outstanding
        if move is None:
            if train in state.crossing and train not in state.joining:
                lines.append(f"{train} has no move and is crossing")
            continue
        for resource in (move.transit, move.into):
            if state.locks.get(resource) != train:
                lines.append(f"{train} is moving through {resource} and not holding it")
        if state.crossing.get(train) != move.transit:
            lines.append(
                f"{train} is moving through {move.transit} and not crossing it"
            )
    for train in state.crossing:
        if train not in placed:
            lines.append(f"{train} is crossing and not placed")
    transits = sorted(
        (resource, holder)
        for resource, holder in state.locks.items()
        if "." in resource
    )
    for i, (one, by) in enumerate(transits):
        for other, also in transits[i + 1 :]:
            if by != also and state.layout.conflicts(one, other):
                lines.append(f"{one} locked to {by} conflicts with {other} of {also}")
    return sorted(lines)


# -- what a transition returns for the dispatcher to publish -----------------


@dataclass(frozen=True)
class Disputed:
    """The blocks the sensors dispute once a reading is recorded
    (`Table.disputed_blocks`), for `state/disputed`."""

    blocks: frozenset[str]


@dataclass(frozen=True)
class Granted:
    """Locks taken for `train`, for one `lock_granted` naming them in this
    order."""

    train: str
    resources: tuple[str, ...]


@dataclass(frozen=True)
class Released:
    """Locks `train` has given up, for one `lock_released` naming them in
    this order."""

    train: str
    resources: tuple[str, ...]


@dataclass(frozen=True)
class HeadIn:
    """The head of `train` is in `block`, the block its move entered. The
    dispatcher publishes the aspects and the allocation here, before any grant
    that follows: the scheduler moves the train's facing when the allocation
    names it in the block its move entered, and `layout` reads that facing for
    the next `move` (#1025, #1038, ADR-0052)."""

    train: str
    block: str


@dataclass(frozen=True)
class MoveEnded:
    """The newest move of `train` has ended, at its entry sensor reading
    `clear` or its far sensor reading `occupied`. What its request does is the
    dispatcher's to decide."""

    train: str


@dataclass(frozen=True)
class Placed:
    """`train` stands in `block` and holds its lock, for `train_placed`: the
    ledger line for a placement. A `lock_released` and a `lock_granted` would
    say a route gave a block up and took another, which is not what happened:
    a hand lifted a locomotive."""

    train: str
    block: str


@dataclass(frozen=True)
class Removed:
    """`train` is off the layout, for `train_removed`."""

    train: str


@dataclass(frozen=True)
class Opened:
    """Residue `train` held, given up, for one `lock_released` naming the
    resources sorted."""

    train: str
    resources: tuple[str, ...]


@dataclass(frozen=True)
class WithdrawWanted:
    """`layout` is to be asked to take back the move `train` has outstanding,
    over `transit` into `into`, for `withdraw_wanted`: a reading on the entry
    or far sensor of `into` is unexplained, and the train's head is known to
    be short of the sensor it leaves its block by (#1499)."""

    train: str
    transit: str
    into: str


Effect = (
    Disputed
    | WithdrawWanted
    | Granted
    | Released
    | HeadIn
    | MoveEnded
    | Placed
    | Removed
    | Opened
)


# -- the transitions ----------------------------------------------------------


def reading(
    table: Table, sensor: str, occupied: bool, held: frozenset[str] = frozenset()
) -> tuple[Table, list[Effect]]:
    """A sensor's settled reading (ADR-0047), taken against every move still
    expecting that sensor, oldest first, in the order the train reaches that
    move's sensors (`_taken`, #1492). A reading changes the table only for
    the move that expects it, and a person backing a train at a platform
    changes nothing (GOALS.md).

    A sensor reports presence, which is a level: a reading that repeats what
    `readings` holds is an at-least-once repeat, and the table comes back as
    given with no effect. A changed reading is recorded, and its first effect
    is `Disputed`. The table given is left unchanged.

    A reading that changes to `occupied` is judged as it comes, before any
    move takes it, and the answer is kept (#1492): the sensor goes on
    `unexplained` unless a train explains the reading (`_explained`). `held`
    is the trains a throttle holds, which `state/taken` names. A reading that
    changes to `clear` takes its sensor off `unexplained`.

    Where the reading is unexplained, and its sensor is the entry or far
    sensor of the block a train's outstanding move enters, and that train's
    head is known to be short of the move's exit sensor (`_short_of_exit`),
    `WithdrawWanted` names the move, after `Disputed`. The move stands: the
    table changes when `layout` answers (`withdrawing`).

    A reading that changes to `occupied` on the far sensor of a block a move
    brought a train into is kept with that block (`ByMove.far_read`)."""
    if table.readings.get(sensor) == occupied:
        return table, []
    unexplained = table.unexplained - {sensor}
    if occupied and not _explained(table, sensor, held):
        unexplained |= {sensor}
    recorded = replace(
        table, readings={**table.readings, sensor: occupied}, unexplained=unexplained
    )
    effects: list[Effect] = [Disputed(recorded.disputed_blocks)]
    if sensor in unexplained:
        for train, active in table.active.items():
            move, each = active.outstanding, table.newest(train)
            if (
                move is not None
                and each is not None
                and sensor in (each.entry, each.far)
                and _short_of_exit(table, train, each)
            ):
                effects.append(WithdrawWanted(train, move.transit, move.into))
    new = _copied(recorded)
    for train, following in new.following.items():
        for each in list(following):
            effects += _followed(new, train, each, sensor, occupied)
    if occupied:
        for train, blocks in new.by_move.items():
            new.by_move[train] = [
                replace(each, far_read=True) if each.far == sensor else each
                for each in blocks
            ]
    return new.table(), effects


def _explained(table: Table, sensor: str, held: frozenset[str]) -> bool:
    """Whether a train explains `sensor`, of block B, reading `occupied`, as
    the table stands when the reading comes (#1492). `held` is the trains a
    throttle holds. One of these has to hold:

    1. a move still followed expects the sensor, as its exit, entry or far
       sensor, and the order the train reaches them in allows it (`_taken`):
       the reading is not out of order. The exit sensor counts only while the
       train occupies the block it leaves;
    2. a throttle holds a train that occupies B: a person backing a train at
       a platform;
    3. a train occupies B, a move brought it in, and the sensor is that
       move's far sensor: where the train stands or will stand;
    4. a train occupies B, a move brought it in, the sensor is that move's
       entry sensor, and the train's tail has not been seen in;
    5. a train occupies B and no move brought it in (`Table.by_move`): it was
       placed there and has not left since. Nothing is known about where in
       the block it stands, so it explains both sensors;
    6. B is residue of a removal (ADR-0069), or is at either end of a
       transit `crossing` names with no move behind it: a restored crossing,
       or a join's last move (`Table.joining`), which so explains both
       sensors of the held block.

    A lock held ahead explains nothing.

    Two readings are judged by a wider rule instead, by which line 6 holds
    and any train that occupies B, or has the move into it outstanding,
    explains the reading: the first reading the table takes for a sensor,
    which is the dispatcher's start, and a reading that comes while its
    sensor is on `unknown_sensors`, which is a sensor returning
    (`_accounted`)."""
    block = block_of(sensor)
    if sensor not in table.readings or sensor in table.unknown_sensors:
        return _accounted(table, block)
    if _held_for_a_reading(table, block):
        return True
    occupying = [train for train, listed in table.occupied.items() if block in listed]
    if any(
        sensor in (each.exit, each.entry, each.far)
        and (sensor != each.exit or train in occupying)
        and not _taken(table, train, each, sensor, True)[1].out_of_order
        for train, following in table.following.items()
        for each in following
    ):
        return True
    for train in occupying:
        came = next(
            (
                each
                for each in table.by_move.get(train, ())
                if block_of(each.entry) == block
            ),
            None,
        )
        if (
            train in held
            or came is None
            or sensor == came.far
            or (sensor == came.entry and not came.tail_in)
        ):
            return True
    return False


def _held_for_a_reading(table: Table, block: str) -> bool:
    """Line 6 of `_explained`: `block` is residue of a removal, or is at
    either end of a transit a train crosses with no move outstanding."""
    if block in table.residue:
        return True
    return any(
        (active is None or active.outstanding is None)
        and block in transit_blocks(table.layout, transit)
        for train, transit in table.crossing.items()
        for active in [table.active.get(train)]
    )


def _accounted(table: Table, block: str) -> bool:
    """Whether a train explains a reading in `block` by the wider rule of
    `_explained`: line 6 holds, a train occupies `block`, or a train's
    outstanding move enters it."""
    return (
        _held_for_a_reading(table, block)
        or any(block in listed for listed in table.occupied.values())
        or any(
            active.outstanding is not None and active.outstanding.into == block
            for active in table.active.values()
        )
    )


def not_reporting(table: Table, sensors: frozenset[str]) -> tuple[Table, list[Effect]]:
    """The sensors `layout` lists as not reporting (`state/unknown_sensors`).
    A block with one is out of use (#1152). A list equal to the one held
    changes nothing, and the table comes back as given. The table given is
    left unchanged."""
    if sensors == table.unknown_sensors:
        return table, []
    return replace(table, unknown_sensors=sensors), []


def set_listed(table: Table, transits: frozenset[str]) -> tuple[Table, list[Effect]]:
    """The transits `layout` lists as set (`state/set`, #1425). A list equal
    to the one held changes nothing, and the table comes back as given. The
    table given is left unchanged."""
    if transits == table.set_transits:
        return table, []
    return replace(table, set_transits=transits), []


def releasing(
    table: Table, train: str, keep: Collection[str]
) -> tuple[Table, list[Effect]]:
    """Everything the train holds given up but `keep`, in one `Released`
    sorted.

    The release is by holder: a train at rest holds its standing block, a
    restored crossing train holds its block as any placed train does (#154),
    and a train under `FullRoute` holds every block of a route it will now
    never run. A cancellation keeps what the train is on (ADR-0049); a
    removal keeps what still reads occupied (ADR-0069). Residue of an earlier
    removal is never released here: it waits for its clear reading whatever
    the train does next. Nothing to give up returns the table as given. The
    table given is left unchanged."""
    released = sorted(
        resource
        for resource, holder in table.locks.items()
        if holder == train and resource not in keep and resource not in table.residue
    )
    if not released:
        return table, []
    gone = set(released)
    locks = {r: holder for r, holder in table.locks.items() if r not in gone}
    return replace(table, locks=locks), [Released(train, tuple(released))]


def retiring(
    table: Table, train: str, keep: Collection[str] | None = None
) -> tuple[Table, list[Effect]]:
    """The train's request ended without it arriving: everything it holds
    given up but `keep` (`releasing`), and the train no longer active,
    crossing or departing. `keep` is by default what the train is on, its
    `occupied` list and the block it stands in: releasing that would leave a
    locomotive in a block the dispatcher believes free (ADR-0049). A join's
    last move ends with it. The table given is left unchanged."""
    if keep is None:
        keep = _on(table, train)
    released, effects = releasing(table, train, keep)
    new = _copied(released)
    del new.active[train]
    new.crossing.pop(train, None)
    new.departure.pop(train, None)
    new.joining.pop(train, None)
    return new.table(), effects


def _on(table: Table, train: str) -> Sequence[str]:
    """What the train is on: its `occupied` list and the block it stands in."""
    standing = table.block_of.get(train)
    on = table.occupied.get(train, ())
    return on if standing is None else (*on, standing)


def placing(table: Table, train: str, block: str) -> tuple[Table, list[Effect]]:
    """A train put on the layout, or moved by hand from where it was, in a
    block that is free of every claim (`Table.free`), its requests already
    ended.

    What it occupied behind it is released, a transit left by a far sensor's
    reading among it (#1171), and it is followed no more: a person has said
    where it is. Its standing lock moves to the block, which is `Placed` and
    not a release and a grant; the lock it stood on is released only if it
    holds it, since another train's lock is not this train's to give up. A
    block it still holds as residue of its own removal becomes its standing
    lock (ADR-0069), and a transit kept for that block alone opens after the
    placement, having nothing left to wait for. Another train's residue
    becomes its standing lock too: that train gives up the block and any
    transit kept for it alone, in one `Opened` last (#2153). The block of a
    train joined, which `removing` left locked to that train and not as
    residue, passes with no release. Whatever it was
    crossing, it
    is not crossing it now. Placed in the block it stands in, it keeps that
    block's lock (#1440).

    No move brought it into the block (`Table.by_move`), and what the block's
    sensors read is explained: they leave `unexplained` (#1492). The table
    given is left unchanged."""
    standing = table.block_of.get(train)
    holder = table.locks.get(block)
    released, effects = releasing(
        table, train, (block,) if standing is None else (standing, block)
    )
    new = _copied(released)
    new.residue.discard(block)
    given_up = (
        _open(new, holder, [block, *_spent(new, holder)])
        if holder is not None and holder != train and block in table.residue
        else []
    )
    if standing is not None and new.locks.get(standing) == train:
        del new.locks[standing]
    new.locks[block] = train
    new.block_of[train] = block
    new.occupied[train] = [block]
    new.following.pop(train, None)
    new.crossing.pop(train, None)
    new.by_move.pop(train, None)
    new.joining.pop(train, None)
    new.unexplained = frozenset(
        sensor for sensor in new.unexplained if block_of(sensor) != block
    )
    effects.append(Placed(train, block))
    effects += _open(new, train, _spent(new, train))
    return new.table(), effects + given_up


def removing(
    table: Table, train: str, given: str | None = None
) -> tuple[Table, list[Effect]]:
    """A train taken off the layout: lifted out of its block by hand. It
    stays on the roster and can be placed again; what it loses is its place
    on the rails (ADR-0039).

    What it held is released, except what a loco may still be standing on
    (`Table.kept`), which stays locked to it as residue until it reads clear
    (`opening`, ADR-0069). A block the layout has said nothing about has
    nothing to wait for and is released. The train is no longer recorded in a
    block, occupying, followed, crossing or brought into a block by a move:
    a crossing hint goes with the placement it belonged to. What it left
    unexplained stays so until the sensor reads clear or a train is placed in
    the block. A train already off the layout is left alone, and the table
    comes back as given. The table given is left unchanged.

    `given` is the block of a train joined at "joined", which passes
    to the joining train: it stays locked to `train`, neither released nor
    residue, for the placement that follows, and a transit kept for it alone
    is released. `train` loses its split mark."""
    if train not in table.block_of and train not in table.crossing:
        return table, []
    kept = table.kept(train)
    held = set(kept)
    if given is not None:
        kept.discard(given)
        kept -= {
            transit
            for transit in held
            if transit not in table.layout.blocks
            and not kept & transit_blocks(table.layout, transit)
        }
        held = kept | {given}
    released, effects = releasing(table, train, held)
    new = _copied(released)
    new.residue |= kept
    new.block_of.pop(train, None)
    new.occupied.pop(train, None)
    new.following.pop(train, None)
    new.crossing.pop(train, None)
    new.by_move.pop(train, None)
    new.joining.pop(train, None)
    if given is not None:
        new.split.pop(train, None)
    return new.table(), [*effects, Removed(train)]


def passing(table: Table, block: str, train: str) -> tuple[Table, list[Effect]]:
    """A split: `block`, which its marked train has given up or holds as
    residue of its removal, passes to `train`, a train new to the table. It
    stands there as placed (`Table.by_move`), and the block's sensors leave
    `unexplained`. A transit the marked train kept for that block alone opens
    after the `Placed`. The table given is left unchanged."""
    new = _copied(table)
    marked = new.locks.get(block)
    new.residue.discard(block)
    new.locks[block] = train
    new.block_of[train] = block
    new.occupied[train] = [block]
    new.unexplained = frozenset(
        sensor for sensor in new.unexplained if block_of(sensor) != block
    )
    effects: list[Effect] = [Placed(train, block)]
    if marked is not None:
        effects += _open(new, marked, _spent(new, marked))
    return new.table(), effects


def marking(table: Table, train: str, wanted: bool) -> tuple[Table, list[Effect]]:
    """A person setting or clearing a train's split mark
    (`tc49/dispatch/split_wanted`). For a train at rest (`Table.at_rest`) the
    mark is set to the block it stands in where `wanted` is true, and cleared
    where it is false. Any other train's comes back as the table given. There
    are no effects. The table given is left unchanged."""
    block = table.at_rest(train)
    if block is None:
        return table, []
    split = {other: at for other, at in table.split.items() if other != train}
    if wanted:
        split[train] = block
    return replace(table, split=split), []


def splitting(
    result: tuple[Table, list[Effect]], names: Collection[str]
) -> tuple[Table, list[Effect]]:
    """A transition's result, with each split it makes: a marked train that
    no longer holds the block it was marked in, or holds it only as residue
    of its removal, loses its mark, and the block passes to a new train
    (`passing`). No `Released` or `Opened` names the block. The new train's
    `Placed` comes where that release would have come, or after everything
    else where the effects place or remove the marked train.

    The new train is named `<train> cars`, then `<train> cars (2)` and on, the
    first that is not in `names`, the train names in use, and that this call
    has not already given."""
    table, effects = result
    given: set[str] = set()
    for train, block in sorted(table.split.items()):
        if table.locks.get(block) == train and block not in table.residue:
            continue
        name, n = f"{train} cars", 1
        while name in names or name in given:
            n += 1
            name = f"{train} cars ({n})"
        given.add(name)
        unmarked = replace(
            table,
            split={other: at for other, at in table.split.items() if other != train},
        )
        table, placed = passing(unmarked, block, name)
        effects = _passed_on(effects, train, block, placed)
    return table, effects


def _passed_on(
    effects: list[Effect], train: str, block: str, placed: list[Effect]
) -> list[Effect]:
    """`effects` with `block` left out of `train`'s releases and `placed`
    put where the release of it was, or last where there was none or where
    `effects` place or remove `train`."""
    out: list[Effect] = []
    at: int | None = None
    for effect in effects:
        if (
            isinstance(effect, Released | Opened)
            and effect.train == train
            and block in effect.resources
        ):
            rest = tuple(each for each in effect.resources if each != block)
            if rest:
                out.append(replace(effect, resources=rest))
            at = len(out)
        else:
            out.append(effect)
    if at is None or any(
        isinstance(effect, Placed | Removed) and effect.train == train
        for effect in effects
    ):
        at = len(out)
    return [*out[:at], *placed, *out[at:]]


def opening(table: Table) -> tuple[Table, list[Effect]]:
    """A block a removed train still holds opens when neither of its sensors
    reads occupied and neither is listed: the hand has lifted the loco
    (ADR-0069, #1171). The dispatcher asks after each reading and each change
    of `state/unknown_sensors`, since a sensor returning with an equal level
    changes no reading.

    It releases the block, and the transit kept for it once neither of that
    transit's blocks is still residue, in one `Opened`, block by block in
    sorted order. A clear reading under a train that stands in its block is
    not one: a detector dropping out under a dirty wheel reads the same, and
    only a removal says it was a lift. Nothing to open returns the table as
    given. The table given is left unchanged."""
    lifted = [
        block
        for block in sorted(table.residue)
        if block in table.layout.blocks
        and not table.reads_occupied(block)
        and block not in table.out_of_use
    ]
    if not lifted:
        return table, []
    new = _copied(table)
    effects: list[Effect] = []
    for block in lifted:
        train = new.locks[block]
        new.residue.discard(block)
        effects += _open(new, train, [block, *_spent(new, train)])
    return new.table(), effects


def entered(layout: Layout, route: Route) -> str:
    """The end of its arrival block a route comes in through."""
    return _ends(layout, route.arrival_block, route.transits[-1])[0]


def _ends(layout: Layout, block: str, transit: str) -> tuple[str, str]:
    """The two ends a route's transit joins, the end on `block` first."""
    ends = transit_ends(layout, block, transit)
    assert ends is not None  # a route's transits reach its blocks
    return ends


def committing(
    table: Table, train: str, request_id: str, route: Route, locked: Sequence[str]
) -> tuple[Table, list[Effect]]:
    """A route committed for a train, with what the locking strategy said to
    lock for it: locked to the train, in one `Granted` in the order given.

    The train is active on the route, at its first block with no move. A
    route is fixed once chosen (ADR-0002), so the end the train leaves by
    once it is done is settled here rather than on arrival (`departure`): the
    end of the arrival block opposite the one the route comes in through, or
    a terminal block's one connected end. A route of one block, a join's
    from the block before the held one, settles no end and locks nothing,
    and there is no `Granted` where nothing is locked. The table given is
    left unchanged."""
    new = _copied(table)
    for resource in locked:
        new.locks[resource] = train
    new.active[train] = Active(request_id, route, 0, None)
    if route.transits:
        new.departure[train] = departure_end(table.layout, entered(table.layout, route))
    return new.table(), [Granted(train, tuple(locked))] if locked else []


def locking(
    table: Table, train: str, resources: Sequence[str]
) -> tuple[Table, list[Effect]]:
    """Resources locked to an active train ahead of the move over them, in
    one `Granted` in the order given: a move's own transit and block, where
    its points are not yet set (#1425), or the second increment while a move
    runs. The train's record is unchanged, and so is the table given."""
    new = _copied(table)
    for resource in resources:
        new.locks[resource] = train
    return new.table(), [Granted(train, tuple(resources))]


def granting(table: Table, train: str, move: Move) -> tuple[Table, list[Effect]]:
    """A move granted to an active train: what it newly locks, in one
    `Granted` where there is any.

    The move is outstanding and the train is crossing its transit, one block
    further along its route. The transit goes to the head of what the train
    occupies, moved there on a move back over the transit it came by. The
    move's readings are expected from now on (`Following`), its exit already
    read where that sensor reads occupied, unless a move the train is still
    followed on entered by that end (#1336). Whether the head is known to be
    short of that sensor is not settled here: it is asked at each reading
    (`_short_of_exit`). An older move that has
    reached its far sensor expects nothing more: what that one left on the
    list stays until this move's tail is in (#1171). The table given is left
    unchanged."""
    new = _copied(table)
    for resource in move.locked:
        new.locks[resource] = train
    effects: list[Effect] = [Granted(train, tuple(move.locked))] if move.locked else []
    active = new.active[train]
    new.active[train] = replace(
        active, cur_index=active.cur_index + 1, outstanding=move
    )
    new.crossing[train] = move.transit
    _to_head(new.occupied[train], move.transit)
    entry, leaving = _ends(table.layout, move.into, move.transit)
    following = new.following.get(train, [])
    reverses = any(each.entry == leaving for each in following)
    new.following[train] = [each for each in following if not each.at_far] + [
        Following(
            move,
            leaving,
            entry,
            opposite_end(entry),
            exit_read=not reverses and new.readings.get(leaving) is True,
        )
    ]
    return new.table(), effects


def granting_last(
    table: Table, train: str, transit: str, held: str
) -> tuple[Table, list[Effect]]:
    """A join's last move granted: the train, standing in the block
    before with no move outstanding, crosses `transit` into `held`, whose lock
    stays with the train it holds. `transit` is locked to the train, in one
    `Granted` where it was not already, and goes to the head of what the
    train occupies. The train stays recorded in the block before and active
    with no move outstanding, and no move of it is followed any more, so no
    reading releases anything it holds (`Table.joining`). The table given is
    left unchanged."""
    new = _copied(table)
    effects: list[Effect] = []
    if new.locks.get(transit) != train:
        new.locks[transit] = train
        effects.append(Granted(train, (transit,)))
    new.crossing[train] = transit
    _to_head(new.occupied[train], transit)
    new.following.pop(train, None)
    new.joining[train] = held
    return new.table(), effects


def cancelling(table: Table, train: str) -> tuple[Table, list[Effect]]:
    """A person's cancel of the train's run, taking effect at once: what it
    holds ahead given up and nothing it is on, and the train no longer active
    (`retiring`, ADR-0049). The table given is left unchanged."""
    return retiring(table, train)


def withdrawing(table: Table, train: str) -> tuple[Table, list[Effect]]:
    """`layout` took back the move the train had outstanding, so the train is
    still in its block: nothing had driven it since `layout` acted on the
    move (#1068), or it runs on short of that block's far sensor, where
    `layout` stops it (#1495). It is put back where it was before the grant,
    one block back along its route with no move, not crossing, the move's
    transit no longer among what it occupies and the move followed no more.
    It stays
    active, and what the grant locked stays locked: what the run does next
    is the dispatcher's. The table given is left unchanged."""
    new = _copied(table)
    active = new.active[train]
    move = active.outstanding
    assert move is not None  # the dispatcher withdraws only an outstanding move
    new.active[train] = replace(
        active, cur_index=active.cur_index - 1, outstanding=None
    )
    del new.crossing[train]
    occupying = new.occupied[train]
    occupying.remove(move.transit)
    if new.block_of[train] not in occupying:
        occupying.append(new.block_of[train])
    new.following[train].pop()
    return new.table(), []


def completing(table: Table, train: str) -> tuple[Table, list[Effect]]:
    """The train's run has ended at its route's last block: it is no longer
    active. It keeps what it is on, and the end it leaves by
    (`departure`). The table given is left unchanged."""
    active = {other: each for other, each in table.active.items() if other != train}
    return replace(table, active=active), []


def adopting(
    table: Table,
    standing: Mapping[str, str],
    occupied: Mapping[str, Sequence[str]],
    crossing: Mapping[str, str],
    split: AbstractSet[str],
) -> tuple[Table, list[Effect]]:
    """A restart's picture adopted (`dispatch.restored`): each train standing
    in its block and occupying what it occupied, tail to head, all of it
    locked to it, in one `Granted` per train in the order given; the
    transit each train was crossing, as a placement hint with no move behind
    it (#123, #1171); and each train of `split` marked split in the block it
    stands in. Each train counts as placed in what it occupies: no
    move is recorded as having brought it in (`Table.by_move`). The table
    given is left unchanged."""
    new = _copied(table)
    new.crossing.update(crossing)
    new.split.update({train: standing[train] for train in split})
    effects: list[Effect] = []
    for train, block in standing.items():
        occupying = list(occupied[train])
        for resource in occupying:
            new.locks[resource] = train
        new.block_of[train] = block
        new.occupied[train] = occupying
        effects.append(Granted(train, tuple(occupying)))
    return new.table(), effects


@dataclass
class _Draft:
    """A table one transition is changing: `Table`'s fields under the same
    names, with its own maps, lists and set, made a `Table` again when the
    transition returns."""

    layout: Layout
    locks: dict[str, str]
    block_of: dict[str, str]
    active: dict[str, Active]
    departure: dict[str, str]
    crossing: dict[str, str]
    readings: dict[str, bool]
    occupied: dict[str, list[str]]
    following: dict[str, list[Following]]
    residue: set[str]
    unknown_sensors: frozenset[str]
    set_transits: frozenset[str]
    unexplained: frozenset[str]
    by_move: dict[str, list[ByMove]]
    joining: dict[str, str]
    split: dict[str, str]

    def table(self) -> Table:
        return Table(**vars(self))


def _copied(table: Table) -> _Draft:
    """A draft of `table` for a transition to change."""
    own: dict[str, Any] = dict(vars(table))
    for name in _MAPS:
        own[name] = dict(own[name])
    for name in _LISTS:
        own[name] = {train: list(listed) for train, listed in own[name].items()}
    own["residue"] = set(table.residue)
    return _Draft(**own)


def _spent(draft: _Draft, train: str) -> list[str]:
    """The transits `train` holds as residue that no residual block of its
    own is left to keep."""
    return [
        resource
        for resource in draft.residue
        if resource not in draft.layout.blocks
        and draft.locks.get(resource) == train
        and not any(
            draft.locks.get(block) == train and block in draft.residue
            for block in transit_blocks(draft.layout, resource)
        )
    ]


def _open(draft: _Draft, train: str, resources: list[str]) -> list[Effect]:
    """Residue given up, in one `Opened`."""
    for resource in resources:
        del draft.locks[resource]
        draft.residue.discard(resource)
    return [Opened(train, tuple(sorted(resources)))] if resources else []


def _short_of_exit(table: Table | _Draft, train: str, each: Following) -> bool:
    """Whether the head of `train` is known to be short of the exit sensor of
    `each`, its move out of block X (#1492): a move brought the train into X
    through X's other end, so the exit sensor is that move's far sensor, and
    that sensor has not read `occupied` as the head came into X or since
    (`ByMove.far_read`) and is not on `unknown_sensors`. A train placed in X
    is not known to be short, nor is one that has reached X's far sensor: it
    can stand wholly past it."""
    return each.exit not in table.unknown_sensors and any(
        came.far == each.exit and not came.far_read
        for came in table.by_move.get(train, ())
    )


def _taken(
    table: Table | _Draft, train: str, each: Following, sensor: str, occupied: bool
) -> tuple[Following, Facts]:
    """`each`, a move of `train`, with `sensor`'s reading taken in the order
    the train reaches the move's sensors, and the facts the reading gives
    (`tc49.lib.following.follow`, #1492). An `occupied` reading out of that
    order gives `Facts.out_of_order` alone: on the entry sensor while the
    head is known to be short of the exit sensor (`_short_of_exit`), and on
    the far sensor before the head is in, unless the entry sensor is on
    `unknown_sensors`."""
    return follow(
        each,
        exit=each.exit,
        entry=each.entry,
        far=each.far,
        sensor=sensor,
        occupied=occupied,
        short_of_exit=_short_of_exit(table, train, each),
        entry_unknown=each.entry in table.unknown_sensors,
    )


def _followed(
    draft: _Draft, train: str, each: Following, sensor: str, occupied: bool
) -> list[Effect]:
    """A changed reading, taken against one move that may expect it (#1171):
    the facts it gives (`_taken`) and what each does to the table. Any other
    reading changes nothing, and so does one out of order, which `reading`
    has put on `unexplained`.

    A request ends when the whole train is in its last block, or when the far
    sensor reads `occupied` if the entry sensor was not seen to clear
    (GOALS.md): the newest move ending is `MoveEnded`. The far sensor's
    reading counts only once the head is in, so a reading that was there
    before ends no move until it has read `clear` and `occupied` again.

    `each` is found on the train's list by identity, not by value: a train
    can have two equal moves expecting readings."""
    following = draft.following[train]
    at = next(i for i, listed in enumerate(following) if listed is each)
    newest = at == len(following) - 1
    seen, facts = _taken(draft, train, each, sensor, occupied)
    following[at] = seen
    effects: list[Effect] = []
    if facts.head_in:
        effects += _head_in(draft, train, at)
    if facts.at_far and newest:
        effects.append(MoveEnded(train))
    if facts.tail_out:
        effects += _tail_out(draft, train, at)
    if facts.whole_in:
        effects += _tail_in(draft, train, at)
        if newest:
            effects.append(MoveEnded(train))
    return effects


def _head_in(draft: _Draft, train: str, at: int) -> list[Effect]:
    """The head is in Y (`Facts.head_in`), and the train may be granted its
    next move (GOALS.md).

    The move is no longer outstanding, and the train is no longer crossing. Y
    goes to the head of what the train occupies, from wherever a move back
    over a transit left it, and the train is recorded in Y, past the signal
    it left by, which now shows `stop` (ADR-0093). Y is a block this move
    brought the train into, its tail not yet seen in (`Table.by_move`). Its
    far sensor has read `occupied` where it reads so now
    (`ByMove.far_read`)."""
    followed = draft.following[train][at]
    into = followed.move.into
    active = draft.active.get(train)
    if active is not None:
        draft.active[train] = replace(active, outstanding=None)
    draft.crossing.pop(train, None)
    _to_head(draft.occupied[train], into)
    draft.block_of[train] = into
    draft.by_move[train] = [
        *(
            each
            for each in draft.by_move.get(train, ())
            if block_of(each.entry) != into
        ),
        ByMove(
            followed.entry,
            followed.far,
            far_read=draft.readings.get(followed.far) is True,
        ),
    ]
    return [HeadIn(train, into)]


def _to_head(occupying: list[str], entry: str) -> None:
    """`entry` at the head of what a train occupies, moved there if it was
    already on the list."""
    if entry in occupying:
        occupying.remove(entry)
    occupying.append(entry)


def _tail_out(draft: _Draft, train: str, at: int) -> list[Effect]:
    """The tail has left X (`Facts.tail_out`), and X is released (#1492):
    the exit sensor has read `occupied` and then `clear`, and the head is in
    Y, at whichever came last. So a reading on the exit sensor that the
    train did not make releases nothing while its head is in X, and a train
    shorter than the run from the exit sensor to Y's entry sensor keeps X
    until its head is in Y.

    A move older than this one into X is dropped, so another train entering
    X later reads nothing for this one."""
    following = draft.following[train]
    left = following[at].move.from_block
    occupying = draft.occupied[train]
    if left not in occupying:
        return []
    effects = _give_up(draft, train, [left])
    following[:at] = [older for older in following[:at] if older.move.into != left]
    return effects


def _tail_in(draft: _Draft, train: str, at: int) -> list[Effect]:
    """The whole train is in Y (`Facts.whole_in`), and T is released, with
    anything of that train's still held behind it (GOALS.md), in one
    `Released`.

    A transit a later move has taken again is not this one's to give up, nor
    is a block on the train's route ahead whose transit in is locked to it
    (#1230). The tail has been seen into Y (`Table.by_move`). This move and
    any older are no longer followed."""
    following = draft.following[train]
    occupying = draft.occupied[train]
    transit = following[at].move.transit
    effects: list[Effect] = []
    if transit in occupying:
        ahead = _entered_ahead(draft, train)
        behind = occupying[: occupying.index(transit) + 1]
        effects = _give_up(draft, train, [r for r in behind if r not in ahead])
    entry = following[at].entry
    _brought_in(
        draft,
        train,
        [
            replace(each, tail_in=True) if each.entry == entry else each
            for each in draft.by_move.get(train, ())
        ],
    )
    del following[: at + 1]
    return effects


def _entered_ahead(draft: _Draft, train: str) -> set[str]:
    """The blocks on the train's route from the one it is granted into on,
    each with the transit into it locked to the train. A transit the route
    crossed at an earlier position that is still on the train's `occupied`
    list is held from that time, and does not count."""
    active = draft.active.get(train)
    if active is None:
        return set()
    route = active.route
    occupying = draft.occupied[train]
    return {
        route.blocks[i]
        for i in range(max(active.cur_index, 1), len(route.blocks))
        if draft.locks.get(transit := route.transits[i - 1]) == train
        and not held_from_earlier(transit, route.transits[: i - 1], occupying)
    }


def _give_up(draft: _Draft, train: str, resources: list[str]) -> list[Effect]:
    """What a train has left behind it, off its list and released, and no
    longer a block a move brought it into."""
    occupying = draft.occupied[train]
    for resource in resources:
        occupying.remove(resource)
        if draft.locks.get(resource) == train:
            del draft.locks[resource]
    _brought_in(
        draft,
        train,
        [
            each
            for each in draft.by_move.get(train, ())
            if block_of(each.entry) not in resources
        ],
    )
    return [Released(train, tuple(resources))]


def _brought_in(draft: _Draft, train: str, blocks: list[ByMove]) -> None:
    """`blocks` as the train's entry in `by_move`, which a train with none
    does not have."""
    if blocks:
        draft.by_move[train] = blocks
    else:
        draft.by_move.pop(train, None)
