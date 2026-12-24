"""The core app behind the layout interface, hardware-independent.

`docs/layout/README.md` says what it does with each topic and why.

A frame that cannot be read, or that the layout contradicts, is dropped: an
exception here would stop the app that runs the railroad.

Below, a report is one message from a sensor. Its level has stood once no
report has said the other level for the confirm time or the clear hold. A report
is in order where the train can have made it, by the order it reaches its move's
sensors."""

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Literal

from bus.bus import Bus, Handler, Payload
from bus.clock import Clock
from bus.inventory import (
    AUTOMATIC,
    CLEAR,
    DRAINING,
    MAIN,
    MANUAL,
    OCCUPIED,
    OFF,
    ON,
    PROGRAMMING,
    UNKNOWN,
    Aspect,
    device_topic,
    split_addressed,
    split_device,
)

from tc49.layout.following import Facts, Seen, follow
from tc49.layout.forced_stops import ForcedStops
from tc49.layout.momentum import Ahead, Momentum, addressed, target
from tc49.layout.points import Points
from tc49.lib import settings
from tc49.lib.cv_request import (
    CV_ANSWERED,
    CV_ASKED,
    CV_WANTED,
    CvAnswer,
    CvRequest,
    cv_request,
    said_answer,
    said_request,
)
from tc49.lib.layout import (
    FACINGS,
    HEAD,
    SHUNTING_SPEED_KMH,
    STOPPING_SPEED_KMH,
    Layout,
    block_of,
    end_letter,
    facing_ends,
    opposite_end,
    transit_ends,
)
from tc49.lib.loading import BUILT
from tc49.lib.payload import (
    Command,
    Ordering,
    Withdrawal,
    alignment,
    alive_throttle,
    command,
    desired_function,
    detected,
    granted_joins,
    kept_allocation,
    kept_facing,
    kept_leading,
    link_up,
    named_train,
    observed_position,
    placement,
    published_lengths,
    readable_id,
    reported_reason,
    reported_sensor,
    shown_aspects,
    supply,
    train_joined,
    wanted_driving,
    wanted_function,
    wanted_settings,
    wanted_take,
    wanted_throttle,
    withdrawal,
)
from tc49.lib.power import TrackPower
from tc49.lib.roster import KEPT_OFF, MOMENTARY, Roster
from tc49.lib.settings import (
    POINT_GAP_S,
    KeptInstallation,
    KeptSettings,
    mm_per_s,
    said,
    taken,
)
from tc49.lib.speed_curve import (
    CURVE,
    speed_curve,
)
from tc49.lib.top_speed import throttle_maximum

_log = logging.getLogger(__name__)

ALIGN = "tc49/layout/align"
MOVE = "tc49/layout/move"
WITHDRAW_WANTED = "tc49/layout/withdraw_wanted"
MOVE_WITHDRAWN = "tc49/layout/move_withdrawn"
PASS_TIMED = "tc49/layout/pass_timed"
POWER_WANTED = "tc49/layout/power_wanted"
DRIVING_WANTED = "tc49/layout/driving_wanted"
TAKE_WANTED = "tc49/layout/take_wanted"
THROTTLE_ALIVE = "tc49/layout/throttle_alive"
THROTTLE_WANTED = "tc49/layout/throttle_wanted"
FUNCTION_WANTED = "tc49/layout/function_wanted"
SETTINGS_WANTED = "tc49/layout/settings_wanted"
PLACED = "tc49/dispatch/train_placed"
REMOVED = "tc49/dispatch/train_removed"
JOINED = "tc49/dispatch/train_joined"
ASPECTS = "tc49/dispatch/state/aspects"
MOVING = "tc49/dispatch/state/moving"
ALLOCATION = "tc49/dispatch/state/allocation"
FACING = "tc49/schedule/state/facing"
BLOCK_LENGTHS = "tc49/occupancy/state/block_lengths"
DEVICE = "tc49/layout/state/device/#"

RAILROAD = "tc49/layout/state/railroad"
ALIVE_CONFIRMED = "tc49/layout/alive_confirmed"
POWER = "tc49/layout/state/power"
DRIVING = "tc49/layout/state/driving"
TAKEN = "tc49/layout/state/taken"
FUNCTIONS = "tc49/layout/state/functions"
SETTINGS = "tc49/layout/state/settings"
UNKNOWN_SENSORS = "tc49/layout/state/unknown_sensors"
OVERDUE = "tc49/layout/state/overdue"
FORCED_STOPS = "tc49/layout/state/forced_stops"
SET = "tc49/layout/state/set"
SPEEDS_NOW = "tc49/layout/state/speeds"
SETTLED_SENSOR = "tc49/layout/state/settled/sensor"
WANTED_TRACTION = "tc49/layout/state/wanted/traction"
WANTED_FUNCTION = "tc49/layout/state/wanted/function"
WANTED_POINT = "tc49/layout/state/wanted/point"
WANTED_SIGNAL = "tc49/layout/state/wanted/signal"
WANTED_TRACK = "tc49/layout/state/wanted/track"
SENSOR = "tc49/layout/sensor"
DEVICE_TRACK = "tc49/layout/state/device/track"
DEVICE_LINK = "tc49/layout/state/device/link"
DEVICE_POINT = "tc49/layout/state/device/point"

THROTTLE_SILENCE_S = settings.THROTTLE_SILENCE_S
SENSOR_SILENCE_S = settings.SENSOR_SILENCE_S
ARRIVAL_ALLOWANCE_S = settings.ARRIVAL_ALLOWANCE_S

NO_REPORT_SINCE_START = "no report since start"
NO_REASON_GIVEN = "no reason given"
CV_UNREADABLE = "the request could not be read"
CV_READ_ON_MAIN = "a CV is read on the programming track only"
CV_NO_ADDRESS = "a write on the main needs the decoder's address"
CV_ADDRESS_ON_PROGRAMMING = "a request on the programming track names no address"
CV_POWER_NOT_ON = "track power must be on for a write on the main"
CV_RUNNING = "the locomotive must stand still for a write on the main"


@dataclass(frozen=True)
class _Crossing(Seen):
    """A move this app carried out, kept until the far sensor settles
    `occupied`. `Seen` holds what the settled levels have said of it."""

    # The block the train leaves.
    origin: str
    # The sensor it leaves `origin` by.
    exit: str
    # The sensor of the entered block its head reaches last.
    far: str
    train: str
    # Qualified, `<connection>.<transit>`.
    transit: str
    # Of the entered block in mm, as it was when the move was acted on.
    length: int
    # The front is past `exit`.
    left: bool = False
    # The train has an addressed car and the move could be signed. False once
    # the move may give no speed any more.
    gives_speed: bool = False
    head_first: bool = True
    # This app drives the train, and not a throttle or nobody.
    driving: bool = True
    # False from the arrival, or once a further move carries the train on.
    outstanding: bool = True
    # The address and position asked of each reported point, until `tail_in`.
    reported: tuple[tuple[str, str], ...] = ()
    # The whole train has settled in.
    tail_in: bool = False
    # The entry sensor has reported `occupied` in order. Unlike `head_in` it did
    # not have to stand, and it is never taken back.
    entry_said: bool = False
    # Stopped for its far sensor, so `_give` asks no speed. A lever that drives
    # the train on does not clear it, so that sensor does not stop it twice.
    standing: bool = False
    # When the arrival allowance last started, None while it does not run.
    timed: float | None = None
    # When the entry sensor first reported, for a train with one locomotive, and
    # its `Momentum.changes` then.
    entry_at: float | None = None
    entry_changes: int = 0
    # The far sensor has reported `occupied` in order, or read it as the head
    # came in.
    far_said: bool = False
    # As `far_said`, but forgets a report from before the entry sensor's first.
    far_since_entry: bool = False
    # `Momentum.ran` at the entry sensor's first report. None until then: the
    # train has no count in this block.
    ran_at_entry: float | None = None
    # The run during the report delay at the speed held then, in mm.
    delayed: float = 0.0
    # How far past the entry sensor the front is to stop in a centered stop, in
    # mm. None where nothing was measured.
    target: float | None = None
    # The move ends in a centered stop, until a further move or another arrival
    # ends it.
    centered: bool = False
    # The entry or far sensor whose `occupied` stood out of order, until a
    # `clear` has stood there.
    out_of_order: frozenset[str] = frozenset()

    @property
    def entry(self) -> str:
        """The sensor the train comes in at."""
        return opposite_end(self.far)

    @property
    def arrived_centered(self) -> bool:
        """Whether the move arrived with the whole train in, short of its far
        sensor."""
        return self.centered and self.tail_in and not self.outstanding


@dataclass(frozen=True)
class _Count:
    """A level reported and not yet acted on, and when it was first reported.
    `reason` is given for `unknown` only."""

    level: str
    since: float
    reason: str = ""


