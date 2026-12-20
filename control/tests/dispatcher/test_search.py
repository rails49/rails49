"""Every order in which sensors can read for the trains of a case on a small
railroad, against the rules' module (`tc49.dispatcher.rules`).

The search keeps a model of the steel beside the module's table and drives
the module's transitions directly, with no bus. It visits every state
reachable from a case's placements once, keyed on the table together with
the model, and checks at each one the required properties of GOALS.md that
the module answers for.

**The railroads.** Two, each cut into cells (`Railroad`). A block is cut
from A to B into the stretch beyond the sensor at A, the sensor at A, the
cells between the sensors, the sensor at B and the stretch beyond it; its
count of cells counts them all. A transit is one cell unless its count is
given. A front on the stretch beyond a sensor is just past it and fouls no
point (RULES.md, Words).

The loop (`LOOP`): `stub` is a terminal track, its A end a buffer stop. Its B
end meets a turnout, whose two ways lead into `up` and `down` by their A
ends, and the B ends of `up` and `down` are joined, so the two make a loop.
Each block is seven cells, three between the sensors. The loop with a long
stub (`LONG_STUB`) is the same with `stub` twenty cells.

        |[ stub ]=< points >=[ up   ]=\\
                            =[ down ]=/  loop

The line (`LINE`): one long block, `long`, of seventeen cells, then three
short blocks of six, two between the sensors. The transit between `s1` and
`s2` is three cells, the others one.

        [ long ]=c1=[ s1 ]==c2==[ s2 ]=c3=[ s3 ]

**The steel.** A sensor reads `occupied` while a train covers its cell. A
train is the stretch of cells it covers, tail to head, and moves head first,
one end one cell at a time, covering between `lo` and `hi` cells. On the
loop a short train covers one or two cells, so it fits between a block's
sensors; a long one covers four or five, so it cannot, and it is still no
longer than its block, sensor to sensor. On the line a short train covers
one or two cells. A train longer than one block covers five or six, more
than a short block from sensor to sensor; one longer than two blocks covers
fourteen or fifteen, more than any two short blocks and the transit between;
one longer than the long transit covers six or seven, more than that
transit and the stretches beyond the sensors at its ends. On the loop with a
long stub a train covers seventeen or eighteen cells, more than the loop
from the points round to the points.

A train runs as it was told: its head goes as far as the far sensor of the
last block it was told into, where `layout` stops it, and onto the stretch
beyond only with a telling beyond. It may stop anywhere short of that, so
every relative speed of the trains is tried. A train given a route back out
by the end its tail is towards runs on the way it was going until it stops
and turns, which is a step of its own: `layout` holds such a move until the
train has stopped. A train turned with track kept behind it is told from
the furthest block of that track the new way, so its first telling can name
a block past the route's second.

**The steps.** From each state: a train's head or tail moving one cell on,
with the reading it causes taken by the module at once, and a request whose
last move ended completing; a train stopping and turning; a request launched
for a train with none, on a route of two or three blocks from either end of
its block, with its first move told; the next move of a train whose nose was
shown in the block it was last told into; or, for a train still on its way
into that block, the next move kept ahead (`reaching`). A transit is set as
soon as it is kept: the `Align` is taken at once.

**The false reading.** The search can add one more step: a sensor reads
`occupied` with nothing on the track there, and later `clear`. It comes at
most once in a run, as in the TLA+ cases `one-false`. A sensor then reads
`occupied` while a train covers it or the false reading is on it, and the
module takes each change of that level. So a false reading may start on a
sensor a train covers, and may outlast the train. It is tried on every
sensor at every state but the sensor a train's nose is due at next, the
known hole of property 1 (`due`). A train told to reverse that has not yet
turned has its nose due next both ways.

A telling asked back (`WithdrawWanted`) is followed both ways: not answered,
the move stands; taken back, where the train's head has not passed the
sensor it leaves its block by, the module takes `withdrawing` and the train
goes no further than that sensor until it is told the move again.

**The properties, at every state**, each one function named for its number:
1, 2 (both halves), 8 and 12; 3 and 9, which hold with nothing but trains on
a sensor, in a search without the false reading; 5 at each telling; 9 at each
request that ends; 10 at each placement, that the block is kept for no other
train; 6 and 7 at each transition of the module, on the table it returns and
the order of its results. Two trains never cover one cell (`requirement`),
and the search goes no further from a state where they do.

A train placed with its head beyond the sensor it leaves by is outside the
person's word until it is placed again: properties 1 and 8 leave it out, as
the TLA+ specification does, and so do 3 and 9: its first reading is out of
order and its block stays kept until a person places it again (RULES.md).
While it covers a sensor of a block not kept for it, that block is disputed
and the block it was placed in stays kept (difference 12, `difference_12`).

**The closing check.** A false reading changes nothing for good. From every
state the search with the false reading visits with no false reading
outstanding and no request under way, some sequence of steps with every
sensor truthful leads to a state the search of the same case without the
false reading visits (`lasting`). One more step is allowed on the way: a
train with no request that stands in a disputed block is placed again. Every
step on the way is checked as the search checks its steps.

**The cases.** Each starts from placements. The readings come first, then
the placements.

- A short and a long train; two short trains; two long trains.
- A train placed beyond the sensor it leaves by: a short train on the
  stretch beyond `stub.B`, and a long train over `down.B` with its head on
  the stretch beyond it.
- A long train placed in `up` with its head on `down.B`: `down` is disputed
  and `up` stays kept (difference 12).
- One short train and one long train, each with the false reading.
- On the line: one train longer than one block; one train longer than two
  blocks; a short train; a train longer than the long transit; a train
  longer than one block and a short train.
- On the loop with a long stub: a train longer than the loop. It meets its
  own tail on the turnout, and is refused the transit there.

Each case asserts its count of states visited. A case that visits more than
about 160,000 states is marked `by_hand`, and `scripts/check.sh` leaves it
out; its last result and date are in RULES.md's table of search cases.

**Left out:** what RULES.md lists as left out; the deadlock check; readings
reaching the dispatcher later than the steel gave them; and, in this file, a
sensor that is `unknown`, a cancel, a removal, a restart, a join and a
split.
"""

from collections import deque
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cache, cached_property

import pytest
from bus.inventory import ON, Aspect

from tc49.dispatcher import rules
from tc49.dispatcher.rules import (
    Align,
    Chain,
    MoveEnded,
    Opened,
    Refused,
    Result,
    Route,
    Table,
    Told,
    WithdrawWanted,
)
from tc49.lib.layout import Layout, block_of, is_block, opposite_end, transit_ends


