"""The invariants: what an ADR says the bus shows, read off the retained values
(ADR-0096).

An invariant reads only what the bus shows, never an app's internal state,
so it describes the railroad rather than the code and holds through a rewrite
of the app that keeps it (GLOSSARY.md, Invariant). Each one here is a
function named for the ADR that states it, `adr_<nnnn>_<short_name>`, and the
module is the list of which ADRs state invariants: an issue that adds an ADR
stating one adds its function to `INVARIANTS`.

A function takes a `View` — the retained rows, the loaded drawing and its
roster — and answers one line per breach, `[]` where it holds. Like every
reader of a payload it never raises (BUS.md, rule 4): a row that cannot be
read is read as the readers in `tc49.lib.payload` read it, and a name the
drawing does not hold is a breach where the rule is about the drawing and is
passed over where it is not.

When one is checked is the caller's, and `cross_app` is what it decides by:
an invariant over one app's rows holds after every message, one over several
apps' only once nothing is left to deliver (ADR-0096, decision 3). Nothing
here runs on the railroad: the property suite and the stateful tests call
these (decision 4).

A history invariant reads what the messages so far have said as well: a
`Record` kept by observing each one, since some of what a rule is about — which
transits an `align` has named, for one — no retained row holds (ADR-0096,
decision 1). Its function is handed the record, the view and the message,
before the record observes it, and once with `QUIET` when nothing is left to
deliver, which is where a rule that one message is followed by another is breached. One over
several apps' topics is checked only where every subscriber sees one order
(decision 3). The record is checked with one message per delivery: from the
bus alone it cannot know what an app had heard when it acted, so with two
inputs queued the answer to the first lands behind the second and the bus
shows an order the dispatcher did not act in. The record does not accept
either order for messages within one delivery.

The rules over `layout`'s rows — traction, points, the track and who holds
a train — are here as well. ADR-0089's, that no throttle holds two trains,
holds since `layout` releases a throttle's train before it takes another
(#1050). One is not here: ADR-0085's "while `railroad` says `built:
false`, power does not come on" is not an invariant over the bus: the page
refuses ON, and `layout` answers it so a person can power an unfinished track
plan to test part of it (#889, #1049).

Two state what a signal waits for (#1425), named for ADR-0093.
`adr_0093_points_asked_for_a_proceed`: every end shown as anything but `stop`
has the points of the transit past it wanted at the position that transit
needs, and reported there where the drawing says the point reports.
`adr_0093_points_had_their_gap`: an end leaves `stop` only a point gap after
the last move of each of those points. The `Record` keeps, per address, the
stamp of the last `wanted/point` that changed the position, and the
`point_gap` `state/settings` last said. Both read `wanted/point` and
`device/point`, not `layout`'s word on which transits are set. A third,
`adr_0093_stop_before_a_release` (#2195), states when a signal goes back to
`stop`: at a `track_opened`, no end of the route of the train the track was
kept for whose aspect counts a piece that opens shows better than `stop`. It
reads `track_opened`, `state/aspects` and `state/allocation`, the dispatcher's own
topics, so it is checked after every message.

Two state how a train's leading end is kept beside its facing (#1509), named
for ADR-0019 as the facing rule is.
`adr_0019_facing_and_leading_name_the_same_trains`: the two maps of the facing
row name the same trains, each leading end `head` or `rear`.
`adr_0019_leading_end_changes_only_with_a_turn`: a leading end changes only in
a facing row that also turns the train at rest, or after a
`leading_end_wanted` naming the train, and never on a move. The `Record`
counts the `leading_end_wanted` heard for each train, less one for each change
of its leading end that is no turn at rest.

`ADR-0026` holds only where the dispatcher runs `Incremental`. The strategy
is not on the bus, so the `View` carries no field for it and the caller that
knows it leaves that invariant out.
"""

from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import cast

from bus.bus import Payload
from bus.inventory import (
    DRAINING,
    OCCUPIED,
    OFF,
    ON,
    UNKNOWN,
    Aspect,
    device_topic,
    is_state_topic,
    split_device,
)

from tc49.lib.layout import (
    FACINGS,
    LEADING_ENDS,
    Layout,
    Point,
    block_of,
    end_letter,
    facing_ends,
    opposite_end,
    transit_ends,
)
from tc49.lib.payload import (
    KeptTrack,
    alignment,
    awaited_turns,
    chosen,
    command,
    commanded_power,
    desired_position,
    desired_speed,
    detected,
    gesture,
    grant,
    granted_aspect,
    kept_allocation,
    kept_facing,
    kept_leading,
    link_up,
    moving,
    named_train,
    observed_position,
    overdue,
    placement,
    power,
    readable_id,
    recorded_starts,
    said_point_gap,
    shown_aspects,
    stamp,
    supply,
    taken,
    unknown_sensors,
    wanted_power,
    withdrawal,
)
from tc49.lib.roster import Roster

ALLOCATION = "tc49/dispatch/state/allocation"
ASPECTS = "tc49/dispatch/state/aspects"
MOVING = "tc49/dispatch/state/moving"
UNFIT = "tc49/dispatch/state/unfit"
FACING = "tc49/schedule/state/facing"
POWER = "tc49/layout/state/power"
UNKNOWN_SENSORS = "tc49/layout/state/unknown_sensors"
OVERDUE = "tc49/layout/state/overdue"
SET = "tc49/layout/state/set"
SETTLED_SENSOR = "tc49/layout/state/settled/sensor"
ROUTE_CHOSEN = "tc49/dispatch/route_chosen"
MOVE_GRANTED = "tc49/dispatch/move_granted"
TRACK_KEPT = "tc49/dispatch/track_kept"
TRACK_OPENED = "tc49/dispatch/track_opened"
TRAIN_PLACED = "tc49/dispatch/train_placed"
TRAIN_REMOVED = "tc49/dispatch/train_removed"
TRAIN_JOINED = "tc49/dispatch/train_joined"
REQUEST_COMPLETED = "tc49/dispatch/request_completed"
REQUEST_CANCELLED = "tc49/dispatch/request_cancelled"
REQUEST_REJECTED = "tc49/dispatch/request_rejected"
REQUEST_SUBMITTED = "tc49/dispatch/request_submitted"
CANCEL_WANTED = "tc49/dispatch/cancel_wanted"
REVERSAL_WANTED = "tc49/schedule/reversal_wanted"
LEADING_END_WANTED = "tc49/schedule/leading_end_wanted"
TIMETABLE = "tc49/schedule/state/timetable"
POWER_WANTED = "tc49/layout/power_wanted"
ALIGN = "tc49/layout/align"
MOVE = "tc49/layout/move"
WITHDRAW_WANTED = "tc49/layout/withdraw_wanted"
MOVE_WITHDRAWN = "tc49/layout/move_withdrawn"
RAILROAD = "tc49/layout/state/railroad"
TAKEN = "tc49/layout/state/taken"
WANTED_TRACTION = "tc49/layout/state/wanted/traction"
WANTED_POINT = "tc49/layout/state/wanted/point"
WANTED_TRACK = "tc49/layout/state/wanted/track"
DEVICE_TRACK = "tc49/layout/state/device/track"
DEVICE_LINK = "tc49/layout/state/device/link"
DEVICE_POINT = "tc49/layout/state/device/point"
SETTINGS = "tc49/layout/state/settings"

EVERY_TRACTION = f"{WANTED_TRACTION}/+"
EVERY_SETTLED = f"{SETTLED_SENSOR}/+"
EVERY_POINT = f"{WANTED_POINT}/+"
EVERY_LINK = f"{DEVICE_LINK}/+"
EVERY_REPORT = f"{DEVICE_POINT}/+"
"""The addressed rows a rule reads, one per address, as the filter that
matches them all: a rule about traction reads every car's row."""

ENDED = (REQUEST_COMPLETED, REQUEST_CANCELLED, REQUEST_REJECTED)
"""The three ways a request ends without a placement (ADR-0049)."""

WRITERS = ("tc49/dispatch/", "tc49/schedule/", "tc49/layout/")
"""The prefix each writing app's topics carry: the dispatcher's, the
scheduler's and `layout`'s (BUS.md, rule 1)."""


@dataclass(frozen=True)
class View:
    """What an invariant reads: the retained values — `bus.last_values` — and
    the drawing and roster the run was built on, which no row carries."""

    rows: Mapping[str, Payload]
    layout: Layout
    roster: Roster


@dataclass(frozen=True)
class Invariant:
    adr: str  # "0093"
    states: str  # the rule, one plain sentence
    reads: tuple[str, ...]  # the topics it reads
    breaches: Callable[[View], list[str]]  # one line per breach; [] when it holds


def cross_app(invariant: "Invariant | HistoryInvariant") -> bool:
    """True when `reads` names topics of more than one writing app: tc49/dispatch/ is
    the dispatcher's, tc49/schedule/ the scheduler's, tc49/layout/ layout's (BUS.md, rule 1).
    """
    writers = {
        prefix
        for topic in invariant.reads
        for prefix in WRITERS
        if topic.startswith(prefix)
    }
    return len(writers) > 1


# -- reading the rows ---------------------------------------------------------


@dataclass(frozen=True)
class _Request:
    """One entry of the allocation's `requests`, as far as it can be read."""

    id: str
    train: str
    dest: tuple[str, ...]
    after: str | None
    route: tuple[str, ...] | None  # interleaved block, transit, block, ...
    standing: int | None  # index in `route` of the block its train is in
    join: str | None = None  # the train a join names
    join_granted: bool = False  # a join's last move is granted


def _fields(payload: object) -> dict[str, object]:
    return cast(dict[str, object], payload) if isinstance(payload, dict) else {}


def _trains(view: View) -> dict[str, str]:
    kept = kept_allocation(view.rows.get(ALLOCATION))
    return kept.trains if kept is not None else {}


def _crossing(view: View) -> dict[str, str]:
    kept = kept_allocation(view.rows.get(ALLOCATION))
    return kept.crossing if kept is not None else {}


