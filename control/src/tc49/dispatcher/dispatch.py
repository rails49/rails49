"""Dispatcher: admission, the request list, routing and the grant sweep, on
the rules' module (`rules.py`).

Fully asynchronous at the bus boundary (SYSTEM.md, dispatcher footprint):
requests arrive as events, every fate is announced as an event, and the
request id is both correlation and idempotency key. The dispatcher grants on
the events that arrive (ADR-0047): a sensor reading is applied where it
lands, and a sweep — one grant pass over the active trains and the whole
pending queue — runs wherever the table or the waiting set changes: a
request admitted, a reading opening track, the power coming back `on`, the
sensors not reporting changing, the transits whose points are set changing.
A train runs from one stopping place to the next: its route grows by one leg
at a time (`legs.py`), and a leg is given only where the finishing order the
dispatcher keeps allows it (`finishing.py`). What is kept for each train is
published at startup — from the last picture where the bus binding has kept
one across a restart, and from the placement the run was built with where it
has not (#123).

The dispatcher holds requests and the bus, and no rule. Each payload becomes
a call to one of the rules' module's transitions, and what the transition
returns is published in the order returned (`_take`).

It is also the sole payload authority (SYSTEM.md, dispatcher footprint):
anything at all may be published on a topic it declares, so admission reads a
payload rather than trusting one and never raises on what it finds — an
unreadable request is an answer where it can be addressed and a drop where
it cannot (ADR-0034). Who sent one is not asked and is nowhere to be read:
`tc49/dispatch/request_submitted` names the dispatcher that answers it, and a
second scheduler submitting alongside the first needs no change here
(BUS.md, rule 4).

The whole of what arrives is read that way (#260). Two filters: the requests
this app answers — `request_submitted`, `placement_wanted`,
`cancel_wanted`, `arrival_wanted`, `reorder_wanted` and `point_wanted`, from the ui, the scheduler, or a second scheduler introduced
later — and what
the layout interface observes, on a filter that also carries the `align` and
`move` commands, which name the layout and are passed by unread. Every leaf
goes through a reader in `lib.payload` and nothing subscripts a frame it has
not read. A sensor reading no train explains is named on `state/disputed`
and the rest keeps running (#1154).

Each telling at `caution` or `clear` is followed at once by
`tc49/layout/move` (#1664). It says in `last` whether the request ends with
that move (#1681). `layout` ends a move in a centered stop only where `last`
is true: a centered stop is for a train whose request ends in the block, and
a train whose route goes on takes the far stop in every block, whatever the
block's stop position, and waits for its way out at the far signal.

A request with `join` is a join (DISPATCH.md, *Requests*): `_to_launch` launches
it, `_last_moves` tells its last move and `_joined` ends it.
"""

import sys
import threading
from collections.abc import Callable, Collection, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field, replace

from bus.bus import Bus, Payload
from bus.inventory import DRAINING, OFF, ON, Refusal, split_device

from tc49.dispatcher.finishing import (
    Board,
    Order,
    finishing,
    giving,
    in_the_way,
    rule_6_told,
)
from tc49.dispatcher.legs import Leg, Spot, Trip, Ways, closed_to, stopping_places
from tc49.dispatcher.rules import (
    Active,
    Align,
    Chain,
    Disputed,
    Join,
    Kept,
    MoveEnded,
    Opened,
    Pictured,
    Placed,
    Refused,
    Removed,
    Result,
    Route,
    Table,
    Told,
    WithdrawWanted,
    aspects,
    broken,
    cancelled_joins,
    cancelling,
    claimed_transits,
    completing,
    crossing,
    disputed,
    extending,
    faced,
    free,
    granting,
    joined,
    joining,
    launching,
    marking,
    nose_in,
    not_reporting,
    picture,
    placing,
    reaching,
    reading,
    recorded_in,
    removing,
    restarting,
    rule_1_open,
    rule_5_may_be_told,
    set_listed,
    stuck,
    told_into,
    withdrawing,
)
from tc49.dispatcher.rules import moving as moving_now
from tc49.lib.cancellation import Reason as Cancellation
from tc49.lib.layout import (
    FACINGS,
    HEAD,
    REAR,
    Layout,
    Point,
    block_of,
    connected_end,
    end_letter,
    facing_ends,
    opposite_end,
    transit_ends,
)
from tc49.lib.payload import (
    Ordering,
    gesture,
    kept_allocation,
    kept_facing,
    kept_leading,
    listed_requests,
    overdue,
    placement,
    power,
    readable_id,
    requested_vias,
    said_short_blocks,
    set_transits,
    settled_reading,
    split_wanted,
    taken,
    unknown_sensors,
    wanted_point,
    wanted_power,
    wanted_reorder,
    withdrawal,
)
from tc49.lib.rejection import PlacementRefusal, Reason
from tc49.lib.roster import Roster

# The two state topics named in full, because each is read as well as
# written: the allocation by a dispatcher coming back up, and either by a
# test seeding the file a session comes up on.
ALLOCATION = "tc49/dispatch/state/allocation"
ASPECTS = "tc49/dispatch/state/aspects"
POWER = "tc49/layout/state/power"
UNKNOWN_SENSORS = "tc49/layout/state/unknown_sensors"
OVERDUE = "tc49/layout/state/overdue"
SET = "tc49/layout/state/set"
TAKEN = "tc49/layout/state/taken"
SETTINGS = "tc49/layout/state/settings"
SETTLED_SENSOR = "tc49/layout/state/settled/sensor"
FACING = "tc49/schedule/state/facing"
"""Read at "joined" alone, for the ends of the two trains that met."""
WITHDRAW_WANTED = "tc49/layout/withdraw_wanted"
"""Where the dispatcher asks `layout` to take a move back: at a cancel and a
restart (`rules.WithdrawWanted`)."""
POWER_WANTED = "tc49/layout/power_wanted"
"""Where a fault asks `layout` for a drain, as a person's press would
(ADR-0078)."""
UNFIT = "tc49/dispatch/state/unfit"
"""The trains the last rebuild under the same name took off the layout (#709).
The UI's run view reads it."""

GONE = "gone"
"""`unfit`'s `why` for a train whose block the new drawing lacks."""


@dataclass
class Request:
    id: str
    train: str
    # The end the train departs through, or a bare letter for a request the
    # scheduler chained by naming only the end. None while a request chained
    # by `after` waits for the one it follows to arrive (ADR-0080).
    depart: str | None
    arrivals: tuple[str, ...]  # surviving arrival ends
    phase: int  # sweeps run when admitted; the arrival-order key
    # The ends of each via, in route order, as admitted; () where it names none.
    vias: tuple[tuple[str, ...], ...] = ()
    # The latest `grant_refused` for it since its last grant, at a launch or
    # for its next move: on `state/allocation` as `refused`, so a page that
    # connects later is told why it waits (#1117).
    refused: Refused | None = None
    # The train's `priority_key` from the roster, taken at admission: where
    # the request goes in the list (ADR-0080), and the order its active train
    # is offered its next move and its second block in (`_by_priority`). The
    # default is the key of a train with no priority.
    priority: tuple[int, int] = (1, 0)
    # The id of the train's request this one follows, which it starts where
    # that one ends (ADR-0080).
    after: str | None = None
    # The train a join names, which stands in the block of every arrival end.
    # The train's route runs to the block before.
    join: str | None = None
    # The blocks its `dest` and `via` name, those of pruned ends included:
    # its train is routed over them whatever its kind.
    named: frozenset[str] = frozenset()
    # Where its train is on its trip at the end of its route so far, once it
    # has started.
    spot: Spot | None = None
    # What its legs depend on, fixed when it starts, so that it finishes as it
    # began.
    trip: Trip | None = None


def resolve_departure(depart: str, origin: str) -> str:
    """A bare end letter (chained request) resolves against the origin."""
    return depart if "." in depart else f"{origin}.{depart}"


def departs_elsewhere(depart: str | None, expected: str | None) -> bool:
    """Whether a stated departure block disagrees with the block the train
    departs from. A bare end letter states no block and so cannot disagree,
    nor can a request chained by `after`, which states no end at all, and
    neither can anything while an earlier pending request leaves that
    block a future dispatcher choice (`expected` is None). Admission and the
    launch stage both ask it, of the origin each by then has, so one rule
    serves both (#146)."""
    if depart is None or "." not in depart or expected is None:
        return False
    return block_of(depart) != expected


def emptied_reason(pruned: Sequence[Mapping[str, object]]) -> Reason:
    """The rejection for a request whose arrival ends, or the ends of one of
    its vias, `pruned` left none of, before reachability is asked."""
    if any(p["reason"] == Reason.NO_FIT for p in pruned):
        return Reason.NO_FIT
    return Reason.NO_ENTRY


@dataclass
class State:
    """The dispatcher's state: the rules' table and what else it reads."""

    layout: Layout
    # train -> its length, over the railroad's roster. Being in it is what
    # makes a train known, which is separate from being placed — a request
    # naming a train that is not here is answered `unknown_train`, and one
    # naming a train that is here and has no track kept is answered
    # `no_origin` (ADR-0039).
    roster: dict[str, int]
    table: Table
    # `on`, `draining` or `off`: what the layout last said about the one
    # switch a person turns (ADR-0078). The dispatcher routes, grants and
    # keeps track only while it reads `on`; `draining` and `off` commit
    # nothing, and requests wait. Not an emergency stop for what is already
    # told — a move already sent is not retractable and runs to its sensor
    # whatever the power — so it gates the sweep's grant pass and the aspects,
    # and admission goes on. The dispatcher hands it to `rules.aspects`.
    #
    # `off` until the layout says otherwise, because the railroad comes up
    # `off` and nothing is routed over rails nobody has heard from.
    power: str = OFF
    # The trains `layout` last listed on `state/overdue`: stopped for not
    # arriving within the allowance (#1191). No row means none.
    # `rules.moving` is its only reader.
    overdue: frozenset[str] = frozenset()
    # The trains `layout` last named on `state/taken`: held by a throttle
    # (#1187). No row means none. `rules.moving` reads it: a held train is not
    # left out for both its sensors being unknown, since `layout` stops such a
    # train only where no throttle holds it.
    held: frozenset[str] = frozenset()
    # Whether `layout` last said the railroad's settings let a route end in or
    # pass through a block shorter than the train (`state/settings`, #1287).
    # Routing and admission read it; placing and restoring do not, since a
    # placed or restored train keeps only its block and a tail over points
    # would be unprotected. `False` until a row says otherwise, so a railroad
    # just loaded routes on fit until its own row is heard.
    short_blocks: bool = False
    # The trains a listed join names: written by the grant pass before it
    # offers the first move. None of them is granted a move, and each stands
    # for good in the finishing order.
    named_by_join: frozenset[str] = frozenset()


def effective_departure(origin: str, depart: str, remembered: str | None) -> str | None:
    """The end to route from out of `origin`, for a request that states
    `depart`. A stated end in another block is replaced by `remembered`, the
    end the train's last route leaves it facing (`Chain.departure`), or gives
    None where `remembered` is None or is not in `origin` either: the request
    is rejected `wrong_origin`."""
    if not departs_elsewhere(depart, origin):
        return resolve_departure(depart, origin)
    if remembered is None or block_of(remembered) != origin:
        return None
    return remembered


def _aligned(point: Point) -> Payload:
    """A point as `tc49/layout/align` lists it: its address, the position the
    way needs and whether the address reports (ADR-0097)."""
    return {"addr": point.addr, "position": point.position, "reported": point.reported}


def allocation(
    table: Table,
    requests: Sequence[Request],
    expected: Mapping[str, list[str]] | None = None,
) -> Payload:
    """The run's picture: where every train stands and which of them are
    crossing a transit, the track kept for each train and how far it was
    told (`rules.picture`), every request still alive — carrying the route a
    started one is running and the index in it of the block its train is
    recorded in (`standing`), why one waits where it was last refused, and
    whether a join's last move is told — and the trains marked split.
    `expected` is request id to the pieces after its route, for each started
    request whose route does not end at its destination.

    A projection of the table and the request list, published beside it as
    `aspects` is (ADR-0032). Everything a joining client draws is here,
    because the events that built it were published before it connected and
    an event topic is never replayed. The requests are in list order, the
    order the dispatcher serves them (ADR-0080), and the maps sorted, so the
    picture is a function of the state and not of a dict's insertion history.
    """
    pictured = picture(table)
    started: dict[str, dict[str, object]] = pictured.pop("requests")
    return {
        **pictured,
        "requests": [
            {
                "id": request.id,
                "train": request.train,
                "depart": request.depart,
                "dest": list(request.arrivals),
                "via": [list(via) for via in request.vias],
                **({} if request.after is None else {"after": request.after}),
                **({} if request.join is None else {"join": request.join}),
                **started.get(request.id, {}),
                **(
                    {}
                    if expected is None or request.id not in expected
                    else {"expected": expected[request.id]}
                ),
                **(
                    {}
                    if request.refused is None
                    else {
                        "refused": {
                            "reason": request.refused.reason,
                            "obstacles": request.refused.obstacles,
                        }
                    }
                ),
            }
            for request in requests
        ],
    }