@dataclass(frozen=True)
class Railroad:
    """A layout cut into cells. `blocks` gives each block's count of cells,
    the stretches beyond its sensors included, and `long` each transit's
    that is longer than one cell. Railroads compare by name."""

    name: str
    layout: Layout = field(compare=False)
    blocks: Mapping[str, int] = field(compare=False)
    long: Mapping[str, int] = field(compare=False, default_factory=dict[str, int])

    @cached_property
    def transits(self) -> frozenset[str]:
        return frozenset(
            f"{connection.name}.{transit}"
            for connection in self.layout.connections.values()
            for transit in connection.transits
        )

    @cached_property
    def sensors(self) -> frozenset[str]:
        return frozenset(
            f"{block}.{end}" for block in self.layout.blocks for end in "AB"
        )

    @cached_property
    def piece(self) -> Mapping[str, str]:
        """The piece each cell lies on: the transit, or the block."""
        found = {
            cell: block
            for block in self.layout.blocks
            for cell in cells(self, block, f"{block}.B")
        }
        for transit in self.transits:
            found.update(dict.fromkeys(self.crossing(transit, ""), transit))
        return found

    @cached_property
    def index(self) -> Mapping[str, int]:
        """Where each cell of a block lies in it, counted from the A end."""
        return {
            cell: at
            for block in self.layout.blocks
            for at, cell in enumerate(cells(self, block, f"{block}.B"))
        }

    @cached_property
    def resources(self) -> Mapping[str, frozenset[str]]:
        """The pieces a train covering a cell may have kept for it, one of
        which must be: the transit, or the block. The stretch beyond a sensor
        is the block's, and also each transit's at that end, since a tail past
        an exit sensor has left the block and is on the transit."""
        found: dict[str, frozenset[str]] = {}
        for cell, piece in self.piece.items():
            if not is_block(piece) or not self.beyond(cell):
                found[cell] = frozenset([piece])
                continue
            end = f"{piece}.{cell.partition('.')[2].upper()}"
            found[cell] = frozenset(
                [piece, *(t for t, _ in self.layout.transits_at(end))]
            )
        return found

    def crossing(self, transit: str, start: str) -> tuple[str, ...]:
        """The transit's cells in the order a train from end `start` covers
        them. One cell is named as the transit; more are numbered from the
        end that sorts first."""
        count = self.long.get(transit, 1)
        if count == 1:
            return (transit,)
        ordered = tuple(f"{transit}:{k}" for k in range(1, count + 1))
        ends = sorted(
            end
            for block in self.layout.blocks
            for end in (f"{block}.A", f"{block}.B")
            if transit in dict(self.layout.transits_at(end))
        )
        return ordered[::-1] if start == ends[1] else ordered

    def beyond(self, cell: str) -> bool:
        """Whether `cell` is the stretch beyond one of its block's sensors."""
        return self.piece[cell] != cell and cell.partition(".")[2] in ("a", "b")

    def inside(self, cell: str, block: str) -> bool:
        """Whether `cell` lies between the sensors of `block`, the sensors
        included."""
        return self.piece.get(cell) == block and not self.beyond(cell)


@cache
def cells(railroad: Railroad, block: str, towards: str) -> tuple[str, ...]:
    """The block's cells in the order a train heading for end `towards`
    covers them: the stretch beyond the sensor at A, the sensor at A, the
    cells between the sensors, the sensor at B and the stretch beyond it."""
    inner = (str(k) for k in range(1, railroad.blocks[block] - 3))
    ordered = tuple(f"{block}.{cut}" for cut in ("a", "A", *inner, "B", "b"))
    return ordered if towards == f"{block}.B" else ordered[::-1]


LOOP = Railroad(
    "loop",
    Layout.from_document(
        {
            "layout": "stub-and-loop",
            "blocks": {
                "stub": {"length": 1000},
                "up": {"length": 1000},
                "down": {"length": 1000},
            },
            "connections": {
                "points": {
                    "transits": {
                        "to_up": ["stub.B", "up.A"],
                        "to_down": ["stub.B", "down.A"],
                    }
                },
                "loop": {"transits": {"join": ["up.B", "down.B"]}},
            },
        }
    ),
    {"stub": 7, "up": 7, "down": 7},
)
LINE = Railroad(
    "line",
    Layout.from_document(
        {
            "layout": "line",
            "blocks": {
                "long": {"length": 3000},
                "s1": {"length": 1000},
                "s2": {"length": 1000},
                "s3": {"length": 1000},
            },
            "connections": {
                "c1": {"transits": {"t": ["long.B", "s1.A"]}},
                "c2": {"transits": {"t": ["s1.B", "s2.A"]}},
                "c3": {"transits": {"t": ["s2.B", "s3.A"]}},
            },
        }
    ),
    {"long": 17, "s1": 6, "s2": 6, "s3": 6},
    {"c2.t": 3},
)
LONG_STUB = Railroad("loop, with a long stub", LOOP.layout, {**LOOP.blocks, "stub": 20})


@dataclass(frozen=True)
class Steel:
    """Where one train is: the cells it covers, tail to head; the cells it
    may still run on to; the end of its block its head is heading for; and,
    once it has been told a route back out the way it is heading from, that
    route's cells, for it to take once it has stopped and turned.

    `trail` is the cells its head has run over since it was placed or
    turned, oldest first, ending at its head, less those behind the first
    cell behind its tail on which nothing is kept for it. `trail[since:]` are
    the cells its head moved onto since then. `placed_in` is the block it
    was placed in, and `outside` whether it was placed there with its head
    beyond the sensor it leaves by. `due_next` is the sensor rule 16 made
    its nose due at next at a telling that voided what was shown of it,
    until its head reaches it, and empty otherwise."""

    stretch: tuple[str, ...]
    ahead: tuple[str, ...]
    facing: str
    turning: tuple[str, ...] = ()
    trail: tuple[str, ...] = ()
    since: int = 0
    placed_in: str = ""
    outside: bool = False
    due_next: str = ""


@dataclass(frozen=True)
class Case:
    """The railroad, the trains, each with the fewest and most cells it
    covers, and where each is placed: the cells it covers and the end it
    faces."""

    railroad: Railroad
    lengths: dict[str, tuple[int, int]]
    placed: dict[str, Steel]


SHORT, LONG = (1, 2), (4, 5)
# On the line: longer than a short block, sensor to sensor; longer than two
# short blocks and the transit between; longer than the long transit and the
# stretches beyond the sensors at its ends. On the loop with a long stub:
# longer than the loop from the points round to the points.
OVER_ONE, OVER_TWO, OVER_TRANSIT = (5, 6), (14, 15), (6, 7)
OVER_LOOP = (17, 18)

# The table, the trains, the sensor the false reading is on, empty where
# there is none, and whether the false reading has come in this run.
State = tuple[Table, tuple[Steel, ...], str, bool]


def routes(railroad: Railroad, origin: str) -> Iterator[Route]:
    """Every route out of `origin`, by either end, of two or three blocks
    with none twice."""

    def onward(
        blocks: tuple[str, ...], transits: tuple[str, ...], end: str
    ) -> Iterator[Route]:
        for transit, across in railroad.layout.transits_at(end):
            into = block_of(across)
            if into in blocks:
                continue
            route = Route((*blocks, into), (*transits, transit))
            yield route
            if len(route.blocks) < 3:
                yield from onward(route.blocks, route.transits, opposite_end(across))

    for end in (f"{origin}.A", f"{origin}.B"):
        yield from onward((origin,), (), end)


def entry(railroad: Railroad, block: str, transit: str) -> str:
    """The end of `block` that `transit` joins."""
    ends = transit_ends(railroad.layout, block, transit)
    assert ends is not None
    return ends[0]