def _kept(view: View) -> dict[str, KeptTrack]:
    """Each train's kept track, as the allocation gives it."""
    kept = kept_allocation(view.rows.get(ALLOCATION))
    return kept.kept if kept is not None else {}


def _kept_for(view: View) -> dict[str, str]:
    """Each kept block and transit with the train it is kept for."""
    return _kept_for_in(_kept(view))


def _kept_for_in(kept: Mapping[str, KeptTrack]) -> dict[str, str]:
    return {piece: train for train, track in kept.items() for piece in track.pieces}


def _beyond(track: KeptTrack | None, block: str) -> tuple[str, ...]:
    """The pieces of a kept track past `block`, the block the train stands
    in: those kept ahead of it. `()` where `block` is not on it."""
    if track is None or block not in track.pieces:
        return ()
    return track.pieces[track.pieces.index(block) + 1 :]


def _strings(value: object) -> tuple[str, ...] | None:
    if not isinstance(value, list):
        return None
    items = cast(list[object], value)
    if not all(isinstance(item, str) for item in items):
        return None
    return tuple(cast(list[str], items))


def _requests(view: View) -> list[_Request]:
    """The allocation's requests in list order, each one that cannot be read
    passed over."""
    return _requests_in(view.rows.get(ALLOCATION))


def _requests_in(allocation: object) -> list[_Request]:
    listed = _fields(allocation).get("requests")
    if not isinstance(listed, list):
        return []
    read: list[_Request] = []
    for entry in cast(list[object], listed):
        fields = _fields(entry)
        rid, train, after = fields.get("id"), fields.get("train"), fields.get("after")
        join = fields.get("join")
        dest = _strings(fields.get("dest"))
        if not isinstance(rid, str) or not isinstance(train, str) or dest is None:
            continue
        route = _strings(fields.get("route"))
        standing = fields.get("standing")
        if route is not None and not _a_block_of(standing, route):
            continue
        read.append(
            _Request(
                rid,
                train,
                dest,
                after if isinstance(after, str) else None,
                route,
                cast(int, standing) if route is not None else None,
                join if isinstance(join, str) else None,
                fields.get("join_granted") is True,
            )
        )
    return read


def _a_block_of(standing: object, route: tuple[str, ...]) -> bool:
    """Whether `standing` is the index of a block of the interleaved `route`."""
    return (
        isinstance(standing, int)
        and not isinstance(standing, bool)
        and 0 <= standing < len(route)
        and standing % 2 == 0
    )


def _unfit(view: View) -> list[str]:
    """The trains `state/unfit` lists."""
    listed = _fields(view.rows.get(UNFIT)).get("trains")
    if not isinstance(listed, list):
        return []
    return [
        train
        for entry in cast(list[object], listed)
        if isinstance(train := _fields(entry).get("train"), str)
    ]


@dataclass(frozen=True)
class _Journey:
    """A started request's route, split, with where its train is recorded."""

    train: str
    blocks: tuple[str, ...]
    transits: tuple[str, ...]
    standing: int  # index into `blocks` of the block the train is recorded in
    join_granted: bool = False  # a join's last move is granted

    def ahead(self) -> list[int]:
        """The indices into `blocks` past `standing`, each block at the first
        of them only: a block is kept for the nearer visit to it."""
        return [
            i
            for i in range(self.standing + 1, len(self.blocks))
            if self.blocks[i] not in self.blocks[self.standing : i]
        ]


def _journeys(view: View) -> Iterator[_Journey]:
    """Every started request whose train is recorded in the block of its route
    that `standing` names. A route alternates block and transit, from the
    block it starts in to the one it arrives in (BUS.md, `state/allocation`)."""
    trains = _trains(view)
    for request in _requests(view):
        route, standing = request.route, request.standing
        if route is None or standing is None or len(route) % 2 == 0:
            continue
        if trains.get(request.train) == route[standing]:
            yield _Journey(
                request.train,
                route[0::2],
                route[1::2],
                standing // 2,
                request.join_granted,
            )


def _listed(view: View) -> frozenset[str]:
    return unknown_sensors(view.rows.get(UNKNOWN_SENSORS)) or frozenset()


def _overdue(view: View) -> frozenset[str]:
    """The trains `state/overdue` lists, none for no row or an unreadable one."""
    return overdue(view.rows.get(OVERDUE)) or frozenset()


def _proceeding(view: View) -> dict[str, str]:
    """Each end a train's route leaves a block by, to the transit it runs
    through there, where that transit is kept for the train."""
    kept_for = _kept_for(view)
    through: dict[str, str] = {}
    for journey in _journeys(view):
        for block, transit in zip(journey.blocks, journey.transits, strict=False):
            ends = transit_ends(view.layout, block, transit)
            if ends is not None and kept_for.get(transit) == journey.train:
                through[ends[0]] = transit
    return through


def _points(layout: Layout, transit: str) -> tuple[Point, ...]:
    """The points a transit's way needs, `()` for one the drawing has not."""
    name, _, way = transit.partition(".")
    connection = layout.connections.get(name)
    return connection.points.get(way, ()) if connection else ()


def _known_transit(layout: Layout, transit: str) -> bool:
    connection, _, name = transit.partition(".")
    held = layout.connections.get(connection)
    return held is not None and name in held.transits


def _addresses(roster: Roster, train: str) -> tuple[tuple[str, str], ...]:
    """Each car of the train that has an address, with the way round it is
    coupled, in the train's order: what `layout` writes traction to
    (ADR-0045). `()` for a train the roster does not name."""
    made_up = roster.trains.get(train)
    return tuple(
        (coupled.car.addr, coupled.orientation)
        for coupled in (made_up.cars if made_up is not None else ())
        if coupled.car.addr is not None
    )


def _written(topic: str, payload: object) -> tuple[str, float] | None:
    """The address a `wanted/traction` row is for, from its topic, and the
    speed it asks for; None for any other topic, or a speed that cannot be
    read."""
    split = split_device(topic)
    if split is None or split[0] != WANTED_TRACTION:
        return None
    speed = desired_speed(payload)
    return None if speed is None else (split[1], speed)


def _traction(rows: Mapping[str, Payload]) -> dict[str, float]:
    """Every `wanted/traction` row's speed by address, each that cannot be
    read passed over."""
    return {
        written[0]: written[1]
        for topic, payload in rows.items()
        if (written := _written(topic, payload)) is not None
    }


def _dead(rows: Mapping[str, Payload]) -> bool:
    """Whether the hardware reports the supply off or any link down."""
    if DEVICE_TRACK in rows and supply(rows[DEVICE_TRACK]) == OFF:
        return True
    return any(
        not link_up(payload)
        for topic, payload in rows.items()
        if topic.startswith(f"{DEVICE_LINK}/")
    )


# -- the invariants -----------------------------------------------------------


def adr_0001_pass_through(view: View) -> list[str]:
    """A route enters each block by one end and leaves by the other, so a
    terminal block is only first or last on a route
    ([ADR-0001](../../../docs/adr/0001-no-reversal-within-a-route.md))."""
    lines: list[str] = []
    for request in _requests(view):
        route = request.route
        if route is None:
            continue
        blocks, transits = route[0::2], route[1::2]
        for i, block in enumerate(blocks[1:-1], start=1):
            if block in view.layout.terminal_blocks:
                lines.append(f"{request.id} passes through terminal block {block}")
            entered = transit_ends(view.layout, block, transits[i - 1])
            left = transit_ends(view.layout, block, transits[i])
            if entered is None or left is None:
                lines.append(f"{request.id} has a transit that misses {block}")
            elif entered[0] == left[0]:
                lines.append(f"{request.id} enters and leaves {block} by {left[0]}")
    return lines


def adr_0006_no_conflicting_transits(view: View) -> list[str]:
    """No two trains have transits kept for them that conflict: a pair not
    listed `concurrent` at their connection
    ([ADR-0006](../../../docs/adr/0006-conflicts-declared-by-inversion.md))."""
    kept = sorted(
        (piece, train)
        for piece, train in _kept_for(view).items()
        if _known_transit(view.layout, piece)
    )
    lines: list[str] = []
    for i, (one, by) in enumerate(kept):
        for other, also in kept[i + 1 :]:
            if by != also and view.layout.conflicts(one, other):
                lines.append(f"{one} kept for {by} conflicts with {other} of {also}")
    return lines


def adr_0007_route_ends_at_an_arrival(view: View) -> list[str]:
    """A started request's route ends at one of the arrival ends the request
    named ([ADR-0007](../../../docs/adr/0007-requests-name-a-set-of-arrival-ends.md)).
    """
    lines: list[str] = []
    for request in _requests(view):
        route = request.route
        if route is None or len(route) < 3:
            continue
        ends = transit_ends(view.layout, route[-1], route[-2])
        arrival = ends[0] if ends is not None else None
        if arrival not in request.dest:
            lines.append(
                f"{request.id} arrives by {arrival}, not one of {list(request.dest)}"
            )
    return lines


def adr_0019_facing_and_leading_name_the_same_trains(view: View) -> list[str]:
    """In the `tc49/schedule/state/facing` row, every train `facing` names is
    named by `leading` with `head` or `rear`, and every train `leading` names
    is named by `facing` (#1509). Named for
    [ADR-0019](../../../docs/adr/0019-facing-is-scheduler-state.md), as the
    facing rule is.

    The row's two maps are read as they are. `kept_facing` leaves out a train
    they disagree on."""
    row = _fields(view.rows.get(FACING))
    facing, leading = _fields(row.get("facing")), _fields(row.get("leading"))
    lines: list[str] = []
    for train in sorted(facing, key=str):
        if train not in leading:
            lines.append(f"{train} has a facing and no leading end")
        elif leading[train] not in LEADING_ENDS:
            lines.append(f"{train} has the leading end {leading[train]!r}")
    lines += [
        f"{train} has a leading end and no facing"
        for train in sorted(leading, key=str)
        if train not in facing
    ]
    return lines


