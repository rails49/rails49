"""Every order in which sensors can read for the trains of a case on a small
railroad, against the rules' module (`tc49.dispatcher.rules`).

The search keeps a model of the steel beside the module's table and drives
the module's transitions directly, with no bus. It visits every state
reachable from a case's placements once, keyed on the table together with
the model, and checks at each one the required properties of GOALS.md that
the module answers for.

The railroads. Two, each cut into cells (`Railroad`). A block is cut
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

The steel. A sensor reads `occupied` while a train covers its cell. A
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

The steps. From each state: a train's head or tail moving one cell on,
with the reading it causes taken by the module at once, and a request whose
last move ended completing; a train stopping and turning; a request launched
for a train with none, on a route of two or three blocks from either end of
its block, with its first move told; the next move of a train whose nose was
shown in the block it was last told into; or, for a train still on its way
into that block, the next move kept ahead (`reaching`). A transit is set as
soon as it is kept: the `Align` is taken at once.

The switches. A switch is one more kind of step, off unless a case
turns it on. One is on at a time.

The false reading. A sensor reads
`occupied` with nothing on the track there, and later `clear`. It comes at
most once in a run, as in the TLA+ cases `one-false`. A sensor then reads
`occupied` while a train covers it or the false reading is on it, and the
module takes each change of that level. So a false reading may start on a
sensor a train covers, and may outlast the train. It is tried on every
sensor at every state but the sensor a train's nose is due at next on
track it was told onto (`told_sensors`), the known hole of property 1
(`due`). A train told to reverse that has not yet turned has its nose due
next both ways, and neither is tried.

A telling asked back at a cancel or a restart (`WithdrawWanted`) is
followed both ways: not answered, the move stands; taken back, where the
train's head has not passed the sensor it leaves its block by, the module
takes `withdrawing` and the train goes no further than that sensor until it
is told the move again.

An unknown sensor. A sensor stops reporting, at most once in a run, and
later reports again: the module takes `not_reporting` with the sensor
listed, and again with none. The trains keep running; difference 7, where
`layout` stops them, is not modelled. Each change of the sensor's level
goes to the module while it does not report, and the module holds it. The
reading of a nose that comes onto the sensor then never comes (`unseen`).
A case with this switch checks properties 1, 2, 5, 6, 7 and 12 and the
requirement, and leaves out properties 3, 8 and 9, which GOALS.md lets a
failure break.

A cancel, and a move taken back. The request of a train that has one is
cancelled (`cancelling`), and the telling it asks back is followed both
ways. A request may then be launched for a train still on its way into the
block it was last told into, or still to turn. Its first move is told only
once the readings show its nose in that block, as at a grant, and is added
to where the train may run.

A removal and a placement. A person takes off a train with no request
(`removing`): whole, or leaving it all on the track as stock where it lies
in one block and covers one of its sensors. Stock is no train, and is taken
off by a person in a step of its own. A train taken off, with no stock of
its own left, is placed wholly between the sensors of a block the module
gives (`rules.free`) with no stock in it, facing either end, with each
length it may have. The readings of its sensors come first, then
`placing`.

A restart. The dispatcher restarts, at most once in a run, as the
module's `restarting` has it: a new table takes every sensor's reading and
the transits set, then each train as `rules.picture` of the old table has
it. The tellings asked back are followed both ways. A train whose nose is
past the far sensor of the first block of its kept track is `past_left`.

A join. A train at rest that faces a train standing wholly in the next
block, also at rest, joins it: a request on its own block with the join
after (`launching`), and the join's last move told (`joining`). The standing
train stands. A person drives the train up to it and no further, and once
the train stands wholly in that block says "joined" (`joined`): one train of
the two, there. On the last move a person may take off the standing train,
and the join is cancelled (`cancelling`), or the joining train, its request
cancelled first. The sensors the train taken off covered read `clear`. A
train whose join was cancelled gets no request (`cancelled_joins`).

A split. A person marks a train at rest wholly in a block "Split"
(`marking`) and leaves its rear cars there, on no sensor. The cars are a
train of `Case.spare` that the module does not have until rule 18 keeps the
block for it, and then a train with no locomotive, never sent anywhere. The
train that left them stops short of them.

The properties, at every state, each one function named for its number:
1, 2 (both halves), 8 and 12; 3 and 9, which hold with every reading
received and nothing but trains on a sensor: without the false reading and
with no stock on a sensor; 5 at each telling and each reversal; 9 at each
request that ends; 10 at each placement, that the block is kept for no other
train; 6 and 7 at each transition of the module, on the table it returns and
the order of its results. The requirement of GOALS.md at each telling: no
train is told into a block another train or stock stands in
(`requirement`). Two trains never cover one cell (`collision`), and the
search goes no further from a state where they do.

A train placed with its head beyond the sensor it leaves by is outside the
person's word until it is placed again: properties 1 and 8 leave it out, as
the TLA+ specification does, and so do 3 and 9: its first reading is out of
order and its block stays kept until a person places it again (RULES.md).
While it covers a sensor of a block not kept for it, that block is disputed
and the block it was placed in stays kept (difference 12, `difference_12`).
Properties 3 and 9 also leave out a train `past_left` and a train on a
join's last move, and 9 a request with a join, which ends at "joined".
Properties 1, 5 and 7 take the join's last move as GOALS.md does.

The closing check. A false reading changes nothing for good. From every
state the search with the false reading visits with no false reading
outstanding and no request under way, some sequence of steps with every
sensor truthful leads to a state the search of the same case without the
false reading visits, the block each train was last placed in left out of
the comparison (`lasting`). One more step is allowed on the way: a train
with no request that stands in a disputed block is placed again. Every step
on the way is checked as the search checks its steps.

The cases. Each starts from placements. The readings come first, then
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
- An unknown sensor, a cancel, a removal and a restart, each with one short
  train on the loop and with one train longer than one block on the line.
- A join: two short trains on the loop. A split: a long train on the loop,
  which leaves cars.
- Two short trains with an unknown sensor, a cancel, a removal or a
  restart: marked `by_hand` and not run.

The deletion tests. Each replaces one function of the module by one
that lets everything through, or shows nothing, as the rule's deletion
means, and runs the search on the smallest case that fails, with the switch
the rule needs. It stops at the first fault and asserts that the faults of
that step include the property RULES.md names for the rule. That of rule
17 leaves out property 7 and the requirement, which fail at the telling, a
step before property 1. A second test of rule 9 has it read the track kept
for the train, told or not (`_on_kept_track`).

Each case asserts its count of states visited. The slow cases are marked
`daily`. Where a case visits more than about 160,000 states, or the file
takes more than about 30 s on 6 workers, cases are marked `by_hand` instead,
as RULES.md says; the last result and date of each are in RULES.md's table
of search cases.

Left out: what RULES.md lists as left out; the deadlock check; and
readings reaching the dispatcher later than the steel gave them.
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
    until its head reaches it, and empty otherwise.

    `removed` is a train the module does not have: taken off, or the cars of
    a split not yet kept for a new train. Its `stretch` is then the stock it
    left on the track, which is no train. `grown` is the cells a join added
    to the train, or less those a split left. `past_left` is a train whose
    nose was past the sensor it left by at a restart. `unseen` are the
    sensors its head last came onto while they were `unknown`: the reading
    that showed its nose there never came. `elsewhere` is a train whose
    request was launched while it was on its way to the block the request
    starts from, until its head comes onto the entry sensor of the
    request's last block from outside that block."""

    stretch: tuple[str, ...]
    ahead: tuple[str, ...]
    facing: str
    turning: tuple[str, ...] = ()
    trail: tuple[str, ...] = ()
    since: int = 0
    placed_in: str = ""
    outside: bool = False
    due_next: str = ""
    removed: bool = False
    grown: int = 0
    past_left: bool = False
    unseen: frozenset[str] = frozenset()
    elsewhere: bool = False