def disputes(blocks: AbstractSet[str]) -> Payload:
    """The blocks with a sensor whose `occupied` reading no train explains
    (`rules.disputed`, rule 20). Either of a block's sensors is enough. A
    reading is judged for as long as it stands, so a block stays on the list
    until that sensor reads `clear`, a train is placed in the block, or what
    the train has shown explains the reading. It can be a block a train is in.

    Track kept ahead explains nothing past where the train's nose was
    last shown. A hand can put a locomotive on a block kept for a train on
    its way, so the block is named, and nothing is told into it, the
    train's own move included.

    A clear reading disputes nothing. A short train stands between its
    block's two sensors and both read clear, so the reading says nothing about
    where the train is, and it is told as any other.

    On power-up the detectors assert straight away — anonymously, so no
    reading names a train — at exactly the moment the placement is least
    trustworthy: it is where the last session *believed* the railroad was,
    and the steel has stood unwatched since (GLOSSARY.md, recovery). Naming
    the blocks turns walking the whole railroad into checking a handful. It
    resolves nothing: the check points, and a person ends every entry with
    a `placement_wanted`, or the block's sensors read clear.

    At every power value (#1154): a hand or a throttle can make one with
    the power on, the others run, and the person has to be told while they do.

    Only sensors that have reported take part: one the layout has said
    nothing about is unknown, and its block is not on the list for it.
    """
    return {"blocks": sorted(blocks)}


@dataclass(frozen=True)
class Adopted:
    """What a restart takes from the last picture (`restored`)."""

    # train -> the block it comes up in, its kept track and how far it was
    # told, in the order the trains come up
    pictured: dict[str, Pictured]
    # train -> (the block the picture stood it in, `GONE`): the pictured
    # trains whose block the drawing lacks and nothing else placed, which
    # come up off the layout (#709)
    unfit: dict[str, tuple[str, str]] = field(
        default_factory=dict[str, tuple[str, str]]
    )
    # train -> the block it is marked split in: the trains marked split that
    # come up in the block the picture stood them in
    split: dict[str, str] = field(default_factory=dict[str, str])


def restored(
    picture: object, layout: Layout, roster: Roster, cold: dict[str, str]
) -> Adopted:
    """Where each train comes up, off the last picture the bus kept across a
    restart, or the run's own `cold` placement where there is none (#123).

    The picture is read, in `lib.payload` where every payload is read: a
    value waiting on a broker that outlived the app is a payload like any
    other, and rule 4 does not exempt the moment one is read at construction
    (#278). A value that states no picture leaves this exactly where an
    absent one does — every train on its cold placement, keeping its block
    alone, the queue empty — because refusing to start recovers nothing and
    tells a person less than starting cold does. It is the same case and not
    a new one.

    Adoption is selective: `trains`, `kept` and `split` are taken, and
    `requests` left behind. Each train comes up with the track the picture
    kept for it and how far it was told, which the rules' restart takes
    (`rules.restarting`, rule 19), its block alone where the picture keeps it
    nothing; the queue comes back empty, and no request id resumes
    (ADR-0033). Stock stays the roster's, so the picture's word for a
    train it does not carry is dropped, and a train the picture does not name
    falls back to its cold placement.

    The picture's word is taken only where the block still exists. A
    picture is kept through a rebuild of the railroad under the same name
    (ADR-0071), and the drawing it was taken against may since have lost the
    block. Its length is not judged, as a placement's is not (#1597): a train
    the picture stood in a block shorter than it comes up there. A train
    whose block is gone is treated as one the picture does not name, so a run
    an operator drives — which has no cold placement — brings it up off the
    layout. Such a train is returned in `unfit` with the block it stood in
    and `GONE`, for a person to come and place (#709); one its cold placement
    stood somewhere else is not.

    It is taken per train (#164), so only the trains in a collision pay
    for one. A contested block goes to the train with fewer answers: one
    the picture does not name has only the document to stand on, while one it
    does name still has its own starting block. A train both of whose answers
    are taken is placed by neither and comes up off the layout (ADR-0039);
    nothing is resolved automatically, and #153 points a person at what is
    left. A train that did not keep its restored position loses its kept
    track and its split mark with it: both belong to the block the picture
    stood it in, and neither says anything about the block the document put
    the train in.
    """
    stated = kept_allocation(picture)
    named = stated.trains if stated is not None else {}
    misfit = {
        train: (at, GONE)
        for train, at in named.items()
        if train in roster.trains and at not in layout.blocks
    }
    pictured = {
        train: at
        for train, at in named.items()
        if train in roster.trains and train not in misfit
    }
    settled: dict[str, str] = {}

    def place(train: str, block: str) -> None:
        if block not in settled.values():
            settled[train] = block

    for train, at in cold.items():  # named by no picture: the document
        if train not in pictured:
            place(train, at)
    for train, at in pictured.items():  # the picture's word, where it is free
        place(train, at)
    for train in pictured:  # pushed off it: the document, or nowhere
        if train not in settled and train in cold:
            place(train, cold[train])
    # Back into one stated order, whatever order they were settled in: the
    # trains come up one at a time from this. The document's trains first,
    # then whatever else the picture placed, so a railroad a document
    # describes reads as it always did.
    order = list(cold) + [train for train in pictured if train not in cold]
    standing = {train: settled[train] for train in order if train in settled}
    kept = {train for train, at in pictured.items() if standing.get(train) == at}
    tracks = stated.kept if stated is not None else {}
    up: dict[str, Pictured] = {}
    for train, block in standing.items():
        track = tracks.get(train) if train in kept else None
        if track is None or block not in track.pieces:
            up[train] = Pictured(block, (block,), 1)
        else:
            up[train] = Pictured(block, track.pieces, track.told)
    return Adopted(
        up,
        {train: misfit[train] for train in sorted(misfit) if train not in standing},
        (
            {train: standing[train] for train in sorted(stated.split & kept)}
            if stated is not None
            else {}
        ),
    )


@dataclass
class Submission:
    """A payload read as the request it claims to be: the fields of
    `request_submitted` with the shapes the inventory promises (BUS.md).
    Read rather than trusted, in `lib.payload`'s terms.
    """

    id: str
    train: str
    depart: str | None
    dest: tuple[str, ...]
    after: str | None = None
    vias: tuple[tuple[str, ...], ...] = ()
    join: str | None = None

    @property
    def named(self) -> frozenset[str]:
        """The blocks of its arrival ends and via ends."""
        return frozenset(
            block_of(end) for ends in (self.dest, *self.vias) for end in ends
        )


def submission(payload: Payload, rid: str) -> Submission | None:
    """The request the payload states, or None where it states none —
    `malformed`, the one structural reason.

    A request is a gesture with an id and a departure end (ADR-0036), so the
    gesture is read where the scheduler reads one and the departure end,
    which only a request carries, is read here. A request with `after` states
    no end: its `depart` is `null`, the end being the dispatcher's once the
    request it follows has arrived (ADR-0080). An `after` that is not a
    non-empty id, or that comes with a stated end, states no request, and so
    does a `via` that `requested_vias` cannot read, and a `join` that is not
    a non-empty train name."""
    wanted = gesture(payload)
    vias = requested_vias(payload)
    if wanted is None or vias is None:
        return None
    depart = payload.get("depart")
    after = payload.get("after")
    join = wanted.join
    if after is not None:
        if not isinstance(after, str) or not after or depart is not None:
            return None
        return Submission(rid, wanted.train, None, wanted.arrivals, after, vias, join)
    if not isinstance(depart, str):
        return None
    return Submission(rid, wanted.train, depart, wanted.arrivals, vias=vias, join=join)