def adr_0022_points_set_for_the_crossing(view: View) -> list[str]:
    """While a train crosses a transit, every addressed point that transit
    needs is wanted at the position it needs
    ([ADR-0022](../../../docs/adr/0022-a-symbol-carries-its-hardware-address.md),
    with ADR-0031 and ADR-0068).

    The transit crossed and not every one kept: a transit kept ahead of a
    train may still wait for its `align`, held back by a transit of the same
    route it conflicts with (#1430)."""
    lines: list[str] = []
    for train, transit in sorted(_crossing(view).items()):
        name, _, way = transit.partition(".")
        connection = view.layout.connections.get(name)
        for point in connection.points.get(way, ()) if connection else ():
            wanted = desired_position(
                view.rows.get(device_topic(WANTED_POINT, point.addr))
            )
            if wanted != point.position:
                lines.append(
                    f"{train} crosses {transit} with point {point.addr}"
                    f" wanted {wanted or 'nowhere'}, not {point.position}"
                )
    return lines


def adr_0026_two_blocks_ahead(view: View) -> list[str]:
    """Under `Incremental`, no train with a route has more than two blocks
    kept beyond the block it is recorded in
    ([ADR-0026](../../../docs/adr/0026-two-blocks-ahead-is-full-speed.md)).
    A block on its kept track behind that block is kept for its own cars, not
    ahead of it (#1230)."""
    kept = _kept(view)
    lines: list[str] = []
    for journey in _journeys(view):
        here = journey.blocks[journey.standing]
        beyond = _beyond(kept.get(journey.train), here)
        ahead = [piece for piece in beyond if piece in view.layout.blocks]
        if len(ahead) > 2:
            lines.append(f"{journey.train} has {ahead} kept ahead")
    return lines


def adr_0029_block_with_its_transit(view: View) -> list[str]:
    """A block kept ahead of a train is kept together with the transit that
    leads into it
    ([ADR-0029](../../../docs/adr/0029-a-lock-held-ahead-is-a-block-the-check-must-see.md)).
    Ahead is past the block the train is recorded in on its kept track: a
    block behind it is kept for its own cars (#1230)."""
    kept = _kept(view)
    lines: list[str] = []
    for journey in _journeys(view):
        track = kept.get(journey.train)
        beyond = _beyond(track, journey.blocks[journey.standing])
        for i in journey.ahead():
            block, transit = journey.blocks[i], journey.transits[i - 1]
            if block in beyond and transit not in beyond:
                lines.append(
                    f"{journey.train} has {block} kept ahead without {transit}"
                )
    return lines


def adr_0039_unplaced_has_no_facing(view: View) -> list[str]:
    """A train that is not placed has no facing
    ([ADR-0039](../../../docs/adr/0039-a-train-may-be-off-the-layout.md))."""
    facing = kept_facing(view.rows.get(FACING)) or {}
    trains = _trains(view)
    return [
        f"{train} faces {held} and is not placed"
        for train, held in sorted(facing.items())
        if train not in trains
    ]


def _both_listed(
    layout: Layout,
    next_move: tuple[str, str] | None,
    transit: str,
    listed: frozenset[str],
) -> bool:
    """Whether both sensors of the block `transit` enters are listed, where
    `next_move` is the transit out of the block the train's route records it
    in and the block beyond. A crossing no route carries is a restored hint,
    and `layout` drives no move for it to have stopped."""
    into = next_move[1] if next_move is not None and next_move[0] == transit else None
    ends = None if into is None else transit_ends(layout, into, transit)
    return ends is not None and ends[0] in listed and opposite_end(ends[0]) in listed


def adr_0062_moving_while_crossing(view: View) -> list[str]:
    """`moving` is true whenever a train is crossing, unless both sensors of the
    block it is crossing into are listed and `state/taken` does not name the
    train, which `layout` has stopped it at, or `state/overdue` lists the train
    ([ADR-0062](../../../docs/adr/0062-track-power-is-cut-only-when-nothing-is-moving-and-the-layout-checks.md),
    as narrowed by #844, #1152, #1171, #1191 and #1187). A train a throttle
    holds runs on between two unknown sensors, so it counts. A train whose
    request's row carries `join_granted` does not: a person drives a join's
    last move."""
    if moving(view.rows.get(MOVING)):
        return []
    listed = _listed(view)
    overdue_trains = _overdue(view)
    held = taken(view.rows.get(TAKEN))
    joining = {request.train for request in _requests(view) if request.join_granted}
    next_moves = {
        journey.train: (
            journey.transits[journey.standing],
            journey.blocks[journey.standing + 1],
        )
        for journey in _journeys(view)
        if journey.standing < len(journey.transits)
    }
    crossing = sorted(
        train
        for train, transit in _crossing(view).items()
        if train not in overdue_trains
        and train not in joining
        and (
            train in held
            or not _both_listed(view.layout, next_moves.get(train), transit, listed)
        )
    )
    return [f"moving reads false with {crossing} crossing"] if crossing else []


def adr_0063_power_follows_the_hardware(view: View) -> list[str]:
    """Power does not read `on` while `device/track` reads `off` or a
    `device/link` reads `down`
    ([ADR-0063](../../../docs/adr/0063-the-desired-half-may-ask-for-what-the-observed-half-cannot-report.md),
    as amended by ADR-0078). `draining` is held over the fold until the drain
    ends (BUS.md, `state/power`), so it is not read as `on`."""
    if power(view.rows.get(POWER)) != ON or not _dead(view.rows):
        return []
    return ["power reads on while the hardware reports it off or a link down"]


def adr_0071_placed_in_the_drawing(view: View) -> list[str]:
    """Every placed train stands in a block of the loaded drawing
    ([ADR-0071](../../../docs/adr/0071-a-rebuild-under-the-same-name-keeps-the-placements.md)).
    Length is not asked (#1287): a train sent into a shorter block while the
    railroad's settings say `short_blocks` still stands there once a person
    turns the setting off, and a breach would drain the railroad. Neither a
    placement nor a restore judges length either (#1597)."""
    return [
        f"{train} stands in {block}, which the drawing has not"
        for train, block in sorted(_trains(view).items())
        if block not in view.layout.blocks
    ]


def adr_0071_unfit_is_not_placed(view: View) -> list[str]:
    """A train listed on `unfit` is not placed
    ([ADR-0071](../../../docs/adr/0071-a-rebuild-under-the-same-name-keeps-the-placements.md)).
    """
    trains = _trains(view)
    return [
        f"{train} is unfit and placed in {trains[train]}"
        for train in _unfit(view)
        if train in trains
    ]


def adr_0076_placed_holds_its_block(view: View) -> list[str]:
    """The block a placed train stands in is kept for it
    ([ADR-0076](../../../docs/adr/0076-a-broken-lock-table-holds-the-run.md))."""
    kept_for = _kept_for(view)
    return [
        f"{train} stands in {block}, which is kept for {kept_for.get(block, 'nobody')}"
        for train, block in sorted(_trains(view).items())
        if kept_for.get(block) != train
    ]


def adr_0076_crossing_is_placed(view: View) -> list[str]:
    """A crossing train is placed
    ([ADR-0076](../../../docs/adr/0076-a-broken-lock-table-holds-the-run.md))."""
    trains = _trains(view)
    return [
        f"{train} is crossing {transit} and not placed"
        for train, transit in sorted(_crossing(view).items())
        if train not in trains
    ]


def adr_0076_kept_to_the_nose_for_one_train(view: View) -> list[str]:
    """No piece of a train's kept track from its tail up to its nose, the
    transit it is crossing or else the block it stands in, is kept for
    another train as well
    ([ADR-0076](../../../docs/adr/0076-a-broken-lock-table-holds-the-run.md),
    #1171)."""
    kept = kept_allocation(view.rows.get(ALLOCATION))
    if kept is None:
        return []
    lines: list[str] = []
    for train, track in sorted(kept.kept.items()):
        head = kept.crossing.get(train, kept.trains.get(train))
        if head not in track.pieces:
            continue
        for piece in track.pieces[: track.pieces.index(head) + 1]:
            lines += [
                f"{train} has {piece} kept to its nose, which is kept for {other}"
                for other, theirs in sorted(kept.kept.items())
                if other != train and piece in theirs.pieces
            ]
    return lines


def adr_0080_after_follows(view: View) -> list[str]:
    """A request chained with `after` is listed after the request it follows
    ([ADR-0080](../../../docs/adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).
    """
    requests = _requests(view)
    place = {request.id: i for i, request in enumerate(requests)}
    return [
        f"{request.id} follows {request.after} and is listed before it"
        for i, request in enumerate(requests)
        if request.after is not None and place.get(request.after, -1) > i
    ]


def adr_0089_one_train_a_throttle(view: View) -> list[str]:
    """No throttle id holds two trains
    ([ADR-0089](../../../docs/adr/0089-a-throttle-holds-one-train.md))."""
    held = Counter(taken(view.rows.get(TAKEN)).values())
    return [
        f"{throttle} holds {count} trains"
        for throttle, count in sorted(held.items())
        if count > 1
    ]


def adr_0093_stop_without_power(view: View) -> list[str]:
    """While power is not `on`, every signal shows `stop`
    ([ADR-0093](../../../docs/adr/0093-every-signal-along-a-trains-locked-blocks-shows-its-aspect-and-a-passed-signal-shows-stop.md),
    with [ADR-0078](../../../docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)).
    """
    stated = power(view.rows.get(POWER))
    if stated == ON:
        return []
    shown = shown_aspects(view.rows.get(ASPECTS)) or {}
    return [
        f"{end} shows {aspect} with power {stated}"
        for end, aspect in sorted(shown.items())
        if aspect != Aspect.STOP
    ]