def turned(railroad: Railroad, head: str, cell: str, facing: str) -> str:
    """The end of its block a train's head heads for once it has moved from
    `head` onto `cell`."""
    block = railroad.piece[cell]
    if not is_block(block):
        return facing
    if railroad.piece[head] == block:
        before = railroad.index[head]
        return f"{block}.B" if railroad.index[cell] > before else f"{block}.A"
    return f"{block}.B" if cell.partition(".")[2] == "a" else f"{block}.A"


def last_block(chain: Chain) -> int:
    """The index in `chain.pieces` of the last block the train was placed in
    or told into."""
    return max((i for i in range(chain.told) if is_block(chain.pieces[i])), default=0)


@dataclass(frozen=True)
class Fault:
    """Something a check found wrong."""

    check: str
    detail: str


Step = tuple[str, State, list[Fault]]


def _refused(results: list[Result]) -> bool:
    return bool(results) and isinstance(results[0], Refused)


def _took(
    railroad: Railroad, before: Table, done: tuple[Table, list[Result]]
) -> tuple[Table, list[Result], list[Fault]]:
    """A transition the module made on `before`, with what properties 6 and
    7 find in it. One that gave the table back unchanged is not checked."""
    after, results = done
    if after is before:
        return after, results, []
    return (
        after,
        results,
        [
            *property_6(railroad, before, after, results),
            *property_7(railroad, after, results),
        ],
    )


def _aligned(
    railroad: Railroad, table: Table, results: list[Result]
) -> tuple[Table, list[Fault]]:
    """`layout` setting the points of each transit `results` aligns, which
    unsets each transit that conflicts with it."""
    faults: list[Fault] = []
    for result in results:
        if isinstance(result, Align):
            set_now = frozenset(
                transit
                for transit in table.set_transits
                if not railroad.layout.conflicts(transit, result.transit)
            )
            listed = rules.set_listed(table, set_now | {result.transit})
            table, _, found = _took(railroad, table, listed)
            faults += found
    return table, faults


def _with(steel: tuple[Steel, ...], i: int, each: Steel) -> tuple[Steel, ...]:
    return (*steel[:i], each, *steel[i + 1 :])


def _put(railroad: Railroad, each: Steel, block: str) -> Steel:
    """The train placed in `block` as it stands."""
    return replace(
        each,
        trail=each.stretch,
        since=len(each.stretch),
        placed_in=block,
        due_next="",
        outside=not railroad.inside(each.stretch[-1], block),
    )


def _trimmed(case: Case, table: Table, state: State) -> State:
    """The state with each train's trail cut behind the first cell behind
    its tail on which nothing is kept for it."""
    table, steel, false, spent = state
    resources = case.railroad.resources
    trimmed: list[Steel] = []
    for train, each in zip(sorted(case.placed), steel):
        chain = table.chains.get(train)
        kept = set(chain.pieces) if chain is not None else set[str]()
        start = len(each.trail) - len(each.stretch)
        while start > 0 and resources[each.trail[start - 1]] & kept:
            start -= 1
        trimmed.append(
            replace(each, trail=each.trail[start:], since=max(each.since - start, 0))
        )
    return table, tuple(trimmed), false, spent


def placed(case: Case) -> tuple[State, list[Fault]]:
    """Every sensor read as the steel has it, then the case's trains placed,
    each in the block its tail is in."""
    railroad = case.railroad
    names = sorted(case.placed)
    steel = tuple(
        _put(railroad, each, railroad.piece[each.stretch[0]])
        for each in (case.placed[train] for train in names)
    )
    covered = {cell for each in steel for cell in each.stretch}
    table = Table(railroad.layout)
    faults: list[Fault] = []
    for sensor in sorted(railroad.sensors):
        done = rules.reading(table, sensor, sensor in covered)
        table, _, found = _took(railroad, table, done)
        faults += found
    for train, each in zip(names, steel):
        faults += property_10(table, train, each.placed_in)
        done = rules.placing(table, train, each.placed_in)
        table, _, found = _took(railroad, table, done)
        faults += found
    return _trimmed(case, table, (table, steel, "", False)), faults


def due(railroad: Railroad, each: Steel) -> set[str]:
    """The sensors the train's nose is due at next: the first sensor ahead
    of its head, and the sensor rule 16 made it due at (`due_next`). A train
    told to reverse that rolls on the way it was going until it stops has
    its nose due next at both."""
    found = _next_sensors(railroad, each.stretch[-1], each.ahead, each.facing)
    return found | {each.due_next} if each.due_next else found


def _next_sensors(
    railroad: Railroad, head: str, ahead: tuple[str, ...], facing: str
) -> set[str]:
    """The first sensor ahead of `head`: on `ahead` if one is there, and
    otherwise the end of its block it heads for, or past that end every
    sensor across it."""
    for cell in ahead:
        if cell in railroad.sensors:
            return {cell}
    if not is_block(railroad.piece[head]):
        return set()
    at, end = railroad.index[head], railroad.index[facing]
    if (at < end) if facing.endswith(".B") else (at > end):
        return {facing}
    return {across for _, across in railroad.layout.transits_at(facing)}


def steps(case: Case, state: State, false_readings: bool = False) -> Iterator[Step]:
    """Every next step from `state`, each with what it found wrong on the
    way. With `false_readings`, the false reading starting or ending is among
    them."""
    table, steel, false, spent = state
    railroad = case.railroad
    names = sorted(case.placed)
    covered = {cell for each in steel for cell in each.stretch}
    for i, train in enumerate(names):
        lo, hi = case.lengths[train]
        each = steel[i]
        if len(each.stretch) < hi and each.ahead:
            cell = each.ahead[0]
            yield from _moved(
                f"{train} head onto {cell}",
                case,
                state,
                i,
                _head_on(railroad, each, cell),
                cell,
                True,
            )
        if len(each.stretch) > lo:
            cell = each.stretch[0]
            yield from _moved(
                f"{train} tail off {cell}",
                case,
                state,
                i,
                replace(each, stretch=each.stretch[1:]),
                cell,
                False,
            )
        if each.turning:
            yield (
                f"{train} stops and turns",
                _trimmed(
                    case,
                    table,
                    (table, _with(steel, i, _turned(railroad, each)), false, spent),
                ),
                [],
            )
    for i, train in enumerate(names):
        chain = table.chains[train]
        active = chain.active
        if active is None:
            yield from _launches(case, state, i, train)
        elif active.at + 1 < len(active.route.blocks):
            if _nose_in(chain):
                yield from _grants(case, state, i, train)
            else:
                yield from _reaches(case, state, train)
    if not false_readings:
        return
    if false:
        label = f"the false reading on {false} ends"
        after = (table, steel, "", spent)
        if false in covered:
            yield label, after, []
        else:
            yield from _read(label, case, after, false, False)
        return
    if spent:
        return
    left_out = {sensor for each in steel for sensor in due(railroad, each)}
    for sensor in sorted(railroad.sensors - left_out):
        label = f"a false reading on {sensor}"
        after = (table, steel, sensor, True)
        if sensor in covered:
            yield label, after, []
        else:
            yield from _read(label, case, after, sensor, True)


def _nose_in(chain: Chain) -> bool:
    """Whether the readings showed the train's nose at the entry sensor of
    the last block it was told into, or further on, or its last telling has
    ended."""
    return chain.ended or (not chain.void and chain.reached >= last_block(chain))


