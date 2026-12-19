"""The event inventory: each topic's payload fields in the trace's canonical
order, and the closed sets of values the fields take.

BUS.md says what each topic means, who writes it and what its fields hold.

The four mappings share one namespace, because the trace records a row by its
name alone. A `TOPICS` or `ADDRESSED_TOPICS` row is named by its leaf, and a
`DEVICE_TOPICS` row by its key past `DEVICE_PREFIX`. The trace holds no
`WIDGET_TOPICS` row.
"""

from enum import StrEnum
from typing import NamedTuple


class Topic(NamedTuple):
    """One inventory row. `browser` marks a topic a page may publish on.
    `address` names the payload field that repeats the address the topic ends
    in, and is empty where the topic carries none."""

    fields: tuple[str, ...]
    browser: bool = False
    address: str = ""


AT = "at"
"""The stamp that leads every state payload but a widget's, in seconds: the run
clock on the in-process bus, wall time on the broker. The binding writes it,
never an app. It orders the values of one run only."""


TOPICS: dict[str, Topic] = {
    "tc49/layout/state/railroad": Topic((AT, "name", "built")),
    "tc49/layout/railroad_wanted": Topic(("railroad",), browser=True),
    "tc49/layout/alive_confirmed": Topic(()),
    "tc49/schedule/scheduler_alive_confirmed": Topic(()),
    "tc49/dispatch/dispatcher_alive_confirmed": Topic(()),
    "tc49/layout/sensor": Topic(("addr", "occupancy", "reason")),
    "tc49/layout/state/unknown_sensors": Topic((AT, "sensors")),
    "tc49/layout/state/overdue": Topic((AT, "trains")),
    "tc49/layout/state/forced_stops": Topic((AT, "trains")),
    "tc49/layout/state/set": Topic((AT, "transits")),
    "tc49/layout/state/speeds": Topic((AT, "speeds")),
    "tc49/occupancy/state/block_lengths": Topic((AT, "lengths")),
    "tc49/layout/power_wanted": Topic(("power",), browser=True),
    "tc49/layout/state/power": Topic((AT, "power")),
    "tc49/layout/align": Topic(("connection", "transit", "points")),
    "tc49/layout/move": Topic(
        ("train", "connection", "transit", "into", "last", "join")
    ),
    "tc49/layout/withdraw_wanted": Topic(("train", "transit", "into")),
    "tc49/layout/move_withdrawn": Topic(("train", "transit", "into")),
    "tc49/layout/pass_timed": Topic(
        ("train", "block", "entry", "seconds", "length", "cars", "addr", "fraction")
    ),
    "tc49/layout/throttle_wanted": Topic(
        ("train", "speed", "throttle", "at_once", "braking", "shunting"), browser=True
    ),
    "tc49/layout/take_wanted": Topic(("train", "throttle"), browser=True),
    "tc49/layout/throttle_alive": Topic(("throttle",), browser=True),
    "tc49/layout/state/taken": Topic((AT, "taken")),
    "tc49/layout/function_wanted": Topic(
        ("train", "throttle", "function", "on"), browser=True
    ),
    "tc49/layout/state/functions": Topic((AT, "functions")),
    "tc49/layout/driving_wanted": Topic(("driving",), browser=True),
    "tc49/layout/state/driving": Topic((AT, "driving")),
    "tc49/layout/state/clock": Topic((AT, "time", "speed_up")),
    "tc49/layout/clock_wanted": Topic(("time", "speed_up"), browser=True),
    "tc49/layout/state/settings": Topic(
        (
            AT,
            "point_gap",
            "short_blocks",
            "throttle_silence",
            "sensor_silence",
            "arrival_allowance",
            "confirm_time",
            "clear_hold",
            "scale",
        )
    ),
    "tc49/layout/settings_wanted": Topic(
        (
            "point_gap",
            "short_blocks",
            "throttle_silence",
            "sensor_silence",
            "arrival_allowance",
            "confirm_time",
            "clear_hold",
            "scale",
        ),
        browser=True,
    ),
    "tc49/layout/cv_wanted": Topic(
        ("id", "track", "addr", "cv", "value"), browser=True
    ),
    "tc49/layout/cv_asked": Topic(("id", "track", "addr", "cv", "value")),
    "tc49/layout/cv_answered": Topic(("id", "cv", "value", "failed")),
    "tc49/schedule/request_wanted": Topic(
        ("train", "dest", "via", "join"), browser=True
    ),
    "tc49/schedule/reversal_wanted": Topic(("train",), browser=True),
    "tc49/schedule/leading_end_wanted": Topic(("train",), browser=True),
    "tc49/schedule/state/exhausted": Topic((AT, "exhausted")),
    "tc49/schedule/state/facing": Topic((AT, "facing", "leading")),
    "tc49/schedule/timetable_wanted": Topic(("timetable", "new"), browser=True),
    "tc49/schedule/timetable_record_wanted": Topic(("record",), browser=True),
    "tc49/schedule/timetable_rename_wanted": Topic(("to",), browser=True),
    "tc49/schedule/timetable_repeat_wanted": Topic(("repeat",), browser=True),
    "tc49/schedule/entry_wanted": Topic(("was", "now"), browser=True),
    "tc49/schedule/timetable_start_wanted": Topic((), browser=True),
    "tc49/schedule/timetable_stop_wanted": Topic((), browser=True),
    "tc49/schedule/timetable_to_start_wanted": Topic((), browser=True),
    "tc49/schedule/state/timetable": Topic(
        (
            AT,
            "timetable",
            "phase",
            "record",
            "start",
            "repeat",
            "trains",
            "entries",
            "stop",
        )
    ),
    "tc49/dispatch/request_submitted": Topic(
        ("id", "train", "depart", "dest", "via", "after", "join")
    ),
    "tc49/dispatch/placement_wanted": Topic(("train", "block"), browser=True),
    "tc49/dispatch/cancel_wanted": Topic(("id",), browser=True),
    "tc49/dispatch/arrival_wanted": Topic(("id",), browser=True),
    "tc49/dispatch/split_wanted": Topic(("train", "split"), browser=True),
    "tc49/dispatch/reorder_wanted": Topic(("id", "before"), browser=True),
    "tc49/dispatch/point_wanted": Topic(("addr", "position"), browser=True),
    "tc49/dispatch/request_admitted": Topic(("id", "dest", "via", "pruned")),
    "tc49/dispatch/request_rejected": Topic(("id", "reason")),
    "tc49/dispatch/request_completed": Topic(("id",)),
    "tc49/dispatch/request_cancelled": Topic(("id", "reason")),
    "tc49/dispatch/route_chosen": Topic(("id", "route", "k_tried")),
    "tc49/dispatch/move_granted": Topic(("id", "train", "transit", "into", "aspect")),
    "tc49/dispatch/grant_refused": Topic(("id", "reason", "obstacles")),
    "tc49/dispatch/lock_granted": Topic(("train", "resources")),
    "tc49/dispatch/lock_released": Topic(("train", "resources")),
    "tc49/dispatch/train_placed": Topic(("train", "block")),
    "tc49/dispatch/placement_refused": Topic(("train", "block", "reason")),
    "tc49/dispatch/train_removed": Topic(("train",)),
    "tc49/dispatch/train_joined": Topic(("train", "joined", "block")),
    "tc49/dispatch/state/moving": Topic((AT, "moving")),
    "tc49/dispatch/state/aspects": Topic((AT, "aspects")),
    "tc49/dispatch/state/disputed": Topic((AT, "blocks")),
    "tc49/dispatch/state/unfit": Topic((AT, "trains")),
    "tc49/dispatch/state/broken": Topic((AT, "rules")),
    "tc49/dispatch/state/allocation": Topic(
        (AT, "trains", "crossing", "locks", "occupied", "requests", "split")
    ),
    "tc49/curves/decoder_wanted": Topic(("addr", "action", "make"), browser=True),
    "tc49/curves/state/makes": Topic((AT, "makes")),
}