class LayoutInterface:
    def __init__(
        self,
        bus: Bus,
        layout: Layout,
        roster: Roster,
        clock: Clock,
        throttle_silence_s: float = THROTTLE_SILENCE_S,
        position: dict[str, str] | None = None,
        built: bool = True,
        reread: Callable[[], Roster | None] | None = None,
        point_gap: float = POINT_GAP_S,
        keep: Callable[[KeptSettings | KeptInstallation], None] | None = None,
        sensor_silence_s: float = SENSOR_SILENCE_S,
        arrival_allowance_s: float = ARRIVAL_ALLOWANCE_S,
        short_blocks: bool = False,
        confirm_time_s: float = settings.CONFIRM_TIME_S,
        clear_hold_s: float = settings.CLEAR_HOLD_S,
        scale: str = settings.SCALE,
        report_delay_s: float = settings.REPORT_DELAY_S,
    ) -> None:
        """The settings are those kept in the store, and a person changes them on
        `settings_wanted`, bar `report_delay_s`.

        `clock`: read here, and advanced by whoever owns the loop.

        `position`: train to block, from the last build under the same railroad
        name. The dispatcher's retained allocation adds the trains it lacks.

        `built`: False where the drawing is not valid and `layout` is empty.

        `reread`: the store's roster read again, None where it cannot be read.
        The bus loop waits on it, so it makes one attempt.

        `keep`: called with each settings document a person changed. The bus
        loop calls it, so it must not wait on the store.

        `short_blocks`: said on `state/settings` for the dispatcher, and not
        used here."""
        self._bus = bus
        self._layout = layout
        self._roster = roster
        self._reread = reread
        self._clock = clock
        self._installation = KeptInstallation(
            throttle_silence_s,
            sensor_silence_s,
            arrival_allowance_s,
            confirm_time_s,
            clear_hold_s,
            scale,
            report_delay_s,
        )
        self._settings = KeptSettings(point_gap, short_blocks)
        self._keep = keep
        # Train to block. A placement is an event, so after a restart the
        # dispatcher's retained allocation says where the trains stand.
        self._position: dict[str, str] = dict(position or {})
        kept = kept_allocation(bus.last_values.get(ALLOCATION))
        for train, block in (kept.trains if kept is not None else {}).items():
            if block in layout.blocks:
                self._position.setdefault(train, block)
        self._facing: dict[str, str] = {}
        self._leading: dict[str, str] = {}
        # `_taken` is train to throttle, and `_heard` when each was last heard.
        self._driving = MANUAL
        self._taken: dict[str, str] = {}
        self._heard: dict[str, float] = {}
        self._momentum = Momentum(
            clock,
            lambda: self._roster,
            lambda: self._installation.scale,
            self._publish_traction,
            self._ahead,
            self._put_back,
        )
        self._forced = ForcedStops()
        # The held trains whose throttle has had a nonzero speed accepted since
        # the take. Stopping any other is no forced stop.
        self._levered: set[str] = set()
        # The value of each `wanted/function` row known, by address and number.
        self._lit: dict[tuple[str, str], bool] = {}
        # The waiting moves, by transit. These wait for an `align`.
        self._held: dict[str, Command] = {}
        self._point_record = Points()
        # These wait for a facing that names the block they leave.
        self._unfaced: dict[str, Command] = {}
        # These wait for the power.
        self._kept: dict[str, Command] = {}
        # These turn the train back, and wait for it to stop.
        self._reversing: dict[str, Command] = {}
        # The withdrawals asked of moves in `_reversing`, by transit.
        self._unwanted: dict[str, Withdrawal] = {}
        # By block end. One not named reads `stop`.
        self._aspects: Mapping[str, str] = {}
        # The far sensor up to which each train is held to the block's stopping
        # speed while its signal shows `stop`.
        self._slow: dict[str, str] = {}
        # The trains driven since their last move was acted on, one running
        # then included.
        self._driven: set[str] = set()
        # The trains on the last move of a join, until placed, removed, or no
        # longer granted it on `state/allocation`.
        self._joining: set[str] = set()
        # The transit and block of each train's move taken back before it came.
        self._withdrawing: dict[str, tuple[str, str]] = {}
        # By sensor: the settled level, the last one reported, and the one that
        # has not stood yet.
        self._level: dict[str, str] = {}
        self._said: dict[str, str] = {}
        self._counts: dict[str, _Count] = {}
        # By the block entered, in the order the moves were acted on.
        self._crossing: dict[str, _Crossing] = {}
        self._sensors = tuple(
            f"{block}.{letter}" for block in layout.blocks for letter in ("A", "B")
        )
        # The sensors not reporting, each with the reason for a person.
        self._unknown: dict[str, str] = dict.fromkeys(
            self._sensors, NO_REPORT_SINCE_START
        )
        # The reports of `unknown` that have not stood yet.
        self._going_unknown: dict[str, _Count] = {}
        self._last_report: dict[str, float] = {}
        # The trains whose waiting moves `settle` puts back.
        self._to_put_back: list[str] = []
        # Train to the block it was entering and the reason for a person.
        self._overdue: dict[str, tuple[str, str]] = {}
        self._overdue_said: dict[str, tuple[str, str]] = {}
        self._speeds_said: dict[str, dict[str, float]] | None = None
        self._track_power = TrackPower()
        self._track = OFF
        # By publisher id. One never heard is not waited for.
        self._links: dict[str, bool] = {}
        self._power = OFF
        self._ordering = Ordering()
        # These stand in place of the drawing's lengths.
        self._published: dict[str, int] = {}
        # The commands first: one sent while the rows below go out would be
        # lost. A state row is handed over whenever it is subscribed.
        self._subscribe(ALIGN, self._on_align)
        self._subscribe(MOVE, self._on_move)
        self._subscribe(WITHDRAW_WANTED, self._on_withdraw_wanted)
        self._subscribe(POWER_WANTED, self._on_power_wanted)
        self._subscribe(DRIVING_WANTED, self._on_driving_wanted)
        self._subscribe(TAKE_WANTED, self._on_take_wanted)
        self._subscribe(THROTTLE_ALIVE, self._on_throttle_alive)
        self._subscribe(THROTTLE_WANTED, self._on_throttle_wanted)
        self._subscribe(FUNCTION_WANTED, self._on_function_wanted)
        self._subscribe(CV_WANTED, self._on_cv_wanted)
        self._subscribe(SETTINGS_WANTED, self._on_settings_wanted)
        self._subscribe(PLACED, self._on_placed)
        self._subscribe(REMOVED, self._on_removed)
        self._subscribe(JOINED, self._on_joined)
        self._subscribe(ALLOCATION, self._on_allocation)
        bus.publish(RAILROAD, {"name": layout.name, BUILT: built})
        # Before the device rows are subscribed: a supply row a bus that
        # outlived this app hands back then replaces this `off`.
        bus.publish(WANTED_TRACK, {"power": OFF})
        bus.publish(POWER, {"power": OFF})
        # A retained speed would run its locomotive as the power comes on.
        self._traction_rest()
        # These replace what the last session left: a restart holds no train.
        bus.publish(DRIVING, {"driving": MANUAL})
        bus.publish(TAKEN, {"taken": {}})
        # Unlike traction, the function rows are read back: a light left on is
        # still on.
        bus.publish(FUNCTIONS, {"functions": {}})
        self._keep_off()
        bus.publish(SETTINGS, said(self._settings, self._installation))
        self._publish_unknown()
        bus.publish(OVERDUE, {"trains": []})
        bus.publish(FORCED_STOPS, {"trains": []})
        bus.publish(SET, {"transits": []})
        self._publish_speeds()
        self._subscribe(ASPECTS, self._on_aspects)
        self._subscribe(MOVING, self._on_moving)
        self._subscribe(FACING, self._on_facing)
        self._subscribe(DEVICE, self._on_device)
        self._subscribe(SENSOR, self._on_sensor)
        self._subscribe(WANTED_FUNCTION + "/#", self._on_function_row)
        self._subscribe(CURVE + "/+", self._on_curve)
        self._subscribe(BLOCK_LENGTHS, self._on_block_lengths)

    # -- live state ---------------------------------------------------------

    @property
    def point_gap(self) -> float:
        """In seconds."""
        return self._settings.point_gap

    @property
    def position(self) -> dict[str, str]:
        """The block each train stands in, or is crossing into."""
        return dict(self._position)

    # -- the confirm time and the clear hold ----------------------------------

    def settle(self) -> None:
        """Do what the clock has made due, the levels first: a far sensor that
        settles in this call is an arrival, and not overdue.

        The owner of the loop calls it each period and at `due()`, as well as
        after a message."""
        listed = dict(self._unknown)
        due = [
            (at, end, count.level)
            for end, count in self._counts.items()
            if (at := count.since + self._stands_for(count.level)) <= self._clock.now
        ]
        # The sort is stable, so levels due together keep their order.
        due.sort(key=lambda settled: settled[0])
        for _at, end, level in due:
            del self._counts[end]
            if level != self._level.get(end) or end in self._unknown:
                self._settled(end, level)
            if level != OCCUPIED:
                self._stood_clear(end)
        halted = {block for block, held in self._crossing.items() if self._halted(held)}
        self._list_unknown()
        if self._unknown != listed:
            # The row that says why goes out before the `0.0`.
            self._publish_unknown()
            self._stop_halted(halted)
        owed, self._to_put_back = self._to_put_back, []
        for train in owed:
            self._put_back(train)
        self._stop_overdue()
        self._momentum.step()
        self._write_points()
        self._publish_set()
        self._let_go_of_silent()
        self._publish_speeds()

    def due(self) -> float | None:
        """The run clock at which `settle` next has a level to act on or a
        train's speed to look at, None with neither. It may be in the past
        after a late call. The silences, the arrival allowance and the point gap are left
        out: they wait for the next period."""
        ends = [
            count.since + self._stands_for(count.level)
            for count in self._counts.values()
        ]
        ends += [
            going.since + self._installation.confirm_time
            for going in self._going_unknown.values()
        ]
        step = self._momentum.due()
        if step is not None:
            ends.append(step)
        return min(ends, default=None)

    # -- the two commands ---------------------------------------------------

    def _on_align(self, topic: str, payload: Payload) -> None:
        """Every point is written each time, though its row may already say the
        position: a hand may have moved it since, or its solenoid failed (#1136).

        An `align` with no transit is a throw by hand and authorises no move."""
        aligning = alignment(payload)
        if aligning is None:
            return
        thrown: dict[str, str] = {}
        for point in aligning.points:
            thrown.setdefault(point.addr, point.position)
        transit = aligning.transit_id
        self._point_record.align(
            transit,
            thrown,
            frozenset(point.addr for point in aligning.points if point.reported),
        )
        self._write_points()
        self._publish_set()
        if transit is None:
            return
        waiting = self._held.pop(transit, None)
        if waiting is not None:
            self._cross(waiting)

    def _on_move(self, topic: str, payload: Payload) -> None:
        commanded = command(payload)
        if commanded is None:
            return
        # The train's next move ends a withdrawal asked before it came, and is
        # dropped where it is the one named.
        withdrawn = self._withdrawing.pop(commanded.train, None)
        if withdrawn == (commanded.transit_id, commanded.into):
            return
        self._cross(commanded)

    def _on_withdraw_wanted(self, topic: str, payload: Payload) -> None:
        """Take a move back, with no answer where the train may be on the points.
        BUS.md, `tc49/layout/withdraw_wanted`, has each case."""
        wanted = withdrawal(payload)
        if wanted is None:
            return
        train, transit, into = wanted.train, wanted.transit, wanted.into
        if self._momentum.running(train):
            reversing = self._reversing.get(transit)
            if (
                reversing is not None
                and reversing.train == train
                and reversing.into == into
            ):
                self._unwanted[transit] = wanted
            else:
                self._take_back(wanted)
            return
        for waiting in (self._held, self._unfaced, self._kept, self._reversing):
            held = waiting.get(transit)
            if held is not None and held.train == train and held.into == into:
                del waiting[transit]
                self._unwanted.pop(transit, None)
                self._withdraw(wanted)
                return
        crossed = [
            (block, crossing)
            for block, crossing in self._crossing.items()
            if crossing.train == train and crossing.transit == transit
        ]
        if crossed:
            block, crossing = crossed[-1]
            if crossing.head_in or train in self._driven:
                return
            del self._crossing[block]
            self._position[train] = crossing.origin
            self._withdraw(wanted)
            return
        if self._position.get(train) == into:
            return
        self._withdrawing[train] = (transit, into)
        self._withdraw(wanted)

    def _take_back(self, wanted: Withdrawal) -> None:
        """Take back the move of a running train whose head is short of its own
        block's far sensor. The crossing into that block is the outstanding one
        again. Nothing is written: the train runs on to that sensor."""
        flight = self._outstanding(wanted.train)
        if flight is None:
            return
        into, onward = flight
        if into != wanted.into or onward.transit != wanted.transit:
            return
        brought = self._crossing.get(onward.origin)
        ends = transit_ends(self._layout, into, onward.transit)
        if (
            brought is None
            or brought.train != wanted.train
            or ends is None
            or ends[1] != brought.far
            or brought.far_since_entry
            or brought.far in self._unknown
        ):
            return
        del self._crossing[into]
        if not brought.outstanding:
            self._crossing[onward.origin] = replace(
                brought,
                outstanding=True,
                gives_speed=onward.gives_speed,
                head_first=onward.head_first,
                driving=onward.driving,
                timed=onward.timed,
            )
        self._position[wanted.train] = onward.origin
        self._withdrawn(wanted)

    def _withdraw(self, withdrawn: Withdrawal) -> None:
        """Answer for a train that stands, with a `0.0` unless a throttle holds
        it."""
        if withdrawn.train not in self._taken:
            self._stop(withdrawn.train)
        self._withdrawn(withdrawn)

    def _withdrawn(self, withdrawn: Withdrawal) -> None:
        self._bus.publish(
            MOVE_WITHDRAWN,
            {
                "train": withdrawn.train,
                "transit": withdrawn.transit,
                "into": withdrawn.into,
            },
        )

    def _cross(self, commanded: Command) -> None:
        """Act on a move, keep it waiting, or drop it. A move that waited comes
        back through every rule here, as the railroad may have changed meanwhile.
        `docs/layout/README.md`, *The three command rules* and *Two refusals*.

        A move this app does not drive is recorded like any other, for its arrival
        and for this app to take up later."""
        transit = commanded.transit_id
        ends = transit_ends(self._layout, commanded.into, transit)
        if ends is None:
            return
        entered, near = ends
        if self._power == OFF:
            self._kept[transit] = commanded
            return
        if self._position.get(commanded.train) != block_of(near):
            return
        if not self._point_record.authorised(transit):
            self._held[transit] = commanded
            return
        driving = self._drives(commanded.train) and not commanded.join
        wheels = bool(addressed(self._roster, commanded.train)) and not commanded.join
        head_first = self._traction(commanded, near)
        if wheels and head_first is None:
            if driving:
                self._unfaced[transit] = commanded
                return
            # This app does not drive it, so it needs no sign. It gives no speed
            # later either.
            wheels = False
        if wheels and self._reverses(commanded.train, near):
            self._reversing[transit] = commanded
            return
        # An `align` authorises one move.
        reported = self._point_record.spend(transit)
        self._position[commanded.train] = commanded.into
        if commanded.join:
            self._joining.add(commanded.train)
            if commanded.train in self._taken:
                self._momentum.shunt(commanded.train, True)
        # A train already running is driven: its decoder keeps its speed.
        if self._momentum.running(commanded.train):
            self._driven.add(commanded.train)
        else:
            self._driven.discard(commanded.train)
        # The crossing that brought the train here says whether it passed
        # `near`, where that is its far sensor. Otherwise, as for a train placed
        # here, the sensor does.
        before = self._crossing.get(block_of(near))
        if (
            before is not None
            and before.train == commanded.train
            and before.far == near
        ):
            left = before.far_said
        else:
            left = self._reads_occupied(near)
        made_up = self._roster.trains.get(commanded.train)
        length = self._length(commanded.into)
        crossing = _Crossing(
            origin=block_of(near),
            exit=near,
            far=opposite_end(entered),
            train=commanded.train,
            transit=transit,
            length=length,
            left=left,
            gives_speed=wheels,
            head_first=bool(head_first),
            driving=driving,
            reported=reported,
            centered=commanded.last
            and not commanded.join
            and self._layout.stops_centered(
                commanded.into,
                None if made_up is None else made_up.length,
                length,
            ),
        )
        crossing = replace(
            crossing, out_of_order=self._out_of_order_at_move(commanded.into, crossing)
        )
        # Popped first, so that this crossing is the last in order.
        self._crossing.pop(commanded.into, None)
        self._crossing[commanded.into] = crossing
        if driving:
            self._give(commanded.into, crossing)
        elif commanded.train in self._taken or commanded.join:
            self._passed(commanded.train, commanded.into)
            count = self._counts.get(crossing.far)
            if count is not None and count.level == OCCUPIED:
                self._stand(crossing.far)

    def _reverses(self, train: str, near: str) -> bool:
        """Whether a move out by `near` turns back a train this app has not stopped
        yet. The near end is compared and not the facing, which may lag the train.

        Nothing reports that a train has stopped, so the move goes as soon as the
        `0.0` is written, with no wait (ADR-0084)."""
        braking = self._momentum.braking(train)
        if braking is not None and opposite_end(braking) == near:
            return True
        departed = self._crossing.get(block_of(near))
        return (
            departed is not None
            and departed.train == train
            and (
                departed.outstanding
                or (departed.arrived_centered and self._momentum.under_way(train))
            )
            and departed.driving
            and not departed.standing
            and departed.entry == near
        )

    def _passed(self, train: str, block: str) -> None:
        """End the train's moves before the one into `block`, so it does not stop
        at their far sensors. Their crossings stay until those sensors settle."""
        for entered, crossing in list(self._crossing.items()):
            if entered == block:
                return
            if crossing.train == train and (
                crossing.outstanding or crossing.arrived_centered
            ):
                self._crossing[entered] = replace(
                    crossing,
                    outstanding=False,
                    gives_speed=False,
                    standing=False,
                    centered=False,
                )

    def _publish_set(self) -> None:
        listed = self._point_record.set_changed(self._clock.now)
        if listed is not None:
            self._bus.publish(SET, {"transits": listed})

    # -- the point gap ------------------------------------------------------

    def _write_points(self) -> None:
        for addr, position in self._point_record.due(
            self._clock.now, self._settings.point_gap
        ):
            self._bus.publish(
                device_topic(WANTED_POINT, addr), {"addr": addr, "position": position}
            )

    def _on_point(self, addr: str, payload: Payload) -> None:
        """Stop a train whose move asked another position of the point than it
        now reports. The same report again stops nothing, so a throttle can drive
        the train on."""
        position = observed_position(payload)
        if position is None:
            return
        if self._point_record.lies(addr, position):
            for block, crossing in list(self._crossing.items()):
                if all(
                    asked == position
                    for reported, asked in crossing.reported
                    if reported == addr
                ):
                    continue
                if crossing.driving or crossing.train in self._taken:
                    self._force_stop(crossing.train, "point", addr)
                self._crossing[block] = replace(crossing, gives_speed=False)
        self._publish_set()

    # -- the traction write -------------------------------------------------

    def _traction(self, commanded: Command, near: str) -> bool | None:
        """Whether the move runs the train head first, None where its facing
        cannot be used. Asked once a move: a facing row that comes later does not
        turn the train."""
        facing = self._faces(commanded.train, block_of(near))
        if facing is None:
            return None
        nose_first = facing_ends(facing)[1] == near
        return self._head_first(commanded.train, nose_first)

    def _head_first(self, train: str, nose_first: bool) -> bool:
        """Whether a movement is head first: nose-first with the head leading, or
        propelled with the rear leading."""
        return nose_first == (self._leading.get(train) == HEAD)

    def _one_locomotive(self, train: str) -> str | None:
        """The address of the train's locomotive, None where it has not exactly one
        with an address."""
        made_up = self._roster.trains.get(train)
        addrs = made_up.locomotives if made_up is not None else ()
        return addrs[0] if len(addrs) == 1 else None

    def _points(self, train: str) -> str | None:
        """The train's facing, None where it has none or it cannot be read."""
        facing = self._facing.get(train)
        if facing is None or end_letter(facing) not in FACINGS:
            return None
        return facing

    def _faces(self, train: str, block: str) -> str | None:
        """The train's facing, None also where it names a block other than `block`."""
        facing = self._points(train)
        return facing if facing is not None and block_of(facing) == block else None

    def _publish_traction(self, addr: str, speed: float) -> None:
        self._bus.publish(
            device_topic(WANTED_TRACTION, addr), {"addr": addr, "speed": speed}
        )

    def _stop(self, train: str) -> None:
        """`0.0` to each addressed car at once, which ends any change of speed.
        Where that was a braking for a centered stop, the moves that waited for it
        go back through the rules at the next `settle`."""
        if self._momentum.stop(train):
            self._to_put_back.append(train)

    def _force_stop(self, train: str, reason: str, at: str) -> None:
        """`_stop`, listed as a forced stop where the throttle asks a speed. The
        row goes out before the `0.0`."""
        if train in self._levered and self._momentum.asked(train) != 0.0:
            self._forced.force(train, reason, at)
            self._publish_forced_stops()
        self._stop(train)

    def _end_wait(self, train: str) -> None:
        self._forced.end(train)
        self._publish_forced_stops()

    def _publish_forced_stops(self) -> None:
        listed = self._forced.changed()
        if listed is not None:
            self._bus.publish(FORCED_STOPS, {"trains": listed})

    def _give(self, block: str, crossing: _Crossing) -> None:
        """Take up the driving of this crossing, and ask the train its speed limit.
        A train is asked none while it stands for its far sensor, while its move
        is halted, or once overdue: nothing retries (ADR-0040)."""
        crossing = replace(crossing, driving=True)
        if crossing.standing:
            self._crossing[block] = crossing
            self._passed(crossing.train, block)
            if self._momentum.running(crossing.train):
                self._stop(crossing.train)
            return
        timed = self._clock.now if self._gives(crossing) else None
        crossing = replace(crossing, timed=timed)
        self._crossing[block] = crossing
        self._passed(crossing.train, block)
        if crossing.train in self._overdue:
            return
        if self._halted(crossing):
            if self._momentum.running(crossing.train):
                self._stop(crossing.train)
            return
        if not crossing.gives_speed:
            return
        self._driven.add(crossing.train)
        far = self._short_of(crossing.train)
        if far is not None and not self._momentum.running(crossing.train):
            self._slow[crossing.train] = far
        limit = self._limit(crossing.train)
        self._momentum.ask(crossing.train, limit if crossing.head_first else -limit)

    def _timeable(self, crossing: _Crossing) -> bool:
        """Whether the arrival allowance may run for this crossing."""
        return (
            crossing.outstanding
            and crossing.driving
            and crossing.train not in self._taken
            and crossing.train not in self._joining
        )

    def _gives(self, crossing: _Crossing) -> bool:
        """Whether `_give` would ask a speed, `standing` aside."""
        return (
            crossing.gives_speed
            and not self._halted(crossing)
            and crossing.train not in self._overdue
        )

    def _halted(self, crossing: _Crossing) -> bool:
        """Whether this app may not run the train: a sensor its move reads is
        unknown, or reads `occupied` out of order. Those are the sensor it leaves
        its block by and the two of the block it enters."""
        return (
            (
                any(
                    end in self._unknown
                    for end in (crossing.exit, crossing.entry, crossing.far)
                )
                or bool(crossing.out_of_order)
            )
            and crossing.outstanding
            and crossing.train not in self._taken
        )

    def _short_of(self, train: str) -> str | None:
        """The far sensor the train's front is short of, None where it is past it
        or the train has no crossing. With no move out of the block the front
        counts as short of it, whatever that sensor has reported."""
        entered, onward = self._front(train)
        if onward is not None:
            return None if onward.left else onward.exit
        return entered.far if entered is not None else None

    def _front(self, train: str) -> tuple[_Crossing | None, _Crossing | None]:
        """The last of the train's crossings with the head in, and the first after
        it with the head not in."""
        entered: _Crossing | None = None
        onward: _Crossing | None = None
        for crossing in self._crossing.values():
            if crossing.train != train:
                continue
            if crossing.entry_said or crossing.head_in:
                entered, onward = crossing, None
            elif onward is None:
                onward = crossing
        return entered, onward

    def _limit(self, train: str) -> float:
        """The train's speed limit where its front is, in scale km/h.
        `docs/layout/README.md`, *The speed limit*."""
        maximum = self._momentum.rates(train).maximum
        far = self._short_of(train)
        standing = self._position.get(train, "")
        stopping = False
        if far is not None:
            entered, _onward = self._front(train)
            stopping = (
                self._slow.get(train) == far
                or entered is None
                or entered.ran_at_entry is None
                or entered.centered
            )
        elif standing in self._layout.blocks and not any(
            crossing.train == train for crossing in self._crossing.values()
        ):
            return min(self._stopping_speed(standing), maximum)
        else:
            _entered, onward = self._front(train)
            if onward is None:
                return maximum
            passing = self._layout.passing_speed
            return min(
                max(
                    passing.get(block_of(onward.exit), maximum),
                    passing.get(block_of(onward.far), maximum),
                ),
                maximum,
            )
        if self._aspects.get(far, Aspect.STOP) != Aspect.STOP:
            limit = self._layout.passing_speed.get(block_of(far), maximum)
        elif stopping:
            limit = self._stopping_speed(block_of(far))
        else:
            limit = maximum
        return min(limit, maximum)

    def _to_limit(self, train: str) -> None:
        """Ask a train this app runs the limit where its front now is. It starts no
        train that stands."""
        self._momentum.to_limit(train, self._limit(train))

    def _came_in(self, train: str) -> None:
        """Hold the train to the block's stopping speed where it runs at or below
        it now. Called as the front comes in, and as the far signal goes to
        `stop`."""
        far = self._short_of(train)
        if far is not None and abs(self._momentum.speed(train)) <= (
            self._stopping_speed(block_of(far))
        ):
            self._slow[train] = far
        else:
            self._slow.pop(train, None)

    def _stopping_speed(self, block: str) -> float:
        return self._layout.stopping_speed.get(block, STOPPING_SPEED_KMH)

    def _stopping(self, train: str) -> tuple[str, _Crossing] | None:
        """The crossing the train is to stop in, with its block: the outstanding
        one, or one that arrived centered."""
        found: tuple[str, _Crossing] | None = None
        for block, crossing in self._crossing.items():
            if crossing.train == train:
                found = (block, crossing)
        if found is None or not (found[1].outstanding or found[1].arrived_centered):
            return None
        return found

    def _ahead(self, train: str) -> Ahead | None:
        """Which stop this app drives the train to, None where it does not drive it."""
        flight = self._stopping(train)
        if flight is None or train in self._taken:
            return None
        _block, crossing = flight
        if not crossing.driving or not crossing.gives_speed:
            return None
        stop: Literal["far", "centered"] | None = None
        if (
            not crossing.standing
            and crossing.ran_at_entry is not None
            and self._aspects.get(crossing.far, Aspect.STOP) == Aspect.STOP
        ):
            if crossing.arrived_centered and crossing.target is not None:
                stop = "centered"
            elif self._short_of(train) == crossing.far:
                stop = "far"
        return Ahead(
            stop,
            crossing.far,
            crossing.length,
            crossing.head_first,
            crossing.ran_at_entry,
            crossing.target,
            crossing.delayed,
            crossing.centered,
            self._slow.get(train) == crossing.far,
        )

    def _traction_rest(self) -> None:
        """`0.0` on every retained `wanted/traction` row, one from a past session
        included. A point has no resting position, so its row replays
        (ADR-0054)."""
        addrs = [
            split[1]
            for topic in self._bus.last_values
            if (split := split_device(topic)) is not None
            and split[0] == WANTED_TRACTION
        ]
        self._to_put_back += self._momentum.rest(addrs)

    # -- who drives, and a person's throttle ---------------------------------

    def _drives(self, train: str) -> bool:
        return self._driving == AUTOMATIC and train not in self._taken

    def _on_driving_wanted(self, topic: str, payload: Payload) -> None:
        """To `manual` writes no speed: a train under way finishes its move, as one
        stopped between two blocks would strand where no sensor sees it."""
        wanted = wanted_driving(payload)
        if wanted is None or wanted == self._driving:
            return
        self._driving = wanted
        self._bus.publish(DRIVING, {"driving": wanted})
        if wanted != AUTOMATIC:
            return
        for train in {crossing.train for crossing in self._crossing.values()}:
            if (
                train not in self._taken
                and train not in self._joining
                and self._outstanding(train) is not None
            ):
                self._take_up(train)

    def _on_settings_wanted(self, topic: str, payload: Payload) -> None:
        wanted = wanted_settings(payload)
        if wanted is None:
            return
        self._settings, self._installation, changed = taken(
            self._settings, self._installation, wanted
        )
        self._bus.publish(SETTINGS, said(self._settings, self._installation))
        if self._keep is None:
            return
        for document in changed:
            self._keep(document)

    def _on_take_wanted(self, topic: str, payload: Payload) -> None:
        """A take writes no speed: the train keeps the one it has until its lever
        moves. A `throttle` of None releases the train, whoever holds it."""
        wanted = wanted_take(payload)
        if wanted is None:
            return
        if wanted.throttle is None:
            self._let_go(wanted.train)
            return
        if wanted.train not in self._roster.trains:
            self._learn()
        holder = self._taken.get(wanted.train)
        if holder is not None and holder != wanted.throttle:
            _log.info(
                "take of %s by %s dropped, %s holds it",
                wanted.train,
                wanted.throttle,
                holder,
            )
            return
        self._heard[wanted.throttle] = self._clock.now
        if holder is not None:
            return
        for train, throttle in list(self._taken.items()):
            if throttle == wanted.throttle:
                self._let_go(train)
        self._taken[wanted.train] = wanted.throttle
        if wanted.train in self._joining:
            self._momentum.shunt(wanted.train, True)
        self._end_wait(wanted.train)
        self._overdue.pop(wanted.train, None)
        self._publish_taken()
        flight = self._outstanding(wanted.train)
        if flight is not None:
            block, crossing = flight
            self._crossing[block] = replace(crossing, driving=False)
            self._passed(wanted.train, block)
        self._publish_overdue()

    def _learn(self) -> None:
        """Add the trains made since the last build. A train already known keeps
        its entry until the next one (ADR-0092)."""
        if self._reread is None:
            return
        read = self._reread()
        if read is None:
            return
        trains = dict(self._roster.trains)
        for name, train in read.trains.items():
            trains.setdefault(name, train)
        self._roster = replace(self._roster, trains=trains)

    def _on_throttle_alive(self, topic: str, payload: Payload) -> None:
        throttle = alive_throttle(payload)
        if throttle is None or throttle not in self._taken.values():
            return
        self._heard[throttle] = self._clock.now

    def _let_go_of_silent(self) -> None:
        holding = set(self._taken.values())
        self._heard = {
            throttle: at for throttle, at in self._heard.items() if throttle in holding
        }
        silent = {
            throttle
            for throttle, at in self._heard.items()
            if self._clock.now - at >= self._installation.throttle_silence
        }
        for train, throttle in list(self._taken.items()):
            if throttle in silent:
                _log.info("%s released, %s went silent", train, throttle)
                self._let_go(train)

    def _let_go(self, train: str) -> None:
        """The train's throttle lets go of it. In `automatic`, one running mid-move
        goes on at the speed last asked of it where that is not above its limit:
        given the limit it would lurch (ADR-0101, decision 6)."""
        if not self._release(train):
            return
        if self._driving != AUTOMATIC or train in self._joining:
            self._stop(train)
            return
        flight = self._outstanding(train)
        if (
            flight is not None
            and self._power != OFF
            and self._momentum.asked(train) != 0.0
            and not self._halted(flight[1])
        ):
            block, crossing = flight
            self._crossing[block] = replace(
                crossing, driving=True, standing=False, timed=self._clock.now
            )
            limit = min(abs(self._momentum.asked(train)), self._limit(train))
            self._momentum.to_limit(train, limit)
            return
        self._take_up(train)

    def _release(self, train: str) -> bool:
        """The train's throttle lets go of it, no speed written. Whether one
        held it."""
        if self._taken.pop(train, None) is None:
            return False
        self._levered.discard(train)
        self._end_wait(train)
        self._momentum.release_brake(train)
        self._momentum.shunt(train, False)
        self._publish_taken()
        self._unhold(train)
        return True

    def _take_up(self, train: str) -> None:
        """Give the train the speed its move gives, or stop it. Over dead rails it
        is stopped too: a speed left on its row would start it with the power."""
        flight = self._outstanding(train)
        if flight is not None and self._power != OFF and flight[1].gives_speed:
            self._give(*flight)
            return
        self._stop(train)

    def _publish_taken(self) -> None:
        self._bus.publish(TAKEN, {"taken": dict(self._taken)})

    def _outstanding(self, train: str) -> tuple[str, _Crossing] | None:
        """The train's last crossing, with the block it enters, where its move is
        outstanding. In `manual` an earlier one may be outstanding too: the train
        stops at that far sensor where nobody drives it on."""
        found: tuple[str, _Crossing] | None = None
        for block, crossing in self._crossing.items():
            if crossing.train == train:
                found = (block, crossing)
        if found is None or not found[1].outstanding:
            return None
        return found

    def _on_throttle_wanted(self, topic: str, payload: Payload) -> None:
        """A lever's speed, positive the way the train faces.
        `docs/layout/README.md`, *Who drives, and a person's throttle*."""
        turned = wanted_throttle(payload)
        if turned is None or turned.throttle is None:
            return
        train = turned.train
        if self._taken.get(train) != turned.throttle:
            return
        if self._power == OFF or train not in self._position:
            return
        # Which block the facing names is not asked: it may lag the train, and
        # a person pulling back to stop must be heard.
        if self._points(train) is None:
            return
        # Head first positive.
        speed = turned.speed if self._head_first(train, True) else -turned.speed
        # Before the refusals: a refused frame states `shunting` too.
        self._momentum.shunt(train, turned.shunting or train in self._joining)
        if turned.at_once and speed == 0.0:
            self._end_wait(train)
            self._stop(train)
            return
        if self._momentum.braking(train) is not None:
            if speed == 0.0:
                self._momentum.lever_zero(train)
            return
        if self._forced.waits(train) and speed != 0.0:
            self._momentum.refuse(train)
            return
        self._end_wait(train)
        if self._momentum.reverses(train, speed):
            self._momentum.refuse(train)
            return
        if turned.at_once:
            self._momentum.at_once(train, speed)
        else:
            self._momentum.lever(train, speed, brake=turned.braking)
        if speed != 0.0:
            self._levered.add(train)
            # Not under way where its brake holds it at a stand.
            if self._momentum.under_way(train):
                self._driven.add(train)

    # -- a train's functions ------------------------------------------------

    def _on_function_wanted(self, topic: str, payload: Payload) -> None:
        switched = wanted_function(payload)
        if switched is None or self._taken.get(switched.train) != switched.throttle:
            return
        reached = self._reaches(switched.train, switched.function)
        if not reached:
            _log.info(
                "%s of %s dropped, no addressed car declares it",
                switched.function,
                switched.train,
            )
            return
        for addr, number in reached:
            self._bus.publish(
                device_topic(WANTED_FUNCTION, addr, number),
                {"addr": addr, "function": number, "value": switched.on},
            )
            self._function_known(addr, number, switched.on)

    def _unhold(self, train: str) -> None:
        """Write off the train's momentary functions that are on: nobody holds
        their buttons now, and the off its throttle sends later is dropped."""
        made_up = self._roster.trains.get(train)
        for function in made_up.functions if made_up is not None else ():
            if function.mode != MOMENTARY:
                continue
            for addr, number in self._reaches(train, function.name):
                if not self._lit.get((addr, number), False):
                    continue
                self._bus.publish(
                    device_topic(WANTED_FUNCTION, addr, number),
                    {"addr": addr, "function": number, "value": False},
                )
                self._function_known(addr, number, False)

    def _keep_off(self) -> None:
        """Write off every `off` function of every car, in a train or not: a
        decoder may remember one as on."""
        cars = [*self._roster.cars.values()]
        for made_up in self._roster.trains.values():
            cars.extend(coupled.car for coupled in made_up.cars)
        kept = {
            (car.addr, number)
            for car in cars
            if car.addr is not None
            for number, function in car.functions.items()
            if function.mode == KEPT_OFF
        }
        for addr, number in sorted(kept):
            self._bus.publish(
                device_topic(WANTED_FUNCTION, addr, number),
                {"addr": addr, "function": number, "value": False},
            )
            self._lit[(addr, number)] = False

    def _on_function_row(self, topic: str, payload: Payload) -> None:
        """This app's own write, or a row a bus that outlived it hands back."""
        split = split_device(topic)
        if split is None or split[0] != WANTED_FUNCTION:
            return
        levels = split[1].split("/")
        value = desired_function(payload)
        if len(levels) != 2 or value is None:
            return
        if not self._ordering.accepts(topic, payload):
            return
        self._function_known(levels[0], levels[1], value)

    def _on_curve(self, topic: str, payload: Payload) -> None:
        """Used from the train's next start from standstill (`Momentum.ask`)."""
        split = split_addressed(topic)
        curve = speed_curve(payload)
        if split is None or curve is None or curve.addr != split[1]:
            return
        if not self._ordering.accepts(topic, payload):
            return
        self._momentum.curve(curve)

    def _on_block_lengths(self, topic: str, payload: Payload) -> None:
        """Used from the next move into a block: a crossing keeps the length it
        was made with."""
        lengths = published_lengths(payload)
        if lengths is None or not self._ordering.accepts(topic, payload):
            return
        self._published = lengths

    def _length(self, block: str) -> int:
        """In mm: the occupancy service's length, or the drawing's without one."""
        return self._published.get(block, self._layout.blocks[block])

    def _function_known(self, addr: str, number: str, value: bool) -> None:
        if self._lit.get((addr, number)) == value:
            return
        self._lit[(addr, number)] = value
        self._bus.publish(FUNCTIONS, {"functions": self._functions()})

    def _reaches(self, train: str, name: str) -> list[tuple[str, str]]:
        """The address and number of each row a press of `name` writes: one for
        each addressed car that declares it, its first number for it. Never an
        `off` function."""
        made_up = self._roster.trains.get(train)
        reached: list[tuple[str, str]] = []
        for coupled in made_up.cars if made_up is not None else ():
            if coupled.car.addr is None:
                continue
            for number, function in coupled.car.functions.items():
                if function.name == name and function.mode != KEPT_OFF:
                    reached.append((coupled.car.addr, number))
                    break
        return reached

    def _functions(self) -> dict[str, dict[str, bool]]:
        """Each train's functions by name, on where any of its rows is. One with no
        row known is left out."""
        stated: dict[str, dict[str, bool]] = {}
        for train, made_up in self._roster.trains.items():
            for function in made_up.functions:
                known = [
                    self._lit[reached]
                    for reached in self._reaches(train, function.name)
                    if reached in self._lit
                ]
                if known:
                    stated.setdefault(train, {})[function.name] = any(known)
        return stated

    # -- a CV request -------------------------------------------------------

    def _on_cv_wanted(self, topic: str, payload: Payload) -> None:
        """Pass the request on, or answer it `failed`. One that cannot be read is
        answered only where its `id` reads."""
        request = cv_request(payload)
        if request is None:
            rid = readable_id(payload)
            if rid is not None:
                answer = CvAnswer(rid, None, failed=CV_UNREADABLE)
                self._bus.publish(CV_ANSWERED, said_answer(answer))
            return
        refused = self._cv_refused(request)
        if refused is None:
            self._bus.publish(CV_ASKED, said_request(request))
        else:
            answer = CvAnswer(request.id, request.cv, failed=refused)
            self._bus.publish(CV_ANSWERED, said_answer(answer))

    def _cv_refused(self, request: CvRequest) -> str | None:
        """Why the request is refused, the first reason that applies, or None. The
        programming track is not the main: neither the power nor a running train
        matters there."""
        if request.track == PROGRAMMING and request.addr is not None:
            return CV_ADDRESS_ON_PROGRAMMING
        if request.track != MAIN:
            return None
        if request.value is None:
            return CV_READ_ON_MAIN
        if request.addr is None:
            return CV_NO_ADDRESS
        if self._power != ON:
            return CV_POWER_NOT_ON
        if self._momentum.written(request.addr) != 0.0:
            return CV_RUNNING
        return None

    # -- where the trains stand ---------------------------------------------

    def _on_placed(self, topic: str, payload: Payload) -> None:
        """The dispatcher cancelled the train's requests before it accepted the
        placement, so every move held for it is dropped."""
        placed = placement(payload)
        if placed is None or placed.block is None:
            return
        if placed.train not in self._roster.trains:
            self._learn()
        self._position[placed.train] = placed.block
        self._end_wait(placed.train)
        self._forget(placed.train)
        if placed.train not in self._taken and self._momentum.running(placed.train):
            self._stop(placed.train)
        self._publish_overdue()

    def _on_removed(self, topic: str, payload: Payload) -> None:
        """The train is told `0.0` whatever the power, and a throttle holding it
        lets go: its decoder keeps the last speed it was told."""
        train = named_train(payload)
        if train is None:
            return
        self._position.pop(train, None)
        self._end_wait(train)
        self._forget(train)
        self._release(train)
        self._stop(train)
        self._publish_overdue()

    def _on_joined(self, topic: str, payload: Payload) -> None:
        """The joining train's entry replaced by the roster read again, and the
        train joined forgotten. A store that does not answer leaves the
        roster as it was."""
        joined = train_joined(payload)
        if joined is None or self._reread is None:
            return
        read = self._reread()
        if read is None:
            return
        trains = dict(self._roster.trains)
        trains.pop(joined.joined, None)
        if joined.train in read.trains:
            trains[joined.train] = read.trains[joined.train]
        self._roster = replace(self._roster, trains=trains)

    def _on_allocation(self, topic: str, payload: Payload) -> None:
        """A join that ended with no placement, cancelled or revoked, ends the
        last move's treatment of its train."""
        if not self._ordering.accepts(topic, payload):
            return
        granted = granted_joins(payload)
        if granted is not None:
            self._joining &= granted

    def _forget(self, train: str) -> None:
        """Drop every move held for the train, with any withdrawal, unanswered."""
        self._driven.discard(train)
        self._joining.discard(train)
        self._overdue.pop(train, None)
        self._withdrawing.pop(train, None)
        self._unwanted = {
            transit: wanted
            for transit, wanted in self._unwanted.items()
            if wanted.train != train
        }
        self._crossing = {
            block: crossing
            for block, crossing in self._crossing.items()
            if crossing.train != train
        }
        for waiting in (self._held, self._unfaced, self._kept, self._reversing):
            for transit in [t for t, c in waiting.items() if c.train == train]:
                del waiting[transit]

    # -- which way each train points ----------------------------------------

    def _on_facing(self, topic: str, payload: Payload) -> None:
        """The row replaces the whole map: a train it does not name has no facing.

        A held train asked a speed is stopped where its leading end changes, as
        its lever now means the other way."""
        if not self._ordering.accepts(topic, payload):
            return
        held = kept_facing(payload)
        leading = kept_leading(payload)
        if held is None or leading is None:
            return
        changed = [
            train
            for train, end in leading.items()
            if self._leading.get(train, end) != end
        ]
        self._facing = held
        self._leading = leading
        for train in changed:
            if train not in self._taken:
                continue
            if self._momentum.asked(train) != 0.0:
                self._force_stop(train, "turned", self._position[train])
            # Stopped by a refused reversal, with its lever still up: the new
            # leading end must not let that lever drive it.
            elif self._momentum.refused(train):
                self._forced.wait_unlisted(train)
        waiting, self._unfaced = self._unfaced, {}
        for commanded in waiting.values():
            self._cross(commanded)

    # -- the signals --------------------------------------------------------

    def _on_aspects(self, topic: str, payload: Payload) -> None:
        """Write each signal its aspect. A running train is asked its limit again
        where that, or whether its far signal shows `stop`, changed."""
        if not self._ordering.accepts(topic, payload):
            return
        shown = shown_aspects(payload)
        if shown is None:
            return

        def ahead(train: str) -> tuple[float, bool]:
            far = self._short_of(train)
            stop = (
                far is not None and self._aspects.get(far, Aspect.STOP) == Aspect.STOP
            )
            return self._limit(train), stop

        before = {
            crossing.train: ahead(crossing.train)
            for crossing in self._crossing.values()
        }
        self._aspects = shown
        for train, (_kmh, stop) in before.items():
            if not stop and ahead(train)[1]:
                self._came_in(train)
        for train, was in before.items():
            if ahead(train) != was:
                self._to_limit(train)
        for end, aspect in shown.items():
            addr = self._layout.signal_at.get(end)
            if addr is None:
                continue
            self._bus.publish(
                device_topic(WANTED_SIGNAL, addr), {"addr": addr, "aspect": aspect}
            )

    # -- the power ----------------------------------------------------------

    def _on_moving(self, topic: str, payload: Payload) -> None:
        """Read only to end a drain."""
        word = self._track_power.moving(topic, payload)
        if word is not None:
            self._apply(word)

    def _on_power_wanted(self, topic: str, payload: Payload) -> None:
        word = self._track_power.answer(payload, self._folded())
        if word is not None:
            self._apply(word)

    def _apply(self, word: str) -> None:
        """Carry out a power word. `docs/layout/README.md`, *Power*."""
        if word == OFF:
            # Before the supply goes off, so that a station still hears the stop.
            self._traction_rest()
            if self._driving != MANUAL:
                self._driving = MANUAL
                self._bus.publish(DRIVING, {"driving": MANUAL})
        if word != DRAINING:
            self._bus.publish(WANTED_TRACK, {"power": word})
        self._publish_power()
        if word == ON:
            self._resume()

    def _resume(self) -> None:
        """Give each train its move's speed again, in `manual` only one this app was
        driving at the cut. It does not wait for the hardware to report the supply
        back: a translator sends the row once the rails are live."""
        for train in {crossing.train for crossing in self._crossing.values()}:
            flight = self._outstanding(train)
            if train in self._taken or flight is None or not flight[1].gives_speed:
                continue
            if self._driving != AUTOMATIC and not flight[1].driving:
                continue
            self._give(*flight)

    def _on_device(self, topic: str, payload: Payload) -> None:
        """`device/refused` is for a person to read, and is passed over."""
        split = split_device(topic)
        if split is None:
            return
        row, address = split
        if row == DEVICE_POINT:
            if not self._ordering.accepts(topic, payload):
                return
            self._on_point(address, payload)
            return
        if row == DEVICE_TRACK:
            if not self._ordering.accepts(topic, payload):
                return
            self._track = supply(payload)
        elif row == DEVICE_LINK:
            if not self._ordering.accepts(topic, payload):
                return
            self._links[address] = link_up(payload)
        else:
            return
        self._publish_power()

    # -- the sensors ----------------------------------------------------------

    def _on_sensor(self, _topic: str, payload: Payload) -> None:
        """An event, so it has no stamp to check."""
        end = reported_sensor(payload)
        if end is not None:
            self._on_reading(end, payload)

    def _on_reading(self, end: str, payload: Payload) -> None:
        """Start, go on with or end the count of a reported level, which `settle`
        acts on. A first `occupied` report in order also acts at once: on the
        speed limit, on a pass and on a held train.
        `docs/layout/README.md`, *Sensors*."""
        level = detected(payload)
        said, self._said[end] = self._said.get(end), level
        now = self._clock.now
        on_drawing = end in self._sensors
        if on_drawing:
            self._last_report[end] = now
        if level == UNKNOWN:
            if on_drawing and end not in self._going_unknown:
                self._going_unknown[end] = _Count(
                    UNKNOWN, now, reported_reason(payload) or NO_REASON_GIVEN
                )
            if said != UNKNOWN:
                _log.info(
                    "detector at %s says unknown: %s",
                    end,
                    reported_reason(payload) or NO_REASON_GIVEN,
                )
            return
        self._going_unknown.pop(end, None)
        in_order = level == OCCUPIED and self._in_order(end)
        if in_order:
            self._entered(end)
            self._far_reported(end)
            # Before `_left` changes the speed.
            self._timed(end)
            self._left(end)
        # The level held already: its count is over. A listed sensor counts any
        # level, and so does a far sensor a train stands for.
        if (
            level == self._level.get(end)
            and end not in self._unknown
            and not self._stands_at(end)
        ):
            self._counts.pop(end, None)
            return
        count = self._counts.get(end)
        if count is None or count.level != level:
            self._counts[end] = _Count(level, now)
            if level == CLEAR:
                self._keep_target(end, said == OCCUPIED)
        if in_order:
            self._stand(end)

    def _keep_target(self, end: str, tail: bool) -> None:
        """A `clear` from the entry sensor of a move that ends in a centered stop:
        the run past it is the train's length, and gives the target. Without `tail`
        the sensor did not read `occupied` before, so nothing was measured."""
        block = block_of(end)
        crossing = self._crossing.get(block)
        if (
            crossing is None
            or end != crossing.entry
            or not crossing.centered
            or crossing.ran_at_entry is None
        ):
            return
        kept: float | None = None
        if tail:
            kept = target(
                crossing.length,
                self._momentum.ran(crossing.train) - crossing.ran_at_entry,
                mm_per_s(
                    abs(self._momentum.speed(crossing.train)), self._installation.scale
                ),
                self._installation.report_delay,
            )
        self._crossing[block] = replace(crossing, target=kept)

    def _stand(self, end: str) -> None:
        """Stop a held train at its far sensor's `occupied` report. One this app
        drives stops at the arrival."""
        block = block_of(end)
        crossing = self._crossing.get(block)
        if (
            crossing is None
            or end != crossing.far
            or crossing.standing
            or not (crossing.outstanding or crossing.arrived_centered)
            or crossing.train not in self._taken
            or crossing.train in self._joining
        ):
            return
        self._force_stop(crossing.train, "far_sensor", block)
        self._crossing[block] = replace(crossing, standing=True)

    def _stands_at(self, end: str) -> bool:
        """Whether a train stands for `end`, its far sensor."""
        crossing = self._crossing.get(block_of(end))
        return crossing is not None and crossing.standing and crossing.far == end

    def _stood_clear(self, end: str) -> None:
        """A `clear` that stood at the far sensor a train stands for: that stop was
        no arrival, and a train this app drives is given its speed again."""
        if not self._stands_at(end):
            return
        block = block_of(end)
        crossing = replace(self._crossing[block], standing=False)
        self._crossing[block] = crossing
        self._carry_on(block, crossing)

    def _follow(
        self, block: str, crossing: _Crossing, end: str, occupied: bool
    ) -> tuple[_Crossing, Facts]:
        """What `end` says of the crossing, by the order the train reaches the
        move's sensors."""
        return follow(
            crossing,
            exit=None,
            entry=crossing.entry,
            far=crossing.far,
            sensor=end,
            occupied=occupied,
            short_of_exit=self._short_of_exit(block, crossing),
            entry_unknown=crossing.entry in self._unknown,
        )

    def _short_of_exit(self, block: str, crossing: _Crossing) -> bool:
        """Whether the head is known to be short of the sensor the train leaves its
        block by. It is not known for a train placed in that block."""
        before = self._crossing.get(crossing.origin)
        ends = transit_ends(self._layout, block, crossing.transit)
        return (
            before is not None
            and before.train == crossing.train
            and ends is not None
            and ends[1] == before.far
            and not before.far_said
            and before.far not in self._unknown
        )

    def _out_of_order_at_move(self, block: str, crossing: _Crossing) -> frozenset[str]:
        """The sensors of a new crossing whose settled `occupied` is out of order
        for it."""
        return frozenset(
            end
            for end in (crossing.entry, crossing.far)
            if self._level.get(end) == OCCUPIED
            and self._follow(block, crossing, end, occupied=True)[1].out_of_order
        )

    def _in_order(self, end: str) -> bool:
        """Whether the train can have made this `occupied` report. The entry
        sensor's first report counts as the head in, without standing."""
        block = block_of(end)
        crossing = self._crossing.get(block)
        if crossing is None:
            return True
        seen = replace(crossing, head_in=crossing.head_in or crossing.entry_said)
        _seen, facts = self._follow(block, seen, end, occupied=True)
        return not facts.out_of_order

    def _reads_occupied(self, end: str) -> bool:
        """Whether the last level reported is `occupied`, stood or not."""
        count = self._counts.get(end)
        level = count.level if count is not None else self._level.get(end)
        return level == OCCUPIED

    def _blocked(self, block: str) -> None:
        """Stop the held train whose head came in while its far sensor's last
        report was `occupied`, as that sensor will not report it. A train this
        app drives stood for that reading before its head was in."""
        crossing = self._crossing.get(block)
        if (
            crossing is None
            or crossing.standing
            or not crossing.outstanding
            or crossing.train not in self._taken
            or crossing.train in self._joining
            or not self._reads_occupied(crossing.far)
        ):
            return
        self._force_stop(crossing.train, "occupied", block)
        self._crossing[block] = replace(crossing, standing=True)

    def _entered(self, end: str) -> None:
        """The entry sensor's `occupied` report. The first one brings the front into
        the block: the count of its run and the pass start there."""
        block = block_of(end)
        crossing = self._crossing.get(block)
        if crossing is None or end != crossing.entry:
            return
        addr = self._one_locomotive(crossing.train)
        # Before the limit is asked, so that a change it makes is in the pass.
        if crossing.entry_at is None and addr is not None:
            crossing = replace(
                crossing,
                entry_at=self._clock.now,
                entry_changes=self._momentum.changes(addr),
            )
        first = not crossing.entry_said
        if first:
            under = self._reads_occupied(crossing.far)
            crossing = replace(
                crossing,
                far_since_entry=under,
                far_said=crossing.far_said or under,
                ran_at_entry=self._momentum.ran(crossing.train),
                delayed=mm_per_s(
                    abs(self._momentum.speed(crossing.train)), self._installation.scale
                )
                * self._installation.report_delay,
            )
        self._crossing[block] = replace(crossing, entry_said=True)
        self._blocked(block)
        if first:
            self._came_in(crossing.train)
            self._to_limit(crossing.train)

    def _far_reported(self, end: str) -> None:
        block = block_of(end)
        crossing = self._crossing.get(block)
        if crossing is not None and end == crossing.far:
            self._crossing[block] = replace(crossing, far_since_entry=True)

    def _left(self, end: str) -> None:
        """The front is past `end`, the sensor a move leaves its block by."""
        for block, crossing in list(self._crossing.items()):
            if crossing.exit == end and not crossing.left:
                self._crossing[block] = replace(crossing, left=True)
                self._to_limit(crossing.train)

    def _timed(self, end: str) -> None:
        """Publish the pass at the far sensor's first report, where the train ran the
        block at one steady speed. `docs/layout/README.md`, *A pass timed*."""
        block = block_of(end)
        crossing = self._crossing.get(block)
        if crossing is None or end != crossing.far or crossing.far_said:
            return
        self._crossing[block] = replace(crossing, far_said=True)
        train = crossing.train
        addr = self._one_locomotive(train)
        if (
            crossing.entry_at is None
            or addr is None
            or not (crossing.driving or train in self._taken)
            or self._momentum.changes(addr) != crossing.entry_changes
            or block not in self._layout.blocks
        ):
            return
        seconds = self._clock.now - crossing.entry_at
        fraction = self._momentum.written(addr)
        if fraction == 0.0 or not seconds > 0.0:
            return
        self._bus.publish(
            PASS_TIMED,
            {
                "train": train,
                "block": block,
                "entry": crossing.entry,
                "seconds": seconds,
                "length": crossing.length,
                "cars": len(self._roster.trains[train].cars),
                "addr": addr,
                "fraction": fraction,
            },
        )

    def _stands_for(self, level: str) -> float:
        """How many seconds a level has to stand."""
        if level == OCCUPIED:
            return self._installation.confirm_time
        return self._installation.clear_hold

    def _list_unknown(self) -> None:
        now = self._clock.now
        for end, going in list(self._going_unknown.items()):
            if going.since + self._installation.confirm_time <= now:
                del self._going_unknown[end]
                self._unknown[end] = going.reason
        silence = self._installation.sensor_silence
        for end in self._sensors:
            if end not in self._unknown and now - self._last_report[end] >= silence:
                self._unknown[end] = f"no report for {silence:g} s"

    def _stop_halted(self, halted: set[str]) -> None:
        """Stop at once each train this app drives whose move is halted since
        `halted`, the blocks entered by moves halted then. One already stopped
        for another sensor is written nothing."""
        for block, crossing in list(self._crossing.items()):
            if block not in halted and crossing.driving and self._halted(crossing):
                self._stop(crossing.train)
                self._crossing[block] = replace(crossing, timed=None)

    def _stop_overdue(self) -> None:
        """Stop each train whose move has run for the arrival allowance. The move
        stays outstanding, and its arrival still ends it."""
        allowance = self._installation.arrival_allowance
        now = self._clock.now
        overdue = [
            (block, crossing)
            for block, crossing in self._crossing.items()
            if self._timeable(crossing)
            and crossing.timed is not None
            and now - crossing.timed >= allowance
        ]
        reason = f"no arrival for {allowance:g} s"
        for block, crossing in overdue:
            _log.info("%s stopped short of %s: %s", crossing.train, block, reason)
            self._overdue[crossing.train] = (block, reason)
        self._publish_overdue()
        for block, crossing in overdue:
            self._stop(crossing.train)
            self._crossing[block] = replace(crossing, gives_speed=False, timed=None)

    def _publish_overdue(self) -> None:
        if self._overdue == self._overdue_said:
            return
        self._overdue_said = dict(self._overdue)
        self._bus.publish(
            OVERDUE,
            {
                "trains": [
                    {"train": train, "into": into, "reason": reason}
                    for train, (into, reason) in sorted(self._overdue.items())
                ]
            },
        )

    def _subscribe(self, topic_filter: str, handler: Handler) -> None:
        """Subscribe, with `state/speeds` published after each frame that changed it."""

        def handled(topic: str, payload: Payload) -> None:
            handler(topic, payload)
            self._publish_speeds()

        self._bus.subscribe(topic_filter, handled)

    def _publish_speeds(self) -> None:
        """A train's speed is said positive the way it faces, as a lever's is."""
        speeds: dict[str, dict[str, float]] = {}
        for train in self._position:
            speed = self._momentum.speed(train)
            if not self._head_first(train, True):
                speed = -speed
            rates = self._momentum.rates(train)
            speeds[train] = {
                # `+ 0.0` turns a -0.0 into 0.0.
                "speed": round(speed, 1) + 0.0,
                "maximum": rates.maximum,
                "throttle_maximum": throttle_maximum(rates.maximum),
                "acceleration": rates.acceleration,
                "deceleration": rates.deceleration,
                "full_power_speed": rates.full_power,
                "limit": round(self._limit(train), 1),
                "shunting": self._momentum.shunting(train),
                "shunting_speed": SHUNTING_SPEED_KMH,
            }
        if speeds == self._speeds_said:
            return
        self._speeds_said = speeds
        self._bus.publish(SPEEDS_NOW, {"speeds": speeds})

    def _publish_unknown(self) -> None:
        """`reported`: the sensor has had a level stand since this app started."""
        self._bus.publish(
            UNKNOWN_SENSORS,
            {
                "sensors": [
                    {
                        "sensor": end,
                        "reason": self._unknown[end],
                        "reported": end in self._level,
                    }
                    for end in sorted(self._unknown)
                ]
            },
        )

    def _publish_settled(self, end: str, level: str) -> None:
        """A report may name anything, and a broker's client raises on a wildcard
        in a topic."""
        if "+" not in end and "#" not in end:
            self._bus.publish(
                device_topic(SETTLED_SENSOR, end), {"addr": end, "occupancy": level}
            )

    def _settled(self, end: str, level: str) -> None:
        """A level that stood. It halts a train this app drives, or gives one
        that stood halted its speed again once nothing halts it."""
        self._level[end] = level
        self._publish_settled(end, level)
        # Before the sensor leaves the list.
        halted = {block for block, held in self._crossing.items() if self._halted(held)}
        self._unknown.pop(end, None)
        crossing = self._crossing.get(block_of(end))
        if crossing is not None:
            self._read_crossing(block_of(end), crossing, end, level)
        self._stop_halted(halted)
        for block in halted:
            crossing = self._crossing.get(block)
            if crossing is not None and not self._halted(crossing):
                self._carry_on(block, crossing)

    def _read_crossing(
        self, block: str, crossing: _Crossing, end: str, level: str
    ) -> None:
        """What a settled level comes to for the crossing into `block`.
        `docs/layout/README.md`, *Arrival* and *Sensors*.

        One case leaves the train standing. The entry sensor goes unknown as the
        train passes it, and comes back clear: the train is given its speed again,
        and the far sensor's `occupied` is out of order, as the head is not known
        to be in. It stops the train until it reads `clear`."""
        crossing, facts = self._follow(block, crossing, end, level == OCCUPIED)
        if facts.out_of_order:
            crossing = replace(crossing, out_of_order=crossing.out_of_order | {end})
        elif level != OCCUPIED:
            crossing = replace(crossing, out_of_order=crossing.out_of_order - {end})
        if facts.at_far:
            if crossing.outstanding:
                if not crossing.entry_said:
                    _log.info(
                        "%s arrived at %s with no reading from %s",
                        crossing.train,
                        crossing.far,
                        crossing.entry,
                    )
                crossing = self._arrival(block, crossing)
            elif (
                crossing.arrived_centered
                and crossing.driving
                and crossing.train not in self._taken
                and self._momentum.running(crossing.train)
            ):
                self._stop(crossing.train)
            del self._crossing[block]
            self._put_back(crossing.train)
            return
        if facts.whole_in:
            crossing = replace(crossing, tail_in=True, reported=())
        self._crossing[block] = crossing
        if end == crossing.far and level == OCCUPIED and crossing.entry_said:
            self._blocked(block)
        elif end == crossing.entry and level == OCCUPIED and not facts.out_of_order:
            self._blocked(block)
            if facts.head_in and not crossing.entry_said:
                self._came_in(crossing.train)
                self._to_limit(crossing.train)
        elif facts.whole_in and crossing.outstanding and crossing.centered:
            self._arrived_centered(block, crossing)
            if not self._momentum.under_way(crossing.train):
                self._put_back(crossing.train)

    def _arrival(self, block: str, crossing: _Crossing) -> _Crossing:
        """End the move, and stop the train where this app or a throttle drives it.
        One standing for the far sensor was stopped already."""
        if (
            not crossing.standing
            and (crossing.driving or crossing.train in self._taken)
            and crossing.train not in self._joining
        ):
            self._force_stop(crossing.train, "far_sensor", block)
        crossing = replace(
            crossing,
            gives_speed=False,
            outstanding=False,
            standing=False,
            centered=False,
        )
        self._crossing[block] = crossing
        self._overdue.pop(crossing.train, None)
        return crossing

    def _arrived_centered(self, block: str, crossing: _Crossing) -> None:
        """End the move with the whole train in, and begin its centered stop. The
        crossing stays, as the train has not reached its far sensor, and keeps
        `gives_speed` for the run to the target."""
        self._crossing[block] = replace(crossing, outstanding=False)
        self._overdue.pop(crossing.train, None)
        self._momentum.to_target(crossing.train)

    def _put_back(self, train: str) -> None:
        """Act on the moves that waited for the train to stop, or answer the
        withdrawal asked for one. A train still braking is left to its `0.0`."""
        if self._momentum.braking(train) is not None:
            return
        for transit, commanded in list(self._reversing.items()):
            if commanded.train == train:
                del self._reversing[transit]
                ask = self._unwanted.pop(transit, None)
                if (
                    ask is not None
                    and ask.train == commanded.train
                    and ask.into == commanded.into
                ):
                    self._withdraw(ask)
                else:
                    self._cross(commanded)

    def _carry_on(self, block: str, crossing: _Crossing) -> None:
        """Give a train that had to stand its speed again, where this app drives it."""
        if crossing.outstanding and self._drives(crossing.train) and self._power != OFF:
            self._give(block, crossing)

    def _folded(self) -> str:
        """The supply's word, or `off` while any link ever heard is down: one whose
        publisher died after saying `down` still counts."""
        if not all(self._links.values()):
            return OFF
        return self._track

    def _publish_power(self) -> None:
        stated = self._track_power.stated(self._folded())
        if stated != self._power:
            self._power = stated
            self._time_from_power(stated)
            if stated == OFF:
                self._forced.end_all()
                self._publish_forced_stops()
                self._momentum.supply_off()
            self._bus.publish(POWER, {"power": stated})
            if stated == ON:
                self._carry_out_kept()

    def _time_from_power(self, stated: str) -> None:
        """The arrival allowances stop with the supply, and start again in full when
        it is back."""
        now = self._clock.now
        for block, crossing in list(self._crossing.items()):
            if stated == OFF:
                self._crossing[block] = replace(crossing, timed=None)
            elif stated == ON and self._timeable(crossing) and self._gives(crossing):
                self._crossing[block] = replace(crossing, timed=now)

    def _carry_out_kept(self) -> None:
        """Act on the moves that came while the power was off."""
        kept, self._kept = self._kept, {}
        for commanded in kept.values():
            self._cross(commanded)