def _head_on(railroad: Railroad, each: Steel, cell: str) -> Steel:
    head = each.stretch[-1]
    return replace(
        each,
        stretch=(*each.stretch, cell),
        ahead=each.ahead[1:],
        facing=turned(railroad, head, cell, each.facing),
        trail=(*each.trail, cell),
        due_next="" if cell == each.due_next else each.due_next,
    )


def _moved(
    label: str,
    case: Case,
    state: State,
    i: int,
    moved: Steel,
    cell: str,
    occupied: bool,
) -> Iterator[Step]:
    """A train's head moved on to `cell`, or its tail off it. A sensor
    reads `occupied` while a train covers it or the false reading is on it,
    and the module takes each change of that level."""
    table, steel, false, spent = state
    others = {c for j, each in enumerate(steel) if j != i for c in each.stretch}
    after = (table, _with(steel, i, moved), false, spent)
    if cell in case.railroad.sensors and cell not in others and cell != false:
        yield from _read(label, case, after, cell, occupied)
    else:
        yield label, _trimmed(case, table, after), []


def _read(
    label: str, case: Case, state: State, sensor: str, occupied: bool
) -> Iterator[Step]:
    """A step that changes a sensor's level, with the module taking the
    reading."""
    table, steel, false, spent = state
    done = rules.reading(table, sensor, occupied)
    table, results, faults = _took(case.railroad, table, done)
    yield from _outcome(label, case, (table, steel, false, spent), results, faults)


def _outcome(
    label: str,
    case: Case,
    state: State,
    results: list[Result],
    faults: list[Fault],
) -> Iterator[Step]:
    """A step whose transition returned `results`, taken as the dispatcher
    and `layout` take them: each transit aligned is set, and a request whose
    last move ended completes. A telling asked back is followed both ways:
    the step is given with the move standing, as where `layout` gives no
    answer, and again with the move taken back, where `layout` can."""
    table, steel, false, spent = state
    table, found = _aligned(case.railroad, table, results)
    faults = [*faults, *found]
    ended: dict[str, Route] = {}
    for result in results:
        if isinstance(result, MoveEnded):
            active = table.chains[result.train].active
            if active is not None and active.at + 1 == len(active.route.blocks):
                ended[result.train] = active.route
                done = rules.completing(table, result.train)
                table, _, found = _took(case.railroad, table, done)
                faults += found
    after = (table, steel, false, spent)
    faults = [*faults, *property_9(case, after, ended)]
    yield label, _trimmed(case, table, after), faults
    for asked in results:
        if isinstance(asked, WithdrawWanted):
            back = _taken_back(case, after, asked)
            if back is not None:
                yield (
                    f"{label}, and the move of {asked.train} into {asked.into} is "
                    + "taken back",
                    _trimmed(case, back[0][0], back[0]),
                    [*faults, *back[1]],
                )


def _taken_back(
    case: Case, state: State, asked: WithdrawWanted
) -> tuple[State, list[Fault]] | None:
    """`layout` taking back the move `asked` names, where the train's head
    has not passed the sensor it leaves its block by: it goes no further than
    that sensor until it is told the move again. None where it has."""
    table, steel, false, spent = state
    i = sorted(case.placed).index(asked.train)
    each = steel[i]
    leaves = transit_ends(case.railroad.layout, asked.into, asked.transit)
    assert leaves is not None
    beyond = cells(case.railroad, block_of(leaves[1]), leaves[1])[-1]
    if beyond in each.turning:
        back = replace(each, turning=each.turning[: each.turning.index(beyond)])
    elif beyond in each.ahead:
        back = replace(each, ahead=each.ahead[: each.ahead.index(beyond)])
    else:
        return None
    done = rules.withdrawing(table, asked.train, asked.transit, asked.into)
    table, _, faults = _took(case.railroad, table, done)
    return (table, _with(steel, i, back), false, spent), faults


def _told(
    railroad: Railroad, table: Table, train: str
) -> tuple[Table, list[Result], list[Fault]] | None:
    """The next move of `train` told, as the dispatcher's grant tells it:
    kept, its transit set by `layout` at the `Align`, and told. None where
    the module refuses it. With the faults of properties 5, 6 and 7."""
    before = table
    table, results, faults = _took(railroad, table, rules.granting(table, train))
    if _refused(results):
        return None
    if not any(isinstance(result, Told) for result in results):
        before, found = _aligned(railroad, table, results)
        table, more, again = _took(railroad, before, rules.granting(before, train))
        if not any(isinstance(result, Told) for result in more):
            return None
        results, faults = [*results, *more], [*faults, *found, *again]
    return table, results, [*faults, *property_5(railroad, before, results)]


def _launches(case: Case, state: State, i: int, train: str) -> Iterator[Step]:
    """Each route a train with no request may be launched on, with its
    first move told."""
    table, steel, false, spent = state
    railroad = case.railroad
    each = steel[i]
    chain = table.chains[train]
    origin = chain.pieces[last_block(chain)]
    for route in routes(railroad, origin):
        done = rules.launching(table, train, "r", route)
        launched, results, found = _took(railroad, table, done)
        if _refused(results):
            continue
        told = _told(railroad, launched, train)
        if told is None:
            continue
        granted, results, faults = told
        faults = [*found, *faults]
        active = granted.chains[train].active
        assert active is not None
        leaving = entry(railroad, origin, route.transits[0])
        path = _along_route(railroad, route, active.at)
        if each.facing == leaving:
            moved = _onto(railroad, each, each.stretch, path)
        else:
            moved = replace(each, turning=path)
        if chain.placed or each.facing != leaving:
            whole = _along_route(railroad, route, len(route.transits))
            moved = replace(moved, due_next=_due_by_rule_16(railroad, state, whole))
        label = f"{train} launched {'-'.join(route.blocks)}"
        after = (granted, _with(steel, i, moved), false, spent)
        yield from _outcome(label, case, after, results, faults)


def _along_route(railroad: Railroad, route: Route, upto: int) -> tuple[str, ...]:
    """The cells along `route` from its first block to the far sensor of
    `route.blocks[upto]`, starting on the stretch beyond the sensor at the
    first block's other end."""
    far = entry(railroad, route.blocks[0], route.transits[0])
    path = list(cells(railroad, route.blocks[0], far))
    for transit, into in zip(route.transits[:upto], route.blocks[1 : upto + 1]):
        path += railroad.crossing(transit, far)
        far = opposite_end(entry(railroad, into, transit))
        path += cells(railroad, into, far)
    return tuple(path[:-1])


def _leaves_by(railroad: Railroad, path: tuple[str, ...]) -> int:
    """The index in `path`, which starts on the stretch beyond a sensor of
    the block a train stands in, of the sensor it leaves that block by."""
    return len(cells(railroad, railroad.piece[path[0]], "")) - 2


def _due_by_rule_16(railroad: Railroad, state: State, path: tuple[str, ...]) -> str:
    """The sensor a telling along `path`, a route's cells, that voids what
    was shown of the nose makes it due at next: the first sensor beyond the
    run of sensors that read `occupied` from the sensor the train leaves its
    block by. Empty where every sensor of the route reads `occupied`."""
    _, steel, false, _ = state
    occupied = {cell for each in steel for cell in each.stretch} | {false}
    free = railroad.sensors - occupied
    ahead = path[_leaves_by(railroad, path) :]
    return next((cell for cell in ahead if cell in free), "")