DEVICE_PREFIX = "tc49/layout/state/"
"""A device row is named by its key past this: `wanted/point` or
`device/point`, because `point` alone would not say which of the two."""


DEVICE_TOPICS: dict[str, Topic] = {
    "tc49/layout/state/wanted/traction": Topic((AT, "addr", "speed"), address="addr"),
    "tc49/layout/state/wanted/function": Topic(
        (AT, "addr", "function", "value"), address="addr"
    ),
    "tc49/layout/state/wanted/point": Topic((AT, "addr", "position"), address="addr"),
    "tc49/layout/state/wanted/signal": Topic((AT, "addr", "aspect"), address="addr"),
    "tc49/layout/state/wanted/track": Topic((AT, "power")),
    "tc49/layout/state/settled/sensor": Topic(
        (AT, "addr", "occupancy"), address="addr"
    ),
    "tc49/layout/state/device/point": Topic((AT, "addr", "position"), address="addr"),
    "tc49/layout/state/device/track": Topic((AT, "power", "reason")),
    "tc49/layout/state/device/link": Topic((AT, "id", "link", "detail"), address="id"),
    "tc49/layout/state/device/refused": Topic(
        (AT, "id", "addr", "detail"), address="id"
    ),
}
"""The device vocabulary under the layout interface, keyed by the topic above
the address (BUS.md, *Device vocabulary*). A `wanted/` row is what the hardware
should do, and a `device/` row what whoever drives the hardware reports.
`settled/sensor` is neither: it is the layout interface's own settled reading of
a sensor."""