@dataclass(frozen=True)
class Case:
    """The railroad, the trains, each with the fewest and most cells it
    covers, and where each is placed: the cells it covers and the end it
    faces. A train of `spare` is not on the railroad at the start: it is
    the cars a split leaves, named as rule 18 names them, and has no
    locomotive, so it is never sent anywhere."""

    railroad: Railroad
    lengths: dict[str, tuple[int, int]]
    placed: dict[str, Steel]
    spare: frozenset[str] = frozenset()


SHORT, LONG = (1, 2), (4, 5)
# On the line: longer than a short block, sensor to sensor; longer than two
# short blocks and the transit between; longer than the long transit and the
# stretches beyond the sensors at its ends. On the loop with a long stub:
# longer than the loop from the points round to the points.
OVER_ONE, OVER_TWO, OVER_TRANSIT = (5, 6), (14, 15), (6, 7)
OVER_LOOP = (17, 18)

# The table, the trains, the sensor the false reading is on, empty where
# there is none, and whether the step that comes once in a run has come:
# the false reading, a sensor going `unknown` or a restart.
State = tuple[Table, tuple[Steel, ...], str, bool]

# The switches: each turns on one more kind of step.
FALSE_READING = "the false reading"
UNKNOWN = "an unknown sensor"
UNKNOWN_BREAKS = frozenset({"property 3", "property 8", "property 9"})
CANCEL = "a cancel"
REMOVAL = "a removal"
RESTART = "a restart"
JOIN = "a join"
SPLIT = "a split"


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


def told_sensors(chain: Chain) -> tuple[str, ...]:
    """The sensors on the track the train was told onto: up to the far sensor
    of the last block it was placed in or told into."""
    return chain.sensors[: last_block(chain) + 2]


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
    its tail on which nothing is kept for it. The block a train on a join's
    last move was told into counts as kept for it."""
    table, steel, false, spent = state
    resources = case.railroad.resources
    trimmed: list[Steel] = []
    for train, each in zip(sorted(case.placed), steel):
        chain = table.chains.get(train)
        kept = set(chain.pieces) if chain is not None else set[str]()
        if chain is not None and chain.joining is not None:
            kept.add(chain.joining)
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
        each if each.removed else _put(railroad, each, railroad.piece[each.stretch[0]])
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
        if each.removed:
            continue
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
    if each.removed:
        return set()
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


def _lengths(case: Case, train: str, each: Steel) -> tuple[int, int]:
    """The fewest and most cells the train covers now."""
    lo, hi = case.lengths[train]
    return max(1, lo + each.grown), hi + each.grown


def _cars(case: Case, steel: tuple[Steel, ...]) -> set[str]:
    """The cells the cars of a split stand on until rule 18 keeps their
    block for them. The train that left them stops short of them."""
    return {
        cell
        for train, each in zip(sorted(case.placed), steel)
        if each.removed and train in case.spare
        for cell in each.stretch
    }


def steps(case: Case, state: State, switch: str = "") -> Iterator[Step]:
    """Every next step from `state`, each with what it found wrong on the
    way. `switch` names the one more kind of step among them, or is empty."""
    table, steel, false, spent = state
    railroad = case.railroad
    names = sorted(case.placed)
    cars = _cars(case, steel)
    standing = {
        c.active.join.standing
        for c in table.chains.values()
        if c.active is not None and c.active.join is not None
    }
    for i, train in enumerate(names):
        each = steel[i]
        if each.removed or train in standing:
            continue
        lo, hi = _lengths(case, train, each)
        if len(each.stretch) < hi and each.ahead and each.ahead[0] not in cars:
            cell = each.ahead[0]
            moved = _head_on(railroad, each, cell, table.unknown_sensors)
            if each.elsewhere and _comes_in(railroad, table.chains[train], each, cell):
                moved = replace(moved, elsewhere=False)
            yield from _moved(
                f"{train} head onto {cell}", case, state, i, moved, cell, True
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
        if steel[i].removed or train in case.spare:
            continue
        chain = table.chains[train]
        active = chain.active
        if active is None:
            if train not in standing and train not in rules.cancelled_joins(table):
                yield from _launches(case, state, i, train)
        elif active.at + 1 < len(active.route.blocks):
            if _nose_in(chain):
                yield from _grants(case, state, i, train)
            else:
                yield from _reaches(case, state, train)
    if switch == FALSE_READING:
        yield from _false_readings(case, state)
    elif switch == UNKNOWN:
        yield from _unknown(case, state)
    elif switch == CANCEL:
        yield from _cancels(case, state)
    elif switch == REMOVAL:
        yield from _removals(case, state)
    elif switch == RESTART and not spent:
        yield from _restart(case, state)
    elif switch == JOIN:
        yield from _joins(case, state)
    elif switch == SPLIT:
        yield from _splits(case, state)


def _false_readings(case: Case, state: State) -> Iterator[Step]:
    """The false reading starting, at most once in a run, or ending."""
    table, steel, false, spent = state
    railroad = case.railroad
    covered = {cell for each in steel for cell in each.stretch}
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
    left_out = {
        sensor
        for train, each in zip(sorted(case.placed), steel)
        for sensor in due(railroad, each)
        if each.turning or sensor in told_sensors(table.chains[train])
    }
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


def _comes_in(railroad: Railroad, chain: Chain, each: Steel, cell: str) -> bool:
    """Whether the train's head, moving onto `cell`, comes onto the entry
    sensor of its request's last block from outside that block."""
    active = chain.active
    if active is None or not active.route.transits:
        return False
    last = active.route.arrival_block
    into = entry(railroad, last, active.route.transits[-1])
    return cell == into and not railroad.inside(each.stretch[-1], last)