def _onto(
    railroad: Railroad, each: Steel, stretch: tuple[str, ...], path: tuple[str, ...]
) -> Steel:
    """The train covering `stretch`, heading along `path`, which starts in
    the block it stands in and leaves it by its far sensor."""
    head = path.index(stretch[-1])
    overlap = min(len(stretch), head + 1)
    assert path[head - overlap + 1 : head + 1] == stretch[-overlap:], stretch
    facing = path[_leaves_by(railroad, path)]
    return replace(
        each, stretch=stretch, ahead=path[head + 1 :], facing=facing, turning=()
    )


def _turned(railroad: Railroad, each: Steel) -> Steel:
    """A train told a route back out the way it came, once it has stopped:
    `layout` holds such a move until then."""
    back = each.stretch[::-1]
    turned = _onto(railroad, each, back, each.turning)
    return replace(turned, trail=back, since=len(back))


def _grants(case: Case, state: State, i: int, train: str) -> Iterator[Step]:
    """The next move of a train whose nose is in the block it was last told
    into, as the dispatcher's grant tells it."""
    table, steel, false, spent = state
    railroad = case.railroad
    told = _told(railroad, table, train)
    if told is None:
        return
    granted, results, faults = told
    move = next(result for result in results if isinstance(result, Told))
    ends = transit_ends(railroad.layout, move.into, move.transit)
    assert ends is not None
    onward = (
        cells(railroad, block_of(ends[1]), ends[1])[-1],
        *railroad.crossing(move.transit, ends[1]),
        *cells(railroad, move.into, opposite_end(ends[0]))[:-1],
    )
    each = steel[i]
    if each.turning:
        moved = replace(each, turning=(*each.turning, *onward))
    else:
        moved = replace(each, ahead=(*each.ahead, *onward))
    label = f"{train} told into {move.into}"
    after = (granted, _with(steel, i, moved), false, spent)
    yield from _outcome(label, case, after, results, faults)


def _reaches(case: Case, state: State, train: str) -> Iterator[Step]:
    """The next move kept ahead of a train still on its way into the block
    it was last told into, where the module keeps it."""
    table, steel, false, spent = state
    done = rules.reaching(table, train)
    kept, results, faults = _took(case.railroad, table, done)
    if _refused(results) or not results:
        return
    label = f"{train} keeps its next move"
    yield from _outcome(label, case, (kept, steel, false, spent), results, faults)


# -- the properties ---------------------------------------------------------------


def requirement(case: Case, state: State) -> list[Fault]:
    """No two trains cover one cell."""
    faults: list[Fault] = []
    covering: dict[str, str] = {}
    for train, each in zip(sorted(case.placed), state[1]):
        for cell in each.stretch:
            if cell in covering:
                faults.append(
                    Fault("collision", f"{train} and {covering[cell]} cover {cell}")
                )
            covering[cell] = train
    return faults


def property_1(case: Case, state: State) -> list[Fault]:
    """Every piece a train covers is kept for that train. A train placed
    outside the person's word is left out."""
    table, steel, _, _ = state
    resources = case.railroad.resources
    faults: list[Fault] = []
    for train, each in zip(sorted(case.placed), steel):
        if each.outside:
            continue
        kept = set(table.chains[train].pieces)
        faults += [
            Fault("property 1", f"{train} covers {cell}, which is not kept for it")
            for cell in each.stretch
            if not resources[cell] & kept
        ]
    return faults


def property_2(railroad: Railroad, state: State) -> list[Fault]:
    """No piece is kept for two trains. No two transits that conflict are
    kept at once, for one train or for two."""
    table = state[0]
    faults: list[Fault] = []
    owners: list[tuple[str, str]] = [
        (kept, train)
        for train, chain in sorted(table.chains.items())
        for kept in chain.pieces
    ]
    for at, (one, holder) in enumerate(owners):
        for other, by in owners[at + 1 :]:
            if one == other:
                faults.append(
                    Fault("property 2", f"{one} is kept for {holder} and {by}")
                )
            elif (
                not is_block(one)
                and not is_block(other)
                and railroad.layout.conflicts(one, other)
            ):
                faults.append(
                    Fault(
                        "property 2",
                        f"{one} of {holder} conflicts with {other} of {by}",
                    )
                )
    return faults


def property_3(case: Case, state: State) -> list[Fault]:
    """With every reading received and nothing but trains on a sensor: once
    the whole train is beyond a sensor, and that sensor is an entry sensor
    the nose has reached, or the nose has reached a sensor further on, in
    both cases since the train was placed or last turned, no piece behind
    that sensor is kept for the train. A train told to reverse that has not
    yet turned is left out until it turns, and a train placed outside the
    person's word until it is placed again."""
    table, steel, _, _ = state
    sensors = case.railroad.sensors
    faults: list[Fault] = []
    for train, each in zip(sorted(case.placed), steel):
        if each.turning or each.outside:
            continue
        trail, since = each.trail, each.since
        tail = len(trail) - len(each.stretch)
        reached = [at for at in range(since, len(trail)) if trail[at] in sensors]
        for at in range(tail):
            sensor = trail[at]
            if sensor not in sensors:
                continue
            is_entry = not case.railroad.beyond(trail[at + 1])
            if not ((at >= since and is_entry) or any(later > at for later in reached)):
                continue
            faults += [
                Fault(
                    "property 3",
                    f"{train} is wholly beyond {sensor}, and {kept} behind it is "
                    "kept for it",
                )
                for kept in table.chains[train].pieces
                if _behind(sensors, trail, kept, at)
            ]
    return faults


def _behind(
    sensors: frozenset[str], trail: tuple[str, ...], kept: str, at: int
) -> bool:
    """Whether the piece `kept` lies wholly behind `trail[at]`, a sensor: a
    transit the trail runs over before it, or a block the trail leaves before
    it or by it."""
    if not is_block(kept):
        return kept in trail[:at]
    return any(
        trail[i] in sensors
        and block_of(trail[i]) == kept
        and trail[i + 1] == f"{kept}.{trail[i].partition('.')[2].lower()}"
        for i in range(at + 1)
    )


def property_5(railroad: Railroad, before: Table, results: list[Result]) -> list[Fault]:
    """At a telling: no train is told it may run into a block while one of
    its sensors reads `occupied` or `unknown`, or while the block is
    disputed, and no train is told a move that leaves its block by a sensor
    that is `unknown` or has an unexplained reading. `before` is the table
    the telling was made on."""
    faults: list[Fault] = []
    levels = rules.levels(before)
    for told in results:
        if not isinstance(told, Told):
            continue
        ends = transit_ends(railroad.layout, told.into, told.transit)
        assert ends is not None
        leaves = ends[1]
        if any(levels.get(f"{told.into}.{end}") is not False for end in "AB"):
            faults.append(
                Fault("property 5", f"{told.train} told into {told.into}, not clear")
            )
        if told.into in rules.disputed(before):
            faults.append(
                Fault("property 5", f"{told.train} told into disputed {told.into}")
            )
        if leaves in before.unknown_sensors or (
            levels.get(leaves) and not rules.rule_20_explained(before, leaves)
        ):
            faults.append(
                Fault("property 5", f"{told.train} told a move out by {leaves}")
            )
    return faults