class Dispatcher:
    def __init__(
        self,
        bus: Bus,
        layout: Layout,
        roster: Roster,
        placement: dict[str, str],
        reread: Callable[[], Roster | None] | None = None,
        add_train: Callable[[str, Callable[[], bool]], None] | None = None,
        join: Callable[[str, str, str, str], bool] | None = None,
    ) -> None:
        """The railroad's `roster` is the stock: every train it owns, whether
        anything places it or not. `placement` is train to block, and it is
        the whole of what a run can be *built* standing somewhere — the
        harness's batch loop, which is built from a scenario document
        (`bench/runner.py`). A run an operator drives passes none: its trains
        arrive by gesture, and a train nothing places comes up off the
        layout — known, standing nowhere, and waiting for a person to put it
        somewhere (ADR-0039).

        `reread` reads the railroad's roster again, once and without waiting
        on a store that does not answer, and is None where it cannot be read
        (ADR-0092, decision 1). A placement naming a train this dispatcher was
        not built with asks it, because a train made in the stock view after
        the last build is on the store's roster and nowhere else. The bench
        passes none: its stock is the scenario's and nothing changes it.

        `add_train` asks the store to add a train with no cars to the
        railroad's roster, for a split (`_take`), while the predicate it is
        handed holds. It may wait on a store that does not answer, so it runs
        on a thread of its own. None asks nothing, which is the bench's.

        `join` asks the store to join a train into another at "joined", once
        and without waiting on a store that does not answer, and answers
        whether it did (`_joined`). It is handed the joining train, the
        train joined, and the end of each that met the other. None joins
        nothing, which is the bench's: "joined" then changes nothing.

        Where the bus holds a kept `state/allocation` row, each request it
        lists is cancelled `revoked`, in the row's order; then each train comes
        up on the track it kept for it (`restored`) and each move it was told
        is asked back, before the opening rows: a restart adopts no request,
        and the first allocation row lists none (#1528).
        """
        self._bus = bus
        self._reread = reread
        self._add_train = add_train
        # The trains a split made whose store add is still wanted.
        self._adds: set[str] = set()
        self._join = join
        # The last `state/facing` row, read at "joined" alone (`_met`).
        self._facing: Payload = {}
        # The last picture, where the bus binding held one across a restart:
        # the dispatcher's own state topic, found waiting exactly as it would
        # be against a broker that outlived the app (#123). Read here rather
        # than through `subscribe`, because placement has to be settled before
        # the kept track below is published, and a subscription delivers
        # at the drain. Being read rather than subscripted is `restored`'s,
        # and what is left here is whether there is a value at all (#278).
        picture = bus.last_values.get(ALLOCATION, {})
        adopted = restored(picture, layout, roster, placement)
        self._priority = {
            name: train.priority_key for name, train in roster.trains.items()
        }
        # train -> its kind, None for a train that lists no cars: such a
        # train keeps a block and gets no request.
        self._kinds = {name: train.kind for name, train in roster.trains.items()}
        longest = layout.max_train_length or max(roster.lengths().values(), default=0)
        self._ways = Ways(layout, stopping_places(layout, longest))
        # The last finishing order. The trains it covers are those going.
        self._order: Order = ()
        # The stamps held against the state topics this app consumes, which
        # are `state/power`, `state/unknown_sensors`, `state/overdue`,
        # `state/set` and `state/taken` (#240). Two power
        # values delivered backwards would otherwise leave the dispatcher
        # believing the track is dead while it is live, or the other way about,
        # with nothing to notice.
        self._ordering = Ordering()
        # The settled levels and the sensors not reporting the bus holds, for
        # the restart below: rule 19 voids what was shown of each nose by
        # rules 15 and 16, which read them. Through the ordering, so the
        # replay of the same value is no change.
        readings: dict[str, bool] = {}
        for topic, payload in list(bus.last_values.items()):
            device = split_device(topic)
            if device is None or device[0] != SETTLED_SENSOR:
                continue
            level = settled_reading(payload)
            if level is not None and self._ordering.accepts(topic, payload):
                readings[level[0]] = level[1]
        listed = frozenset[str]()
        stated = bus.last_values.get(UNKNOWN_SENSORS)
        if stated is not None and self._ordering.accepts(UNKNOWN_SENSORS, stated):
            listed = unknown_sensors(stated) or frozenset()
        self._state = State(
            layout,
            roster.lengths(),
            Table(
                layout,
                readings=readings,
                unknown_sensors=listed,
                split=adopted.split,
                names=frozenset(roster.trains),
            ),
            # The railroad comes up `off` (`State.power`), restored or cold,
            # so nothing is routed until a person turns the power on
            # (ADR-0078): a restored picture is wherever the last session
            # left the steel, and the person turning it on is the one who has
            # looked.
        )
        # Before the opening rows and not after. Over a broker a publish is
        # asynchronous where a subscribe waits for the broker to acknowledge,
        # so publishing first opens a window a round trip wide in which a
        # gesture addressed to this app is lost — `state/moving` is what a
        # client waits for to know the dispatcher is up, and a gesture is an event
        # that nothing replays. In one process the window had no width and the
        # order did not show. Safe here because `_on_dispatch` already ignores
        # this app's own announcements coming back past it, and nothing on
        # `tc49/layout/#` is published from this constructor at all.
        bus.subscribe("tc49/layout/#", self._on_layout)
        bus.subscribe("tc49/dispatch/#", self._on_dispatch)
        bus.subscribe(FACING, self._on_facing)
        # Every request still alive, waiting or started, in the order the
        # dispatcher serves them (ADR-0080). A restart loses it.
        self._requests: list[Request] = []
        self._seen_ids: set[str] = set()
        # id -> (train, the end it leaves its follower departing by): each
        # request that has ended, so one chained after it is settled however
        # late it arrives. The end is None where it was rejected, ended by a
        # placement or a removal, or cancelled while it waited.
        self._finished: dict[str, tuple[str, str | None]] = {}
        self._phases = 0  # sweeps run; stamps admissions for grant order
        self._aspects: dict[str, str] = {}  # last published, so only changes go
        self._allocation: Payload = {}  # likewise: the picture, when it moves
        self._disputed: Payload = {}  # and what the detectors dispute
        # The tellings of the grant pass under way, held until its end, or
        # None outside it (`_grant`).
        self._tellings: list[Told] | None = None
        # The trains the rebuild left off, until a person places each one.
        self._unfit = dict(adopted.unfit)
        # Before the trains come up, so a train that comes up placed has no
        # request left (ADR-0049). Kept so a request chained after one of
        # them is cancelled too.
        for rid, train in (listed_requests(picture) or {}).items():
            self._publish(
                "request_cancelled", {"id": rid, "reason": Cancellation.REVOKED}
            )
            self._finished[rid] = (train, None)
        self._take(restarting(self._state.table, adopted.pictured))
        # The power, where the bus already holds a value of it: read here for
        # the reason the picture is, so a railroad that is already on routes
        # what is admitted from the first event rather than from the drain
        # that delivers the subscription. Through the ordering, so the
        # replay of the same value is no change. A bus holding none leaves
        # the railroad `off` (`State.power`).
        stated = bus.last_values.get(POWER)
        if stated is not None and self._ordering.accepts(POWER, stated):
            self._state.power = power(stated)
        # And the trains stopped for not arriving, so the first `moving` leaves
        # them out.
        stated = bus.last_values.get(OVERDUE)
        if stated is not None and self._ordering.accepts(OVERDUE, stated):
            self._state.overdue = overdue(stated) or frozenset()
        # And the transits whose points are set, so the first sweep grants
        # over them and shows their aspects.
        stated = bus.last_values.get(SET)
        if stated is not None and self._ordering.accepts(SET, stated):
            self._take(
                set_listed(self._state.table, set_transits(stated) or frozenset())
            )
        # And the trains a throttle holds, so the first `moving` counts them.
        stated = bus.last_values.get(TAKEN)
        if stated is not None and self._ordering.accepts(TAKEN, stated):
            self._state.held = frozenset(taken(stated))
        # And whether a route may use a block shorter than the train, so the
        # first request is admitted and launched under the railroad's own
        # settings. No sweep: the opening rows below follow it.
        stated = bus.last_values.get(SETTINGS)
        if stated is not None and self._ordering.accepts(SETTINGS, stated):
            self._on_settings(stated)
        # The last `state/moving` value published, so the topic moves only
        # when what it says moves.
        self._published_moving: bool | None = None
        # The rules the table breaks at the last check (`_check`), so only
        # a rule newly broken drains the railroad, and `state/broken` moves
        # only when the list does. `None` until the first check publishes it.
        self._broken: list[str] | None = None
        # Whether a drain has been asked for (`_drain`) and `layout` has not
        # yet answered it, so nothing is granted in between (#1087).
        self._drain_asked = False
        # The opening statement is the whole of what the dispatcher holds, in
        # the order a grant phase says it. Aspects are in it because a restart
        # has a previous value on that topic too: the last session's
        # `caution` for a route this one did not restore would stand until
        # the first grant phase, and a panel joining in that window draws a
        # clear road nothing is kept for. `moving` opens it for the
        # same reason and one step earlier: it is the frame the rest is read
        # in, and a joining client is served a value rather than left to
        # read one out of an absence (ADR-0032). The disputed set closes it
        # for the same reason again: nothing has been reported yet, so the
        # set is empty, and saying so is what clears whatever the last
        # session left standing on that topic. The check that ends it says
        # which of the table's rules are broken, `[]` where none is, for
        # the same reason (#1118).
        self._publish_moving()
        self._publish_aspects()
        self._publish_allocation()
        self._publish_disputed()
        self._publish_unfit()
        self._check()

    # -- live state, for the property tests' oracles ------------------------

    @property
    def state(self) -> State:
        return self._state

    @property
    def pending(self) -> tuple[Request, ...]:
        """The requests waiting, those not yet started, in list order."""
        return tuple(req for req in self._requests if not self._started(req))

    @property
    def requests(self) -> tuple[Request, ...]:
        """Every request alive, waiting or started, in list order."""
        return tuple(self._requests)

    def _started(self, req: Request) -> bool:
        active = self._active(req.train)
        return active is not None and active.request_id == req.id

    def _active(self, train: str) -> Active | None:
        """The request `train` runs, None where it runs none."""
        chain = self._state.table.chains.get(train)
        return None if chain is None else chain.active

    def _actives(self) -> dict[str, Active]:
        """Each train that runs a request, with the request."""
        return {
            train: chain.active
            for train, chain in self._state.table.chains.items()
            if chain.active is not None
        }

    def _listed(self, rid: str) -> Request | None:
        return next((req for req in self._requests if req.id == rid), None)

    def _request(self, active: Active) -> Request:
        """The request an active train runs, which stays listed until it
        ends."""
        req = self._listed(active.request_id)
        assert req is not None
        return req

    def _refused(self) -> frozenset[str]:
        """The active trains whose request was last refused."""
        return frozenset(
            train
            for train, active in self._actives().items()
            if self._request(active).refused is not None
        )

    # -- admission ---------------------------------------------------------

    def _on_request(self, payload: Payload) -> None:
        """The one place a payload from outside is read, and nothing in it
        raises: the submitter may be a browser, and once the relay is deleted
        nothing stands in front of the dispatcher at all (ADR-0034)."""
        rid = readable_id(payload)
        if rid is None:  # nothing to address an answer to; the trace has it
            return
        if rid in self._seen_ids:  # idempotency: duplicates are dropped
            return
        self._seen_ids.add(rid)
        request = submission(payload, rid)
        if request is None:
            self._reject(rid, Reason.MALFORMED)
            return
        if request.train not in self._state.roster:
            self._reject(rid, Reason.UNKNOWN_TRAIN)
            return
        if self._kinds[request.train] is None:
            self._reject(rid, Reason.NO_CARS, request.train)
            return
        if request.join is not None and not self._joinable(request):
            self._reject(rid, Reason.NO_JOIN, request.train)
            return
        if request.after is not None and not self._follows_own(request):
            self._reject(rid, Reason.MALFORMED)
            return
        if self._names_no_such_block(request):
            self._reject(rid, Reason.UNKNOWN_BLOCK, request.train)
            return
        if request.train not in self._state.table.chains:
            # Known but off the layout (ADR-0039): a train nothing placed,
            # one adoption could not place (#164), or one a person has
            # lifted off. A removal cancels the train's requests first, so a
            # request that gets past this line names a train with track kept
            # for it.
            self._reject(rid, Reason.NO_ORIGIN, request.train)
            return
        expected = self._expected_block(request.train)
        table = self._state.table
        if expected is not None and request.train in crossing(table):
            # Listed crossing with no request of its own, as a restart leaves
            # it (#1326): it may stand anywhere on that transit until its
            # nose is shown in the next block, `layout` takes the move back,
            # or a placement or a removal ends the entry.
            self._reject(rid, Reason.CROSSING, request.train)
            return
        if request.train in cancelled_joins(table):
            # Its join cancelled on its last move: a person drove it, and
            # places it or removes it.
            self._reject(rid, Reason.CROSSING, request.train)
            return
        if departs_elsewhere(request.depart, expected):
            self._reject(rid, Reason.WRONG_ORIGIN, request.train)
            return

        surviving: list[str] = []
        pruned: list[dict[str, str | int]] = []
        for end in request.dest:
            if block_of(end) == expected and not request.vias:
                # Possibly degenerate — the request names the block the train
                # stands in, accepted whichever end it names (DISPATCH.md);
                # the first launch attempt decides.
                surviving.append(end)
                continue
            cause = self._unenterable(end, request.train, request.join is None)
            if cause is None:
                surviving.append(end)
            else:
                pruned.append({"end": end, "reason": cause})
        if not surviving:
            self._reject(rid, emptied_reason(pruned), request.train)
            return
        vias: list[tuple[str, ...]] = []
        for index, via in enumerate(request.vias):
            dropped: list[dict[str, str | int]] = []
            kept: list[str] = []
            for end in via:
                cause = self._unenterable(end, request.train)
                if cause is None:
                    kept.append(end)
                else:
                    dropped.append({"end": end, "reason": cause, "via": index})
            pruned += dropped
            if not kept:
                self._reject(rid, emptied_reason(dropped), request.train)
                return
            vias.append(tuple(kept))

        # A join's route is looked for to the block before the held one.
        def arrivals(ends: Sequence[str]) -> tuple[str, ...]:
            return tuple(ends) if request.join is None else self._approach(ends)

        launch = self._launch_to_come(request)
        if launch is not None:
            origin, depart = launch
            for index, via in enumerate(vias):
                kept = []
                for end in via:
                    through = (*vias[:index], (end,), *vias[index + 1 :])
                    if self._reaches(depart, arrivals(surviving), request, through):
                        kept.append(end)
                    else:
                        pruned.append(
                            {"end": end, "reason": Reason.UNREACHABLE, "via": index}
                        )
                if not kept:
                    self._reject(rid, Reason.UNREACHABLE, request.train)
                    return
                vias[index] = tuple(kept)
            reachable: list[str] = []
            for end in surviving:
                # With no via, an end in the origin block is the degenerate
                # case: it has no route to look for, and the launch stage
                # decides it. So is a join whose train leaves the block before
                # by `depart`.
                if (
                    not vias
                    and (
                        block_of(end) == origin
                        or (
                            request.join is not None
                            and self._held_step(depart, (end,)) is not None
                        )
                    )
                ) or self._reaches(depart, arrivals((end,)), request, tuple(vias)):
                    reachable.append(end)
                else:
                    pruned.append({"end": end, "reason": Reason.UNREACHABLE})
            surviving = reachable
            if not surviving:
                self._reject(rid, Reason.UNREACHABLE, request.train)
                return

        admitted = Request(
            rid,
            request.train,
            request.depart,
            tuple(surviving),
            self._phases,
            priority=self._priority[request.train],
            after=request.after,
            vias=tuple(vias),
            join=request.join,
            named=request.named,
        )
        self._list(admitted)
        self._bus.publish(
            "tc49/dispatch/request_admitted",
            {
                "id": rid,
                "dest": surviving,
                "via": [list(via) for via in vias],
                "pruned": pruned,
            },
        )
        if request.after is not None and request.after in self._finished:
            # The request it follows ended before this one arrived, which a
            # scheduler racing the end of a short request can see.
            self._follow(admitted, self._finished[request.after][1])
        # The waiting set grew: the request is considered now, not at a beat.
        self._sweep()

    def _reject(self, rid: str, reason: Reason, train: str | None = None) -> None:
        """A request refused. Where its train is known the end is kept, so a
        request chained after it is cancelled rather than left waiting."""
        if train is not None:
            self._finished[rid] = (train, None)
        self._publish("request_rejected", {"id": rid, "reason": reason})

    def _list(self, req: Request) -> None:
        """A new request into the list: after every request whose train has
        the same priority or a higher one (ADR-0080)."""
        at = 0
        for index, listed in enumerate(self._requests):
            if listed.priority <= req.priority:
                at = index + 1
        self._requests.insert(at, req)

    def _follows_own(self, request: Submission) -> bool:
        """Whether `after` names a request of the same train, still in the
        list or already ended. Anything else names no request it could
        follow, and the payload states none."""
        assert request.after is not None
        listed = self._listed(request.after)
        if listed is not None:
            return listed.train == request.train
        ended = self._finished.get(request.after)
        return ended is not None and ended[0] == request.train

    def _ending(
        self, req: Request, onward: str | None, revoking: Collection[str] = ()
    ) -> None:
        """A request ended: `onward` is the end its train now leaves by,
        where it arrived or was cancelled underway, and None where it was
        rejected, cancelled while it waited, or ended by a placement or a
        removal. The requests chained after it are settled by it (`_follow`),
        but for those in `revoking`, chained before its cancel was asked,
        which are cancelled with it (#836)."""
        self._finished[req.id] = (req.train, onward)
        for follower in self._followers(req):
            self._follow(follower, None if follower.id in revoking else onward)

    def _followers(self, req: Request) -> list[Request]:
        """The requests listed that are chained after `req`."""
        return [each for each in self._requests if each.after == req.id]

    def _follow(self, follower: Request, onward: str | None) -> None:
        """A chained request whose predecessor has ended. Where that one
        arrived, or was cancelled underway before this one was chained after
        it, the follower departs by `onward`, the end of the block the train
        stands in opposite the one it came in through, so it carries on the
        way it was going (#836). In a terminal block that end is the buffer,
        and the follower departs by the block's connected end, the one the
        train came in through (#1523); the scheduler turns the train when
        that move is granted (#1518). Where no end of the block leads
        anywhere it is rejected `unreachable`. Where the predecessor ended
        any other way it is cancelled `revoked`, and so is whatever follows
        it in turn (ADR-0080, #836)."""
        if onward is not None:
            onward = connected_end(self._state.layout, onward)
        if onward is not None and onward in self._state.layout.end_connection:
            follower.depart = onward
            return
        self._requests.remove(follower)
        if onward is None:
            self._publish(
                "request_cancelled",
                {"id": follower.id, "reason": Cancellation.REVOKED},
            )
        else:
            self._publish(
                "request_rejected", {"id": follower.id, "reason": Reason.UNREACHABLE}
            )
        self._ending(follower, None)

    def _names_no_such_block(self, request: Submission) -> bool:
        """Whether the request names track the layout does not have — its
        arrival and via blocks, and the departure block where it states one. A
        fact only the dispatcher holds, so it is answered rather than raised,
        and it is not `wrong_origin`: the train is not standing there, but
        neither is anything else."""
        blocks = set(request.named)
        if request.depart is not None and "." in request.depart:
            blocks.add(block_of(request.depart))
        return any(block not in self._state.layout.blocks for block in blocks)

    def _unenterable(self, end: str, train: str, fit: bool = True) -> Reason | None:
        """Why the train can never enter a block by `end`: `no_fit` where it
        does not fit, the settings do not say `short_blocks` and `fit` asks,
        `no_entry` where nothing connects at that end; None where it can."""
        if (
            fit
            and not self._state.short_blocks
            and self._state.roster[train] > self._state.layout.blocks[block_of(end)]
        ):
            return Reason.NO_FIT
        if end not in self._state.layout.end_connection:
            return Reason.NO_ENTRY
        return None

    def _joinable(self, request: Submission) -> bool:
        """Whether the train a join names is another known train, at rest
        in the block of every end of `dest`: the last block it was placed in
        or told into, with no telling that has not ended."""
        joined = request.join
        if (
            joined is None
            or joined == request.train
            or joined not in self._state.roster
        ):
            return False
        chain = self._state.table.chains.get(joined)
        return (
            chain is not None
            and chain.ended
            and all(block_of(end) == told_into(chain) for end in request.dest)
        )

    def _approach(self, ends: Sequence[str]) -> tuple[str, ...]:
        """The ends a route enters a block by to leave it over a transit into
        one of `ends`, those of a held block that a train may enter by: where
        a join's route ends."""
        layout = self._state.layout
        held = {block_of(end) for end in ends}
        return tuple(
            dict.fromkeys(
                opposite_end(across)
                for end in ends
                if layout.may_enter(end)
                for _, across in layout.transits_at(end)
                if block_of(across) not in held
            )
        )

    def _held_step(self, leave: str, ends: Sequence[str]) -> tuple[str, str] | None:
        """The transit out of a block by `leave` into one of `ends`, those of
        a held block, and that block; None where no transit there reaches
        one a train may enter by."""
        return next(
            (
                (transit, block_of(across))
                for transit, across in self._state.layout.transits_at(leave)
                if across in ends and self._state.layout.may_enter(across)
            ),
            None,
        )

    def _has_pending(self, train: str) -> bool:
        """Whether a request of the train's own is still waiting, which is
        what makes both where it will stand and where it will depart from a
        future dispatcher choice."""
        return any(req.train == train for req in self.pending)

    def _expected_block(self, train: str) -> str | None:
        """Where the train stands (#99) — None while a request of its own is
        pending or running. Requests go in at the start of a run (ADR-0047),
        so a chained one arrives while its train is under way, and the block
        it states was composed against a snapshot: the launch stage judges
        it, correcting a stated block from the end the committed route leaves
        the train facing (#135)."""
        if self._has_pending(train) or self._active(train) is not None:
            return None
        return told_into(self._state.table.chains[train])

    def _launch_to_come(self, request: Submission) -> tuple[str, str] | None:
        """The origin and departure end the request will launch from. Behind a
        request under way that is the block its route ends in, or the held
        block of its join, once it has its last leg. None where they are not
        known yet: behind a request still pending, behind one whose route does
        not reach its destination yet, and for a request chained by `after`.
        None too where the stated end is in another block and nothing replaces
        it (`effective_departure`)."""
        if request.depart is None or self._has_pending(request.train):
            return None
        chain = self._state.table.chains[request.train]
        if chain.active is not None and not chain.active.whole:
            return None
        if chain.active is None:
            origin = told_into(chain)
        elif chain.active.join is not None:
            origin = chain.active.join.held
        else:
            origin = chain.active.route.arrival_block
        depart = effective_departure(origin, request.depart, chain.departure)
        return None if depart is None else (origin, depart)

    def _reaches(
        self,
        depart: str,
        arrivals: tuple[str, ...],
        request: Submission,
        vias: tuple[tuple[str, ...], ...],
    ) -> bool:
        """Whether any route out of the block of `depart` by it through `vias`
        arrives at one of `arrivals`.

        Asked with no block out of use: a request that has to wait for one is
        not rejected. `short_blocks` and, at a join, the train's length and
        kind change at run time. Changed between admission and the launch,
        they can leave the request with no route to any end admitted, and the
        launch rejects it `unreachable`.
        """
        trip = self._trip(request.train, arrivals, vias, request.named)
        return self._ways.reaches(trip, Spot(depart, 0))

    def _trip(
        self,
        train: str,
        arrivals: Sequence[str],
        vias: Sequence[Sequence[str]],
        named: frozenset[str],
    ) -> Trip:
        """What the legs of a request of `train` depend on now."""
        return Trip(
            (*(frozenset(via) for via in vias), frozenset(arrivals)),
            self._state.roster[train],
            closed_to(self._state.layout, self._kinds[train], named),
            self._state.short_blocks,
        )

    def _trip_of(self, req: Request) -> Trip:
        """The trip of `req`: a join's to the block before the held one."""
        return self._trip(req.train, self._to_launch(req).arrivals, req.vias, req.named)

    # -- what is addressed to the dispatcher --------------------------------

    def _on_dispatch(self, topic: str, payload: Payload) -> None:
        """The seven topics the dispatcher responds to, on one filter.

        A request, and the six gestures a person makes on a page: all six
        name the dispatcher because the dispatcher is what answers them, and
        none of them says who sent it. The scheduler submits requests today
        and a second one could submit them tomorrow with nothing here to
        change (BUS.md, rule 4).

        Everything else on `tc49/dispatch/#` is the dispatcher's own
        announcements coming back past it, and is ignored — the filter is the
        component, as every consumer's is (BUS.md, rule 3). What it cannot
        act on it drops, in silence and to the trace: a gesture carries no id
        and there is nothing to address an answer to (ADR-0034). A placement
        is the exception: its answer, `placement_refused`, names what the
        gesture named instead (ADR-0092).
        """
        leaf = topic.rsplit("/", 1)[-1]
        if leaf == "request_submitted":
            self._on_request(payload)
        elif leaf == "placement_wanted":
            self._place(payload)
        elif leaf == "cancel_wanted":
            self._revoke(payload)
        elif leaf == "arrival_wanted":
            self._arrive(payload)
        elif leaf == "split_wanted":
            self._mark(payload)
        elif leaf == "reorder_wanted":
            self._reorder(payload)
        elif leaf == "point_wanted":
            self._throw(payload)
        self._check()

    def _place(self, payload: Payload) -> None:
        """Where a train actually is, said by the person who can see it: the
        block it stands in, or nowhere at all.

        One gesture in two directions (ADR-0039). Putting a locomotive on
        the track and lifting it off are the same act said with a different
        destination, so `block: null` is a placement whose answer is *off the
        layout* rather than a leaf of its own.

        The train has to be known either way, on this dispatcher's roster or,
        read again, on the store's (ADR-0092), and either direction is
        accepted at any power (#821, ADR-0069): a person puts a train on
        the rails or lifts it off whenever they need to, and what decides
        whether a block can take it is whether the block is free — kept
        for no other train and on no other train's remaining route
        (`rules.free`). A
        removal opens everything kept for the train (rule 8), and a block
        that still reads `occupied` is disputed. A
        request in flight was a precondition and is not one any more
        (ADR-0049): the gesture cancels it first and then places the
        train, so `request_cancelled` precedes `train_placed` or
        `train_removed` and those two always describe a train with no request.
        The reason says which direction the gesture pointed — `removed` off
        the layout, `displaced` into a block.

        The block is judged first (`_judged`): it has to exist and be free of every claim but those the cancellation would open.
        Leaving those out is what makes the placement possible at all rather
        than merely permitted: the train's own route holds the blocks it was
        going to run through, so a person standing it in one of them would
        otherwise be refused for a claim that belongs to the very request
        their gesture is ending. The block it stands in is no claim either:
        placed there, the train's requests end and the block, its keeping and
        the train's facing stay as they were, which is how a person ends a
        move whose sensor will never read (#1440). What the old precondition
        protected still holds with nothing left to protect it — a cancelled
        request departs from nowhere, and no queued request outlives the
        placement to depart from the wrong block.

        A placement the railroad cannot accept changes nothing (#1062):
        the requests stand, and so does the train's move. Cancelled first, a
        train crossing would have its route opened under it and no
        `train_placed` to tell `layout`, which would go on driving it.

        A refusal is answered, never dropped in silence: `placement_refused`
        names the train and block the gesture named and why (ADR-0092,
        decision 3), an unknown train being one the store's roster lacks too.
        A payload that cannot be read as a placement names no train, and is
        dropped with no answer.

        Where the train stands *now* is no precondition at all: one adoption
        placed nowhere (`restored`) is exactly the train a person has to say
        something about.
        """
        wanted = placement(payload)
        state = self._state
        if wanted is None:
            return
        if wanted.train not in state.roster:
            self._learn()
        if wanted.train not in state.roster:
            self._refuse(wanted.train, wanted.block, PlacementRefusal.UNKNOWN_TRAIN)
            return
        if wanted.block is None:
            self._remove(wanted.train)
        else:
            refused = self._judged(wanted.train, wanted.block)
            if refused is not None:
                self._refuse(wanted.train, wanted.block, refused)
                return
            moved = recorded_in(state.table).get(wanted.train) != wanted.block
            self._cancel(wanted.train, Cancellation.DISPLACED)
            self._stand(wanted.train, wanted.block)
            if moved:
                self._unjoin(wanted.train)
            # What the placement opened is track somebody else may have been
            # refused for (ADR-0047). The sweep also publishes what a
            # placement moves besides that: the picture, the disputed set the
            # entry just resolved
            # leaves (#153), and `moving`, which saying where a crossing train
            # stands drops — the way out of a drain a wedged train holds open
            # (ADR-0062), so the row has to follow it or `layout` waits
            # forever to switch the supply off.
            self._sweep()

    def _mark(self, payload: Payload) -> None:
        """A person setting or clearing a train's split mark
        (`rules.marking`). A mark not taken is dropped with no answer."""
        wanted = split_wanted(payload)
        if wanted is None:
            return
        self._take(marking(self._state.table, wanted.train, wanted.split))
        self._publish_allocation()

    def _learn(self) -> None:
        """The trains the store's roster has and this dispatcher lacks, added
        (ADR-0092, decision 1). A train it already has keeps the length, kind
        and priority it was built with until the next build (ADR-0071): a
        placed train whose length changed under it is a rule nobody has
        written. A store that does not answer, or a roster it refuses, adds
        nothing."""
        if self._reread is None:
            return
        roster = self._reread()
        if roster is None:
            return
        for name, train in roster.trains.items():
            if name not in self._state.roster:
                self._state.roster[name] = train.length
                self._kinds[name] = train.kind
                self._priority[name] = train.priority_key
        self._named()

    def _named(self) -> None:
        """The table told the train names the roster holds, which a split's
        new train takes none of (rule 18)."""
        names = frozenset(self._state.roster)
        self._state.table = replace(self._state.table, names=names)

    def _judged(self, train: str, block: str) -> PlacementRefusal | None:
        """Why the train may not be put in the block, or None where it may:
        the block has to exist and be free of every claim (`rules.free`). Its
        length is no part of it: the person says where the train stands, and
        the roster's length is what a request is planned with (#1597)."""
        state = self._state
        if block not in state.layout.blocks:
            return PlacementRefusal.UNKNOWN_BLOCK
        if not free(state.table, block, train):
            return PlacementRefusal.NOT_FREE
        return None

    def _stand(self, train: str, block: str) -> None:
        """A train put on the layout, or moved by hand from where it was, in
        a block `_judged` accepted (`rules.placing`, rule 8): the block is
        kept for it, facing as the last `state/facing` row says where that
        names the block, and everything else kept for it opens."""
        facing = (kept_facing(self._facing) or {}).get(train)
        self._take(placing(self._state.table, train, block, facing))

    def _refuse(self, train: str, block: str | None, reason: PlacementRefusal) -> None:
        """A placement not accepted, answered with the train and block the
        gesture named and why (ADR-0092, decision 3). It carries no id: what
        it names is what a reader matches it to its drag by (ADR-0034)."""
        self._publish(
            "placement_refused", {"train": train, "block": block, "reason": reason}
        )

    def _remove(self, train: str) -> None:
        """A train taken off the layout: lifted out of its block by hand.

        It is not deletion. The train stays on the roster and can be placed
        again; what it loses is its place on the rails, which is having no
        track kept for it and not a sentinel (ADR-0039).

        Accepted at any power (ADR-0069). Its requests are cancelled first,
        `removed`, so `train_removed` describes a train with none. The table
        then takes the removal (`rules.removing`, rule 8): everything kept for
        the train opens, but for the block of a join's last move, which stays
        kept for the joining train, and a block that still reads `occupied`
        is disputed.
        It sweeps for what opened, and the sweep grants only while power
        reads `on`.

        A train that is already off the layout is left alone. The gesture
        asks for a state it is in, and there is no fact to announce.
        """
        self._cancel(train, Cancellation.REMOVED)
        if train in self._state.table.chains:
            self._take(removing(self._state.table, train))
        self._unjoin(train)
        self._sweep()

    def _take(self, result: tuple[Table, list[Result]]) -> list[Result]:
        """The table a transition returned, held, and what it returned
        published in the order returned; and what it returned. A `Refused`
        is the caller's. A train placed that the roster lacks is a split's new
        train, and is added first (`_add_carless`). Where anything opens, the
        aspects row of the table returned goes out before the first
        `track_opened`, so a signal shows `stop` before the track it leads
        onto opens (#2194)."""
        table, results = result
        for each in results:
            if isinstance(each, Placed) and each.train not in self._state.roster:
                self._add_carless(each.train)
        self._state.table = table
        shown = False
        for each in results:
            match each:
                case Opened(train, pieces):
                    if not shown:
                        self._publish_aspects()
                        shown = True
                    self._publish(
                        "track_opened", {"train": train, "pieces": list(pieces)}
                    )
                case Kept(train, pieces):
                    self._publish(
                        "track_kept", {"train": train, "pieces": list(pieces)}
                    )
                case Align(_, transit):
                    self._align(transit)
                case Told():
                    if self._tellings is None:
                        self._told(each)
                    else:
                        self._tellings.append(each)
                case WithdrawWanted(train, transit, into):
                    self._bus.publish(
                        WITHDRAW_WANTED,
                        {"train": train, "transit": transit, "into": into},
                    )
                case Disputed(blocks):
                    self._publish_disputed(blocks)
                case MoveEnded(train):
                    self._request_over(train)
                case Placed(train, block):
                    self._publish("train_placed", {"train": train, "block": block})
                    if self._unfit.pop(train, None) is not None:
                        self._publish_unfit()
                case Removed(train):
                    self._publish("train_removed", {"train": train})
                case Refused():
                    pass
        return results

    def _told(self, told: Told) -> None:
        """`move_granted` for a telling, and `move` with its `last`. A join's
        last move, the train told into the block kept for the train it
        joins, is sent with `join`."""
        self._publish(
            "move_granted",
            {
                "id": told.request_id,
                "train": told.train,
                "transit": told.transit,
                "into": told.into,
                "aspect": told.aspect,
            },
        )
        chain = self._state.table.chains[told.train]
        self._move(
            told.train, told.transit, told.into, told.last, chain.joining == told.into
        )

    def _add_carless(self, name: str) -> None:
        """A train with no cars added to the dispatcher's roster with length
        0, and the store asked to add it (`add_train`) for as long as it is in
        `_adds`."""
        self._state.roster[name] = 0
        self._kinds[name] = None
        self._priority[name] = (1, 0)
        self._named()
        if self._add_train is not None:
            self._adds.add(name)
            threading.Thread(
                target=self._add_train,
                args=(name, lambda: name in self._adds),
                name="add-train",
                daemon=True,
            ).start()

    def _revoke(self, payload: Payload) -> None:
        """A person ending one request without it arriving (ADR-0049,
        ADR-0080), named by its id.

        It ends at once. One underway opens the track kept ahead that its
        train was not told onto, and `layout` is asked to take back a telling
        that has not ended (`rules.cancelling`, rule 7). The track the train
        was told onto stays kept until the train has passed it or `layout`
        takes the move back (`_withdrawn`). One whose join's last move is told
        is dropped. The requests chained after it are cancelled `revoked`; one
        chained after it later departs from where the train stops (`_follow`,
        #836). An id the dispatcher does not hold is dropped in silence and
        to the trace, as every gesture it cannot act on is (ADR-0034).

        It is accepted at any power. Cancelling is how a person ends work
        the railroad cannot finish — a train that broke down, a route chosen
        against a railroad that has since changed under it — and making them
        turn the power off first would stop every other train to let one go.
        This ends one request, and what it opens the next sweep hands to
        somebody else.
        """
        rid = readable_id(payload)
        req = None if rid is None else self._listed(rid)
        if req is None:
            return
        chain = self._state.table.chains.get(req.train)
        if self._started(req) and chain is not None and chain.joining is not None:
            return
        self._cancel_request(req, Cancellation.REVOKED)
        # What a cancelled route kept is what somebody else has been refused
        # for, and a request that waited can have been what kept its train's
        # next one from starting (ADR-0047).
        self._sweep()

    def _cancel_request(self, req: Request, reason: Cancellation) -> None:
        """One request ended without arriving, as `_revoke` ends it, with
        `reason`."""
        active = self._active(req.train)
        if active is None or active.request_id != req.id:
            self._requests.remove(req)
            self._publish("request_cancelled", {"id": req.id, "reason": reason})
            self._ending(req, None)
            return
        followers = frozenset(each.id for each in self._followers(req))
        self._take(cancelling(self._state.table, req.train))
        self._requests.remove(req)
        self._publish("request_cancelled", {"id": req.id, "reason": reason})
        route, join = active.route, active.join
        if join is not None:
            # A join's route is the whole one, its last move included.
            route = Route((*route.blocks, join.held), (*route.transits, join.transit))
        self._ending(req, self._stopped(route, active.at), followers)

    def _unjoin(self, train: str) -> None:
        """Each listed join naming `train`, which a person has just placed in
        another block or removed, cancelled `no_join` as `cancel_wanted`
        cancels a request. One chained after another such join is
        cancelled with it and is not cancelled again. The caller
        sweeps."""
        for req in [each for each in self._requests if each.join == train]:
            if req in self._requests:
                self._cancel_request(req, Cancellation.NO_JOIN)

    def _arrive(self, payload: Payload) -> None:
        """ "Joined" (`_joined`), for a join whose last move is told.
        Accepted at any power.

        A payload with no readable id, an id the dispatcher does not hold, a
        request still waiting, a request that is not a join, and a join whose
        last move is not told are dropped in silence and to the trace
        (ADR-0034).
        """
        rid = readable_id(payload)
        req = None if rid is None else self._listed(rid)
        if req is None or req.join is None or not self._started(req):
            return
        chain = self._state.table.chains[req.train]
        if chain.joining is not None:
            self._joined(req, chain)

    def _joined(self, req: Request, chain: Chain) -> None:
        """ "Joined": a person saying the train of a join has met the train
        it joins in the held block, and the two are one.

        The store is asked first to join the train named into the joining
        train, with the end of each that met the other (`_met`). Where either
        train has no facing, or the store does not answer or refuses (`join`
        answers false, or there is none), nothing changes and nothing is
        published: the request stays under way and the person says it again.

        On the store's answer the request completes, and the train joined
        loses any store add for it not yet sent and its requests, cancelled
        `removed`. In one step (`rules.joined`, rule 8), the train joined is
        off the layout and the joining train is placed in the held block:
        everything else kept for either opens, and a block the joining train
        is marked split in passes to a new train (rule 18). Its results go
        out in BUS.md's order: what the joining train gives up, then
        `request_completed` and the cancellations, the train joined's
        removal and the new train's placement, `train_joined`, and the
        joining train's placement last. The roster's copy of the joining train is
        replaced and the train joined forgotten (`_rejoined`). A join that
        names either train is cancelled `no_join` (`_unjoin`): the joining
        train no longer stands in the block before. A request
        chained after the join departs from the held block (`_follow`), and
        a sweep hands the track opened on."""
        state = self._state
        train, joined_train = req.train, req.join
        active = chain.active
        assert joined_train is not None and active is not None
        join = active.join
        assert join is not None  # a join's request is launched with its join
        leave = transit_ends(state.layout, active.route.arrival_block, join.transit)
        entered = transit_ends(state.layout, join.held, join.transit)
        assert leave is not None and entered is not None  # the join's transit
        ends = self._met(train, joined_train, leave[0], entered[0])
        if (
            ends is None
            or self._join is None
            or not self._join(train, joined_train, *ends)
        ):
            return
        self._adds.discard(joined_train)
        self._requests.remove(req)
        table, results = joined(state.table, train)
        gone = results.index(Removed(joined_train))
        placed = results.index(Placed(train, join.held))
        self._take((table, results[:gone]))
        self._publish("request_completed", {"id": req.id})
        self._cancel(joined_train, Cancellation.REMOVED)
        self._take((table, results[gone:placed]))
        self._publish(
            "train_joined", {"train": train, "joined": joined_train, "block": join.held}
        )
        self._take((table, results[placed:]))
        self._rejoined(train, joined_train)
        self._unjoin(joined_train)
        self._unjoin(train)
        self._ending(req, opposite_end(entered[0]))
        self._sweep()

    def _met(
        self, train: str, joined: str, leave: str, entered: str
    ) -> tuple[str, str] | None:
        """The end of the joining train and the end of the train joined that
        met, each `head` or `rear`, off both trains' rows on `state/facing`;
        None where either has none. The joining train left its block
        by `leave`, and met the other with its nose, or with its tail where
        `leave` is the end its facing points away from: it was propelled.
        The train joined was met at its end nearer `entered`, the end of the
        held block the joining train came in through. Each train's leading
        end turns nose and tail into `head` and `rear`."""
        facing = kept_facing(self._facing) or {}
        leading = kept_leading(self._facing) or {}

        def end(name: str, towards: str) -> str | None:
            lie = facing.get(name)
            if lie is None or end_letter(lie) not in FACINGS:
                return None
            nose = end_letter(facing_ends(lie)[1]) == end_letter(towards)
            led = leading[name]
            return led if nose else (REAR if led == HEAD else HEAD)

        ends = (end(train, leave), end(joined, entered))
        if ends[0] is None or ends[1] is None:
            return None
        return ends[0], ends[1]

    def _rejoined(self, train: str, joined: str) -> None:
        """The roster read again at `train_joined`: the dispatcher's
        copy of `train` replaced, the one case where it replaces a train it
        already has, and `joined` forgotten. A store that does not answer,
        or a roster that lacks `train`, leaves the copy it had."""
        state = self._state
        state.roster.pop(joined, None)
        self._kinds.pop(joined, None)
        self._priority.pop(joined, None)
        self._named()
        roster = None if self._reread is None else self._reread()
        stock = None if roster is None else roster.trains.get(train)
        if stock is None:
            return
        state.roster[train] = stock.length
        self._kinds[train] = stock.kind
        self._priority[train] = stock.priority_key

    def _on_facing(self, topic: str, payload: Payload) -> None:
        """The scheduler's facing row, kept for `_met` and `_stand`, and
        handed to the table: a placed train nothing was shown of runs the way
        it says (`rules.faced`). An older row than the one held is ignored."""
        if self._ordering.accepts(topic, payload):
            self._facing = payload
            for train, facing in (kept_facing(payload) or {}).items():
                self._take(faced(self._state.table, train, facing))

    def _withdrawn(self, payload: Payload) -> None:
        """`layout` took back the move a train was told, so the train is still
        in its block: nothing had driven it since `layout` acted on the move
        (#1068), or it runs on short of its block's far sensor and `layout`
        stops it there (#1495). The table takes it (`rules.withdrawing`, rule
        7): it is taken only for the train's last telling, asked back and not
        ended, and the pieces the train was told onto open.

        Anything else is dropped (#1080): the answer is about a move this
        dispatcher no longer holds."""
        withdrawn = withdrawal(payload)
        if withdrawn is None or withdrawn.train not in self._state.table.chains:
            return
        result = withdrawing(
            self._state.table, withdrawn.train, withdrawn.transit, withdrawn.into
        )
        if result[0] is self._state.table:
            return
        self._take(result)
        self._sweep()

    def _reorder(self, payload: Payload) -> None:
        """A person moving one request in the list, in front of `before` or
        to the end (ADR-0080).

        Dropped in silence and to the trace where either request is unknown
        or has started, and where the move would put a train's chained
        request before the one it follows. Otherwise the list is served in
        its new order from this sweep on: an earlier request gets the first
        claim, and the train whose request moved ahead of its own others may
        now start that one first.
        """
        wanted = wanted_reorder(payload)
        if wanted is None:
            return
        moved = self._listed(wanted.id)
        if moved is None or self._started(moved):
            return
        order = [req for req in self._requests if req is not moved]
        if wanted.before is None:
            order.append(moved)
        else:
            target = self._listed(wanted.before)
            if target is None or target is moved or self._started(target):
                return
            order.insert(order.index(target), moved)
        at = {req.id: index for index, req in enumerate(order)}
        if any(req.after in at and at[req.after] > at[req.id] for req in order):
            return
        if order == self._requests:
            return
        self._requests = order
        self._sweep()

    def _cancel(self, train: str, reason: Cancellation) -> None:
        """Every request the train has, ended without the train arriving, for
        a placement, a removal or "joined" that ends them (ADR-0049). The
        table takes the gesture after, and it ends the request there.

        The active one first and the waiting ones behind it in list order, so
        a reader of the trace sees the request that was running end before the
        ones that were waiting on it. Each gets its own `request_cancelled`
        with the gesture's reason, the chained ones included: an id is what
        ties a request's events together.

        A placement does not ask the move back, as a `cancel_wanted` does: the
        person is saying where the train actually *is*, and the placement is
        what answers the move — a move whose sensors may never come is the
        case they are standing in front of.

        `_seen_ids` is not pruned. A cancelled id stays used for the session,
        because an id is unique and not meaningful (ADR-0033) and a resubmit
        of it is the duplicate it looks like.
        """
        waiting = [req for req in self.pending if req.train == train]
        for req in waiting:  # out first, so none is cancelled `revoked`
            self._requests.remove(req)
        active = self._active(train)
        if active is not None:
            req = self._request(active)
            self._requests.remove(req)
            self._publish("request_cancelled", {"id": req.id, "reason": reason})
            self._ending(req, None)
        for req in waiting:
            self._publish("request_cancelled", {"id": req.id, "reason": reason})
            self._ending(req, None)

    # -- the sensors, and the sweep they trigger ----------------------------

    def _on_layout(self, topic: str, payload: Payload) -> None:
        """What the layout interface says, and the two commands sent to it.

        `align` and `move` are on this filter because they name the component
        that responds to them, and the dispatcher is not that component: the
        `state/settled/sensor` row is named here so a command passes by unread
        rather than being taken for a reading with no sensor in it. So is its own
        `withdraw_wanted`, and `layout`'s answer to it, `move_withdrawn`, is
        read (#1068). So is `power_wanted`, for a person's `on` (#1087).
        """
        leaf = topic.rsplit("/", 1)[-1]
        device = split_device(topic)
        if device is not None and device[0] == SETTLED_SENSOR:
            # An older value than the one held is ignored as `state/power`'s is,
            # and an unreadable one dropped, the last value standing (#1168).
            settled = settled_reading(payload)
            if self._ordering.accepts(topic, payload) and settled is not None:
                self._on_reading(*settled)
        elif leaf == "move_withdrawn":
            self._withdrawn(payload)
        elif leaf == "power_wanted":
            # A person's `on` ends a hold `layout` has not answered (`_drain`).
            if wanted_power(payload) == ON and self._drain_asked:
                self._drain_asked = False
                self._sweep()
        elif leaf == "power":
            # An older value of the supply than the one already held means
            # the wire handed the pair over backwards: it is ignored, and
            # quietly — the trace has it, as it has every frame.
            if self._ordering.accepts(topic, payload):
                self._on_power(payload)
        elif leaf == "unknown_sensors":
            if self._ordering.accepts(topic, payload):
                self._on_unknown_sensors(payload)
        elif leaf == "overdue":
            if self._ordering.accepts(topic, payload):
                self._on_overdue(payload)
        elif leaf == "taken":
            if self._ordering.accepts(topic, payload):
                self._on_taken(payload)
        elif topic == SET:
            if self._ordering.accepts(topic, payload):
                self._on_set(payload)
        elif leaf == "settings":
            if self._ordering.accepts(topic, payload):
                self._on_settings(payload)
        self._check()

    def _on_reading(self, sensor: str, occupied: bool) -> None:
        """One sensor's settled reading, applied where it lands (ADR-0047):
        the table takes it (`rules.reading`), and a repeat changes nothing.

        A sensor reading occupied that no train explains is named on
        `state/disputed` and a person is told and the rest keeps running
        (#1154, which supersedes ADR-0048's drain). A hand putting a locomotive
        on a detected block, a train pushed while the supply was off, a cut of
        cars a broken coupling left standing, a detector asserting on dirt —
        they differ for the person recovering and not here. What each leaves is
        held apart without stopping anything: no train is told into a block
        whose sensors do not both read `clear` (rule 4). It does not raise:
        the frame is well formed and a handler that raised would take the app
        off the bus for an ordinary act of a person's hand (BUS.md, rule 4).
        Nothing is placed: occupancy is anonymous, so there is no train to
        place, and a person walks to what the set names and places what they
        find.

        Every changed reading ends in a sweep, for whatever it opened or
        disputed.
        """
        self._sensed(reading(self._state.table, sensor, occupied))

    def _sensed(self, result: tuple[Table, list[Result]]) -> None:
        """What a reading or a list of sensors not reporting came to, where it
        changed the table: taken, then a sweep. Where it shows a train's nose
        in another block, the aspects and the allocation go out before what
        it returned: the scheduler moves the train's facing when the
        allocation names it in the block its move entered, and `layout` reads
        that facing for the next `move` (#1025, #1038, ADR-0052)."""
        if result[0] is self._state.table:
            return
        if recorded_in(result[0]) != recorded_in(self._state.table):
            self._state.table = result[0]
            self._publish_aspects()
            self._publish_allocation()
        self._take(result)
        self._sweep()

    def _request_over(self, train: str) -> None:
        """The last telling of the train has ended, at its entry sensor
        clearing or its far sensor reading occupied. At its route's last
        block its request completes. A join's request ends at "joined" and
        not here. Otherwise nothing: its next move has been or will be
        told."""
        active = self._active(train)
        if active is None:
            return
        req = self._request(active)
        last = active.at == len(active.route.blocks) - 1
        if last and active.whole and req.join is None:
            self._take(completing(self._state.table, train))
            self._requests.remove(req)
            self._publish("request_completed", {"id": req.id})
            self._ending(req, opposite_end(self._entered(active.route)))

    def _check(self) -> bool:
        """The table's rules, checked (`rules.broken`): a rule broken now and
        not at the last check drains the railroad and is written to stderr
        (ADR-0076, ADR-0078). That is a bug in the software rather than a
        failure on the railroad, so it stops everything where a reading does
        not (#1154). Answers whether one was.

        The list goes on `state/broken` whenever it differs from the last
        one, back to `[]` once the tables agree again, so the run view can
        say why the railroad drained when nobody pressed for it (#1118).

        A rule still broken from the last check does nothing, so a person who
        has looked and turned the power on again is not overruled by the next
        sweep (#811); one that clears and breaks again drains again. It does
        not raise: an exception out of a handler takes the app off the bus.

        Called at the end of each event and before each grant pass, never
        after a single write: a handler changes several maps in steps, and
        the steps are not meant to agree with each other in between.
        """
        lines = broken(self._state.table)
        new = [line for line in lines if line not in (self._broken or [])]
        if lines != self._broken:
            self._publish("state/broken", {"rules": lines})
        self._broken = lines
        for line in new:
            print(f"dispatcher: broken rule: {line}", file=sys.stderr, flush=True)
        if new:
            self._drain()
        return bool(new)

    def _drain(self) -> None:
        """A fault asking `layout` for a drain: `power_wanted: draining`, the
        press a person makes for an ordinary shutdown (ADR-0078, decision 7).

        Asked, not done. `layout` owns the switch and states the answer on
        `state/power`, and the dispatcher stops routing when it reads it, as
        it does for a person's press; holding the dispatcher on a value of its
        own would split the switch again, and a person turning the power on
        could then find it reading `on` and nothing routing. Only while power
        reads `on`: `draining` is answered from `on` alone, so asking from
        anywhere else asks for nothing — and a railroad that is already
        draining or off is already where a fault would put it.

        From the ask until the answer nothing is granted (#1087). Power
        goes on reading `on` until `layout` answers, and a request or a reading
        arriving in between would otherwise be granted from the table the
        fault just said is wrong. The hold ends on the first `state/power`
        that does not read `on`, after which power holds the grants itself,
        or on a person pressing `on`, which acknowledges the fault
        (ADR-0078, decision 7) and covers a `layout` that never answers.
        """
        if self._state.power == ON:
            self._drain_asked = True
            self._bus.publish(POWER_WANTED, {"power": DRAINING})

    def _on_power(self, payload: Payload) -> None:
        """What the layout says about the one switch a person turns: `on`,
        `draining` or `off` (ADR-0078).

        Anything but `on` routes nothing: no route is chosen, no move
        told and no track kept, and every signalled end shows `stop`
        rather than going on showing `clear` over a train that will not be
        let past it (ADR-0041). Which of the others it is changes nothing here:
        `layout` switches a drain off once `state/moving` reads false, and the
        panel is where the person is told which it is.

        "Anything but `on`" is read literally, so a payload that cannot be
        read at all is one of those cases rather than an exception: the value
        comes through `payload.power`, which answers `off` where a
        subscript would have raised (#175).

        Power returning to `on` runs a sweep (ADR-0078, decision 6): a
        person turning the power on is the whole of the go, after a drain, a
        cut or a fault alike, and every train carries on with what it was
        granted while the waiting requests are routed.

        What it cannot do is undo the cut. A train told a move that no
        sensor will ever answer keeps its track, and every train waiting on
        those pieces waits with it, until somebody
        takes that train off or places it again, which cancels its request
        (ADR-0049) — nothing on the bus retracts a `move` already sent.
        """
        was = self._state.power
        self._state.power = power(payload)
        if self._state.power != ON:
            self._drain_asked = False
        if self._state.power == was:
            return
        if self._state.power == ON:
            self._sweep()
        else:
            self._publish_aspects()

    def _on_unknown_sensors(self, payload: Payload) -> None:
        """Which sensors `layout` says are not reporting (`rules.not_reporting`).
        A block with one is out of use.

        An unreadable row is dropped and the last value stands, and a row that
        changes nothing sweeps nothing, so a binding saying `sensors: []` runs as
        one saying nothing. A change sweeps: a sensor returning routes at once
        with no press and is judged at the level it last settled at, and
        `state/moving` follows the list, since `layout` has stopped a train both
        of whose sensors are on it.
        """
        listed = unknown_sensors(payload)
        if listed is None:
            return
        self._sensed(not_reporting(self._state.table, listed))

    def _on_overdue(self, payload: Payload) -> None:
        """Which trains `layout` has stopped for not arriving within the
        allowance (#1191). Read for `state/moving` alone: it sweeps nothing,
        keeps and opens no track and asks for no drain, and a listed train
        keeps its request, its route, its kept track and its crossing.

        An unreadable row is dropped and the last value stands, and a row that
        changes nothing publishes nothing.
        """
        listed = overdue(payload)
        if listed is None or listed == self._state.overdue:
            return
        self._state.overdue = listed
        self._publish_moving()

    def _on_set(self, payload: Payload) -> None:
        """Which transits `layout` says are set (#1425). A change sweeps
        (ADR-0047): a move waiting for its points is granted in it, and the
        aspects follow the row.

        An unreadable row is dropped and the last value stands, and a row that
        changes nothing sweeps nothing.
        """
        listed = set_transits(payload)
        if listed is None:
            return
        result = set_listed(self._state.table, listed)
        if result[0] is self._state.table:
            return
        self._take(result)
        self._sweep()

    def _on_settings(self, payload: Payload) -> None:
        """What the railroad's settings say the dispatcher runs on: whether a
        route may end in or pass through a block shorter than the train
        (#1287). A row whose field does not read leaves that value held.

        `short_blocks` is read for routing and admission alone: a request
        that has started goes on with the value it started with
        (`Request.trip`), and no request ends.
        """
        said = said_short_blocks(payload)
        if said is not None:
            self._state.short_blocks = said

    def _on_taken(self, payload: Payload) -> None:
        """Which trains a throttle holds (#1187). Read for `state/moving`,
        as `state/overdue` is: a held train between two sensors both
        unknown is one a person is driving, which `layout` does not stop
        (ADR-0101), so it counts. Read too by each reading that comes after
        (`_on_reading`).

        Read an entry at a time (`lib.payload.taken`): an unreadable entry
        leaves its train held by nobody, an unreadable payload holds nothing.
        A row that changes nothing publishes nothing.
        """
        held = frozenset(taken(payload))
        if held == self._state.held:
            return
        self._state.held = held
        self._publish_moving()

    def _sweep(self) -> None:
        """One grant pass, run where the table or the waiting set changed: a
        request admitted, cancelled or moved in the list, a reading opening
        track, the power coming back `on`, the sensors not reporting
        changing, the transits on `state/set` changing. A sweep covers the
        whole list, so a refused request is reconsidered exactly when the
        track it waited on opens (ADR-0047).

        While power reads anything but `on` nothing commits (ADR-0078): a move
        already sent is not retractable, so a sensor still applies where it
        lands, and what is withheld is everything that would commit something
        new — a drain grants no train its next move, and each stops in the
        block it is entering. `_phases` keeps counting whatever the power is
        doing: the count is what stamps an admission with the grant order it
        joined at.
        """
        self._phases += 1
        # Before the grant pass, so a table that has stopped agreeing with
        # itself grants nothing in this sweep (ADR-0076), however long the
        # drain it asked for takes to come back on `state/power`.
        faulted = self._check()
        if self._state.power == ON and not faulted and not self._drain_asked:
            self._grant()
        self._publish_aspects()
        self._publish_allocation()
        self._publish_disputed()
        # And `moving`: a telling starts a move, and a sweep follows each
        # place that ends one, so it is where the boolean moves (ADR-0062).
        self._publish_moving()

    def _grant(self) -> None:
        """Offer each active train whose nose is in the block it was last
        told into its next move, then launch the waiting requests in list
        order, then tell joins their last moves (`_last_moves`), then give
        second blocks (`_second_blocks`). The pass's tellings go out at its
        end, each at the aspect the table then shows at the end the move
        leaves by, so a grant whose second block was kept in the same pass
        goes out at `clear`."""
        self._tellings = []
        self._granting()
        tellings, self._tellings = self._tellings, None
        shown = aspects(self._state.table, self._state.power, self._refused())
        for told in tellings:
            ends = transit_ends(self._state.layout, told.into, told.transit)
            aspect = told.aspect if ends is None else shown.get(ends[1], told.aspect)
            self._told(replace(told, aspect=aspect))

    def _granting(self) -> None:
        """The grant pass itself (`_grant`)."""
        state = self._state
        state.named_by_join = frozenset(
            req.join for req in self._requests if req.join is not None
        )
        self._keep_order()
        for train in self._by_priority():
            chain = state.table.chains[train]
            active = chain.active
            if active is None or not nose_in(chain) or train in state.named_by_join:
                # A train still on its way into the block it was last told
                # into has its next move kept ahead at most (`_second_blocks`).
                # A train a join names stays where it is.
                continue
            req = self._request(active)
            last = active.at == len(active.route.blocks) - 1
            if last and (active.whole or not self._extended(req, chain.ended)):
                continue
            self._granted(req, granting(state.table, train))
        # The list in its order (ADR-0080): each waiting request is offered
        # the first claim in turn, and one that cannot start is skipped, so a
        # later one still starts where an earlier one cannot. A train's own
        # requests run in list order: once one of them is left waiting —
        # refused, or launched and now active — the rest of that train's wait.
        # Letting a later request overtake a refused one would run a train's
        # work out of order and from the wrong origin.
        waiting: set[str] = set(self._actives())
        for req in self.pending:
            if req.train in waiting or req not in self._requests:
                # The second: a request chained after one this sweep has just
                # rejected, and cancelled with it.
                continue
            if req.train in state.named_by_join:
                # A train a join names waits, and nothing says so (#2132).
                waiting.add(req.train)
                continue
            if req.depart is None:
                # Chained, and the request it follows has not arrived.
                waiting.add(req.train)
                continue
            chain = state.table.chains[req.train]
            if not chain.ended:
                # Its last request was cancelled with a move told: the block
                # it departs from is known once a reading ends the move or
                # `layout` takes it back.
                waiting.add(req.train)
                continue
            origin = told_into(chain)
            depart = effective_departure(origin, req.depart, chain.departure)
            if depart is None:
                # The stated end names a block the train is not in and no
                # route of its own supplies a better one, so there is nothing
                # to route from (#146). Asked ahead of the degenerate arrival
                # below, as admission asks it ahead of pruning: a stale request
                # is refused, not completed because the train happens to be
                # there already.
                self._requests.remove(req)
                self._reject(req.id, Reason.WRONG_ORIGIN)
                self._ending(req, None)
                continue
            if not req.vias and any(block_of(end) == origin for end in req.arrivals):
                # Degenerate: already standing in an arrival block, whichever
                # end that arrival names, and no via. Empty route, complete in
                # this phase. The train did not move, so the request chained
                # after it leaves the way this one would have.
                self._requests.remove(req)
                self._publish("route_chosen", {"id": req.id, "route": [origin]})
                self._publish("request_completed", {"id": req.id})
                self._ending(req, depart)
                continue
            waiting.add(req.train)
            if (
                req.join is not None
                and not req.vias
                and self._held_step(depart, req.arrivals) is not None
            ):
                # Standing in the block before: a route of that block alone.
                self._launch(req, Route((origin,), ()), Spot(depart, 0), True)
                continue
            found = self._next_leg(req, Spot(depart, 0))
            if found is None:
                self._requests.remove(req)
                self._reject(req.id, Reason.UNREACHABLE)
                self._ending(req, None)
            elif isinstance(found, Refused):
                self._refused_grant(req, found)
            else:
                leg, order = found
                if self._launch(req, leg.route, leg.then, leg.arrives):
                    self._order = order
        self._last_moves()
        self._second_blocks()

    def _keep_order(self) -> None:
        """The finishing order kept where it still holds, or found again for
        the trains going. A train it no longer covers waits as if it had not
        started."""
        covered = {train for train, _ in self._order}
        going = {
            train: self._where(train)
            for train in self._by_priority()
            if train in covered and self._going(train)
        }
        kept = tuple(step for step in self._order if step[0] in going)
        self._order = finishing(self._ways, self._board(going), kept)

    def _going(self, train: str) -> bool:
        """Whether `train` runs a route that does not reach its destination
        yet, and no listed join names it."""
        active = self._active(train)
        return (
            active is not None
            and not active.whole
            and train not in self._state.named_by_join
        )

    def _where(self, train: str) -> tuple[Trip, Spot]:
        """The trip of the request `train` runs, and where it is on it."""
        active = self._active(train)
        assert active is not None
        req = self._request(active)
        assert req.trip is not None and req.spot is not None  # set when it started
        return req.trip, req.spot

    def _board(self, going: Mapping[str, tuple[Trip, Spot]]) -> Board:
        """What the check is told now, with `going` the trains it brings to
        their destinations."""
        table, named = self._state.table, self._state.named_by_join
        return Board(
            {train: rule_6_told(table, train, named) for train in table.chains},
            going,
        )

    def _next_leg(self, req: Request, spot: Spot) -> tuple[Leg, Order] | Refused | None:
        """The first leg of `req` from `spot` that may be given, with the
        finishing order it leaves; else why the first leg may not be; None
        where no way leads on from there."""
        trip = self._trip_of(req) if req.trip is None else req.trip
        legs = self._ways.legs(trip, spot)
        if not legs:
            return None
        going = {
            train: self._where(train)
            for train in self._by_priority()
            if train != req.train and any(t == train for t, _ in self._order)
        }
        board = self._board({**going, req.train: (trip, spot)})
        first: Refused | None = None
        for leg in legs:
            refused = self._closed_leg(req.train, leg, board)
            if refused is None:
                order = giving(self._ways, board, req.train, leg, self._order)
                if order is not None:
                    return leg, order
                standing = recorded_in(self._state.table)
                refused = Refused(
                    req.train,
                    Refusal.UNSAFE,
                    [
                        {"resource": standing[train], "holder": train}
                        for train in in_the_way(self._ways, board, req.train, leg)
                    ],
                )
            first = first or refused
        return first

    def _closed_leg(self, train: str, leg: Leg, board: Board) -> Refused | None:
        """Why `leg` may not be given to `train` whatever the check says, or
        None: rule 5 refuses the train, rule 1 refuses the first transit of a
        train at rest, the leg's first move enters the block it leaves, which
        the train stands in, a block of the leg is disputed or has a sensor
        `unknown`, its place is not free, a piece of it is held by another
        train, or a train under way comes the other way on it. Each is `held`
        but rule 1's, which gives its own reason."""
        table = self._state.table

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
        if not free(table, leg.place, train):
            return held(leg.place, self._claimant(train, leg.place))
        holder = board.holder(train, leg)
        if holder is not None:
            piece = next(p for p in leg.pieces if p in board.held[holder])
            return held(piece, holder)
        for other, active in self._actives().items():
            if other == train:
                continue
            for end in self._entries(active.route, active.at):
                if opposite_end(end) in leg.entries:
                    return held(block_of(end), other)
        return None

    def _claimant(self, train: str, block: str) -> str:
        """The train other than `train` that `block` is kept for, or on whose
        route ahead it is."""
        for other, chain in sorted(self._state.table.chains.items()):
            active = chain.active
            ahead = () if active is None else active.route.blocks[active.at :]
            if other != train and (block in chain.pieces or block in ahead):
                return other
        return ""

    def _entries(self, route: Route, at: int) -> list[str]:
        """The end `route` enters each block by from its block at index `at`
        on."""
        entries: list[str] = []
        for i in range(max(at, 1), len(route.blocks)):
            ends = transit_ends(
                self._state.layout, route.blocks[i], route.transits[i - 1]
            )
            assert ends is not None  # a route's transits reach its blocks
            entries.append(ends[0])
        return entries

    def _extended(self, req: Request, publish: bool) -> bool:
        """The next leg of the request under way, from the end of its route,
        given where it may be: the route grows by it and `route_chosen` says
        so. A refusal is published where `publish` asks. Gives whether a leg
        was given."""
        assert req.spot is not None  # set when it started
        found = self._next_leg(req, req.spot)
        if not isinstance(found, tuple):
            if publish and found is not None:
                self._refused_grant(req, found)
            return False
        leg, order = found
        join = self._join_move(req, leg.then.end) if leg.arrives else None
        self._take(
            extending(self._state.table, req.train, leg.route, leg.arrives, join)
        )
        self._order, req.spot = order, leg.then
        self._chosen(req)
        return True

    def _refused_grant(self, req: Request, refused: Refused) -> None:
        """A launch or a next move refused: `grant_refused`, and the refusal
        kept for the picture."""
        req.refused = refused
        self._publish(
            "grant_refused",
            {"id": req.id, "reason": refused.reason, "obstacles": refused.obstacles},
        )

    def _granted(self, req: Request, result: tuple[Table, list[Result]]) -> bool:
        """What a transition returned for the train's next move or launch,
        taken: a refusal published, or what it keeps and tells. A move kept
        that waits for its transit on `state/set` is no refusal. Gives
        whether it was taken."""
        refused = next((each for each in result[1] if isinstance(each, Refused)), None)
        if refused is not None:
            self._refused_grant(req, refused)
            return False
        req.refused = None
        self._take(result)
        return True

    def _last_moves(self) -> None:
        """Each join whose train stands in the block before, the move that
        brought it there ended, told the move into the held block, by
        priority (`rules.joining`, rule 17). A train a join names gets no
        telling. A refusal is not published: the join waits. A last transit
        not on `state/set` is kept, and so aligned, and the telling follows
        the row that lists it."""
        state = self._state
        for train in self._by_priority():
            chain = state.table.chains[train]
            active = chain.active
            if (
                active is None
                or active.join is None
                or chain.joining is not None
                or train in state.named_by_join
            ):
                continue
            result = joining(state.table, train)
            if not any(isinstance(each, Refused) for each in result[1]):
                self._take(result)

    def _to_launch(self, req: Request) -> Request:
        """The request `launch` is asked: a join's ends in the block before
        the held one (`_approach`), any other request as it is."""
        if req.join is None:
            return req
        return replace(req, arrivals=self._approach(req.arrivals))

    def _by_priority(self) -> list[str]:
        """The active trains, the highest priority first, then by the order
        their requests were admitted, then by train id. The priority is the
        one the request took at admission."""
        actives = self._actives()

        def key(train: str) -> tuple[tuple[int, int], int, str]:
            req = self._request(actives[train])
            return (req.priority, req.phase, train)

        return sorted(actives, key=key)

    def _second_blocks(self) -> None:
        """Each active train still on its way into the block it was last told
        into asks for its second block, by priority (`_by_priority`), and
        the table keeps it (`rules.reaching`). On the last move of its route
        it asks for its next leg first. A train on `state/overdue`, one a join
        names, and one whose move enters a block disputed or out of use do not
        ask. A second block or a leg not obtained publishes nothing."""
        state = self._state
        for train in self._by_priority():
            chain = state.table.chains[train]
            active = chain.active
            if active is None or nose_in(chain):
                continue
            into = active.route.blocks[active.at]
            blocked = into in stuck(state.table)
            if train in state.overdue or train in state.named_by_join or blocked:
                continue
            if active.at == len(active.route.blocks) - 1:
                req = self._request(active)
                if active.whole or not self._extended(req, publish=False):
                    continue
            result = reaching(state.table, train)
            if not any(isinstance(each, Refused) for each in result[1]):
                self._take(result)

    def _launch(self, req: Request, route: Route, spot: Spot, whole: bool) -> bool:
        """A first leg taken (`rules.launching`): `route_chosen` and the first
        move, told at once where its transit is already on `state/set` and
        otherwise in the sweep that follows the row listing it (#1425). A
        launch the table refuses is a refusal, and no route is chosen. A
        join's route of one block, from the block before the held one, has no
        first move (`_last_moves`). Gives whether it was taken."""
        join = (
            self._join_move(req, spot.end) if whole and req.join is not None else None
        )
        if not self._granted(
            req, launching(self._state.table, req.train, req.id, route, join, whole)
        ):
            return False
        # The request stays where it is in the list, started (ADR-0080).
        req.spot, req.trip = spot, self._trip_of(req)
        self._chosen(req)
        if route.transits:
            self._granted(req, granting(self._state.table, req.train))
        return True

    def _chosen(self, req: Request) -> None:
        """`route_chosen` with the route of `req` from its start to its end so
        far, a join's last transit and held block included once it is whole."""
        active = self._active(req.train)
        assert active is not None
        chosen = active.route.interleaved()
        if active.join is not None:
            chosen += [active.join.transit, active.join.held]
        self._publish("route_chosen", {"id": req.id, "route": chosen})

    def _join_move(self, req: Request, leave: str) -> Join | None:
        """The last move of the join of `req` from the block its route ends
        in, which the train leaves by `leave`; None for a request with no
        join."""
        if req.join is None:
            return None
        last = self._held_step(leave, req.arrivals)
        assert last is not None  # admission found a transit into it
        return Join(*last, req.join)

    def _expected(self) -> dict[str, list[str]]:
        """Each started request whose route does not reach its destination,
        with the pieces after its route as the finishing order has them, a
        join's last transit and held block included; [] where the order does
        not cover it."""
        expected: dict[str, list[str]] = {}
        for train, active in self._actives().items():
            if active.whole:
                continue
            legs = [leg for t, leg in self._order if t == train]
            pieces = [piece for leg in legs for piece in leg.pieces]
            join = (
                None
                if not legs
                else self._join_move(self._request(active), legs[-1].then.end)
            )
            if join is not None:
                pieces += [join.transit, join.held]
            expected[active.request_id] = pieces
        return expected

    def _stopped(self, route: Route, at: int) -> str:
        """The end a train whose request is cancelled underway at block `at`
        of `route` carries on by: the end of the block it stands in opposite
        the one it came in through, or, where it never left its origin, the
        end its route departed by (#836)."""
        if at == 0:
            ends = transit_ends(self._state.layout, route.blocks[0], route.transits[0])
            assert ends is not None  # a route's transits reach its blocks
            return ends[0]
        ends = transit_ends(
            self._state.layout, route.blocks[at], route.transits[at - 1]
        )
        assert ends is not None
        return opposite_end(ends[0])

    def _entered(self, route: Route) -> str:
        """The end of its arrival block a route comes in through."""
        ends = transit_ends(self._state.layout, route.arrival_block, route.transits[-1])
        assert ends is not None  # a route's transits reach its blocks
        return ends[0]

    def _move(
        self, train: str, transit_id: str, into: str, last: bool, join: bool = False
    ) -> None:
        """The command that moves the train, right after its telling: the
        telling's train and block, its transit split into connection and
        transit, and `last`, whether the request ends with this move (#1681).
        `layout` works out the speed (#1659, #1664). `join: true`, sent on a
        join's last move alone, says a person drives it."""
        connection, _, transit = transit_id.partition(".")
        self._bus.publish(
            "tc49/layout/move",
            {
                "train": train,
                "connection": connection,
                "transit": transit,
                "into": into,
                "last": last,
                **({"join": True} if join else {}),
            },
        )

    def _align(self, transit_id: str) -> None:
        """Set the connection to the transit, when it is kept for a train and
        so before the move that takes it (`rules.Align`, rule 3). It is sent
        only for a transit that conflicts with no kept one, the train's own
        included (rule 1).

        Setting the route is the dispatcher's responsibility — it answers for
        the route being free and correctly set up — so `align` is its command
        (ADR-0022). The topic is the layout interface's,
        `tc49/layout/align`, because that is what responds to it; nothing on
        it says the dispatcher sent it. It carries the points the transit
        needs, read from the layout (ADR-0031), so the layout interface throws
        what it is told and holds no table of its own. Always `points`, `[]`
        where nothing needs throwing, and always `reported` on each, `false`
        where the address is not (ADR-0097): the document is quiet, the wire
        explicit.
        """
        connection, _, transit = transit_id.partition(".")
        needed = self._state.layout.connections[connection].points.get(transit, ())
        self._bus.publish(
            "tc49/layout/align",
            {
                "connection": connection,
                "transit": transit,
                "points": [_aligned(point) for point in needed],
            },
        )

    def _throw(self, payload: Payload) -> None:
        """A person throwing a point by hand, passed on unless the point is
        lit (ADR-0068).

        Dropped in silence and to the trace, as every gesture the dispatcher
        cannot act on is (ADR-0034), where the address is one no point on
        this railroad wears — the one a signal wears would change its aspect
        instead — and where any point wearing it lies on the way of a
        transit that is kept, or on the route of a request ahead of its
        train's kept track (`rules.claimed_transits`). Points sharing an address move together,
        so one of them on a lit road is the whole address on it.

        Otherwise it goes out as an `align` naming no transit, carrying the
        one point as asked, `reported` where any point wearing the address is
        (ADR-0097): on `align` and not a topic of its own so that it
        keeps its order against a route's (ADR-0008). The dispatcher keeps no
        record of where it left the point. Every `align` sends all the points
        its transit needs, so the next route over this one sets it again.

        The power does not stop it. Throwing a point on a road nothing is lit
        over commits nothing, which is all power not `on` refuses; with the
        power off the layout stores the row and the point moves
        when power returns (ADR-0054).
        """
        point = wanted_point(payload)
        if point is None:
            return
        connections = self._state.layout.connections
        wearing = [
            (f"{name}.{transit}", each)
            for name, connection in connections.items()
            for transit, needed in connection.points.items()
            for each in needed
            if each.addr == point.addr
        ]
        worn = {transit for transit, _ in wearing}
        if not worn:
            return
        if worn & claimed_transits(self._state.table):
            return
        self._bus.publish(
            "tc49/layout/align",
            {
                "connection": None,
                "transit": None,
                "points": [
                    {
                        "addr": point.addr,
                        "position": point.position,
                        "reported": any(each.reported for _, each in wearing),
                    }
                ],
            },
        )

    def _publish_moving(self) -> None:
        """Whether anything is moving, on `state/moving`: what `layout` reads
        to end a drain by switching the supply off (ADR-0078, ADR-0062).

        A boolean of its own and beside power rather than a value of it: power
        says what a person asked the railroad for, and this says whether the
        railroad has got there. A value that changes nothing publishes
        nothing, as it does for every other state topic here, which is what
        lets this be called wherever `moving` can have moved without a caller
        working out whether it did.
        """
        moving = moving_now(self._state.table, self._state.overdue, self._state.held)
        if moving == self._published_moving:
            return
        self._published_moving = moving
        self._publish("state/moving", {"moving": moving})

    def _publish_aspects(self) -> None:
        """The signalled ends, on a last-value topic, when any of them has
        changed. Every end each time rather than the ones that moved: a late
        subscriber wants the whole picture on connect, not the first change
        after it arrives (BUS.md)."""
        shown = aspects(self._state.table, self._state.power, self._refused())
        if shown != self._aspects:
            self._aspects = shown
            self._bus.publish(ASPECTS, {"aspects": shown})

    def _publish_allocation(self) -> None:
        """The run's picture, on a last-value topic, when any of what it
        carries has moved. Published from the places that move it: a
        request joining the queue, the grant phase that runs it, a split
        mark, and a reading that shows a nose in another block (`_sensed`)."""
        pictured = allocation(self._state.table, self._requests, self._expected())
        if pictured != self._allocation:
            self._allocation = pictured
            self._bus.publish(ALLOCATION, pictured)

    def _publish_disputed(self, blocks: frozenset[str] | None = None) -> None:
        """The blocks the sensors dispute, on a last-value topic, when they
        change — the panel points a person at them, and a panel joining later
        must find them there (ADR-0032). Published from every place that moves
        either side of the comparison: a reading arriving, a placement, and
        whatever starts or ends a move, each of which sweeps. It reads no
        power: the set holds at every value (#1154). `blocks`, where given,
        is the set a transition returned (`Disputed`), and otherwise the
        current table's."""
        found = disputes(disputed(self._state.table) if blocks is None else blocks)
        if found != self._disputed:
            self._disputed = found
            self._publish("state/disputed", found)

    def _publish_unfit(self) -> None:
        """The trains the last rebuild under the same name took off the
        layout, each with the block it stood in and why (#709). Published
        from the constructor whatever it holds, so a joining client is served
        a value and the last build's list does not stand (ADR-0032), and
        again each time a person places one of them."""
        self._bus.publish(
            UNFIT,
            {
                "trains": [
                    {"train": train, "block": block, "why": why}
                    for train, (block, why) in self._unfit.items()
                ]
            },
        )

    def _publish(self, leaf: str, payload: Payload) -> None:
        self._bus.publish(f"tc49/dispatch/{leaf}", payload)