def _head_on(
    railroad: Railroad, each: Steel, cell: str, unknown: frozenset[str]
) -> Steel:
    head = each.stretch[-1]
    unseen = each.unseen
    if cell in unknown:
        unseen = unseen | {cell}
    elif cell in unseen:
        unseen = unseen - {cell}
    return replace(
        each,
        unseen=unseen,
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
    answer, and again with the move taken back, where `layout` can. Cars of
    a split whose block rule 18 kept for a new train become that train."""
    table, steel, false, spent = state
    steel = tuple(
        (
            _put(
                case.railroad,
                replace(each, removed=False),
                table.chains[train].pieces[0],
            )
            if each.removed and train in case.spare and train in table.chains
            else each
        )
        for train, each in zip(sorted(case.placed), steel)
    )
    table, found = _aligned(case.railroad, table, results)
    faults = [*faults, *found]
    ended: dict[str, Route] = {}
    joins: list[str] = []
    for result in results:
        if isinstance(result, MoveEnded):
            active = table.chains[result.train].active
            if active is None or active.at + 1 != len(active.route.blocks):
                continue
            if active.join is not None:
                joins.append(result.train)
                continue
            ended[result.train] = active.route
            done = rules.completing(table, result.train)
            table, _, found = _took(case.railroad, table, done)
            faults += found
    after = (table, steel, false, spent)
    faults = [
        *faults,
        *requirement(case, after, results),
        *property_9(case, after, ended, joins),
    ]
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
    that sensor until it is told the move again. For a train told to reverse
    that has not yet turned, its head once it turns is its tail. None where
    it has."""
    table, steel, false, spent = state
    i = sorted(case.placed).index(asked.train)
    each = steel[i]
    leaves = transit_ends(case.railroad.layout, asked.into, asked.transit)
    assert leaves is not None
    beyond = cells(case.railroad, block_of(leaves[1]), leaves[1])[-1]
    if beyond in each.turning:
        short = each.turning[: each.turning.index(beyond)]
        if each.stretch[0] not in short:
            return None
        back = replace(each, turning=short)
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
    first move told, as at a grant: only once its nose is in the block it
    was last told into. Until then the move is kept ahead at the next
    steps. A train still on its way into that block, or still to turn,
    after a cancel or a restart, is told on from it as at a grant. Where
    the module turns it, one still to turn goes on the way it heads, told
    to reverse now, and any other runs on until it stops and turns."""
    table, steel, false, spent = state
    railroad = case.railroad
    each = steel[i]
    chain = table.chains[train]
    origin = chain.pieces[last_block(chain)]
    on_its_way = not each.outside and (
        bool(each.turning) or railroad.piece[each.stretch[-1]] != origin
    )
    for route in routes(railroad, origin):
        done = rules.launching(table, train, "r", route)
        launched, results, found = _took(railroad, table, done)
        if _refused(results):
            continue
        refusing = _sensor_refusing_rule_5(table, train)
        if launched.chains[train].sensors != chain.sensors and refusing:
            fault = Fault("property 5", f"{train} told to reverse with {refusing}")
            found = [*found, fault]
        label = f"{train} launched {'-'.join(route.blocks)}"
        if not _nose_in(launched.chains[train]):
            moved = replace(each, elsewhere=True)
            after = (launched, _with(steel, i, moved), false, spent)
            yield from _outcome(label, case, after, results, found)
            continue
        told = _told(railroad, launched, train)
        if told is None:
            continue
        granted, results, faults = told
        faults = [*found, *faults]
        active = granted.chains[train].active
        assert active is not None
        if on_its_way and launched.chains[train].sensors == chain.sensors:
            move = next(result for result in results if isinstance(result, Told))
            moved = replace(_told_on(railroad, each, move), elsewhere=True)
            after = (granted, _with(steel, i, moved), false, spent)
            yield from _outcome(label, case, after, results, faults)
            continue
        leaving = entry(railroad, origin, route.transits[0])
        path = _along_route(railroad, route, active.at)
        if on_its_way and each.turning:
            moved = replace(
                _onto(railroad, each, each.stretch, path), since=len(each.trail)
            )
        elif on_its_way:
            moved = replace(each, turning=path)
        elif each.facing == leaving:
            moved = _onto(railroad, each, each.stretch, path)
        else:
            moved = replace(each, turning=path)
        moved = replace(moved, elsewhere=on_its_way)
        if chain.placed or on_its_way or each.facing != leaving:
            whole = _along_route(railroad, route, len(route.transits))
            moved = replace(moved, due_next=_due_by_rule_16(railroad, state, whole))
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
    the block it stands in and leaves it by its far sensor. Its head heads
    for the end of its block that `path` reaches last."""
    head = path.index(stretch[-1])
    overlap = min(len(stretch), head + 1)
    assert path[head - overlap + 1 : head + 1] == stretch[-overlap:], stretch
    block = railroad.piece[stretch[-1]]
    facing = each.facing
    if is_block(block):
        facing = max((f"{block}.A", f"{block}.B"), key=path.index)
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
    moved = _told_on(railroad, steel[i], move)
    label = f"{train} told into {move.into}"
    after = (granted, _with(steel, i, moved), false, spent)
    yield from _outcome(label, case, after, results, faults)


def _onward(railroad: Railroad, transit: str, into: str) -> tuple[str, ...]:
    """The cells a move over `transit` into `into` adds to where the train
    may run: from the stretch beyond the sensor it leaves by up to the far
    sensor of `into`."""
    ends = transit_ends(railroad.layout, into, transit)
    assert ends is not None
    return (
        cells(railroad, block_of(ends[1]), ends[1])[-1],
        *railroad.crossing(transit, ends[1]),
        *cells(railroad, into, opposite_end(ends[0]))[:-1],
    )


def _told_on(railroad: Railroad, each: Steel, move: Told) -> Steel:
    """The train told `move`, the move after the last it was told."""
    onward = _onward(railroad, move.transit, move.into)
    if each.turning:
        return replace(each, turning=(*each.turning, *onward))
    return replace(each, ahead=(*each.ahead, *onward))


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


def _readings(
    railroad: Railroad, table: Table, changed: Sequence[tuple[str, bool]]
) -> tuple[Table, list[Result], list[Fault]]:
    """The module taking each reading of `changed` in turn, with every result
    and what properties 6 and 7 find."""
    results: list[Result] = []
    faults: list[Fault] = []
    for sensor, occupied in changed:
        table, more, found = _took(
            railroad, table, rules.reading(table, sensor, occupied)
        )
        results += more
        faults += found
    return table, results, faults


def _unknown(case: Case, state: State) -> Iterator[Step]:
    """A sensor stops reporting, once in a run, and later reports again.
    `layout` lists it at once, and it keeps the trains running (difference
    7 is not modelled)."""
    table, steel, false, spent = state
    if table.unknown_sensors:
        (sensor,) = table.unknown_sensors
        done = rules.not_reporting(table, frozenset())
        label = f"{sensor} reports again"
    elif not spent:
        for sensor in sorted(case.railroad.sensors):
            done = rules.not_reporting(table, frozenset({sensor}))
            after, results, faults = _took(case.railroad, table, done)
            label = f"{sensor} stops reporting"
            yield from _outcome(
                label, case, (after, steel, false, True), results, faults
            )
        return
    else:
        return
    after, results, faults = _took(case.railroad, table, done)
    yield from _outcome(label, case, (after, steel, false, spent), results, faults)


def _cancels(case: Case, state: State) -> Iterator[Step]:
    """The request of each train that has one cancelled."""
    table, steel, false, spent = state
    for train, chain in sorted(table.chains.items()):
        if chain.active is None or chain.active.join is not None:
            continue
        done = rules.cancelling(table, train)
        after, results, faults = _took(case.railroad, table, done)
        label = f"the request of {train} is cancelled"
        yield from _outcome(label, case, (after, steel, false, spent), results, faults)


def _removals(case: Case, state: State) -> Iterator[Step]:
    """A person taking off a train with no request, whole or leaving it all
    on the track as stock where it covers a sensor and no transit; taking
    the stock off; and placing a train taken off, with no stock of its own
    left, in a block the module gives (`rules.free`) with no stock in it."""
    table, steel, false, spent = state
    railroad = case.railroad
    names = sorted(case.placed)
    for i, train in enumerate(names):
        each = steel[i]
        if each.removed and each.stretch:
            off = replace(each, stretch=())
            others = {c for j, o in enumerate(steel) if j != i for c in o.stretch}
            cleared = [
                (c, False) for c in each.stretch if c in railroad.sensors - others
            ]
            after, results, faults = _readings(railroad, table, cleared)
            label = f"the stock of {train} is taken off"
            yield from _outcome(
                label,
                case,
                (after, _with(steel, i, off), false, spent),
                results,
                faults,
            )
        elif each.removed and train not in case.spare:
            yield from _placements(case, state, i, train)
        elif not each.removed and table.chains[train].active is None:
            done = rules.removing(table, train)
            after, results, faults = _took(railroad, table, done)
            gone = Steel((), (), "", removed=True, grown=each.grown)
            yield from _outcome(
                f"{train} is taken off",
                case,
                (after, _with(steel, i, gone), false, spent),
                results,
                faults,
            )
            pieces = {railroad.piece[c] for c in each.stretch}
            if (
                len(pieces) == 1
                and is_block(pieces.pop())
                and railroad.sensors & {*each.stretch}
            ):
                left = replace(gone, stretch=each.stretch)
                yield from _outcome(
                    f"{train} is taken off, its stock left",
                    case,
                    (after, _with(steel, i, left), false, spent),
                    results,
                    faults,
                )


def _placements(case: Case, state: State, i: int, train: str) -> Iterator[Step]:
    """A person placing a train taken off: wholly between the sensors of a
    block, facing either end, with each length it may have. The readings of
    the sensors it covers come first."""
    table, steel, false, spent = state
    railroad = case.railroad
    covered = {c for each in steel for c in each.stretch}
    stocked = {
        railroad.piece[c] for each in steel if each.removed for c in each.stretch
    }
    lo, hi = _lengths(case, train, steel[i])
    for block in sorted(railroad.layout.blocks):
        if block in stocked or not rules.free(table, block, train):
            continue
        inner = cells(railroad, block, f"{block}.B")[1:-1]
        for length in range(lo, hi + 1):
            for start in range(len(inner) - length + 1):
                stretch = inner[start : start + length]
                if covered & {*stretch}:
                    continue
                for facing, ordered in (
                    (f"{block}.B", stretch),
                    (f"{block}.A", stretch[::-1]),
                ):
                    occupied = [(c, True) for c in ordered if c in railroad.sensors]
                    read, results, faults = _readings(railroad, table, occupied)
                    faults += property_10(read, train, block)
                    after, more, found = _took(
                        railroad, read, rules.placing(read, train, block)
                    )
                    put = _put(
                        railroad,
                        Steel(ordered, (), facing, grown=steel[i].grown),
                        block,
                    )
                    yield from _outcome(
                        f"{train} placed on {'-'.join(ordered)}",
                        case,
                        (after, _with(steel, i, put), false, spent),
                        [*results, *more],
                        [*faults, *found],
                    )


def _restart(case: Case, state: State) -> Iterator[Step]:
    """The dispatcher restarts, once in a run, as the module's `restarting`
    has it: a new table takes every sensor's reading and the transits set,
    and then each train as the picture of the old table has it. Each train
    whose nose is past the sensor it left by is `past_left`."""
    table, steel, false, _ = state
    railroad = case.railroad
    shown = rules.picture(table)
    pictured = {
        train: rules.Pictured(
            shown["trains"][train], tuple(kept["pieces"]), kept["told"]
        )
        for train, kept in shown["kept"].items()
    }
    new, _, faults = _readings(
        railroad, Table(railroad.layout), sorted(table.readings.items())
    )
    new, _, found = _took(railroad, new, rules.set_listed(new, table.set_transits))
    new, results, more = _took(railroad, new, rules.restarting(new, pictured))
    restarted = tuple(
        (
            each
            if each.removed
            else replace(
                each,
                since=len(each.trail),
                past_left=each.past_left
                or _past_left(railroad, new.chains[train], each),
            )
        )
        for train, each in zip(sorted(case.placed), steel)
    )
    yield from _outcome(
        "the dispatcher restarts",
        case,
        (new, restarted, false, True),
        results,
        [*faults, *found, *more],
    )


def _track(railroad: Railroad, chain: Chain) -> tuple[str, ...]:
    """The cells of the track kept for a train, in the order it runs."""
    path: list[str] = []
    for i, piece in enumerate(chain.pieces):
        if is_block(piece):
            path += cells(railroad, piece, chain.sensors[i + 1])
        else:
            path += railroad.crossing(piece, chain.sensors[i])
    return tuple(path)


def _past_left(railroad: Railroad, chain: Chain, each: Steel) -> bool:
    """Whether the train's nose, the way its kept track runs, is past the
    far sensor of the first block of that track. A nose off that track is
    not: property 1 finds it."""
    first = next(i for i, piece in enumerate(chain.pieces) if is_block(piece))
    track = _track(railroad, chain)
    nose = each.stretch[0] if each.turning else each.stretch[-1]
    if nose not in track:
        return False
    return track.index(nose) > track.index(chain.sensors[first + 1])


def _joins(case: Case, state: State) -> Iterator[Step]:
    """A train at rest that faces a train standing wholly in the next block,
    at rest, joins it: its request is launched on its own block with the
    join after, and its last move told (`rules.joining`). A person drives it
    up to the standing train and no further. Once it stands wholly in that
    block, the person says "joined"."""
    table, steel, false, spent = state
    railroad = case.railroad
    names = sorted(case.placed)
    for i, train in enumerate(names):
        each = steel[i]
        if each.removed or train in case.spare:
            continue
        chain = table.chains[train]
        if chain.joining is not None:
            if chain.active is not None:
                yield from _joined(case, state, i, train)
                yield from _taken_off_on_a_join(case, state, i, train)
            continue
        if chain.active is not None or not chain.ended or each.ahead or each.turning:
            continue
        at = last_block(chain)
        origin = chain.pieces[at]
        end = each.facing
        if block_of(end) != origin or not (
            (chain.placed and len(chain.pieces) == 1) or chain.sensors[at + 1] == end
        ):
            continue
        for transit, across in railroad.layout.transits_at(end):
            held = block_of(across)
            for j, other in enumerate(names):
                them = steel[j]
                if j == i or them.removed or other in case.spare:
                    continue
                theirs = table.chains[other]
                if (
                    held not in theirs.pieces
                    or theirs.active is not None
                    or not theirs.ended
                    or them.ahead
                    or them.turning
                    or not all(railroad.inside(c, held) for c in them.stretch)
                ):
                    continue
                join = rules.Join(transit, held, other)
                done = rules.launching(table, train, "j", Route((origin,), ()), join)
                launched, results, faults = _took(railroad, table, done)
                if _refused(results):
                    continue
                told = _told_to_join(railroad, launched, train)
                if told is None:
                    continue
                granted, more, found = told
                onward = _onward(railroad, transit, held)
                reach = min(onward.index(c) for c in them.stretch)
                moved = replace(each, ahead=onward[:reach])
                yield from _outcome(
                    f"{train} joins {other}",
                    case,
                    (granted, _with(steel, i, moved), false, spent),
                    [*results, *more],
                    [*faults, *found, *property_5(railroad, launched, more)],
                )


def _told_to_join(
    railroad: Railroad, table: Table, train: str
) -> tuple[Table, list[Result], list[Fault]] | None:
    """A join's last move told, its transit set by `layout` at the `Align`.
    None where the module refuses it."""
    table, results, faults = _took(railroad, table, rules.joining(table, train))
    if _refused(results):
        return None
    if not any(isinstance(result, Told) for result in results):
        aligned, found = _aligned(railroad, table, results)
        table, more, again = _took(railroad, aligned, rules.joining(aligned, train))
        if not any(isinstance(result, Told) for result in more):
            return None
        results, faults = [*results, *more], [*faults, *found, *again]
    return table, results, faults


def _joined(case: Case, state: State, i: int, train: str) -> Iterator[Step]:
    """ "Joined", once the train on a join's last move stands wholly in the
    block, up to the standing train: one train of the two, in that block."""
    table, steel, false, spent = state
    railroad = case.railroad
    each = steel[i]
    active = table.chains[train].active
    assert active is not None and active.join is not None
    held, standing = active.join.held, active.join.standing
    if each.ahead or not all(railroad.inside(c, held) for c in each.stretch):
        return
    j = sorted(case.placed).index(standing)
    them = steel[j]
    both = {*each.stretch, *them.stretch}
    stretch = tuple(c for c in cells(railroad, held, each.facing) if c in both)
    one = Steel(stretch, (), each.facing, grown=each.grown + len(them.stretch))
    done = rules.joined(table, train)
    after, results, faults = _took(railroad, table, done)
    joined = _with(
        _with(steel, i, _put(railroad, one, held)), j, Steel((), (), "", removed=True)
    )
    yield from _outcome(
        f"{train} and {standing} joined",
        case,
        (after, joined, false, spent),
        results,
        faults,
    )


def _taken_off_on_a_join(
    case: Case, state: State, i: int, train: str
) -> Iterator[Step]:
    """A person taking off, on a join's last move, the standing train, after
    which the join is cancelled `no_join`; or the joining train, its request
    cancelled first, as the dispatcher does both. The sensors the train
    taken off covered read `clear` after."""
    table = state[0]
    railroad = case.railroad
    active = table.chains[train].active
    assert active is not None and active.join is not None
    standing = active.join.standing
    j = sorted(case.placed).index(standing)
    after, results, faults = _took(railroad, table, rules.removing(table, standing))
    after, more, found = _took(railroad, after, rules.cancelling(after, train))
    yield from _lifted(case, state, j, after, [*results, *more], [*faults, *found])
    after, results, faults = _took(railroad, table, rules.cancelling(table, train))
    after, more, found = _took(railroad, after, rules.removing(after, train))
    yield from _lifted(case, state, i, after, [*results, *more], [*faults, *found])


def _lifted(
    case: Case,
    state: State,
    i: int,
    table: Table,
    results: list[Result],
    faults: list[Fault],
) -> Iterator[Step]:
    """The step that took off train `i`, `table` after it: the sensors the
    train covered, and no other, read `clear`."""
    _, steel, false, spent = state
    railroad = case.railroad
    others = {c for k, each in enumerate(steel) if k != i for c in each.stretch}
    lifted = [(c, False) for c in steel[i].stretch if c in railroad.sensors - others]
    after, read, found = _readings(railroad, table, lifted)
    yield from _outcome(
        f"{sorted(case.placed)[i]} is taken off",
        case,
        (after, _with(steel, i, Steel((), (), "", removed=True)), false, spent),
        [*results, *read],
        [*faults, *found],
    )


def _splits(case: Case, state: State) -> Iterator[Step]:
    """A person marks a train at rest wholly in a block "Split" and leaves
    its rear cars there, on no sensor: the train of `spare` named for it,
    which the module does not have until rule 18 keeps the block for it.
    Once in a run."""
    table, steel, false, spent = state
    railroad = case.railroad
    names = sorted(case.placed)
    if table.split:
        return
    for i, train in enumerate(names):
        cars = f"{train} cars"
        each = steel[i]
        if each.removed or cars not in case.spare or cars in table.chains:
            continue
        k = names.index(cars)
        chain = table.chains[train]
        block = chain.pieces[last_block(chain)]
        if (
            chain.active is not None
            or not chain.ended
            or steel[k].stretch
            or not all(railroad.inside(c, block) for c in each.stretch)
        ):
            continue
        marked, _, faults = _took(railroad, table, rules.marking(table, train, True))
        for left in range(1, len(each.stretch)):
            rear = each.stretch[:left]
            if railroad.sensors & {*rear}:
                continue
            front = replace(each, stretch=each.stretch[left:], grown=each.grown - left)
            stock = Steel(rear, (), each.facing, removed=True, grown=left)
            split = _with(_with(steel, i, front), k, stock)
            yield (
                f"{train} leaves {'-'.join(rear)} in {block}",
                _trimmed(case, marked, (marked, split, false, spent)),
                faults,
            )


# -- the properties ---------------------------------------------------------------


def requirement(case: Case, state: State, results: list[Result]) -> list[Fault]:
    """The requirement of GOALS.md, at a telling in `results`: no train is
    told into a block where another train, stock or the cars of a split stand
    between its sensors. A join's last move is told into the standing train's
    block by design."""
    table, steel, _, _ = state
    faults: list[Fault] = []
    for told in results:
        if not isinstance(told, Told) or table.chains[told.train].joining == told.into:
            continue
        faults += [
            Fault(
                "requirement", f"{told.train} told into {told.into}, where {other} is"
            )
            for other, each in zip(sorted(case.placed), steel)
            if other != told.train
            and any(case.railroad.inside(cell, told.into) for cell in each.stretch)
        ]
    return faults


def collision(case: Case, state: State) -> list[Fault]:
    """No two trains cover one cell. Stock counts as a train."""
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
    outside the person's word is left out. The train on a join's last move
    covers the block kept for the standing train."""
    table, steel, _, _ = state
    resources = case.railroad.resources
    faults: list[Fault] = []
    for train, each in zip(sorted(case.placed), steel):
        if each.outside or each.removed:
            continue
        chain = table.chains[train]
        kept = set(chain.pieces)
        active = chain.active
        if (
            chain.joining is not None
            and active is not None
            and active.join is not None
            and active.join.standing in table.chains
            and chain.joining in table.chains[active.join.standing].pieces
        ):
            kept.add(chain.joining)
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
    both cases since the train was placed, last turned or the dispatcher
    restarted, no piece behind that sensor is kept for the train. The nose
    reached a sensor where the reading that showed it there came: not where
    the sensor was `unknown` (`unseen`). A train
    told to reverse that has not yet turned is left out until it turns, a
    train placed outside the person's word or `past_left` until it is placed
    again, and a train on a join's last move until the join ends."""
    table, steel, _, _ = state
    sensors = case.railroad.sensors
    faults: list[Fault] = []
    for train, each in zip(sorted(case.placed), steel):
        if (
            each.turning
            or each.outside
            or each.removed
            or each.past_left
            or table.chains[train].joining is not None
        ):
            continue
        trail, since = each.trail, each.since
        tail = len(trail) - len(each.stretch)
        seen = sensors - each.unseen
        reached = [at for at in range(since, len(trail)) if trail[at] in seen]
        for at in range(tail):
            sensor = trail[at]
            if sensor not in sensors:
                continue
            is_entry = sensor in seen and not case.railroad.beyond(trail[at + 1])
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
    disputed, and no train is told a move while a sensor on the track kept
    for it is `unknown` or has an unexplained reading
    (`_sensor_refusing_rule_5`). `before` is the table the telling was made
    on. A join's last move is told into the standing train's block by
    design."""
    faults: list[Fault] = []
    levels = rules.levels(before)
    for told in results:
        if not isinstance(told, Told):
            continue
        active = before.chains[told.train].active
        join = None if active is None else active.join
        if join is not None and join.held == told.into:
            pass
        elif any(levels.get(f"{told.into}.{end}") is not False for end in "AB"):
            faults.append(
                Fault("property 5", f"{told.train} told into {told.into}, not clear")
            )
        if told.into in rules.disputed(before):
            faults.append(
                Fault("property 5", f"{told.train} told into disputed {told.into}")
            )
        refusing = _sensor_refusing_rule_5(before, told.train)
        if refusing:
            faults.append(
                Fault("property 5", f"{told.train} told a move with {refusing}")
            )
    return faults


def _sensor_refusing_rule_5(table: Table, train: str) -> str:
    """The first sensor of a block kept for `train` that is `unknown` or has
    an unexplained reading, or "" where there is none."""
    levels = rules.levels(table)
    for block in filter(is_block, table.chains[train].pieces):
        for sensor in (f"{block}.A", f"{block}.B"):
            if sensor in table.unknown_sensors or (
                levels.get(sensor) and not rules.rule_20_explained(table, sensor)
            ):
                return sensor
    return ""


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
    lights shows. A join's last move shows `caution` into the block kept for
    the standing train, over the transit kept for its train and set."""
    shown = rules.aspects(table, ON, frozenset())
    signals = [(end, aspect) for end, aspect in shown.items() if aspect != Aspect.STOP]
    for told in results:
        if isinstance(told, Told):
            ends = transit_ends(railroad.layout, told.into, told.transit)
            assert ends is not None
            signals.append((ends[1], told.aspect))
    joins = _join_ends(railroad, table)
    faults = [
        Fault("property 7", f"{end} shows {aspect}")
        for end, aspect in signals
        if (
            aspect != Aspect.CAUTION or not joins.get(end, False)
            if end in joins
            else _kept_ahead(table, end) < (2 if aspect == Aspect.CLEAR else 1)
        )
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


def _join_ends(railroad: Railroad, table: Table) -> dict[str, bool]:
    """The end each join's last move leaves by, with whether its transit is
    kept for its train and set and the block it is told into kept for the
    standing train, or for its own train once the standing train is
    removed."""
    found: dict[str, bool] = {}
    for chain in table.chains.values():
        active = chain.active
        if chain.joining is None or active is None or active.join is None:
            continue
        join = active.join
        ends = transit_ends(railroad.layout, active.route.arrival_block, join.transit)
        assert ends is not None
        found[ends[0]] = (
            join.transit in chain.pieces
            and join.transit in table.set_transits
            and (
                join.held in chain.pieces
                or join.standing in table.chains
                and join.held in table.chains[join.standing].pieces
            )
        )
    return found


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


def _stock(case: Case, steel: tuple[Steel, ...]) -> set[str]:
    """The sensors stock stands on."""
    return {
        cell
        for each in steel
        if each.removed
        for cell in each.stretch
        if cell in case.railroad.sensors
    }


def property_8(case: Case, state: State, switch: str = "") -> list[Fault]:
    """With nothing but trains on a sensor, an `occupied` reading a train
    makes never disputes a block. An `occupied` reading no train could make,
    the false reading or stock on a sensor of a block kept for no train,
    disputes its block. A train placed outside the person's word is left
    out."""
    table, steel, false, _ = state
    disputed = rules.disputed(table)
    faults: list[Fault] = []
    stock = _stock(case, steel)
    if switch != FALSE_READING and not stock:
        for train, each in zip(sorted(case.placed), steel):
            if each.outside or each.removed:
                continue
            faults += [
                Fault("property 8", f"the reading {train} makes on {cell} disputes")
                for cell in each.stretch
                if cell in case.railroad.sensors and block_of(cell) in disputed
            ]
    for sensor in sorted(stock | ({false} if false else set())):
        if (
            not any(block_of(sensor) in c.pieces for c in table.chains.values())
            and block_of(sensor) not in disputed
        ):
            faults.append(
                Fault("property 8", f"the reading on {sensor} disputes nothing")
            )
    return faults


def property_9(
    case: Case,
    state: State,
    ended: Mapping[str, Route],
    joins: Collection[str] = (),
    truthful: bool = False,
) -> list[Fault]:
    """A request ends by arrival at the first of two readings: the last
    block's entry sensor reads `clear` after the nose came in, or its far
    sensor reads `occupied`. Not before: each request in `ended` ended with
    its train's nose come into the last block, not `elsewhere`, and its head
    on that far sensor or the whole train beyond that entry sensor. The
    other ways a request ends are not arrival: the request of each train in
    `joins`, whose last move ended, is still under way with its join, which
    ends at "joined". With `truthful`, nothing but trains on a sensor: no
    request is under way past either reading, but that of a train placed
    outside the person's word or `past_left`, of one `elsewhere`, whose nose
    has not come in, or one with a join."""
    table, steel, _, _ = state
    names = sorted(case.placed)
    faults: list[Fault] = []
    for train in joins:
        active = table.chains[train].active
        if active is None or active.join is None:
            faults.append(
                Fault(
                    "property 9", f"the request of {train} with a join ends by arrival"
                )
            )
    for train, route in ended.items():
        each = steel[names.index(train)]
        if each.elsewhere:
            faults.append(
                Fault(
                    "property 9",
                    f"the request of {train} ends with its nose not come into "
                    f"{route.arrival_block}",
                )
            )
        elif not _arrived(case.railroad, route, each):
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
        if each.removed or each.outside or each.past_left or each.elsewhere:
            continue
        active = table.chains[train].active
        if active is None or active.join is not None:
            continue
        last = active.route.arrival_block
        into = entry(case.railroad, last, active.route.transits[-1])
        head = each.stretch[-1]
        inside = case.railroad.inside(head, last)
        came = into not in each.unseen
        if head == opposite_end(into) or (inside and came and into not in covered):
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
    route of its request. Nothing is kept for a train taken off."""
    table, steel, _, _ = state
    faults: list[Fault] = []
    for train, each in zip(sorted(case.placed), steel):
        if each.removed:
            if train in table.chains:
                faults.append(
                    Fault("property 12", f"{train} is taken off, its track kept")
                )
            continue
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


def checked(case: Case, state: State, switch: str = "") -> list[Fault]:
    """What the state breaks. Properties 3 and 9 hold with every reading
    received and nothing but trains on a sensor: they are checked only
    without the false reading and with no stock on a sensor."""
    faults = [
        *collision(case, state),
        *property_1(case, state),
        *property_2(case.railroad, state),
        *property_8(case, state, switch),
        *property_12(case, state),
        *difference_12(case, state),
    ]
    if switch != FALSE_READING and not _stock(case, state[1]):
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


def searched(case: Case, switch: str, stop_at: Collection[str] = ()) -> Searched:
    """Every state reachable from the case's placements, breadth first, with
    every fault found on the way, so the first comes with the shortest
    sequence of steps that reaches it. A state with a fault is gone on from
    like any other, so one fault does not hide another behind it, but for a
    state where two trains cover one cell. The search ends at the first
    fault of a check named in `stop_at`. With an unknown sensor, properties
    3, 8 and 9 are left out: GOALS.md lets a failure break them."""

    def judged(faults: list[Fault]) -> list[Fault]:
        if switch != UNKNOWN:
            return faults
        return [fault for fault in faults if fault.check not in UNKNOWN_BREAKS]

    start, faults = placed(case)
    faults = judged([*faults, *checked(case, start, switch)])
    assert not faults, faults
    parent: dict[State, tuple[State, str] | None] = {start: None}
    found: list[Found] = []
    queue = deque([start])
    while queue:
        state = queue.popleft()
        for label, new, faults in steps(case, state, switch):
            if new not in parent:
                parent[new] = (state, label)
                faults = [*faults, *checked(case, new, switch)]
                if not any(fault.check == "collision" for fault in faults):
                    queue.append(new)
            faults = judged(faults)
            found += [Found(fault, state, label, new) for fault in faults]
            if any(fault.check in stop_at for fault in faults):
                return Searched(len(parent), found, parent)
    return Searched(len(parent), found, parent)


@cache
def search(name: str, switch: str = "") -> Searched:
    """`searched` for a case of `CASES`, kept, with the switch named on, or
    none."""
    return searched(CASES[name], switch)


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
    the search of the same case without the false reading, the block each
    train was last placed in left out of the comparison (`_unplaced`). What
    can follow is every step of `steps`, and a train placed again
    (`_placed_again`). With them, the faults of every step on the way, each
    state checked as `searched` checks it with the false reading among the
    steps."""
    visited = {_unplaced(state) for state in truthful.parent}
    before: dict[State, list[State]] = {}
    seen = set(settled(found))
    back: list[State] = []
    faults: list[Found] = []
    queue = deque(settled(found))
    while queue:
        state = queue.popleft()
        if _unplaced(state) in visited:
            back.append(state)
            continue
        for label, new, stepped in (*steps(case, state), *_placed_again(case, state)):
            before.setdefault(new, []).append(state)
            if new not in seen:
                seen.add(new)
                stepped = [*stepped, *checked(case, new, FALSE_READING)]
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


def _unplaced(state: State) -> tuple[Table, tuple[Steel, ...]]:
    """The table and the steel of `state`, with no block a train was last
    placed in."""
    return state[0], tuple(replace(each, placed_in="") for each in state[1])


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
    "a join, two short trains": Case(
        LOOP,
        {"s": SHORT, "t": SHORT},
        {
            "s": _steel("stub.2", facing="stub.B"),
            "t": _steel("up.2", facing="up.B"),
        },
    ),
    "a split, a long train": Case(
        LOOP,
        {"l": LONG, "l cars": (0, 0)},
        {
            "l": _steel("up.A", "up.1", "up.2", "up.3", facing="up.B"),
            "l cars": Steel((), (), "", removed=True),
        },
        frozenset({"l cars"}),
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
        pytest.param("a short and a long train", 48694, marks=pytest.mark.daily),
        pytest.param("two short trains", 87050, marks=pytest.mark.daily),
        pytest.param("two long trains", 25571, marks=pytest.mark.daily),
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


@pytest.mark.parametrize(
    ("name", "switch", "visited"),
    [
        pytest.param("one short train", UNKNOWN, 54440, marks=pytest.mark.daily),
        pytest.param(
            "one train longer than one block",
            UNKNOWN,
            95329,
            marks=pytest.mark.by_hand,
        ),
        pytest.param("one short train", CANCEL, 35105, marks=pytest.mark.daily),
        pytest.param(
            "one train longer than one block", CANCEL, 29171, marks=pytest.mark.daily
        ),
        pytest.param("one short train", REMOVAL, 84280, marks=pytest.mark.daily),
        pytest.param(
            "one train longer than one block", REMOVAL, 34251, marks=pytest.mark.daily
        ),
        pytest.param("one short train", RESTART, 34272, marks=pytest.mark.daily),
        pytest.param(
            "one train longer than one block", RESTART, 65313, marks=pytest.mark.daily
        ),
        pytest.param("a join, two short trains", JOIN, 107873, marks=pytest.mark.daily),
        ("a split, a long train", SPLIT, 4680),
        *(
            pytest.param("two short trains", switch, None, marks=pytest.mark.by_hand)
            for switch in (UNKNOWN, CANCEL, REMOVAL, RESTART)
        ),
    ],
)
def test_no_step_of_a_switch_breaks_a_property(
    name: str, switch: str, visited: int | None
) -> None:
    """One switch on: no fault, and the count of states visited. A case run
    by hand that has not been run has no count yet (None)."""
    found = search(name, switch)

    assert not found.faults, found.told(found.faults[0])
    assert visited is None or found.visited == visited


def test_a_train_placed_with_its_head_on_the_next_block_s_sensor_disputes_it() -> None:
    """Difference 12, at the placement."""
    (table, _, _, _), _ = placed(
        CASES["a train placed with its head on the next block's sensor"]
    )

    assert rules.disputed(table) == {"down"}
    assert table.chains["l"].pieces == ("up",)


# -- the deletion tests -------------------------------------------------------------

CHECKS = frozenset(
    {
        "collision",
        "requirement",
        "property 1",
        "property 2",
        "property 3",
        "property 5",
        "property 6",
        "property 7",
        "property 8",
        "property 9",
        "property 10",
        "property 12",
        "difference 12",
    }
)

_rule_1_open = rules.rule_1_open
_rule_7_cancel = rules.rule_7_cancel
_rule_8_placement = rules.rule_8_placement
_rule_9_nose = rules.rule_9_nose


def _open_but_for_its_own(table: Table, train: str, piece: str) -> Refused | None:
    """Rule 1 for the train's own track alone."""
    return _rule_1_open(
        replace(table, chains={train: table.chains[train]}), train, piece
    )


def _open_but_for_others(table: Table, train: str, piece: str) -> Refused | None:
    """Rule 1 for the other trains' track alone."""
    others = {other: c for other, c in table.chains.items() if other != train}
    return _rule_1_open(replace(table, chains=others), train, piece)


def _keeps_all(chain: Chain) -> tuple[Chain, tuple[str, ...]]:
    """A cancel that opens nothing."""
    return chain, ()


def _opens_the_last_move(chain: Chain) -> tuple[Chain, tuple[str, ...]]:
    """A cancel that also opens the transit and block of the last move told,
    as a move taken back opens them, whatever `layout` does."""
    at = last_block(chain)
    if at < 2:
        return _rule_7_cancel(chain)
    stays = replace(
        chain, pieces=chain.pieces[: at - 1], sensors=chain.sensors[:at], told=at - 1
    )
    return stays, chain.pieces[at - 1 :]


def _any_ahead(chain: Chain, sensor: str, now: Mapping[str, bool]) -> int | None:
    """Any `occupied` sensor on the kept track ahead of where the nose was
    last shown shows it, in or out of order."""
    end = len(chain.sensors) - (not is_block(chain.pieces[-1]))
    return next(
        (i for i in range(chain.reached + 1, end) if chain.sensors[i] == sensor), None
    )


def _on_kept_track(chain: Chain, sensor: str, now: Mapping[str, bool]) -> int | None:
    """Rule 9 on the track kept for the train, told or not."""
    return _rule_9_nose(replace(chain, told=len(chain.pieces)), sensor, now)


def _voids_nothing(chain: Chain, readings: Mapping[str, bool]) -> Chain:
    """What was shown of the nose stands."""
    return replace(chain, placed=False)


def _opens_nothing(chain: Chain, i: int) -> tuple[Chain, tuple[str, ...]]:
    return chain, ()


def _keeps_no_split(table: Table, results: list[Result]) -> tuple[Table, list[Result]]:
    """The marked block opens, and the cars stand in it, kept for no train."""
    return table, results


def _true(*_: object) -> bool:
    return True


def _false(*_: object) -> bool:
    return False


def _none(*_: object) -> None:
    return None


def _gives_nothing_back(
    layout: Layout, chain: Chain | None, block: str | None, facing: str | None = None
) -> tuple[Chain | None, tuple[str, ...]]:
    """A removal opens nothing, and the train keeps what was kept for it."""
    if block is None:
        return chain, ()
    return _rule_8_placement(layout, chain, block, facing)


def _hands_on_nothing(layout: Layout, chain: Chain) -> Chain:
    """The block of a join's last move opens with the standing train."""
    return chain


def _tells_no_join(chain: Chain, join: rules.Join) -> Chain:
    """The train is told nothing, and its readings are not explained."""
    return chain


def _no_sensors(*_: object) -> frozenset[str]:
    return frozenset()


@pytest.mark.parametrize(
    ("function", "replacement", "name", "switch", "left_out", "expected"),
    [
        pytest.param(
            "rule_1_open",
            _open_but_for_its_own,
            "two short trains",
            "",
            (),
            {"property 2"},
            id="rule 1, another train's piece",
        ),
        pytest.param(
            "rule_1_open",
            _open_but_for_others,
            "one short train",
            CANCEL,
            (),
            {"property 2", "property 6"},
            id="rule 1, the train's own piece and a conflict",
        ),
        pytest.param(
            "rule_3_set",
            _true,
            "one short train",
            "",
            (),
            {"property 6"},
            id="rule 3",
        ),
        pytest.param(
            "rule_5_may_be_told",
            _true,
            "one short train",
            UNKNOWN,
            (),
            {"property 5"},
            id="rule 5",
        ),
        pytest.param(
            "rule_7_cancel",
            _keeps_all,
            "one short train",
            CANCEL,
            (),
            {"property 12"},
            id="rule 7, first sentence",
        ),
        pytest.param(
            "rule_7_cancel",
            _opens_the_last_move,
            "one short train",
            CANCEL,
            (),
            {"property 1"},
            id="rule 7, second sentence",
        ),
        pytest.param(
            "rule_8_placement",
            _gives_nothing_back,
            "one train longer than one block",
            REMOVAL,
            (),
            {"property 12"},
            id="rule 8",
        ),
        pytest.param(
            "rule_8_join",
            _hands_on_nothing,
            "a join, two short trains",
            JOIN,
            (),
            {"property 7"},
            id="rule 8 on a join",
        ),
        pytest.param(
            "rule_9_nose",
            _any_ahead,
            "one short train",
            FALSE_READING,
            (),
            {"property 1"},
            id="rule 9",
        ),
        pytest.param(
            "rule_9_nose",
            _on_kept_track,
            "one short train",
            FALSE_READING,
            (),
            {"property 1"},
            id="rule 9, told track",
        ),
        pytest.param(
            "rule_11_beyond",
            _false,
            "one train longer than one block",
            "",
            (),
            {"property 3"},
            id="rule 11",
        ),
        pytest.param(
            "rule_12_beyond_entry",
            _false,
            "one short train",
            "",
            (),
            {"property 3"},
            id="rule 12",
        ),
        pytest.param(
            "rule_13_open",
            _opens_nothing,
            "one short train",
            "",
            (),
            {"property 3"},
            id="rule 13",
        ),
        pytest.param(
            "rule_14_may_reverse",
            _none,
            "one short train",
            CANCEL,
            (),
            {"property 3"},
            id="rule 14",
        ),
        pytest.param(
            "rule_15_void",
            _voids_nothing,
            "one short train",
            "",
            (),
            {"property 8"},
            id="rule 15",
        ),
        pytest.param(
            "rule_16_under",
            _no_sensors,
            "one train longer than one block",
            "",
            (),
            {"property 3"},
            id="rule 16",
        ),
        pytest.param(
            "rule_17_join",
            _tells_no_join,
            "a join, two short trains",
            JOIN,
            ("property 7", "requirement"),
            {"property 1"},
            id="rule 17",
        ),
        pytest.param(
            "rule_18_split",
            _keeps_no_split,
            "a split, a long train",
            SPLIT,
            (),
            {"requirement"},
            id="rule 18",
        ),
        pytest.param(
            "rule_19_restart",
            _none,
            "one train longer than one block",
            RESTART,
            (),
            {"property 1"},
            id="rule 19",
        ),
        pytest.param(
            "rule_20_explained",
            _true,
            "one short train",
            FALSE_READING,
            (),
            {"property 8"},
            id="rule 20",
        ),
    ],
)
def test_a_rule_deleted_fails_the_property_rules_md_names(
    monkeypatch: pytest.MonkeyPatch,
    function: str,
    replacement: object,
    name: str,
    switch: str,
    left_out: tuple[str, ...],
    expected: set[str],
) -> None:
    """One function of `rules` replaced by one that lets everything through,
    or shows nothing, as the rule's deletion means. The search with the
    switch on stops at the first fault of a check not `left_out`, and the
    faults of that step include the property RULES.md names."""
    monkeypatch.setattr(rules, function, replacement)
    stop_at = CHECKS - set(left_out)

    found = searched(CASES[name], switch, stop_at)

    first = [each for each in found.faults if each.fault.check in stop_at]
    assert first, f"no fault in {found.visited} states"
    assert expected <= {each.fault.check for each in first}, found.told(first[0])


def _launched(name: str, label: str) -> State:
    """The state a case's placements step to by the step `label`."""
    case = CASES[name]
    start, _ = placed(case)
    return next(new for step, new, _ in steps(case, start) if step == label)


@pytest.mark.daily
def test_stock_left_after_a_removal_disputes_its_block() -> None:
    """With the switch for a removal on, a state is reached where stock
    stands on a sensor after the removal, and its block is disputed."""
    found = search("one train longer than one block", REMOVAL)

    assert any(
        (stock := _stock(CASES["one train longer than one block"], steel))
        and {block_of(sensor) for sensor in stock} <= rules.disputed(table)
        for table, steel, _, _ in found.parent
    )


@pytest.mark.daily
def test_a_train_runs_into_a_block_it_was_told_into_before_a_restart() -> None:
    """With the switch for a restart on: the train is told into `up`, the
    dispatcher restarts, the move is not taken back, and the train runs
    into `up`, which is kept for it."""
    case = CASES["one short train"]
    state, _ = placed(case)
    run = [
        "s launched stub-up",
        "the dispatcher restarts",
        "s head onto stub.3",
        "s tail off stub.2",
        "s head onto stub.B",
        "s tail off stub.3",
        "s head onto stub.b",
        "s tail off stub.B",
        "s head onto points.to_up",
        "s tail off stub.b",
        "s head onto up.a",
        "s tail off points.to_up",
        "s head onto up.A",
    ]
    for label in run:
        state = next(
            new for step, new, _ in steps(case, state, RESTART) if step == label
        )

    assert state in search("one short train", RESTART).parent
    assert state[1][0].stretch[-1] == "up.A"
    assert "up" in state[0].chains["s"].pieces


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


@pytest.mark.daily
@pytest.mark.parametrize(
    ("name", "visited"),
    [("one short train", 29009), ("one long train", 12087)],
)
def test_no_false_reading_breaks_a_property(name: str, visited: int) -> None:
    """The false reading among the steps, once in a run, on every sensor at
    every state but the sensor a nose is due at next on told track: no fault,
    and the count of states visited."""
    found = search(name, FALSE_READING)

    assert not found.faults, found.told(found.faults[0])
    assert found.visited == visited


@pytest.mark.daily
@pytest.mark.parametrize("name", ["one short train", "one long train"])
def test_a_false_reading_changes_nothing_for_good(name: str) -> None:
    """The closing check: from every state with no false reading outstanding
    and no request under way, running on with every sensor truthful leads to
    a state the search without the false reading visits, but for the block a
    train was last placed in. A train held in a disputed block may be placed
    again on the way, and no step on the way has a fault."""
    found = search(name, FALSE_READING)

    left, faults = lasting(CASES[name], search(name), found)

    assert settled(found)
    assert not left, "\n".join(found.reached(left[0]))
    assert not faults, f"{faults[0].fault}\n{faults[0].step}"