def property_6(
    railroad: Railroad, before: Table, after: Table, results: list[Result]
) -> list[Fault]:
    """At a transition made on `before` that returned `after` and `results`:
    a point on a transit kept for a train moves only to set that transit,
    and only before the train is told it may run onto it. An `Align` is
    returned only for a transit kept for its train in `after`, while no
    transit that conflicts with it is kept, and not for a transit the train
    was told onto in `before`. `layout` sets the points after the `Align`
    goes out, so a transit not set in `before` is not told in the same
    results."""
    faults: list[Fault] = []
    for result in results:
        if not isinstance(result, Align):
            continue
        train, transit = result.train, result.transit
        chain = after.chains.get(train)
        if chain is None or transit not in chain.pieces:
            faults.append(
                Fault("property 6", f"{transit} aligned, not kept for {train}")
            )
        faults += [
            Fault("property 6", f"{transit} aligned under {kept} of {other}")
            for other, each in sorted(after.chains.items())
            for kept in each.pieces
            if kept != transit
            and not is_block(kept)
            and railroad.layout.conflicts(kept, transit)
        ]
        had = before.chains.get(train)
        told_before = had is not None and transit in had.pieces[: had.told]
        told_now = transit not in before.set_transits and any(
            isinstance(told, Told) and told.train == train and told.transit == transit
            for told in results
        )
        if told_before or told_now:
            faults.append(
                Fault("property 6", f"{transit} aligned once {train} was told onto it")
            )
    return faults


def property_7(
    railroad: Railroad, table: Table, results: Sequence[Result] = ()
) -> list[Fault]:
    """A signal shows better than `stop` only into a block kept for its
    train, over a transit kept for that train and set, and how far ahead
    it says counts only such blocks: each aspect of `table`, and the aspect
    of each `Told` in `results`, at the end the move leaves by. And it shows
    `stop` no later than the track it leads onto opens: the dispatcher
    publishes the aspects of the table a transition returns before the first
    `Opened` of its results, so no signal of `table` showing better than
    `stop` leads onto a piece an `Opened` names. Every train is taken to have
    a request that was not refused, so every signal of `rules.aspects` it
    lights shows."""
    shown = rules.aspects(table, ON, frozenset())
    signals = [(end, aspect) for end, aspect in shown.items() if aspect != Aspect.STOP]
    for told in results:
        if isinstance(told, Told):
            ends = transit_ends(railroad.layout, told.into, told.transit)
            assert ends is not None
            signals.append((ends[1], told.aspect))
    faults = [
        Fault("property 7", f"{end} shows {aspect}")
        for end, aspect in signals
        if _kept_ahead(table, end) < (2 if aspect == Aspect.CLEAR else 1)
    ]
    opened = {
        piece for each in results if isinstance(each, Opened) for piece in each.pieces
    }
    for end, aspect in signals:
        faults += [
            Fault("property 7", f"{end} shows {aspect} onto {piece} as it opens")
            for piece in _leads_onto(railroad, table, end, aspect)
            if piece in opened
        ]
    return faults


def _kept_ahead(table: Table, end: str) -> int:
    """How many blocks are kept, beyond `end`, for the train whose kept
    track leaves the block of `end` by it, each over a transit kept for that
    train and set, counted until the first that is not. 0 where no train's
    kept track leaves by `end`."""
    for chain in table.chains.values():
        for i in range(len(chain.pieces) - 1):
            if chain.pieces[i] == block_of(end) and chain.sensors[i + 1] == end:
                count = 0
                for j in range(i + 1, len(chain.pieces) - 1, 2):
                    if chain.pieces[j] not in table.set_transits:
                        break
                    count += 1
                return count
    return 0


def _leads_onto(railroad: Railroad, table: Table, end: str, aspect: str) -> list[str]:
    """The track a signal at `end` showing `aspect` leads onto, by the
    transits set: one transit and block for `caution`, two of each for
    `clear`."""
    onto: list[str] = []
    for _ in range(2 if aspect == Aspect.CLEAR else 1):
        ahead = [
            (transit, across)
            for transit, across in railroad.layout.transits_at(end)
            if transit in table.set_transits
        ]
        if not ahead:
            break
        transit, across = ahead[0]
        onto += [transit, block_of(across)]
        end = opposite_end(across)
    return onto


def property_8(case: Case, state: State, false_readings: bool) -> list[Fault]:
    """With nothing but trains on a sensor, an `occupied` reading a train
    makes never disputes a block. An `occupied` reading no train could make,
    the false reading on a sensor of a block kept for no train, disputes its
    block. A train placed outside the person's word is left out."""
    table, steel, false, _ = state
    disputed = rules.disputed(table)
    faults: list[Fault] = []
    if not false_readings:
        for train, each in zip(sorted(case.placed), steel):
            if each.outside:
                continue
            faults += [
                Fault("property 8", f"the reading {train} makes on {cell} disputes")
                for cell in each.stretch
                if cell in case.railroad.sensors and block_of(cell) in disputed
            ]
    elif (
        false
        and not any(block_of(false) in c.pieces for c in table.chains.values())
        and block_of(false) not in disputed
    ):
        faults.append(
            Fault("property 8", f"the false reading on {false} disputes nothing")
        )
    return faults


def property_9(
    case: Case, state: State, ended: Mapping[str, Route], truthful: bool = False
) -> list[Fault]:
    """A request ends by arrival at the first of two readings: the last
    block's entry sensor reads `clear` after the nose came in, or its far
    sensor reads `occupied`. Not before: each request in `ended` ended with
    its train's head on that far sensor or the whole train beyond that entry
    sensor. With `truthful`, nothing but trains on a sensor: no request is
    under way past either reading, but that of a train placed outside the
    person's word."""
    table, steel, _, _ = state
    names = sorted(case.placed)
    faults: list[Fault] = []
    for train, route in ended.items():
        if not _arrived(case.railroad, route, steel[names.index(train)]):
            faults.append(
                Fault(
                    "property 9",
                    f"the request of {train} ends with the train not in "
                    f"{route.arrival_block}",
                )
            )
    if not truthful:
        return faults
    covered = {cell for each in steel for cell in each.stretch}
    for train, each in zip(names, steel):
        active = table.chains[train].active
        if active is None or each.outside:
            continue
        last = active.route.arrival_block
        into = entry(case.railroad, last, active.route.transits[-1])
        head = each.stretch[-1]
        inside = case.railroad.inside(head, last)
        if head == opposite_end(into) or (inside and into not in covered):
            faults.append(
                Fault("property 9", f"the request of {train} has not ended in {last}")
            )
    return faults


def _arrived(railroad: Railroad, route: Route, each: Steel) -> bool:
    """Whether a train is where a request along `route` may end: its head on
    the last block's far sensor, or the whole train beyond that block's
    entry sensor."""
    last = route.arrival_block
    far = opposite_end(entry(railroad, last, route.transits[-1]))
    return each.stretch[-1] == far or all(
        cell in cells(railroad, last, far)[2:] for cell in each.stretch
    )