def adr_0093_points_asked_for_a_proceed(view: View) -> list[str]:
    """Every end `aspects` shows as anything but `stop` has the points of the
    transit the train runs through it wanted at the position that transit
    needs, and each reported point reporting that position
    ([ADR-0093](../../../docs/adr/0093-every-signal-along-a-trains-locked-blocks-shows-its-aspect-and-a-passed-signal-shows-stop.md),
    with ADR-0097, #1425).

    The transit is the one a train's route leaves the end's block by, kept
    for that train. It reads `wanted/point` and `device/point`, not what
    `layout` says is set."""
    shown = shown_aspects(view.rows.get(ASPECTS)) or {}
    through = _proceeding(view)
    lines: list[str] = []
    for end, aspect in sorted(shown.items()):
        transit = through.get(end)
        if aspect == Aspect.STOP or transit is None:
            continue
        for point in _points(view.layout, transit):
            wanted = desired_position(
                view.rows.get(device_topic(WANTED_POINT, point.addr))
            )
            if wanted != point.position:
                lines.append(
                    f"{end} shows {aspect} over {transit} with point {point.addr}"
                    f" wanted {wanted or 'nowhere'}, not {point.position}"
                )
            lies = observed_position(
                view.rows.get(device_topic(DEVICE_POINT, point.addr))
            )
            if point.reported and lies != point.position:
                lines.append(
                    f"{end} shows {aspect} over {transit} with point {point.addr}"
                    f" reporting {lies or 'nothing'}, not {point.position}"
                )
    return lines


INVARIANTS: tuple[Invariant, ...] = (
    Invariant(
        "0001",
        "A route enters each block by one end and leaves by the other, so a"
        " terminal block is only first or last on a route.",
        (ALLOCATION,),
        adr_0001_pass_through,
    ),
    Invariant(
        "0006",
        "No two trains have transits kept for them that conflict (a pair not"
        " listed `concurrent` at their connection).",
        (ALLOCATION,),
        adr_0006_no_conflicting_transits,
    ),
    Invariant(
        "0007",
        "A started request's route ends at one of the arrival ends the request named.",
        (ALLOCATION,),
        adr_0007_route_ends_at_an_arrival,
    ),
    Invariant(
        "0019",
        "In the facing row, every train `facing` names is named by `leading`"
        " with `head` or `rear`, and every train `leading` names is named by"
        " `facing`.",
        (FACING,),
        adr_0019_facing_and_leading_name_the_same_trains,
    ),
    Invariant(
        "0022",
        "While a train crosses a transit, every addressed point that transit"
        " needs is wanted at the position it needs.",
        (ALLOCATION, EVERY_POINT),
        adr_0022_points_set_for_the_crossing,
    ),
    Invariant(
        "0026",
        "Under `Incremental`, no train has more than two blocks kept beyond the"
        " block it is recorded in.",
        (ALLOCATION,),
        adr_0026_two_blocks_ahead,
    ),
    Invariant(
        "0029",
        "A block kept ahead of a train is kept together with the transit that"
        " leads into it.",
        (ALLOCATION,),
        adr_0029_block_with_its_transit,
    ),
    Invariant(
        "0039",
        "A train that is not placed has no facing.",
        (FACING, ALLOCATION),
        adr_0039_unplaced_has_no_facing,
    ),
    Invariant(
        "0062",
        "`moving` is true whenever a train is crossing, unless both sensors of"
        " the block it is crossing into are listed and `state/taken` does not"
        " name the train, or `state/overdue` lists the train.",
        (MOVING, ALLOCATION, UNKNOWN_SENSORS, OVERDUE, TAKEN),
        adr_0062_moving_while_crossing,
    ),
    Invariant(
        "0063",
        "Power does not read `on` while `device/track` reads `off` or a"
        " `device/link` reads `down`.",
        (POWER, DEVICE_TRACK, EVERY_LINK),
        adr_0063_power_follows_the_hardware,
    ),
    Invariant(
        "0071",
        "Every placed train stands in a block of the loaded drawing.",
        (ALLOCATION,),
        adr_0071_placed_in_the_drawing,
    ),
    Invariant(
        "0071",
        "A train listed on `unfit` is not placed.",
        (UNFIT, ALLOCATION),
        adr_0071_unfit_is_not_placed,
    ),
    Invariant(
        "0076",
        "The block a placed train stands in is kept for it.",
        (ALLOCATION,),
        adr_0076_placed_holds_its_block,
    ),
    Invariant(
        "0076",
        "A crossing train is placed.",
        (ALLOCATION,),
        adr_0076_crossing_is_placed,
    ),
    Invariant(
        "0076",
        "No piece of a train's kept track from its tail up to its nose is kept"
        " for another train as well.",
        (ALLOCATION,),
        adr_0076_kept_to_the_nose_for_one_train,
    ),
    Invariant(
        "0080",
        "A request chained with `after` is listed after the request it follows.",
        (ALLOCATION,),
        adr_0080_after_follows,
    ),
    Invariant(
        "0089",
        "No throttle id holds two trains.",
        (TAKEN,),
        adr_0089_one_train_a_throttle,
    ),
    Invariant(
        "0093",
        "While power is not `on`, every signal shows `stop`.",
        (ASPECTS, POWER),
        adr_0093_stop_without_power,
    ),
    Invariant(
        "0093",
        "Every end shown as anything but `stop` has the points of the transit"
        " the train runs through it wanted at the position that transit needs,"
        " and each reported point reporting that position.",
        (ASPECTS, ALLOCATION, EVERY_POINT, EVERY_REPORT),
        adr_0093_points_asked_for_a_proceed,
    ),
)


# -- the record of the messages -----------------------------------------------

QUIET = ""
"""The topic a history invariant is handed once nothing is left to deliver: a
rule that one message is followed by another is breached when the bus goes
quiet without it."""


def _held(payload: object) -> tuple[str, list[str]] | None:
    """The train and resources a `track_kept` or `track_opened` names."""
    fields = _fields(payload)
    train, resources = fields.get("train"), _strings(fields.get("pieces"))
    if not isinstance(train, str) or resources is None:
        return None
    return train, list(resources)


def _leading_changed(before: object, after: object) -> frozenset[str]:
    """The trains whose leading end a `state/facing` value changes, `before`
    being the row it replaces: each train both name, with the other leading
    end."""
    led, leads = kept_leading(before) or {}, kept_leading(after) or {}
    return frozenset(
        train for train in led.keys() & leads.keys() if led[train] != leads[train]
    )


def _turned_at_rest(before: object, after: object) -> frozenset[str]:
    """The trains a `state/facing` value turns at rest, `before` being the
    row it replaces: the train's facing names the same block and the other
    run, and its leading end changes to the other value (#1509)."""
    old, new = kept_facing(before) or {}, kept_facing(after) or {}
    return frozenset(
        train
        for train in _leading_changed(before, after)
        if block_of(old[train]) == block_of(new[train])
        and {end_letter(old[train]), end_letter(new[train])} == set(FACINGS)
    )