WIDGET_TOPICS: dict[str, Topic] = {
    "tc49/ui/state/text": Topic(()),
    "tc49/ui/state/toggle": Topic((), browser=True),
    "tc49/ui/button": Topic((), browser=True),
}
"""The rows of the drawing's widgets, keyed by the topic above the widget's
name. They have no fields and no `at`, because a widget's payload is raw. The
toggle is the one state row a page may write: its payload is always the whole
value (control's ADR-0087 decision 3)."""


ADDRESSED_TOPICS: dict[str, Topic] = {
    "tc49/curves/state/curve": Topic(
        (AT, "addr", "points", "measured", "measurements", "top", "estimated"),
        address="addr",
    ),
    "tc49/curves/state/setup": Topic(
        (AT, "addr", "action", "state", "detail"), address="addr"
    ),
}
"""The rows outside the device vocabulary whose topic ends in a decoder
address, keyed by the topic above it."""


def device_topic(prefix: str, *address: str) -> str:
    """The topic of a `DEVICE_TOPICS` key and the levels of its address. The two
    `track` rows take no address."""
    return "/".join((prefix, *address))


def split_device(topic: str) -> tuple[str, str] | None:
    """A device topic's key and the address under it, which may be several
    levels. The address is empty for the two `track` rows. `None` where the
    topic is no device row, or is an addressed row's bare key."""
    for prefix, row in DEVICE_TOPICS.items():
        addressed = bool(row.address)
        if topic == prefix:
            return None if addressed else (prefix, "")
        if addressed and topic.startswith(prefix + "/"):
            return prefix, topic[len(prefix) + 1 :]
    return None


def split_addressed(topic: str) -> tuple[str, str] | None:
    """An `ADDRESSED_TOPICS` key and the address one level under it, or `None`
    for any other topic, the bare key included."""
    key, _, address = topic.rpartition("/")
    if key in ADDRESSED_TOPICS and address:
        return key, address
    return None


AUTOMATIC = "automatic"
MANUAL = "manual"
DRIVINGS = (MANUAL, AUTOMATIC)
"""The values of `driving`, the railroad's driving mode."""


ON = "on"
DRAINING = "draining"
OFF = "off"


POWERS = (ON, DRAINING, OFF)
"""The values of `power` on `state/power` and `power_wanted`."""


SUPPLY = (ON, OFF)
"""The values of `power` on `device/track` and `wanted/track`. The supply
stays `on` through a drain."""


OCCUPIED = "occupied"
CLEAR = "clear"
UNKNOWN = "unknown"
"""The values of `occupancy`. `unknown` says nothing about the sensor's level: a
consumer keeps the level it last had."""


CLOSED = "closed"
THROWN = "thrown"
"""The values of `position`, a point's."""

MAIN = "main"
PROGRAMMING = "programming"
CV_TRACKS = (MAIN, PROGRAMMING)
"""The values of `track` on a CV request."""


class Aspect(StrEnum):
    """The values of `aspect`. A class, because `CLEAR` is also an occupancy."""

    STOP = "stop"
    CAUTION = "caution"
    CLEAR = "clear"


class Refusal(StrEnum):
    """The values of `reason` on `grant_refused`. `TRANSIT_CONFLICT` is a transit
    that conflicts with one another train has locked at the same connection."""

    UNSAFE = "unsafe"
    HELD = "held"
    TRANSIT_CONFLICT = "transit_conflict"


class Link(StrEnum):
    """The values of `link` on `device/link`: whether the publisher can reach its
    hardware."""

    UP = "up"
    DOWN = "down"


class DecoderAction(StrEnum):
    """The values of `action` on a decoder: its first setup, on the programming
    track, and a later adjustment, on the main."""

    SETUP = "setup"
    ADJUST = "adjust"


class SetupState(StrEnum):
    """The values of `state` on `curves/state/setup`: how the last action on a
    decoder stands."""

    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


def is_state_topic(topic: str) -> bool:
    """Whether the third level is `state` and a name follows it. An address may
    follow the name, so the level is not counted from the end."""
    levels = topic.split("/")
    return len(levels) > 3 and levels[2] == "state"


INBOUND = frozenset(topic for topic, row in TOPICS.items() if row.browser)
"""The whole topics a page may publish on. Nothing enforces it on the broker.
Never a state topic: two pages are two writers, and a state topic keeps only
the last value (control's ADR-0035). A widget row is a pattern, so a page reads
its mark off `WIDGET_TOPICS`."""


def leaf(topic: str) -> str:
    return topic.rsplit("/", 1)[-1]


LEAF_FIELDS: dict[str, tuple[str, ...]] = {
    leaf(topic): row.fields for topic, row in TOPICS.items()
}