def property_10(table: Table, train: str, block: str) -> list[Fault]:
    """At a placement: a train is placed only in a block kept for no other
    train."""
    return [
        Fault("property 10", f"{train} placed in {block}, kept for {other}")
        for other, chain in sorted(table.chains.items())
        if other != train and block in chain.pieces
    ]


def property_12(case: Case, state: State) -> list[Fault]:
    """A piece is kept for a train only while the train may be on it or has
    been told, or is about to be told, it may run onto it: it is under the
    train, behind it on its trail, ahead of it on what it was told, or on the
    route of its request."""
    table, steel, _, _ = state
    faults: list[Fault] = []
    for train, each in zip(sorted(case.placed), steel):
        chain = table.chains[train]
        may = {
            case.railroad.piece[cell]
            for cell in (*each.stretch, *each.ahead, *each.turning, *each.trail)
        }
        if chain.active is not None:
            may |= {*chain.active.route.blocks, *chain.active.route.transits}
        faults += [
            Fault("property 12", f"{kept} is kept for {train}")
            for kept in chain.pieces
            if kept not in may
        ]
    return faults


def difference_12(case: Case, state: State) -> list[Fault]:
    """A train placed outside the person's word: while it covers a sensor of
    a block not kept for it, that block is disputed and the block it was
    placed in stays kept."""
    table, steel, _, _ = state
    disputed = rules.disputed(table)
    faults: list[Fault] = []
    for train, each in zip(sorted(case.placed), steel):
        if not each.outside:
            continue
        kept = table.chains[train].pieces
        for cell in each.stretch:
            if cell in case.railroad.sensors and block_of(cell) not in kept:
                if block_of(cell) not in disputed:
                    faults.append(
                        Fault("difference 12", f"{block_of(cell)} is not disputed")
                    )
                if each.placed_in not in kept:
                    faults.append(
                        Fault("difference 12", f"{each.placed_in} is not kept")
                    )
    return faults


def checked(case: Case, state: State, false_readings: bool = False) -> list[Fault]:
    """What the state breaks. Properties 3 and 9 hold with nothing but
    trains on a sensor, and are checked only without the false reading."""
    faults = [
        *requirement(case, state),
        *property_1(case, state),
        *property_2(case.railroad, state),
        *property_8(case, state, false_readings),
        *property_12(case, state),
        *difference_12(case, state),
    ]
    if not false_readings:
        faults += property_3(case, state) + property_9(case, state, {}, truthful=True)
    return faults


# -- the search -------------------------------------------------------------------


@dataclass(frozen=True)
class Found:
    """A fault, with the step that came to it: the state before, the step and
    the state after."""

    fault: Fault
    before: State
    step: str
    after: State


@dataclass
class Searched:
    visited: int
    faults: list[Found] = field(repr=False)
    parent: dict[State, tuple[State, str] | None] = field(repr=False)

    def reached(self, state: State) -> list[str]:
        """The steps that reach a state visited, in order."""
        labels: list[str] = []
        while (came := self.parent[state]) is not None:
            state, label = came
            labels.append(label)
        return labels[::-1]

    def told(self, found: Found) -> str:
        """A fault, with the steps that reach it."""
        return "\n".join([str(found.fault), *self.reached(found.before), found.step])


def searched(
    case: Case, false_readings: bool, stop_at: Collection[str] = ()
) -> Searched:
    """Every state reachable from the case's placements, breadth first, with
    every fault found on the way, so the first comes with the shortest
    sequence of steps that reaches it. A state with a fault is gone on from
    like any other, so one fault does not hide another behind it, but for a
    state where two trains cover one cell. The search ends at the first
    fault of a check named in `stop_at`."""
    start, faults = placed(case)
    faults += checked(case, start, false_readings)
    assert not faults, faults
    parent: dict[State, tuple[State, str] | None] = {start: None}
    found: list[Found] = []
    queue = deque([start])
    while queue:
        state = queue.popleft()
        for label, new, faults in steps(case, state, false_readings):
            if new not in parent:
                parent[new] = (state, label)
                faults = [*faults, *checked(case, new, false_readings)]
                if not any(fault.check == "collision" for fault in faults):
                    queue.append(new)
            found += [Found(fault, state, label, new) for fault in faults]
            if any(fault.check in stop_at for fault in faults):
                return Searched(len(parent), found, parent)
    return Searched(len(parent), found, parent)


@cache
def search(name: str, false_readings: bool = False) -> Searched:
    """`searched` for a case of `CASES`, kept: with every sensor truthful,
    or with the false reading among the steps."""
    return searched(CASES[name], false_readings)


def settled(found: Searched) -> list[State]:
    """The states visited with no false reading outstanding and no request
    under way, nearest the placements first."""
    return [
        state
        for state in found.parent
        if not state[2] and all(c.active is None for c in state[0].chains.values())
    ]


def lasting(
    case: Case, truthful: Searched, found: Searched
) -> tuple[list[State], list[Found]]:
    """The states of `found`, a search with the false reading, that a false
    reading changed for good: the state is `settled`, and nothing that can
    follow with every sensor truthful leads from it to a state of `truthful`,
    the search of the same case without the false reading. What can follow is
    every step of `steps`, and a train placed again (`_placed_again`). With
    them, the faults of every step on the way, each state checked as
    `searched` checks it with the false reading among the steps."""
    visited = {(state[0], state[1]) for state in truthful.parent}
    before: dict[State, list[State]] = {}
    seen = set(settled(found))
    back: list[State] = []
    faults: list[Found] = []
    queue = deque(settled(found))
    while queue:
        state = queue.popleft()
        if (state[0], state[1]) in visited:
            back.append(state)
            continue
        for label, new, stepped in (*steps(case, state), *_placed_again(case, state)):
            before.setdefault(new, []).append(state)
            if new not in seen:
                seen.add(new)
                stepped = [*stepped, *checked(case, new, True)]
                if not any(fault.check == "collision" for fault in stepped):
                    queue.append(new)
            faults += [Found(fault, state, label, new) for fault in stepped]
    leads = set(back)
    queue = deque(back)
    while queue:
        for state in before.get(queue.popleft(), ()):
            if state not in leads:
                leads.add(state)
                queue.append(state)
    return [state for state in settled(found) if state not in leads], faults


def _placed_again(case: Case, state: State) -> Iterator[Step]:
    """A person placing again each train that has no request and stands in
    a disputed block. A reading is unexplained until the sensor reads
    `clear` or a train is placed in its block (rule 20). A train standing on
    the sensor keeps it from reading `clear`."""
    table, steel, false, spent = state
    for i, train in enumerate(sorted(case.placed)):
        chain = table.chains[train]
        block = chain.pieces[last_block(chain)]
        if chain.active is None and block in rules.disputed(table):
            done = rules.placing(table, train, block)
            again, results, found = _took(case.railroad, table, done)
            faults = [*property_10(table, train, block), *found]
            each = _put(case.railroad, steel[i], block)
            after = (again, _with(steel, i, each), false, spent)
            yield from _outcome(
                f"{train} placed again in {block}", case, after, results, faults
            )


def _steel(*cuts: str, facing: str) -> Steel:
    return Steel(tuple(cuts), (), facing)