class Record:
    """What the messages so far have said, kept by observing every one.

    It starts from the retained rows and keeps them as it hears them, so a
    `View` over `rows` is the bus as an observer of these messages saw it.
    Each train's kept track is the last allocation's, as the picture gives
    it, and no event changes it: a sweep's events come before its
    allocation. The placements and the crossing trains are the last
    allocation's too, carried forward by every event that moves them. Each
    sensor's level is its last `state/settled/sensor`.

    A `move_withdrawn` counts where a `withdraw_wanted` has named that move
    for its train since the train was last told, placed or removed (#1068,
    #1499): its train is no longer crossing. Any other is dropped.
    """

    def __init__(
        self,
        layout: Layout,
        rows: Mapping[str, Payload] | None = None,
        roster: Roster | None = None,
    ):
        self.layout = layout
        self.roster = roster if roster is not None else Roster("", {})
        self.rows: dict[str, Payload] = {}
        self.readings: dict[str, bool] = {}  # sensor -> its last settled level
        self.trains: dict[str, str] = {}
        self.crossing: dict[str, str] = {}
        # train -> its kept track, as the last allocation gave it
        self.kept: dict[str, KeptTrack] = {}
        self.requests: dict[str, str] = {}  # id -> train, until it ends
        self.submitted: dict[str, str] = {}  # id -> train, as submitted, until it ends
        self.listed: tuple[str, ...] = ()  # the last allocation's ids, in order
        self.joins: dict[str, str] = {}  # id -> the train a join names
        self.routes: dict[str, tuple[str, ...]] = {}  # id -> route, once chosen
        self.granted_ids: set[str] = set()  # ids granted a move, until they end
        # ids cancelled after a move was granted them, until they end
        self.cancelled: set[str] = set()
        # train -> the transit and block of the move a `withdraw_wanted` asked
        # back, until `layout` answers, the train is told again, placed or
        # removed
        self.asked: dict[str, tuple[str, str]] = {}
        self.turns: Counter[str] = Counter()  # facing changes a train is owed
        # `leading_end_wanted` heard for a train, less its leading end
        # changes that are no turn at rest
        self.fronts: Counter[str] = Counter()
        self.heard_occupied: set[str] = set()  # read so at the last quiet, and since
        self.placed_over: dict[str, str] = {}  # a block left, to its holder
        self.awaited: dict[str, str] = {}  # end -> aspect a grant showed
        self.cut_wanted = False  # `power_wanted: off` since power changed
        self.pressed: str | None = None  # the last `power_wanted` word, likewise
        # train -> transit and aspect of its last grant, until its `move`
        self.granted: dict[str, tuple[str, str | None]] = {}
        # train -> the far sensor of the block its last `move_granted` enters,
        # until its next grant, placement, removal or answered `move_withdrawn`
        self.granted_far: dict[str, str] = {}
        self.named: set[str] = set()  # every transit an `align` has named
        # train -> the transit and block of a move withdrawn before its `move`
        # came, which `layout` drops when it does (#1080)
        self.withdrawn: dict[str, tuple[str, str]] = {}
        self.signs: dict[str, float] = {}  # addr -> its last nonzero speed, until 0
        self.resting: set[str] = set()  # addrs owed a 0 since `layout` came up
        self.starting: set[str] = set()  # topics owed an `off` since then
        self.cut = False  # the supply cut, until `power_wanted: on`
        self.removed: dict[str, str] = {}  # addr -> train taken off, owed a 0
        # trains a throttle held at their `train_removed`, until `state/taken`
        self.unreleased: set[str] = set()
        # what `state/settings` last said that read; none asked until the row
        # says one
        self.point_gap = 0.0
        self.moved: dict[str, float] = {}  # addr -> stamp of its last move
        # end -> the stamp of the `aspects` it left `stop` at, since the last
        # quiet
        self.left_stop: dict[str, float] = {}
        # train -> the last block of the route of the join it completed at
        # "joined", until its placement, its removal or the next allocation
        self.joins_completed: dict[str, str] = {}
        for topic, payload in (rows or {}).items():
            self.rows[topic] = payload
            if topic == ALLOCATION:
                self._allocation(payload)
            elif topic == SETTINGS:
                self.point_gap = said_point_gap(payload) or 0.0

    def _facing(self) -> dict[str, str]:
        """Train to its facing, as the last `state/facing` row gives it."""
        return kept_facing(self.rows.get(FACING)) or {}

    def keeping(self, piece: str) -> str | None:
        """The train `piece` is kept for, None where it is open."""
        return _kept_for_in(self.kept).get(piece)

    def kept_to_the_nose(self, train: str) -> tuple[str, ...]:
        """The pieces of the train's kept track from its tail up to where its
        nose was last shown: the transit it is crossing, or else the block it
        stands in. `()` where neither is on its kept track."""
        track = self.kept.get(train)
        pieces = () if track is None else track.pieces
        for head in (self.crossing.get(train), self.trains.get(train)):
            if head in pieces:
                return pieces[: pieces.index(head) + 1]
        return ()

    def _reading_occupied(self) -> frozenset[str]:
        """The blocks either of whose sensors last read occupied."""
        return frozenset(
            block_of(sensor) for sensor, occupied in self.readings.items() if occupied
        )

    def observe(self, topic: str, payload: Payload) -> None:
        if topic == QUIET:
            self.heard_occupied = set(self._reading_occupied())
            self.left_stop.clear()
        elif topic == ALLOCATION:
            self._allocation(payload)
        elif topic == ROUTE_CHOSEN:
            found = chosen(payload)
            if found is not None:
                self.routes.setdefault(found.id, found.route)
        elif topic == MOVE_GRANTED:
            self._granted(payload)
        elif topic == TRACK_OPENED:
            self._released(payload)
        elif topic == TRAIN_PLACED:
            self._placed(payload)
        elif topic == TRAIN_REMOVED:
            train = named_train(payload)
            if train is not None:
                if train in taken(self.rows.get(TAKEN)):
                    self.unreleased.add(train)
                self.trains.pop(train, None)
                self.crossing.pop(train, None)
                self.withdrawn.pop(train, None)
                self.asked.pop(train, None)
                self.granted_far.pop(train, None)
                self.joins_completed.pop(train, None)
                for addr, _orientation in _addresses(self.roster, train):
                    self.removed[addr] = train
        elif topic == REQUEST_SUBMITTED:
            rid, train = readable_id(payload), named_train(payload)
            if rid is not None and train is not None:
                self.submitted[rid] = train
            # A join's last move can be granted before an allocation lists
            # the join: its train already stands in the block before.
            wanted = gesture(payload)
            if rid is not None and wanted is not None and wanted.join is not None:
                self.joins[rid] = wanted.join
        elif topic in ENDED:
            rid = readable_id(payload)
            if topic == REQUEST_COMPLETED and rid in self.joins:
                self._join_completed(rid)
            self._ended(rid)
        elif topic == WITHDRAW_WANTED:
            # The dispatcher asks `layout` to take back the train's last
            # telling: at a cancel, at a restart, or for an unexplained
            # reading ahead of a train whose head is short of its exit sensor
            # (#1499, rules 7 and 19).
            withdrawn = withdrawal(payload)
            if withdrawn is not None:
                self.asked[withdrawn.train] = (withdrawn.transit, withdrawn.into)
        elif topic == MOVE_WITHDRAWN:
            # `layout` took back the move a `withdraw_wanted` asked back, and
            # its train is no longer crossing (#1068, #1499). It may come for
            # a train with no request: after a cancel and after a restart.
            withdrawn = withdrawal(payload)
            if withdrawn is not None and self.asked.get(withdrawn.train) == (
                withdrawn.transit,
                withdrawn.into,
            ):
                train = withdrawn.train
                del self.asked[train]
                self.crossing.pop(train, None)
                self.granted_far.pop(train, None)
                granted = self.granted.get(train)
                if granted is not None and granted[0] == withdrawn.transit:
                    self.withdrawn[train] = (withdrawn.transit, withdrawn.into)
        elif topic == CANCEL_WANTED:
            rid = readable_id(payload)
            if rid in self.granted_ids:
                self.cancelled.add(rid)
        elif topic == REVERSAL_WANTED:
            train = named_train(payload)
            if train is not None:
                self.turns[train] += 1
        elif topic == LEADING_END_WANTED:
            train = named_train(payload)
            if train is not None:
                self.fronts[train] += 1
        elif topic == FACING:
            before = self.rows.get(FACING)
            old = kept_facing(before) or {}
            new = kept_facing(payload) or {}
            turned = _turned_at_rest(before, payload)
            for train in _leading_changed(before, payload) - turned:
                if self.fronts[train] > 0:
                    self.fronts[train] -= 1
            for train in old.keys() & new.keys():
                if train in turned and self.turns_out(train):
                    # The grant still owes the facing change of the arrival.
                    continue
                if old[train] != new[train] and self.turns[train] > 0:
                    self.turns[train] -= 1
        elif topic == ASPECTS:
            self.awaited.clear()
            self._left_stop(payload)
        elif topic == POWER_WANTED:
            wanted = wanted_power(payload)
            self.pressed = wanted or self.pressed
            if wanted == OFF:
                self.cut_wanted = True
            elif wanted == ON:
                self.cut = False
        elif topic == POWER:
            self.cut = self.cuts(payload) or (self.cut and power(payload) == OFF)
            self.cut_wanted = False
            self.pressed = None
            self.starting.discard(POWER)
        elif topic == ALIGN:
            aligning = alignment(payload)
            if aligning is not None and aligning.transit_id is not None:
                self.named.add(aligning.transit_id)
        elif topic == MOVE:
            self._commanded(payload)
        elif topic == RAILROAD and payload != self.rows.get(RAILROAD):
            # A value the record already holds is the retained row handed to
            # a late subscriber, and not `layout` coming up.
            self.resting = {
                addr for addr, speed in _traction(self.rows).items() if speed != 0.0
            }
            self.starting = {POWER, WANTED_TRACK}
        elif topic == WANTED_TRACK:
            self.starting.discard(WANTED_TRACK)
        elif topic == TAKEN:
            self.unreleased.clear()
        elif topic == SETTINGS:
            self._settings(payload)
        elif (split := split_device(topic)) is not None and split[0] == SETTLED_SENSOR:
            self._sensor(split[1], payload)
        elif split is not None and split[0] == WANTED_POINT:
            self._point(split[1], topic, payload)
        elif (written := _written(topic, payload)) is not None:
            self._wrote(*written)
        if is_state_topic(topic):
            self.rows[topic] = payload

    def _allocation(self, payload: object) -> None:
        kept = kept_allocation(payload)
        if kept is not None:
            self.trains, self.crossing = dict(kept.trains), dict(kept.crossing)
        self.kept = {} if kept is None else dict(kept.kept)
        listed = _requests_in(payload)
        self.requests = {request.id: request.train for request in listed}
        self.listed = tuple(request.id for request in listed)
        self.joins = {
            request.id: request.join for request in listed if request.join is not None
        }
        self.routes = {
            request.id: request.route or self.routes[request.id]
            for request in listed
            if request.route is not None or request.id in self.routes
        }
        self.placed_over.clear()
        self.joins_completed.clear()

    def _left_stop(self, payload: object) -> None:
        """An `aspects`: each end it shows as anything but `stop` that the row
        before showed at `stop` left it at this row's stamp (#1427)."""
        at = stamp(payload)
        if at is None:
            return
        old = shown_aspects(self.rows.get(ASPECTS)) or {}
        for end, aspect in (shown_aspects(payload) or {}).items():
            if aspect != Aspect.STOP and old.get(end, Aspect.STOP) == Aspect.STOP:
                self.left_stop.setdefault(end, at)

    def _point(self, addr: str, topic: str, payload: object) -> None:
        """A `wanted/point`: one at another position than the row showed
        moves the point at its stamp, and one at the same position moves
        nothing (#1427)."""
        position, at = desired_position(payload), stamp(payload)
        if (
            position is not None
            and at is not None
            and position != desired_position(self.rows.get(topic))
        ):
            self.moved[addr] = at

    def _settings(self, payload: object) -> None:
        """A `state/settings`: a `point_gap` that reads is the value held, and
        one that does not leaves it."""
        gap = said_point_gap(payload)
        if gap is not None:
            self.point_gap = gap

    def _sensor(self, end: str, payload: object) -> None:
        """A sensor's settled level (#1168). `unknown` changes nothing."""
        level = detected(payload)
        if level != UNKNOWN:
            self.readings[end] = level == OCCUPIED
            self.heard_occupied &= self._reading_occupied()

    def _granted(self, payload: object) -> None:
        granted, rid = grant(payload), readable_id(payload)
        if granted is None or rid is None:
            return
        self.asked.pop(granted.train, None)
        ends = transit_ends(self.layout, granted.into, granted.transit)
        aspect = granted_aspect(payload)
        self.granted[granted.train] = (granted.transit, aspect)
        self.granted_ids.add(rid)
        if ends is None:
            self.granted_far.pop(granted.train, None)
        else:
            self.granted_far[granted.train] = opposite_end(ends[0])
        self.crossing[granted.train] = granted.transit
        self.turns[granted.train] += 1
        if ends is not None and aspect is not None:
            shown = shown_aspects(self.rows.get(ASPECTS)) or {}
            if shown.get(ends[1], Aspect.STOP) != aspect:
                self.awaited[ends[1]] = aspect

    def ends_a_join(self, train: str, block: str) -> bool:
        """Whether `block` is the last block of the route of a request of
        `train` that carries a join."""
        return any(
            self.routes.get(rid, ())[-1:] == (block,)
            for rid in self.joins
            if train in (self.requests.get(rid), self.submitted.get(rid))
        )

    def _released(self, payload: object) -> None:
        held = _held(payload)
        if held is None:
            return
        train, resources = held
        for resource in resources:
            if self.placed_over.get(resource) == train:
                del self.placed_over[resource]
        if self.crossing.get(train) in resources:
            del self.crossing[train]

    def _placed(self, payload: object) -> None:
        placed = placement(payload)
        if placed is None:
            return
        self.withdrawn.pop(placed.train, None)
        self.asked.pop(placed.train, None)
        self.joins_completed.pop(placed.train, None)
        if placed.block is None:
            return
        self.granted_far.pop(placed.train, None)
        train, block = placed.train, placed.block
        before = self.trains.get(train)
        holder = None if before is None else self.keeping(before)
        if before is not None and holder not in (None, train):
            self.placed_over[before] = holder
        self.trains[train] = block
        self.crossing.pop(train, None)
        self.turns[train] += 1

    def _join_completed(self, rid: str | None) -> None:
        """A join ended by "joined": a person said its train is in its
        route's last block, where `train_placed` stands it next."""
        train = None if rid is None else self.requests.get(rid)
        route = None if rid is None else self.routes.get(rid)
        if train is not None and route:
            self.joins_completed[train] = route[-1]

    def _ended(self, rid: str | None) -> None:
        if rid is None:
            return
        self.requests.pop(rid, None)
        self.submitted.pop(rid, None)
        self.routes.pop(rid, None)
        self.granted_ids.discard(rid)
        self.cancelled.discard(rid)

    def cuts(self, payload: object) -> bool:
        """Whether this `state/power` is the supply cut: `off` with
        `power_wanted: off` or `draining` the last word pressed, or ending a
        drain. Not `off` after `on` was pressed, nor from `on` with nothing
        pressed: that is the hardware reading the supply off, which no person
        asked for."""
        if power(payload) != OFF or POWER not in self.rows:
            return False
        was = power(self.rows[POWER])
        if was == OFF or self.pressed == ON:
            return False
        return self.pressed in (OFF, DRAINING) or was == DRAINING

    def turns_out(self, train: str) -> bool:
        """Whether the scheduler turns `train` at rest for a move out of a
        terminal block: the nose of the facing it holds is at an end no
        transit leaves, and its last move granted (`granted_far`) leaves by
        the other end of that block (#1509). A train is not turned on its
        arrival there (#1518)."""
        facing = self._facing().get(train)
        far = self.granted_far.get(train)
        if facing is None or end_letter(facing) not in FACINGS or far is None:
            return False
        tail, nose = facing_ends(facing)
        return not self.layout.transits_at(nose) and opposite_end(far) in {
            across for _, across in self.layout.transits_at(tail)
        }

    def _commanded(self, payload: object) -> None:
        commanded = command(payload)
        if commanded is None:
            return
        withdrawn = self.withdrawn.pop(commanded.train, None)
        if withdrawn == (commanded.transit_id, commanded.into):
            return
        self.resting.clear()
        self.granted.pop(commanded.train, None)

    def _wrote(self, addr: str, speed: float) -> None:
        """A speed `layout` wrote on `addr`: whatever 0 it owed is written."""
        self.removed.pop(addr, None)
        self.resting.discard(addr)
        if speed == 0.0:
            self.signs.pop(addr, None)
        else:
            self.signs[addr] = speed