CASES = {
    "a short and a long train": Case(
        LOOP,
        {"s": SHORT, "l": LONG},
        {
            "s": _steel("stub.2", facing="stub.B"),
            "l": _steel("up.A", "up.1", "up.2", "up.3", facing="up.B"),
        },
    ),
    "two short trains": Case(
        LOOP,
        {"s": SHORT, "t": SHORT},
        {
            "s": _steel("stub.2", facing="stub.B"),
            "t": _steel("up.2", facing="up.B"),
        },
    ),
    "two long trains": Case(
        LOOP,
        {"l": LONG, "m": LONG},
        {
            "l": _steel("stub.A", "stub.1", "stub.2", "stub.3", facing="stub.B"),
            "m": _steel("up.A", "up.1", "up.2", "up.3", facing="up.B"),
        },
    ),
    "a train placed beyond the sensor it leaves by": Case(
        LOOP,
        {"s": SHORT, "l": LONG},
        {
            "s": _steel("stub.b", facing="stub.B"),
            "l": _steel("down.2", "down.3", "down.B", "down.b", facing="down.B"),
        },
    ),
    "a train placed with its head on the next block's sensor": Case(
        LOOP,
        {"l": LONG},
        {"l": _steel("up.B", "up.b", "loop.join", "down.b", "down.B", facing="down.A")},
    ),
    "one short train": Case(
        LOOP, {"s": SHORT}, {"s": _steel("stub.2", facing="stub.B")}
    ),
    "one long train": Case(
        LOOP, {"l": LONG}, {"l": _steel("up.A", "up.1", "up.2", "up.3", facing="up.B")}
    ),
    "one train longer than one block": Case(
        LINE,
        {"l": OVER_ONE},
        {"l": _steel(*(f"long.{k}" for k in range(9, 14)), facing="long.B")},
    ),
    "one train longer than two blocks": Case(
        LINE,
        {"l": OVER_TWO},
        {"l": _steel("long.A", *(f"long.{k}" for k in range(1, 14)), facing="long.B")},
    ),
    "a short train": Case(LINE, {"s": SHORT}, {"s": _steel("s1.1", facing="s1.B")}),
    "a train longer than the long transit": Case(
        LINE,
        {"l": OVER_TRANSIT},
        {"l": _steel(*(f"long.{k}" for k in range(8, 14)), facing="long.B")},
    ),
    "a train longer than the loop": Case(
        LONG_STUB,
        {"l": OVER_LOOP},
        {"l": _steel("stub.A", *(f"stub.{k}" for k in range(1, 17)), facing="stub.B")},
    ),
    "a train longer than one block and a short train": Case(
        LINE,
        {"l": OVER_ONE, "s": SHORT},
        {
            "l": _steel(*(f"long.{k}" for k in range(9, 14)), facing="long.B"),
            "s": _steel("s3.1", facing="s3.B"),
        },
    ),
}


@pytest.mark.parametrize(
    ("name", "visited"),
    [
        ("a short and a long train", 48694),
        ("two short trains", 87050),
        ("two long trains", 25571),
        ("a train placed beyond the sensor it leaves by", 1883),
        ("a train placed with its head on the next block's sensor", 1182),
        ("one train longer than one block", 4658),
        ("one train longer than two blocks", 887),
        ("a short train", 7954),
        ("a train longer than the long transit", 4660),
        ("a train longer than the loop", 235),
        pytest.param(
            "a train longer than one block and a short train",
            732005,
            marks=pytest.mark.by_hand,
        ),
    ],
)
def test_no_reading_order_breaks_a_property(name: str, visited: int) -> None:
    """No fault, and the count of states visited, so a change that shrinks
    the search shows."""
    found = search(name)

    assert not found.faults, found.told(found.faults[0])
    assert found.visited == visited


def test_a_train_placed_with_its_head_on_the_next_block_s_sensor_disputes_it() -> None:
    """Difference 12, at the placement."""
    (table, _, _, _), _ = placed(
        CASES["a train placed with its head on the next block's sensor"]
    )

    assert rules.disputed(table) == {"down"}
    assert table.chains["l"].pieces == ("up",)


def test_rule_11_showing_nothing_keeps_track_behind_a_long_train(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With rule 11's function replaced by one that shows nothing, a train
    longer than its block keeps the block behind it: property 3."""

    def shows_nothing(*_: object) -> bool:
        return False

    monkeypatch.setattr(rules, "rule_11_beyond", shows_nothing)

    found = searched(CASES["one train longer than one block"], False, ["property 3"])

    assert any(each.fault.check == "property 3" for each in found.faults)


def test_a_point_that_moves_after_the_telling_breaks_property_6(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With rule 3's function replaced by one that takes every transit as
    set, a train is told over a transit in the transition that aligns it,
    before `layout` has set its points: property 6."""

    def every_transit_set(*_: object) -> bool:
        return True

    monkeypatch.setattr(rules, "rule_3_set", every_transit_set)

    found = searched(CASES["one short train"], False, ["property 6"])

    assert any(each.fault.check == "property 6" for each in found.faults)


def _launched(name: str, label: str) -> State:
    """The state a case's placements step to by the step `label`."""
    case = CASES[name]
    start, _ = placed(case)
    return next(new for step, new, _ in steps(case, start) if step == label)


def test_property_7_holds_after_a_launch() -> None:
    """`stub.B` shows `caution` into `up`, kept for its train over a transit
    kept and set."""
    table = _launched("one short train", "s launched stub-up")[0]

    assert rules.aspects(table, ON, frozenset())["stub.B"] == Aspect.CAUTION
    assert not property_7(LOOP, table)


def test_property_7_finds_a_signal_that_says_more_than_is_kept() -> None:
    """A telling at `clear` with one block kept ahead."""
    table = _launched("one short train", "s launched stub-up")[0]
    told = Told("s", "r", "points.to_up", "up", Aspect.CLEAR, True)

    assert [fault.check for fault in property_7(LOOP, table, [told])] == ["property 7"]


def test_property_7_finds_a_signal_still_showing_as_its_track_opens() -> None:
    """`up` opens while `stub.B` shows `caution` into it."""
    table = _launched("one short train", "s launched stub-up")[0]

    faults = property_7(LOOP, table, [Opened("s", ("up",))])

    assert [fault.check for fault in faults] == ["property 7"]


@pytest.mark.parametrize(
    ("name", "visited"),
    [("one short train", 29839), ("one long train", 12399)],
)
def test_no_false_reading_breaks_a_property(name: str, visited: int) -> None:
    """The false reading among the steps, once in a run, on every sensor at
    every state but the sensor a nose is due at next: no fault, and the count
    of states visited."""
    found = search(name, True)

    assert not found.faults, found.told(found.faults[0])
    assert found.visited == visited


@pytest.mark.parametrize("name", ["one short train", "one long train"])
def test_a_false_reading_changes_nothing_for_good(name: str) -> None:
    """The closing check: from every state with no false reading outstanding
    and no request under way, running on with every sensor truthful leads to
    a state the search without the false reading visits. A train held in a
    disputed block may be placed again on the way, and no step on the way
    has a fault."""
    found = search(name, True)

    left, faults = lasting(CASES[name], search(name), found)

    assert settled(found)
    assert not left, "\n".join(found.reached(left[0]))
    assert not faults, f"{faults[0].fault}\n{faults[0].step}"