@dataclass(frozen=True)
class HistoryInvariant:
    adr: str
    states: str
    reads: tuple[str, ...]
    # Called on each message, before `Record.observe`, and with `QUIET`.
    breaches: Callable[[Record, View, str, Payload], list[str]]


def _owed(owed: Mapping[str, str], why: str) -> list[str]:
    """One line per train with cars still owed a 0, which `why`."""
    trains: dict[str, list[str]] = {}
    for addr, train in sorted(owed.items()):
        trains.setdefault(train, []).append(addr)
    return [
        f"{train} {why} and {addrs} were never written 0"
        for train, addrs in sorted(trains.items())
    ]


# -- the history invariants ---------------------------------------------------


def adr_0002_route_is_fixed(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """Once a request has a route, the route does not change until the
    request ends
    ([ADR-0002](../../../docs/adr/0002-fixed-route-per-request.md))."""
    stated: list[tuple[str, tuple[str, ...]]] = []
    if topic == ROUTE_CHOSEN:
        found = chosen(payload)
        if found is not None:
            stated.append((found.id, found.route))
    elif topic == ALLOCATION:
        stated = [
            (request.id, request.route)
            for request in _requests_in(payload)
            if request.route is not None
        ]
    return [
        f"{rid} was routed {list(record.routes[rid])} and is now {list(route)}"
        for rid, route in stated
        if record.routes.get(rid, route) != route
    ]


def adr_0019_facing_turns_on_a_move(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A train's facing changes only when it makes a move, is turned at rest
    or is placed, never when a route is chosen
    ([ADR-0019](../../../docs/adr/0019-facing-is-scheduler-state.md)).

    A train is turned at rest by a `reversal_wanted` gesture or by a
    turn-round entry of the loaded timetable. The scheduler applies such an
    entry with no gesture (#1353). So a facing change is also allowed for a
    train where the last `tc49/schedule/state/timetable` row reads `running`
    and lists a turn-round entry for that train as `later` or `held`. The
    facing row is published before the row that lists the entry as `ended`.
    While such an entry waits, any change of that train's facing is allowed.

    The scheduler also turns a train at rest itself, in two cases. A turn
    at rest is a facing row in which the train's facing names the same
    block and the other run, and its leading end changes to the other value.

    - Out of a terminal block (#1509): the nose of the facing the train held
      is at an end no transit leaves, and a move granted to the train out of
      that block by its other end is outstanding (`Record.turns_out`). The
      grant still allows the facing change of the arrival. The grant of the
      move into the block allows no turn (#1518).
    - In a timetable start block, when a request from Send to start blocks
      completes (#2118): the last `tc49/schedule/state/timetable` row
      records the new facing for the train at its start block. That is `stop.trains` where the row has
      `stop`, and the row's `trains` otherwise (`recorded_starts`, #1672).
    """
    if topic != FACING:
        return []
    old = kept_facing(record.rows.get(FACING)) or {}
    new = kept_facing(payload) or {}
    turning = awaited_turns(record.rows.get(TIMETABLE))
    starts = recorded_starts(record.rows.get(TIMETABLE))
    turned = _turned_at_rest(record.rows.get(FACING), payload)
    return [
        f"{train} turned from {old[train]} to {new[train]} with no move"
        for train in sorted(old.keys() & new.keys())
        if old[train] != new[train]
        and record.turns[train] == 0
        and train not in turning
        and not (
            train in turned
            and (record.turns_out(train) or starts.get(train) == new[train])
        )
    ]


def adr_0019_leading_end_changes_only_with_a_turn(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A train's leading end changes only in a `state/facing` message that
    also turns the train at rest, or after a `leading_end_wanted` naming the
    train. It never changes on a move (#1509). Named for
    [ADR-0019](../../../docs/adr/0019-facing-is-scheduler-state.md), as the
    facing rule is.

    Read of each train the row named before the message and names after it.
    A train the row did not name before gains a leading end with its facing,
    and is not judged. A turn at rest is a message in which the train's facing
    names the same block and the other run. Each `leading_end_wanted` allows
    one change (`Record.fronts`). A message that moves the train's facing to
    another block and changes its leading end is a breach, whatever was heard.
    """
    if topic != FACING:
        return []
    before = record.rows.get(FACING)
    old, new = kept_facing(before) or {}, kept_facing(payload) or {}
    led, leads = kept_leading(before) or {}, kept_leading(payload) or {}
    turned = _turned_at_rest(before, payload)
    lines: list[str] = []
    for train in sorted(_leading_changed(before, payload) - turned):
        changed = f"{train}'s leading end changed from {led[train]} to {leads[train]}"
        if block_of(old[train]) != block_of(new[train]):
            lines.append(
                f"{changed} as its facing moved from {old[train]} to {new[train]}"
            )
        elif record.fronts[train] == 0:
            lines.append(f"{changed} with no turn at rest and no leading_end_wanted")
    return lines


def adr_0025_grant_shows_its_aspect(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A grant's aspect equals the aspect `aspects` shows at the end the move
    leaves by
    ([ADR-0025](../../../docs/adr/0025-a-signal-is-what-the-dispatcher-tells-the-driver.md),
    with ADR-0093): the one already shown, or the next one shown."""
    if topic != ASPECTS:
        return []
    shown = shown_aspects(payload) or {}
    return [
        f"{end} shows {shown.get(end, Aspect.STOP)}, a grant from it {aspect}"
        for end, aspect in sorted(record.awaited.items())
        if shown.get(end, Aspect.STOP) != aspect
    ]


def adr_0025_move_follows_its_grant(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """Each `move` follows a grant that names the same train and transit,
    and a grant at `stop` gets no `move`
    ([ADR-0025](../../../docs/adr/0025-a-signal-is-what-the-dispatcher-tells-the-driver.md),
    #1664)."""
    commanded = command(payload) if topic == MOVE else None
    if commanded is None:
        return []
    train, transit = commanded.train, commanded.transit_id
    granted = record.granted.get(train)
    if granted is None or granted[0] != transit:
        return [f"{train} moves over {transit} with no grant for it"]
    if granted[1] == Aspect.STOP:
        return [f"{train} moves over {transit} on a grant at stop"]
    return []


def adr_0031_move_follows_its_align(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """Each `move` follows an `align` that names its transit
    ([ADR-0031](../../../docs/adr/0031-the-layout-carries-the-points-a-transit-needs.md)).
    """
    commanded = command(payload) if topic == MOVE else None
    if commanded is None or commanded.transit_id in record.named:
        return []
    return [f"{commanded.train} moves over {commanded.transit_id} before an align"]


def adr_0047_no_grant_while_crossing(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """No `move_granted` for a train the allocation lists as crossing
    ([ADR-0047](../../../docs/adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)).
    A train is no longer crossing from a `move_withdrawn` that answers a
    `withdraw_wanted` heard since it was last told, placed or removed,
    whatever the sensors read, and its request, where it was not cancelled,
    is granted the move again (#1499)."""
    granted = grant(payload) if topic == MOVE_GRANTED else None
    if granted is None or granted.train not in record.crossing:
        return []
    crossing = record.crossing[granted.train]
    return [f"{granted.train} granted {granted.transit} while crossing {crossing}"]


def adr_0049_placed_has_no_request(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """When `train_placed` or `train_removed` is published, the train has no
    request left in the allocation
    ([ADR-0049](../../../docs/adr/0049-a-request-ends-by-cancellation-as-well-as-by-arrival.md)).

    "Joined" completes a join and then places its train in the route's last
    block, while a request chained after it is still listed and not started.
    So a `train_placed` naming the train and block of a join's
    `request_completed` since the last allocation leaves out that train's
    requests with no route."""
    if topic not in (TRAIN_PLACED, TRAIN_REMOVED):
        return []
    train = named_train(payload)
    placed = placement(payload) if topic == TRAIN_PLACED else None
    joined = (
        placed is not None
        and placed.block is not None
        and record.joins_completed.get(placed.train) == placed.block
    )
    return [
        f"{train} is {topic.rsplit('_', 1)[-1]} with {rid} left"
        for rid, holder in sorted(record.requests.items())
        if holder == train and not (joined and rid not in record.routes)
    ]


def adr_0049_no_grant_after_cancel(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A request cancelled after a `move_granted` of it gets no further grant
    before it ends
    ([ADR-0049](../../../docs/adr/0049-a-request-ends-by-cancellation-as-well-as-by-arrival.md)).
    """
    rid = readable_id(payload) if topic == MOVE_GRANTED else None
    if rid is None or rid not in record.cancelled:
        return []
    return [f"{rid} was granted a move after it was cancelled"]


def adr_0054_traction_zeroed_at_start(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """When `layout` starts, every retained traction row is set to 0 before
    any move
    ([ADR-0054](../../../docs/adr/0054-the-railroad-comes-up-at-rest-and-points-replay.md)).
    `layout` starting is its `state/railroad`, the first thing it says."""
    if topic != MOVE or not record.resting:
        return []
    return [f"a move with {sorted(record.resting)} not zeroed since the start"]


def adr_0060_new_railroad_only_while_off(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """`railroad` names a new railroad only while power reads `off`, except
    on a box with none loaded yet
    ([ADR-0060](../../../docs/adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md)).
    """
    if topic != RAILROAD:
        return []
    was = _fields(record.rows.get(RAILROAD)).get("name")
    name = _fields(payload).get("name")
    if not was or not isinstance(name, str) or name in ("", was):
        return []
    stated = power(record.rows.get(POWER))
    if stated == OFF:
        return []
    return [f"{name} loaded over {was} with power {stated}"]


def adr_0062_drain_ends_at_a_stand(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """`layout` writes `wanted/track: off` only while `moving` reads
    `false`, unless `power_wanted: off` was pressed or `layout` is coming up
    ([ADR-0062](../../../docs/adr/0062-track-power-is-cut-only-when-nothing-is-moving-and-the-layout-checks.md),
    as amended by ADR-0078)."""
    if topic != WANTED_TRACK or commanded_power(payload) != OFF:
        return []
    if record.cut_wanted or WANTED_TRACK in record.starting:
        return []
    if not moving(record.rows.get(MOVING)):
        return []
    return ["wanted/track written off while moving"]


def adr_0069_removed_is_stopped(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """On `train_removed`, `layout` writes speed 0 for every addressed car of
    that train
    ([ADR-0069](../../../docs/adr/0069-a-train-comes-off-while-running-and-its-track-opens-when-it-reads-clear.md)).
    """
    if topic != QUIET:
        return []
    return _owed(record.removed, "was taken off")


def adr_0074_comes_up_off(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """The railroad comes up with power `off` and `wanted/track` `off`
    ([ADR-0074](../../../docs/adr/0074-a-person-commands-track-power-and-it-is-cut-when-layout-goes-silent.md),
    as amended by ADR-0078)."""
    if topic not in record.starting:
        return []
    said = power(payload) if topic == POWER else commanded_power(payload)
    return [] if said == OFF else [f"layout came up with {topic} {said}"]


def adr_0077_not_into_occupied(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """No move is granted into, and no piece kept for a train on, a block
    with a sensor heard reading occupied, whoever it is kept for, unless the
    block is on the train's kept track up to its nose or is the last block of
    the route of the train's request that carries a join
    ([ADR-0077](../../../docs/adr/0077-a-train-is-not-sent-into-a-block-that-reads-occupied-and-a-move-ends-on-both-readings.md),
    #1171).

    A reading counts once the bus has gone quiet over it, so every app has
    heard it: a grant can cross one still in flight, and with no drain to stop
    the sweeps that is an ordinary order of delivery (#1154). A stuck detector
    is what this catches, and it stays stuck.
    """
    if topic == MOVE_GRANTED:
        granted = grant(payload)
        if (
            granted is not None
            and granted.into in record.heard_occupied
            and granted.into not in record.kept_to_the_nose(granted.train)
            and not record.ends_a_join(granted.train, granted.into)
        ):
            return [
                f"{granted.train} granted into {granted.into}, which reads occupied"
            ]
    elif topic == TRACK_KEPT:
        held = _held(payload)
        if held is not None:
            return [
                f"{resource} kept for {held[0]}, which reads occupied"
                for resource in held[1]
                if resource in record.heard_occupied
                and resource not in record.kept_to_the_nose(held[0])
                and not record.ends_a_join(held[0], resource)
            ]
    return []


def adr_0077_placement_releases_its_own(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A placement opens the train's previous block only if it was kept for
    the train
    ([ADR-0077](../../../docs/adr/0077-a-train-is-not-sent-into-a-block-that-reads-occupied-and-a-move-ends-on-both-readings.md)).
    """
    kept = kept_allocation(payload) if topic == ALLOCATION else None
    if kept is None:
        return []
    kept_for = _kept_for_in(kept.kept)
    return [
        f"{block}, kept for {holder}, was opened by a placement"
        for block, holder in sorted(record.placed_over.items())
        if kept_for.get(block) != holder
    ]


def adr_0078_nothing_commits_without_power(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """While power reads `draining` or `off`, no route is chosen and no move
    granted
    ([ADR-0078](../../../docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)).
    """
    if topic not in (ROUTE_CHOSEN, MOVE_GRANTED):
        return []
    stated = power(record.rows.get(POWER))
    if stated == ON:
        return []
    return [f"{topic.rsplit('/', 1)[-1]} {readable_id(payload)} with power {stated}"]


def adr_0078_cut_leaves_the_railroad_at_rest(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """From the supply cut until `power_wanted: on`, `wanted/track` reads
    `off` and every traction row reads 0
    ([ADR-0078](../../../docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md),
    with ADR-0101). A cut is `off` after `power_wanted: off` or at the end
    of a drain; the hardware reading the supply off is not one."""
    if topic == POWER and record.cuts(payload):
        lines = [
            f"car {addr} reads {speed} as the supply is cut"
            for addr, speed in sorted(_traction(record.rows).items())
            if speed != 0.0
        ]
        track = record.rows.get(WANTED_TRACK)
        if track is not None and commanded_power(track) != OFF:
            lines.append(f"wanted/track reads {commanded_power(track)} as it is cut")
        return lines
    if not record.cut:
        return []
    written = _written(topic, payload)
    if written is not None and written[1] != 0.0:
        return [f"car {written[0]} written {written[1]} with the supply cut"]
    if topic == WANTED_TRACK and commanded_power(payload) == ON:
        return ["wanted/track written on with the supply cut"]
    return []


def adr_0079_holder_changes_by_release(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """The throttle holding a train never changes to another without a
    release
    ([ADR-0079](../../../docs/adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md)).
    """
    if topic != TAKEN:
        return []
    before, after = taken(record.rows.get(TAKEN)), taken(payload)
    return [
        f"{train} went from {before[train]} to {after[train]} with no release"
        for train in sorted(before.keys() & after.keys())
        if before[train] != after[train]
    ]


def adr_0079_removal_releases(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A throttle holding a train at its `train_removed` lets go of it: the
    next `state/taken` leaves the train out, and the bus does not go quiet
    before it
    ([ADR-0079](../../../docs/adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md)).
    """
    if topic == TAKEN:
        still = record.unreleased & taken(payload).keys()
        return [f"{train} is still held after its removal" for train in sorted(still)]
    if topic == QUIET:
        return [
            f"{train} was removed and never let go of"
            for train in sorted(record.unreleased)
        ]
    return []


def adr_0080_listed_by_priority(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A new request goes in after every waiting request of the same or
    higher priority
    ([ADR-0080](../../../docs/adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).
    A train the roster does not hold has no priority to compare."""
    if topic != ALLOCATION:
        return []
    trains = view.roster.trains
    requests = _requests_in(payload)
    lines: list[str] = []
    for i, new in enumerate(requests):
        if new.id in record.listed or new.route is not None or new.train not in trains:
            continue
        key = trains[new.train].priority_key
        lines += [
            f"{new.id} is listed before {waiting.id}"
            for waiting in requests[i + 1 :]
            if waiting.id in record.listed
            and waiting.route is None
            and waiting.train in trains
            and trains[waiting.train].priority_key <= key
        ]
    return lines


def adr_0084_sign_changes_through_zero(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """A car's traction never changes sign without a 0 written in between
    ([ADR-0084](../../../docs/adr/0084-a-reverser-moves-only-with-the-lever-at-0.md),
    with ADR-0088)."""
    written = _written(topic, payload)
    if written is None or written[1] == 0.0:
        return []
    addr, speed = written
    last = record.signs.get(addr)
    if last is None or (last > 0.0) == (speed > 0.0):
        return []
    return [f"car {addr} went from {last} to {speed} with no 0 between"]


def adr_0093_points_had_their_gap(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """When an end's aspect leaves `stop`, each point of the transit the
    train runs through it last moved at least one point gap earlier
    ([ADR-0093](../../../docs/adr/0093-every-signal-along-a-trains-locked-blocks-shows-its-aspect-and-a-passed-signal-shows-stop.md),
    #1425). A `wanted/point` at the position the row already showed moves
    nothing. The times are the rows' stamps and the gap is `state/settings`'s
    `point_gap`.

    Checked when nothing is left to deliver, over the ends that left `stop`
    since the last such check."""
    if topic != QUIET:
        return []
    through = _proceeding(view)
    lines: list[str] = []
    for end, at in sorted(record.left_stop.items()):
        transit = through.get(end)
        for point in _points(view.layout, transit) if transit else ():
            moved = record.moved.get(point.addr)
            if moved is not None and at < moved + record.point_gap:
                lines.append(
                    f"{end} left stop at {at} over {transit} with point"
                    f" {point.addr} moved at {moved}, the gap {record.point_gap}"
                )
    return lines


def adr_0093_stop_before_a_release(
    record: Record, view: View, topic: str, payload: Payload
) -> list[str]:
    """At a `track_opened`, the aspects row then standing shows nothing
    better than `stop` at an end of the route of the train the track was kept
    for whose aspect counts a piece that opens
    ([ADR-0093](../../../docs/adr/0093-every-signal-along-a-trains-locked-blocks-shows-its-aspect-and-a-passed-signal-shows-stop.md),
    #2195).

    The route and the standing index are the allocation row's then standing.
    An end's aspect counts the transit past it and the block that transit
    enters, and at `clear` the next transit and block too. The ends are taken
    by position along the route from the standing index on, so a block the
    route comes to twice is judged at the visit ahead."""
    held = _held(payload) if topic == TRACK_OPENED else None
    if held is None:
        return []
    train, resources = held
    released = frozenset(resources)
    shown = shown_aspects(view.rows.get(ASPECTS)) or {}
    caution_reach = 2  # the transit past the end and the block it enters
    clear_reach = 2 * caution_reach  # and the next transit and block
    lines: list[str] = []
    for request in _requests(view):
        route, standing = request.route, request.standing
        if request.train != train or route is None or standing is None:
            continue
        for i in range(standing, len(route) - 2, 2):
            ends = transit_ends(view.layout, route[i], route[i + 1])
            if ends is None:
                continue
            aspect = shown.get(ends[0], Aspect.STOP)
            if aspect == Aspect.STOP:
                continue
            reach = clear_reach if aspect == Aspect.CLEAR else caution_reach
            counted = route[i + 1 : i + 1 + reach]
            hit = [each for each in counted if each in released]
            if hit:
                lines.append(f"{ends[0]} shows {aspect} as {train}'s track {hit} opens")
    return lines


HISTORY_INVARIANTS: tuple[HistoryInvariant, ...] = (
    HistoryInvariant(
        "0002",
        "Once a request has a route, the route does not change until the request ends.",
        (ALLOCATION, ROUTE_CHOSEN, *ENDED),
        adr_0002_route_is_fixed,
    ),
    HistoryInvariant(
        "0019",
        "A train's facing changes only when it makes a move, is turned at rest"
        " or is placed, never when a route is chosen; the scheduler turns a"
        " train at rest itself when a move out of a terminal block is granted"
        " to a train whose nose is at the end no transit leaves, and to the"
        " facing `state/timetable` records for a train in its start block.",
        (
            FACING,
            MOVE_GRANTED,
            REVERSAL_WANTED,
            REQUEST_SUBMITTED,
            REQUEST_REJECTED,
            ROUTE_CHOSEN,
            TIMETABLE,
            TRAIN_PLACED,
            MOVE_WITHDRAWN,
            TRAIN_REMOVED,
        ),
        adr_0019_facing_turns_on_a_move,
    ),
    HistoryInvariant(
        "0019",
        "A train's leading end changes only in a facing row that also turns"
        " the train at rest, or after a `leading_end_wanted` naming the train,"
        " and never on a move.",
        (FACING, LEADING_END_WANTED),
        adr_0019_leading_end_changes_only_with_a_turn,
    ),
    HistoryInvariant(
        "0025",
        "A grant's aspect equals the aspect `aspects` shows at the end the move"
        " leaves by.",
        (MOVE_GRANTED, ASPECTS),
        adr_0025_grant_shows_its_aspect,
    ),
    HistoryInvariant(
        "0025",
        "Each `move` follows a grant that names the same train and transit,"
        " and a grant at `stop` gets no `move`.",
        (MOVE_GRANTED, MOVE),
        adr_0025_move_follows_its_grant,
    ),
    HistoryInvariant(
        "0031",
        "Each `move` follows an `align` that names its transit.",
        (ALIGN, MOVE),
        adr_0031_move_follows_its_align,
    ),
    HistoryInvariant(
        "0047",
        "No `move_granted` for a train the allocation lists as crossing, bar"
        " one whose move `layout` has taken back since.",
        (MOVE_GRANTED, ALLOCATION, TRACK_OPENED, TRAIN_PLACED, TRAIN_REMOVED)
        + (CANCEL_WANTED, WITHDRAW_WANTED, MOVE_WITHDRAWN),
        adr_0047_no_grant_while_crossing,
    ),
    HistoryInvariant(
        "0049",
        "When `train_placed` or `train_removed` is published, the train has no"
        ' request left in the allocation; at "joined", a `train_placed` into'
        " the last block of the route it has just completed leaves out its"
        " requests with no route.",
        (TRAIN_PLACED, TRAIN_REMOVED, ALLOCATION, ROUTE_CHOSEN, *ENDED),
        adr_0049_placed_has_no_request,
    ),
    HistoryInvariant(
        "0049",
        "A request cancelled while its move is outstanding gets no further grant.",
        (CANCEL_WANTED, MOVE_GRANTED, TRACK_OPENED, *ENDED),
        adr_0049_no_grant_after_cancel,
    ),
    HistoryInvariant(
        "0054",
        "When `layout` starts, every retained traction row is set to 0 before"
        " any move.",
        (RAILROAD, EVERY_TRACTION, MOVE),
        adr_0054_traction_zeroed_at_start,
    ),
    HistoryInvariant(
        "0060",
        "`railroad` names a new railroad only while power reads `off`, except"
        " on a box with none loaded yet.",
        (RAILROAD, POWER),
        adr_0060_new_railroad_only_while_off,
    ),
    HistoryInvariant(
        "0062",
        "`layout` writes `wanted/track: off` only while `moving` reads"
        " `false`, unless `power_wanted: off` was pressed or `layout` is"
        " coming up.",
        (WANTED_TRACK, MOVING, POWER_WANTED, RAILROAD),
        adr_0062_drain_ends_at_a_stand,
    ),
    HistoryInvariant(
        "0069",
        "On `train_removed`, `layout` writes speed 0 for every addressed car"
        " of that train.",
        (TRAIN_REMOVED, EVERY_TRACTION),
        adr_0069_removed_is_stopped,
    ),
    HistoryInvariant(
        "0074",
        "The railroad comes up with power `off` and `wanted/track` `off`.",
        (RAILROAD, POWER, WANTED_TRACK),
        adr_0074_comes_up_off,
    ),
    HistoryInvariant(
        "0077",
        "No move is granted into, and no piece kept for a train on, a block"
        " with a sensor heard reading occupied, whoever it is kept for, unless"
        " it is on the train's kept track up to its nose.",
        (MOVE_GRANTED, TRACK_KEPT, EVERY_SETTLED, ALLOCATION),
        adr_0077_not_into_occupied,
    ),
    HistoryInvariant(
        "0077",
        "A placement opens the train's previous block only if it was kept for"
        " the train.",
        (TRAIN_PLACED, ALLOCATION, TRACK_OPENED),
        adr_0077_placement_releases_its_own,
    ),
    HistoryInvariant(
        "0078",
        "While power reads `draining` or `off`, no route is chosen and no move"
        " granted.",
        (ROUTE_CHOSEN, MOVE_GRANTED, POWER),
        adr_0078_nothing_commits_without_power,
    ),
    HistoryInvariant(
        "0078",
        "From the supply cut until `power_wanted: on`, `wanted/track` reads"
        " `off` and every traction row reads 0.",
        (POWER, POWER_WANTED, WANTED_TRACK, EVERY_TRACTION),
        adr_0078_cut_leaves_the_railroad_at_rest,
    ),
    HistoryInvariant(
        "0079",
        "The throttle holding a train never changes to another without a release.",
        (TAKEN,),
        adr_0079_holder_changes_by_release,
    ),
    HistoryInvariant(
        "0079",
        "A throttle holding a train at its `train_removed` lets go of it.",
        (TRAIN_REMOVED, TAKEN),
        adr_0079_removal_releases,
    ),
    HistoryInvariant(
        "0080",
        "A new request goes in after every waiting request of the same or"
        " higher priority.",
        (ALLOCATION,),
        adr_0080_listed_by_priority,
    ),
    HistoryInvariant(
        "0084",
        "A car's traction never changes sign without a 0 written in between.",
        (EVERY_TRACTION,),
        adr_0084_sign_changes_through_zero,
    ),
    HistoryInvariant(
        "0093",
        "When an end's aspect leaves `stop`, each point of the transit the"
        " train runs through it last moved at least one point gap earlier.",
        (ASPECTS, ALLOCATION, EVERY_POINT, SETTINGS),
        adr_0093_points_had_their_gap,
    ),
    HistoryInvariant(
        "0093",
        "At a `track_opened`, the aspects row shows nothing better than"
        " `stop` at an end of the route of the train the track was kept for"
        " whose aspect counts a piece that opens.",
        (TRACK_OPENED, ASPECTS, ALLOCATION),
        adr_0093_stop_before_a_release,
    ),
)
