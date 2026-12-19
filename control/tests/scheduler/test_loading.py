"""The scheduler loads a timetable, sends its trains to their start blocks
when a person asks, starts it when a person asks and releases its entries
(#1345, #1353, #2118).

Built as `tests/scheduler/test_recording.py` is: gestures, clock rows, power
rows and the dispatcher's announcements are published at a `Scheduler` on the
in-process bus, with a store client the test supplies. The test reads
`request_submitted`, `clock_wanted`, the state row and the document the store
holds.

The railroad is crossover-yard, with `freight_1` in `yard_w` facing `A-to-B`
and `express_2` in `up_e` facing `B-to-A`. The timetable `evening` starts at
06:00 with `freight_1` in `yard_w`, `express_2` in `dn_w` facing `A-to-B`
and `local_3`, which is off the layout, in `yard_e`.
"""

from collections.abc import Callable
from dataclasses import replace

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock

from tc49.lib.fast_clock import DAY_S
from tc49.lib.invariants import HISTORY_INVARIANTS, Record, View
from tc49.lib.roster import Roster
from tc49.lib.timetable import Entry, Timetable, TrainStart
from tc49.scheduler import Scheduler
from tests.harness import load as railroad
from tests.invariants import history_breaches
from tests.scheduler.test_edits import change
from tests.scheduler.test_recording import (
    ALLOCATION,
    CLOCK,
    POWER,
    RECORD_WANTED,
    STOP_WANTED,
    SUBMITTED,
    TIMETABLE,
    TIMETABLE_WANTED,
    Counting,
    Store,
    Unreadable,
    allocation,
    at,
    clock,
    drag,
    entries,
    power,
    restarted,
    row,
    say,
)
from tests.scheduler.test_scheduler import NONCE, collect, seeded, yard

CLOCK_WANTED = "tc49/layout/clock_wanted"
START_WANTED = "tc49/schedule/timetable_start_wanted"
REJECTED = "tc49/dispatch/request_rejected"
COMPLETED = "tc49/dispatch/request_completed"

TRAINS = {
    "freight_1": TrainStart("yard_w", "A-to-B", "head"),
    "express_2": TrainStart("dn_w", "A-to-B", "head"),
    "local_3": TrainStart("yard_e", "B-to-A", "head"),
}

TO_START = f"express_2-{NONCE}-1"
"""The id of the request that sends `express_2` to its start block."""


def evening(*entries: Entry, trains: dict[str, TrainStart] | None = None) -> Timetable:
    """The timetable `evening` with those entries."""
    return Timetable(
        "evening",
        "crossover-yard",
        at("06:00"),
        DAY_S,
        TRAINS if trains is None else trains,
        entries,
    )


def standing(
    store: Store, reread: Callable[[], Roster | None] | None = None
) -> InProcessBus:
    """A scheduler with both trains placed, power off and the clock standing
    at 05:40: nothing is loaded. `reread` reads the roster."""
    bus = InProcessBus(Clock())
    Scheduler(bus, yard(), seeded(), nonce=NONCE, store=store, reread=reread)
    allocation(bus)
    clock(bus, "05:40")
    power(bus, "off")
    return bus


def load(bus: InProcessBus, name: str = "evening") -> None:
    """A person's load of the timetable `name`."""
    say(bus, TIMETABLE_WANTED, {"timetable": name})


def payloads(seen: list[tuple[str, Payload]]) -> list[Payload]:
    return [payload for _, payload in seen]


def test_a_load_submits_no_request_and_turns_no_train() -> None:
    """`express_2` stands in `up_e`, not in its start block `dn_w`, and
    `freight_1` points the other way than recorded in `yard_w`."""
    trains = TRAINS | {"freight_1": TrainStart("yard_w", "B-to-A", "head")}
    store = Store(evening(Entry(at("06:02"), "freight_1", ("dn_e",)), trains=trains))
    bus = standing(store)
    seen = heard(bus, "tc49/#")

    load(bus)

    assert [topic for topic, _ in seen] == [TIMETABLE_WANTED, TIMETABLE]
    assert row(bus) == {
        "timetable": "evening",
        "phase": "starting",
        "record": False,
        "start": "06:00",
        "repeat": "1d00:00",
        "trains": {
            "freight_1": {"at": "yard_w", "facing": "B-to-A", "leading": "head"},
            "express_2": {"at": "dn_w", "facing": "A-to-B", "leading": "head"},
            "local_3": {"at": "yard_e", "facing": "B-to-A", "leading": "head"},
        },
        "entries": [
            {
                "at": "06:02",
                "train": "freight_1",
                "to": ["dn_e"],
                "state": "later",
                "round": 0,
            }
        ],
    }


def test_a_load_with_power_on_is_dropped() -> None:
    """`untitled` was made when power went on, and stays loaded."""
    bus = standing(Store(evening()))
    power(bus, "on")

    load(bus)

    assert row(bus)["timetable"] == "untitled"


def test_a_load_of_a_name_the_store_does_not_have_leaves_what_was_loaded() -> None:
    bus = standing(Store(evening()))
    load(bus)

    load(bus, "morning")

    assert row(bus)["timetable"] == "evening"


def test_a_load_of_a_document_that_does_not_read_leaves_what_was_loaded() -> None:
    store = Unreadable(evening())
    bus = standing(store)
    load(bus)

    load(bus, "broken")

    assert row(bus)["timetable"] == "evening"


def test_a_load_does_not_write_the_document_back() -> None:
    store = Counting(evening())
    bus = standing(store)

    load(bus)

    assert row(bus)["timetable"] == "evening"
    assert store.puts == 0


def reject(bus: InProcessBus, request: str, reason: str = "unreachable") -> None:
    """The dispatcher's rejection of the request with that id."""
    say(bus, REJECTED, {"id": request, "reason": reason})


def test_with_power_on_and_every_train_in_place_the_timetable_waits_for_start() -> None:
    """At Start `clock_wanted` carries the start time and no speed-up, and
    the row reads `running` with Record off."""
    bus = standing(Store(evening(trains=IN_PLACE)))
    load(bus)
    asked = collect(bus, CLOCK_WANTED)

    power(bus, "on")
    clock(bus, "05:41")

    assert asked == []
    assert row(bus)["phase"] == "starting"

    say(bus, START_WANTED, {})

    assert payloads(asked) == [{"time": at("06:00")}]
    assert (row(bus)["phase"], row(bus)["record"]) == ("running", False)


def test_a_person_starts_a_timetable_with_power_off_and_a_train_out_of_place() -> None:
    """And a second Start, in `running`, is dropped."""
    bus = standing(Store(evening()))
    load(bus)
    asked = collect(bus, CLOCK_WANTED)

    say(bus, START_WANTED, {})

    assert payloads(asked) == [{"time": at("06:00")}]
    assert row(bus)["phase"] == "running"

    say(bus, START_WANTED, {})

    assert len(asked) == 1


def test_a_start_gesture_with_no_timetable_loaded_is_dropped() -> None:
    bus = standing(Store())
    asked = collect(bus, CLOCK_WANTED)

    say(bus, START_WANTED, {})

    assert asked == []


CANCELLED = "tc49/dispatch/request_cancelled"


def test_a_person_starts_a_timetable_after_a_restart_before_the_allocation() -> None:
    store = Store(evening())
    rows = standing_loaded(store)
    bus = restarted(
        store, {topic: one for topic, one in rows.items() if topic != ALLOCATION}
    )
    asked = collect(bus, CLOCK_WANTED)

    assert row(bus)["phase"] == "starting"

    say(bus, START_WANTED, {})

    assert payloads(asked) == [{"time": at("06:00")}]
    assert row(bus)["phase"] == "running"


def test_a_load_replaces_the_loaded_timetable_and_leaves_its_requests_alone() -> None:
    """A person's request in flight is not cancelled."""
    morning = Timetable("morning", "crossover-yard", at("09:00"), DAY_S, {}, ())
    bus = standing(Store(evening(), morning))
    load(bus)
    drag(bus, "express_2", "dn_w")
    seen = heard(bus, "tc49/dispatch/#")

    load(bus, "morning")

    assert seen == []
    assert row(bus) == {
        "timetable": "morning",
        "phase": "starting",
        "record": False,
        "start": "09:00",
        "repeat": "1d00:00",
        "trains": {},
        "entries": [],
    }


IN_PLACE = {
    "freight_1": TrainStart("yard_w", "A-to-B", "head"),
    "express_2": TrainStart("up_e", "B-to-A", "head"),
}
"""Both trains where they stand, so a load sends neither anywhere."""

FACING = "tc49/schedule/state/facing"


def running(store: Store) -> InProcessBus:
    """A scheduler with `evening` loaded, power on and started by a person,
    and the clock row that reads its start time, 06:00, said."""
    bus = standing(store)
    load(bus)
    power(bus, "on")
    say(bus, START_WANTED, {})
    clock(bus, "06:00")
    assert row(bus)["phase"] == "running"
    return bus


def states(bus: InProcessBus) -> list[str]:
    """Each entry's state, in order."""
    return [one["state"] for one in entries(bus)]


def test_an_entry_is_released_at_its_time_as_the_drag_a_person_would_make() -> None:
    """The request is the one a drag of that train to those ends gets from a
    scheduler with no timetable: the same id, departure end and `dest`."""
    entry = Entry(at("06:02"), "freight_1", ("dn_e", "up_e.A"))
    bus = running(Store(evening(entry, trains=IN_PLACE)))
    seen = collect(bus, SUBMITTED)

    clock(bus, "06:01", 59)

    assert seen == []
    assert states(bus) == ["later"]

    clock(bus, "06:02")

    plain = InProcessBus(Clock())
    without = collect(plain, SUBMITTED)
    Scheduler(plain, yard(), seeded(), nonce=NONCE)
    drag(plain, "freight_1", "dn_e", "up_e.A")
    assert payloads(seen) == payloads(without)
    assert payloads(seen) == [
        {
            "id": f"freight_1-{NONCE}-1",
            "train": "freight_1",
            "depart": "yard_w.B",
            "dest": ["dn_e.A", "dn_e.B", "up_e.A"],
        }
    ]
    assert entries(bus) == [
        {
            "at": "06:02",
            "train": "freight_1",
            "to": ["dn_e", "up_e.A"],
            "state": "out",
            "round": 0,
            "request": f"freight_1-{NONCE}-1",
        }
    ]

    clock(bus, "06:02", 1)

    assert len(seen) == 1


def test_an_entry_moved_later_before_it_went_out_is_released_at_the_new_time() -> None:
    """And not at the old one (#1354). A person moves the 06:02 entry to
    06:05 while the clock reads 06:01."""
    was = {"at": "06:02", "train": "freight_1", "to": ["dn_e"]}
    entry = Entry(at("06:02"), "freight_1", ("dn_e",))
    store = Store(evening(entry, trains=IN_PLACE))
    bus = running(store)
    seen = collect(bus, SUBMITTED)
    clock(bus, "06:01")

    change(bus, was, was | {"at": "06:05"})
    clock(bus, "06:02")
    clock(bus, "06:04", 59)

    assert seen == []
    assert [(one["at"], one["state"]) for one in entries(bus)] == [("06:05", "later")]

    clock(bus, "06:05")

    assert payloads(seen) == [
        {
            "id": f"freight_1-{NONCE}-1",
            "train": "freight_1",
            "depart": "yard_w.B",
            "dest": ["dn_e.A", "dn_e.B"],
        }
    ]
    assert [(one["at"], one["state"]) for one in entries(bus)] == [("06:05", "out")]
    held = store.document("evening")
    assert held is not None
    assert held["entries"] == [was | {"at": "06:05"}]


def test_an_entry_at_the_start_time_is_released_as_the_timetable_starts() -> None:
    entry = Entry(at("06:00"), "freight_1", ("dn_e",))
    bus = standing(Store(evening(entry, trains=IN_PLACE)))
    load(bus)
    power(bus, "on")
    seen = collect(bus, SUBMITTED)

    say(bus, START_WANTED, {})

    assert [payload["train"] for payload in payloads(seen)] == ["freight_1"]
    assert states(bus) == ["out"]


def test_a_released_entry_follows_its_request_to_the_end() -> None:
    first = Entry(at("06:02"), "freight_1", ("dn_e",))
    second = Entry(at("06:02"), "express_2", ("dn_w",))
    bus = running(Store(evening(first, second, trains=IN_PLACE)))
    clock(bus, "06:02")
    freight, express = (one["request"] for one in entries(bus))
    clock(bus, "06:05")

    say(bus, COMPLETED, {"id": freight})
    reject(bus, express)

    assert [(one["state"], one.get("ended")) for one in entries(bus)] == [
        ("ended", at("06:05")),
        ("rejected", None),
    ]


def test_a_turn_round_entry_turns_the_train_and_has_ended() -> None:
    """The turn-round changes the train's facing and its leading end in one
    facing message, as Turn around does (#1515). The train's next entry, due
    in the same minute, goes out at once by the end the turn-round gave it,
    and the row is written once for the two."""
    turn = Entry(at("06:02"), "express_2")
    after = Entry(at("06:02"), "express_2", ("dn_w",))
    store = Store(evening(turn, after, trains=IN_PLACE))
    bus = running(store)
    seen = collect(bus, SUBMITTED)
    rows = collect(bus, TIMETABLE)
    facings = collect(bus, FACING)
    bus.drain()
    rows.clear()  # the row the bus holds
    facings.clear()
    assert bus.last_values[FACING]["facing"]["express_2"] == "up_e.B-to-A"
    assert bus.last_values[FACING]["leading"]["express_2"] == "head"

    clock(bus, "06:02")

    assert len(rows) == 1
    assert len(facings) == 1
    assert facings[0][1]["facing"]["express_2"] == "up_e.A-to-B"
    assert facings[0][1]["leading"]["express_2"] == "rear"
    assert entries(bus) == [
        {
            "at": "06:02",
            "train": "express_2",
            "turn": True,
            "state": "ended",
            "round": 0,
        },
        {
            "at": "06:02",
            "train": "express_2",
            "to": ["dn_w"],
            "state": "out",
            "round": 0,
            "request": f"express_2-{NONCE}-1",
        },
    ]
    assert [payload["depart"] for payload in payloads(seen)] == ["up_e.B"]
    held = store.document("evening")
    assert held is not None
    assert len(held["entries"]) == 2


def test_a_turn_round_entry_waits_while_its_train_has_a_request_in_flight() -> None:
    bus = running(Store(evening(Entry(at("06:02"), "express_2"), trains=IN_PLACE)))
    drag(bus, "express_2", "dn_w")

    clock(bus, "06:02")

    assert states(bus) == ["held"]
    assert bus.last_values[FACING]["facing"]["express_2"] == "up_e.B-to-A"

    say(bus, COMPLETED, {"id": f"express_2-{NONCE}-1"})

    assert states(bus) == ["ended"]
    assert bus.last_values[FACING]["facing"]["express_2"] == "up_e.A-to-B"


def test_an_entry_for_a_train_with_a_persons_request_in_flight_chains_after_it() -> (
    None
):
    entry = Entry(at("06:02"), "freight_1", ("up_e",))
    bus = running(Store(evening(entry, trains=IN_PLACE)))
    drag(bus, "freight_1", "dn_e")
    seen = collect(bus, SUBMITTED)

    clock(bus, "06:02")

    assert payloads(seen) == [
        {
            "id": f"freight_1-{NONCE}-2",
            "train": "freight_1",
            "depart": None,
            "dest": ["up_e.A", "up_e.B"],
            "after": f"freight_1-{NONCE}-1",
        }
    ]
    assert states(bus) == ["out"]


def test_a_dwell_holds_back_the_next_entry_and_not_a_persons_drag() -> None:
    """`freight_1` arrives at 06:04 and stands 5 minutes. A person's drag at
    06:05 is submitted at once. The next entry goes out at 06:09."""
    first = Entry(at("06:02"), "freight_1", ("dn_e",), dwell=5)
    second = Entry(at("06:03"), "freight_1", ("up_e",))
    bus = running(Store(evening(first, second, trains=IN_PLACE)))
    clock(bus, "06:02")
    clock(bus, "06:04")
    say(bus, COMPLETED, {"id": f"freight_1-{NONCE}-1"})
    clock(bus, "06:05")
    seen = collect(bus, SUBMITTED)

    assert states(bus) == ["ended", "held"]

    drag(bus, "freight_1", "yard_e")

    assert [(one["id"], one["dest"]) for one in payloads(seen)] == [
        (f"freight_1-{NONCE}-2", ["yard_e.A", "yard_e.B"])
    ]
    assert states(bus) == ["ended", "held"]

    clock(bus, "06:08", 59)

    assert len(seen) == 1

    clock(bus, "06:09")

    assert [(one["id"], one["dest"]) for one in payloads(seen)][1:] == [
        (f"freight_1-{NONCE}-3", ["up_e.A", "up_e.B"])
    ]
    assert states(bus) == ["ended", "out"]


def test_an_entry_for_a_train_off_the_layout_is_skipped() -> None:
    """`local_3` is in the timetable's `trains` and stands in no block."""
    first = Entry(at("06:02"), "local_3", ("dn_e",))
    second = Entry(at("06:02"), "freight_1", ("dn_e",))
    trains = IN_PLACE | {"local_3": TrainStart("yard_e", "B-to-A", "head")}
    bus = running(Store(evening(first, second, trains=trains)))
    seen = collect(bus, SUBMITTED)

    clock(bus, "06:02")

    assert states(bus) == ["skipped", "out"]
    assert [payload["train"] for payload in payloads(seen)] == ["freight_1"]


def test_an_entry_for_a_train_since_removed_is_skipped() -> None:
    """`express_2` was removed after the load, as a join removes the train
    joined. An entry is not checked against the roster (#2133)."""
    first = Entry(at("06:02"), "express_2", ("dn_w",))
    second = Entry(at("06:02"), "freight_1", ("dn_e",))
    bus = running(Store(evening(first, second, trains=IN_PLACE)))
    say(bus, "tc49/dispatch/train_removed", {"train": "express_2"})
    allocation(bus, {"freight_1": "yard_w"})
    seen = collect(bus, SUBMITTED)

    clock(bus, "06:02")

    assert states(bus) == ["skipped", "out"]
    assert [payload["train"] for payload in payloads(seen)] == ["freight_1"]


def test_with_record_on_a_join_is_submitted_and_adds_no_entry() -> None:
    """A replay does not repeat a move the app cannot drive (#2133)."""
    entry = Entry(at("06:02"), "freight_1", ("dn_e",))
    store = Store(evening(entry, trains=IN_PLACE))
    bus = running(store)
    say(bus, RECORD_WANTED, {"record": True})
    clock(bus, "06:01")
    seen = collect(bus, SUBMITTED)

    say(
        bus,
        "tc49/schedule/request_wanted",
        {"train": "freight_1", "dest": ["up_e"], "join": "express_2"},
    )

    assert [(one["train"], one.get("join")) for one in payloads(seen)] == [
        ("freight_1", "express_2")
    ]
    assert row(bus)["record"] is True
    assert [one["train"] for one in entries(bus)] == ["freight_1"]
    held = store.document("evening")
    assert held is not None
    assert held["entries"] == [{"at": "06:02", "train": "freight_1", "to": ["dn_e"]}]


def test_with_record_off_a_persons_drag_during_a_run_adds_no_entry() -> None:
    """A load leaves Record off. Switched on, the drag is added and the
    document written."""
    entry = Entry(at("06:02"), "freight_1", ("dn_e",))
    store = Store(evening(entry, trains=IN_PLACE))
    bus = running(store)
    clock(bus, "06:01")

    drag(bus, "express_2", "dn_w")

    assert row(bus)["record"] is False
    assert [one["train"] for one in entries(bus)] == ["freight_1"]

    say(bus, RECORD_WANTED, {"record": True})
    drag(bus, "express_2", "yard_e")

    assert [(one["at"], one["train"], one["state"]) for one in entries(bus)] == [
        ("06:01", "express_2", "out"),
        ("06:02", "freight_1", "later"),
    ]
    held = store.document("evening")
    assert held is not None
    assert held["entries"] == [
        {"at": "06:01", "train": "express_2", "to": ["yard_e"]},
        {"at": "06:02", "train": "freight_1", "to": ["dn_e"]},
    ]


def test_a_released_entry_is_not_recorded_again_with_record_on() -> None:
    entry = Entry(at("06:02"), "freight_1", ("dn_e",))
    turn = Entry(at("06:02"), "express_2")
    store = Store(evening(entry, turn, trains=IN_PLACE))
    bus = running(store)
    say(bus, RECORD_WANTED, {"record": True})

    clock(bus, "06:02")

    assert states(bus) == ["out", "ended"]
    held = store.document("evening")
    assert held is not None
    assert len(held["entries"]) == 2


def test_before_the_start_a_persons_drag_is_a_request_with_no_entry() -> None:
    store = Store(evening(trains=IN_PLACE))
    bus = standing(store)
    load(bus)
    say(bus, RECORD_WANTED, {"record": True})
    seen = collect(bus, SUBMITTED)

    drag(bus, "freight_1", "dn_e")

    assert len(seen) == 1
    assert entries(bus) == []


def test_a_timetable_runs_on_past_midnight_and_again_the_next_day() -> None:
    """An entry at 1d05:59 goes out on day 1, and in round 1 on day 2."""
    entry = Entry(at("05:59") + DAY_S, "freight_1", ("dn_e",))
    bus = running(Store(evening(entry, trains=IN_PLACE)))
    seen = collect(bus, SUBMITTED)
    say(bus, CLOCK, {"time": at("05:59"), "speed_up": 1.0})

    assert seen == []

    say(bus, CLOCK, {"time": DAY_S + at("05:59"), "speed_up": 1.0})

    assert len(seen) == 1
    (request,) = (one["request"] for one in entries(bus))
    say(bus, "tc49/dispatch/request_completed", {"id": request})
    say(bus, CLOCK, {"time": 2 * DAY_S + at("05:58"), "speed_up": 1.0})

    assert row(bus)["phase"] == "running"
    assert [(one["state"], one["round"]) for one in entries(bus)] == [("later", 1)]
    assert len(seen) == 1

    say(bus, CLOCK, {"time": 2 * DAY_S + at("05:59"), "speed_up": 1.0})

    assert len(seen) == 2
    assert [(one["state"], one["round"]) for one in entries(bus)] == [("out", 1)]


def test_a_restart_adopts_a_loaded_timetable_that_waits_for_start() -> None:
    """With power on and every train in place it stays `starting`."""
    store = Store(evening(trains=IN_PLACE))
    bus = restarted(store, standing_loaded(store))
    asked = collect(bus, CLOCK_WANTED)

    power(bus, "on")

    assert asked == []
    assert (row(bus)["phase"], row(bus)["record"]) == ("starting", False)


def standing_loaded(store: Store) -> dict[str, Payload]:
    """What a broker holds after `evening` was loaded with power off and the
    scheduler gone: its two rows, and the clock, power and allocation rows,
    the last listing no request."""
    bus = standing(store)
    load(bus)
    return bus.last_values


def test_a_restart_goes_on_with_a_running_timetable_from_the_clock() -> None:
    """The entry that went out is not released again, and the next one is
    released at its time."""
    first = Entry(at("06:02"), "freight_1", ("dn_e",))
    second = Entry(at("06:06"), "express_2", ("dn_w",))
    store = Store(evening(first, second, trains=IN_PLACE))
    before = running(store)
    clock(before, "06:02")
    rows = before.last_values
    out = rows["tc49/schedule/state/timetable"]["entries"][0]["request"]
    rows[ALLOCATION] = rows[ALLOCATION] | {
        "requests": [{"id": out, "train": "freight_1"}]
    }

    bus = restarted(store, rows)
    seen = collect(bus, SUBMITTED)
    clock(bus, "06:05")

    assert (row(bus)["phase"], states(bus)) == ("running", ["out", "later"])
    assert seen == []

    clock(bus, "06:06")

    assert [payload["train"] for payload in payloads(seen)] == ["express_2"]
    assert states(bus) == ["out", "out"]


def test_a_scheduler_given_no_store_takes_the_two_gestures_and_does_nothing() -> None:
    bus = InProcessBus(Clock())
    Scheduler(bus, yard(), seeded(), nonce=NONCE)
    seen = collect(bus, "tc49/#")
    bus.drain()
    seen.clear()  # the rows the bus holds

    load(bus)
    say(bus, START_WANTED, {})

    assert [topic for topic, _ in seen] == [TIMETABLE_WANTED, START_WANTED]


# -- a person sends the trains to their start blocks (#2118) -------------------

REVERSAL = "tc49/schedule/reversal_wanted"
FRONT = "tc49/schedule/leading_end_wanted"
TO_START_WANTED = "tc49/schedule/timetable_to_start_wanted"


def heard(bus: InProcessBus, topic_filter: str) -> list[tuple[str, Payload]]:
    """Each frame on the filter from now on, the rows the bus holds left
    out."""
    seen = collect(bus, topic_filter)
    bus.drain()
    seen.clear()
    return seen


def lie(bus: InProcessBus, train: str) -> tuple[str, str]:
    """The train's facing and leading end as the bus holds them."""
    held = bus.last_values[FACING]
    return held["facing"][train], held["leading"][train]


def send(bus: InProcessBus) -> None:
    """A person's Send to start blocks."""
    say(bus, TO_START_WANTED, {})


@pytest.mark.parametrize("facing", ["A-to-B", "B-to-A"])
@pytest.mark.parametrize("recorded", ["head", "rear"])
@pytest.mark.parametrize("leads", ["head", "rear"])
def test_a_train_is_sent_to_the_end_that_leaves_it_pointing_as_recorded(
    facing: str, recorded: str, leads: str
) -> None:
    """`express_2` stands in `up_e` and leads with `leads`. Where that is
    the recorded leading end, `dn_w.A` for `A-to-B` and `dn_w.B` for
    `B-to-A`; where it is not, the other end."""
    trains = {"express_2": TrainStart("dn_w", facing, recorded)}
    bus = standing(Store(evening(trains=trains)))
    load(bus)
    if leads == "rear":
        say(bus, FRONT, {"train": "express_2"})
    seen = collect(bus, SUBMITTED)

    send(bus)

    ends = ("A", "B") if facing == "A-to-B" else ("B", "A")
    end = ends[0] if leads == recorded else ends[1]
    assert payloads(seen) == [
        {
            "id": TO_START,
            "train": "express_2",
            "depart": "up_e.A",
            "dest": [f"dn_w.{end}"],
        }
    ]
    assert row(bus)["phase"] == "starting"


def test_a_train_facing_a_buffer_is_sent_by_the_end_it_leaves_led_by() -> None:
    """`freight_1`, turned around in `yard_w`, faces its buffer led by its
    rear. It is turned as its move out is granted and leaves led by its
    head, the recorded end, so it is sent to `dn_w.A` for `A-to-B`."""
    trains = {"freight_1": TrainStart("dn_w", "A-to-B", "head")}
    bus = standing(Store(evening(trains=trains)))
    load(bus)
    say(bus, REVERSAL, {"train": "freight_1"})
    assert lie(bus, "freight_1") == ("yard_w.B-to-A", "rear")
    seen = collect(bus, SUBMITTED)

    send(bus)

    assert [(one["train"], one["dest"]) for one in payloads(seen)] == [
        ("freight_1", ["dn_w.A"])
    ]


def test_no_request_goes_for_a_train_in_place_off_the_layout_or_under_way() -> None:
    """`freight_1` is turned around in its start block, so its facing and
    leading end are both the opposite of the record; `local_3` is off the
    layout; and `express_2` has a person's request in flight."""
    bus = standing(Store(evening()))
    load(bus)
    say(bus, REVERSAL, {"train": "freight_1"})
    drag(bus, "express_2", "dn_e")
    seen = collect(bus, SUBMITTED)

    send(bus)

    assert seen == []


@pytest.mark.parametrize("stock", ["no cars", "not on the roster"])
def test_no_request_goes_for_a_train_with_no_cars_or_not_on_the_roster(
    stock: str,
) -> None:
    """`express_2`, out of place, lists no cars, or was joined into another
    train and is gone from the roster."""
    _, roster, _ = railroad("crossover-yard/meet")
    trains = dict(roster.trains)
    if stock == "no cars":
        trains["express_2"] = replace(trains["express_2"], cars=())
    else:
        del trains["express_2"]
    read = replace(roster, trains=trains)
    bus = standing(Store(evening()), lambda: read)
    load(bus)
    seen = collect(bus, SUBMITTED)

    send(bus)

    assert seen == []


def test_a_roster_that_cannot_be_read_leaves_no_train_out() -> None:
    bus = standing(Store(evening()), lambda: None)
    load(bus)
    seen = collect(bus, SUBMITTED)

    send(bus)

    assert [one["train"] for one in payloads(seen)] == ["express_2"]


def test_a_train_crossing_out_of_its_start_block_is_sent() -> None:
    """`freight_1` is named in `yard_w`, its start block, as it would stand
    in place there, but crosses `west_ladder`, so it is not in place."""
    bus = standing(Store(evening()))
    load(bus)
    say(
        bus,
        ALLOCATION,
        {
            "trains": STANDING_AT_STOP,
            "crossing": {"freight_1": "west_ladder.to_dn"},
            "occupied": {},
            "locks": {},
            "requests": [],
        },
    )
    seen = collect(bus, SUBMITTED)

    send(bus)

    assert sorted(one["train"] for one in payloads(seen)) == ["express_2", "freight_1"]


def test_a_train_in_its_start_block_pointing_the_other_way_is_sent() -> None:
    """`freight_1` is recorded in `yard_w` facing `B-to-A` led by its head,
    and stands there facing `A-to-B` led by its head."""
    trains = {"freight_1": TrainStart("yard_w", "B-to-A", "head")}
    bus = standing(Store(evening(trains=trains)))
    load(bus)
    seen = collect(bus, SUBMITTED)

    send(bus)

    assert [(one["train"], one["dest"]) for one in payloads(seen)] == [
        ("freight_1", ["yard_w.B"])
    ]


def test_send_to_start_blocks_is_dropped_with_none_loaded_and_in_running() -> None:
    bus = standing(Store(evening()))
    seen = collect(bus, SUBMITTED)

    send(bus)

    assert seen == []

    load(bus)
    say(bus, START_WANTED, {})
    send(bus)

    assert seen == []
    assert row(bus)["phase"] == "running"


def test_after_a_restart_send_to_start_blocks_waits_for_the_allocation() -> None:
    store = Store(evening())
    rows = standing_loaded(store)
    bus = restarted(
        store, {topic: one for topic, one in rows.items() if topic != ALLOCATION}
    )
    seen = collect(bus, SUBMITTED)

    send(bus)

    assert seen == []

    allocation(bus)
    send(bus)

    assert [one["train"] for one in payloads(seen)] == ["express_2"]


ARRIVED = {"freight_1": "yard_w", "express_2": "up_w"}
"""Where the trains stand once `express_2` has reached `up_w`."""


def arrive(bus: InProcessBus) -> None:
    """`express_2` run nose-first from `up_e` into `up_w`, where it faces
    `B-to-A`: the grant, and the allocation that records it there."""
    say(
        bus,
        "tc49/dispatch/move_granted",
        {
            "id": TO_START,
            "train": "express_2",
            "transit": "crossover.up_straight",
            "into": "up_w",
            "aspect": "clear",
        },
    )
    allocation(bus, ARRIVED)


AT_UP_W = {"express_2": TrainStart("up_w", "A-to-B", "rear")}
"""`express_2` recorded in `up_w` facing `A-to-B` led by its rear. It
arrives there facing `B-to-A` led by its head, which points the same way."""


def sent_to_up_w(trains: dict[str, TrainStart]) -> InProcessBus:
    """`evening` loaded with `trains` as its start blocks, and Send to start
    blocks, which sends `express_2` to `up_w.B` as `TO_START`."""
    bus = standing(Store(evening(trains=trains)))
    load(bus)
    seen = collect(bus, SUBMITTED)
    send(bus)
    assert [(one["id"], one["dest"]) for one in payloads(seen)] == [
        (TO_START, ["up_w.B"])
    ]
    return bus


def test_a_train_that_arrives_led_by_the_other_end_is_turned_once() -> None:
    """When the request ends, and not before. Its facing and leading end
    then match the record."""
    bus = sent_to_up_w(AT_UP_W)
    held(bus)
    arrive(bus)

    assert lie(bus, "express_2") == ("up_w.B-to-A", "head")

    seen = heard(bus, FACING)
    say(bus, COMPLETED, {"id": TO_START})

    assert [payload["facing"]["express_2"] for _, payload in seen] == ["up_w.A-to-B"]
    assert lie(bus, "express_2") == ("up_w.A-to-B", "rear")


def test_a_train_that_arrives_led_by_the_recorded_end_is_not_turned() -> None:
    bus = sent_to_up_w({"express_2": TrainStart("up_w", "B-to-A", "head")})
    arrive(bus)
    seen = heard(bus, FACING)

    say(bus, COMPLETED, {"id": TO_START})

    assert seen == []
    assert lie(bus, "express_2") == ("up_w.B-to-A", "head")


def test_a_train_run_to_its_start_block_without_sensors_is_turned() -> None:
    """No move is granted, and the dispatcher says `request_completed`, then
    `train_placed`, then the allocation that records `express_2` in `up_w`.
    It is turned at `request_completed`, in a row after the one that carries
    it into `up_w`."""
    bus = sent_to_up_w(AT_UP_W)
    say(
        bus,
        "tc49/dispatch/route_chosen",
        {
            "id": TO_START,
            "route": ["up_e", "crossover.up_straight", "up_w"],
            "k_tried": 0,
        },
    )
    seen = heard(bus, FACING)

    say(bus, COMPLETED, {"id": TO_START})
    say(bus, "tc49/dispatch/train_placed", {"train": "express_2", "block": "up_w"})
    allocation(bus, ARRIVED)

    assert [payload["facing"]["express_2"] for _, payload in seen] == [
        "up_w.B-to-A",
        "up_w.A-to-B",
    ]
    assert lie(bus, "express_2") == ("up_w.A-to-B", "rear")


@pytest.mark.parametrize("ending", ["unreachable", "no_fit", "cancelled"])
def test_a_rejected_or_cancelled_request_is_followed_by_nothing(ending: str) -> None:
    bus = sent_to_up_w(AT_UP_W)
    seen = heard(bus, "tc49/#")

    if ending == "cancelled":
        say(bus, CANCELLED, {"id": TO_START})
    else:
        reject(bus, TO_START, ending)

    assert [topic for topic, _ in seen if topic in (FACING, SUBMITTED)] == []
    assert lie(bus, "express_2") == ("up_e.B-to-A", "head")


@pytest.mark.parametrize("then", [START_WANTED, TIMETABLE_WANTED])
def test_nothing_follows_a_request_still_out_when_the_timetable_starts_or_loads(
    then: str,
) -> None:
    """Started, or `evening` loaded again, before the request completes."""
    bus = sent_to_up_w(AT_UP_W)
    if then == START_WANTED:
        say(bus, START_WANTED, {})
    else:
        load(bus)
    arrive(bus)
    seen = heard(bus, FACING)

    say(bus, COMPLETED, {"id": TO_START})

    assert seen == []


def test_after_a_restart_nothing_follows_a_request_sent_before_it() -> None:
    store = Store(evening(trains=AT_UP_W))
    before = sent_to_up_w(AT_UP_W)
    allocation(before, None, ((TO_START, "express_2"),))
    bus = restarted(store, before.last_values)
    arrive(bus)
    seen = heard(bus, FACING)

    say(bus, COMPLETED, {"id": TO_START})

    assert seen == []


# -- a person stops a running timetable (#1673) --------------------------------


def stop(bus: InProcessBus) -> None:
    """A person's stop."""
    say(bus, STOP_WANTED, {})


LATE = Entry(at("06:05"), "freight_1", ("dn_e",))


def test_an_entry_due_after_a_stop_is_not_released_with_power_off_and_on() -> None:
    bus = running(Store(evening(LATE, trains=IN_PLACE)))
    seen = collect(bus, SUBMITTED)
    clock(bus, "06:02", 30)

    stop(bus)

    assert row(bus)["phase"] == "stopped"
    assert row(bus)["stop"]["at"] == "06:02"

    clock(bus, "06:05")
    power(bus, "off")
    clock(bus, "06:06")
    power(bus, "on")
    clock(bus, "06:10")

    assert seen == []
    assert (row(bus)["phase"], states(bus)) == ("stopped", ["later"])


@pytest.mark.parametrize("late", [None, CLOCK, POWER, ALLOCATION])
def test_after_a_restart_a_stopped_timetable_releases_nothing(late: str | None) -> None:
    """The phase and `stop` are the retained row's, whichever of the clock,
    power and allocation rows the restart reads last."""
    store = Store(evening(LATE, trains=IN_PLACE))
    before = running(store)
    clock(before, "06:02")
    stop(before)
    rows = dict(before.last_values)
    said = dict(rows[TIMETABLE])
    del said["at"]

    bus = restarted(store, {topic: one for topic, one in rows.items() if topic != late})
    seen = collect(bus, SUBMITTED)
    if late is not None:
        say(bus, late, rows[late])
    clock(bus, "06:05")
    power(bus, "off")
    power(bus, "on")
    clock(bus, "06:10")

    assert seen == []
    assert row(bus) == said


def test_a_stop_with_a_train_under_way_cancels_nothing_and_notes_where_it_ends() -> (
    None
):
    """`express_2` runs without sensors from `up_e` into `up_w`. At
    `request_completed` the stop notes it in `up_w`, ahead of an allocation
    row, and its entry has ended at the stop."""
    entry = Entry(at("06:02"), "express_2", ("up_w",))
    bus = running(Store(evening(entry, trains=IN_PLACE)))
    clock(bus, "06:02")
    request = entries(bus)[0]["request"]
    say(
        bus,
        "tc49/dispatch/route_chosen",
        {"id": request, "route": ["up_e", "crossover.up_straight", "up_w"]},
    )
    clock(bus, "06:03", 30)
    seen = heard(bus, "tc49/dispatch/#")

    stop(bus)

    assert seen == []
    assert row(bus)["stop"] == {
        "at": "06:03",
        "trains": {
            "freight_1": {"at": "yard_w", "facing": "A-to-B", "leading": "head"}
        },
    }

    clock(bus, "06:20")
    say(bus, COMPLETED, {"id": request})

    assert row(bus)["stop"]["trains"]["express_2"] == {
        "at": "up_w",
        "facing": "B-to-A",
        "leading": "head",
    }
    assert (entries(bus)[0]["state"], entries(bus)[0]["ended"]) == (
        "ended",
        at("06:03"),
    )


MORNING = Timetable("morning", "crossover-yard", at("09:00"), DAY_S, IN_PLACE, ())


@pytest.mark.parametrize(("new", "phase"), [(False, "starting"), (True, "running")])
def test_a_load_or_a_new_timetable_over_a_stopped_one_has_no_stop(
    new: bool, phase: str
) -> None:
    bus = running(Store(evening(trains=IN_PLACE), MORNING))
    stop(bus)
    power(bus, "off")

    say(
        bus,
        TIMETABLE_WANTED,
        {"timetable": "morning", "new": True} if new else {"timetable": "morning"},
    )

    assert (row(bus)["timetable"], row(bus)["phase"]) == ("morning", phase)
    assert "stop" not in row(bus)


def test_a_stop_is_dropped_unless_a_timetable_is_running() -> None:
    """With none loaded, in `starting`, and in `stopped`, where `stop.at`
    stays the first stop's."""
    bus = standing(Store(evening(trains=IN_PLACE)))
    stop(bus)

    assert row(bus) == {"timetable": None}

    load(bus)
    stop(bus)

    assert row(bus)["phase"] == "starting"
    assert "stop" not in row(bus)

    power(bus, "on")
    say(bus, START_WANTED, {})
    clock(bus, "06:00")
    clock(bus, "06:02")
    stop(bus)
    clock(bus, "06:07")
    stop(bus)

    assert (row(bus)["phase"], row(bus)["stop"]["at"]) == ("stopped", "06:02")


def test_after_a_restart_a_stop_is_dropped_until_the_first_clock_row() -> None:
    store = Store(evening(trains=IN_PLACE))
    before = running(store)
    clock(before, "06:02")
    rows = {topic: one for topic, one in before.last_values.items() if topic != CLOCK}
    bus = restarted(store, rows)

    stop(bus)

    assert row(bus)["phase"] == "running"

    clock(bus, "06:03")
    stop(bus)

    assert (row(bus)["phase"], row(bus)["stop"]["at"]) == ("stopped", "06:03")


def test_after_a_restart_a_stop_is_dropped_until_the_first_allocation_row() -> None:
    """With a clock row read. Taken after it, `stop.trains` names the trains
    where they stand, and Send to start blocks sends a train moved in the
    break back (#1670)."""
    store = Store(evening(trains=IN_PLACE))
    before = running(store)
    clock(before, "06:02")
    rows = {
        topic: one
        for topic, one in before.last_values.items()
        if topic not in (CLOCK, ALLOCATION)
    }
    bus = restarted(store, rows)
    clock(bus, "06:03")

    stop(bus)

    assert row(bus)["phase"] == "running"

    allocation(bus)
    stop(bus)

    assert (row(bus)["phase"], row(bus)["stop"]["trains"]) == (
        "stopped",
        {
            "freight_1": {"at": "yard_w", "facing": "A-to-B", "leading": "head"},
            "express_2": {"at": "up_e", "facing": "B-to-A", "leading": "head"},
        },
    )
    drag(bus, "express_2", "up_w")
    run(bus, "express_2-again-1", UP)
    seen = collect(bus, SUBMITTED)

    send(bus)

    assert [(one["train"], one["dest"]) for one in payloads(seen)] == [
        ("express_2", ["up_e.B"])
    ]


def test_a_stop_leaves_every_entry_as_it_was() -> None:
    """The 06:05 entry is held on the 06:02 one, which is out (#1673)."""
    first = Entry(at("06:02"), "freight_1", ("dn_e",))
    second = Entry(at("06:05"), "freight_1", ("dn_w",))
    bus = running(Store(evening(first, second, trains=IN_PLACE)))
    clock(bus, "06:02")
    clock(bus, "06:06", 30)
    before = entries(bus)
    assert [one["state"] for one in before] == ["out", "held"]

    stop(bus)
    clock(bus, "06:30")

    assert entries(bus) == before


# -- a person starts a stopped timetable, or sends its trains back (#1674, #2118)

MOVED = f"express_2-{NONCE}-1"
"""The id of the drag that takes `express_2` out of `up_e` in the break."""

BACK = f"express_2-{NONCE}-2"
"""The id of the request that sends `express_2` back to `up_e`."""

UP = ["up_e", "crossover.up_straight", "up_w"]
"""The route from `up_e` into `up_w`."""


def stopped_in_up_e(store: Store | None = None, record: bool = False) -> InProcessBus:
    """`evening` started by a person with `express_2` in `up_e`, run to 06:02
    with power on and stopped, with Record as `record` says. `stop.trains`
    names `express_2` in `up_e` facing `B-to-A`, where the timetable's
    `trains` names `dn_w`."""
    bus = standing(store or Store(evening()))
    load(bus)
    say(bus, START_WANTED, {})
    say(bus, RECORD_WANTED, {"record": record})
    power(bus, "on")
    clock(bus, "06:00")
    clock(bus, "06:02")
    stop(bus)
    assert row(bus)["stop"]["trains"]["express_2"] == {
        "at": "up_e",
        "facing": "B-to-A",
        "leading": "head",
    }
    return bus


def run(bus: InProcessBus, request: str, route: list[str]) -> None:
    """The request run along `route` without sensors and completed, and the
    allocation that records its train at the route's end."""
    say(bus, "tc49/dispatch/route_chosen", {"id": request, "route": route})
    say(bus, COMPLETED, {"id": request})
    allocation(bus, {**STANDING_AT_STOP, "express_2": route[-1]})


STANDING_AT_STOP = {"freight_1": "yard_w", "express_2": "up_e"}


def moved(bus: InProcessBus) -> None:
    """A person's drag of `express_2` into `up_w` in the break."""
    drag(bus, "express_2", "up_w")
    run(bus, MOVED, UP)


def test_a_start_after_a_stop_goes_on_at_once_wherever_the_trains_stand() -> None:
    """With power off and `express_2` moved out of `up_e`: no request and no
    turn, `clock_wanted` with `stop.at`, and `stop` leaves the row."""
    bus = stopped_in_up_e()
    moved(bus)
    power(bus, "off")
    asked = collect(bus, CLOCK_WANTED)
    seen = heard(bus, "tc49/#")

    say(bus, START_WANTED, {})

    assert payloads(asked) == [{"time": at("06:02")}]
    assert [topic for topic, _ in seen if topic in (SUBMITTED, FACING)] == []
    assert row(bus)["phase"] == "running"
    assert "stop" not in row(bus)


def test_a_moved_train_is_sent_back_to_the_block_it_stood_in_at_the_stop() -> None:
    """`up_e`, which `stop.trains` names, by `up_e.B` for `B-to-A`, and not
    `dn_w`, which the timetable's `trains` names. The timetable stays
    `stopped` once the train is back."""
    bus = stopped_in_up_e()
    moved(bus)
    seen = collect(bus, SUBMITTED)

    send(bus)

    assert [(one["id"], one["dest"]) for one in payloads(seen)] == [(BACK, ["up_e.B"])]

    asked = collect(bus, CLOCK_WANTED)
    run(bus, BACK, list(reversed(UP)))

    assert asked == []
    assert (row(bus)["phase"], row(bus)["stop"]["at"]) == ("stopped", "06:02")


def test_a_start_turns_no_train_a_person_turned_in_the_break() -> None:
    """Turn around changes facing and leading end, so the train still points
    as it did at the stop."""
    bus = stopped_in_up_e()
    say(bus, REVERSAL, {"train": "express_2"})
    seen = heard(bus, FACING)

    say(bus, START_WANTED, {})

    assert seen == []
    assert lie(bus, "express_2") == ("up_e.A-to-B", "rear")


def back(bus: InProcessBus) -> None:
    """`express_2` run back from `up_w` into `up_e` by the request back: the
    grant, the allocation that records it there, and the completion."""
    say(
        bus,
        "tc49/dispatch/move_granted",
        {
            "id": BACK,
            "train": "express_2",
            "transit": "crossover.up_straight",
            "into": "up_e",
            "aspect": "clear",
        },
    )
    allocation(bus, STANDING_AT_STOP)
    say(bus, COMPLETED, {"id": BACK})


def test_a_train_turned_in_the_break_is_turned_once_when_it_is_back() -> None:
    """`express_2` moved into `up_w` and turned there is led by its rear, so
    it is sent to `up_e.A`. It runs back nose-first, arrives facing `A-to-B`
    led by its rear, and is turned to how `stop.trains` has it."""
    bus = stopped_in_up_e()
    moved(bus)
    say(bus, REVERSAL, {"train": "express_2"})
    sent = collect(bus, SUBMITTED)
    send(bus)
    assert [one["dest"] for one in payloads(sent)] == [["up_e.A"]]
    held(bus)
    seen = heard(bus, FACING)

    back(bus)

    assert [payload["facing"]["express_2"] for _, payload in seen] == [
        "up_e.A-to-B",
        "up_e.B-to-A",
    ]
    assert lie(bus, "express_2") == ("up_e.B-to-A", "head")


def test_with_record_on_the_requests_and_the_turn_add_no_entry() -> None:
    store = Store(evening())
    bus = stopped_in_up_e(store, record=True)
    moved(bus)
    say(bus, REVERSAL, {"train": "express_2"})
    document = store.document("evening")
    listed = entries(bus)

    send(bus)
    back(bus)

    assert lie(bus, "express_2") == ("up_e.B-to-A", "head")
    assert entries(bus) == listed
    assert store.document("evening") == document


def test_a_train_under_way_at_the_stop_is_sent_back_where_its_request_ended() -> None:
    """`express_2` is under way into `up_w` at the stop. In the break a
    person drags it back to `up_e`. Send to start blocks sends it to
    `up_w`."""
    bus = standing(Store(evening()))
    load(bus)
    say(bus, START_WANTED, {})
    power(bus, "on")
    clock(bus, "06:00")
    drag(bus, "express_2", "up_w")
    stop(bus)
    assert "express_2" not in row(bus)["stop"]["trains"]
    run(bus, MOVED, UP)
    drag(bus, "express_2", "up_e")
    run(bus, BACK, list(reversed(UP)))
    seen = collect(bus, SUBMITTED)

    send(bus)

    assert [(one["train"], one["dest"]) for one in payloads(seen)] == [
        ("express_2", ["up_w.B"])
    ]


def test_with_record_on_before_the_stop_a_drag_after_going_on_is_recorded() -> None:
    bus = stopped_in_up_e(record=True)
    assert row(bus)["record"] is True
    say(bus, START_WANTED, {})
    clock(bus, "06:02")

    drag(bus, "express_2", "up_w")

    assert [(one["at"], one["state"]) for one in entries(bus)] == [("06:02", "out")]


def test_a_start_in_running_is_dropped() -> None:
    bus = stopped_in_up_e()
    say(bus, START_WANTED, {})
    clock(bus, "06:02")
    seen = collect(bus, CLOCK_WANTED) + collect(bus, SUBMITTED)

    say(bus, START_WANTED, {})

    assert seen == []
    assert row(bus)["phase"] == "running"


def test_after_a_restart_a_stopped_timetable_goes_on_before_the_allocation() -> None:
    store = Store(evening())
    rows = stopped_in_up_e(store).last_values
    bus = restarted(
        store, {topic: one for topic, one in rows.items() if topic != ALLOCATION}
    )
    asked = collect(bus, CLOCK_WANTED)

    say(bus, START_WANTED, {})

    assert payloads(asked) == [{"time": at("06:02")}]
    assert row(bus)["phase"] == "running"


SCHEDULERS = [
    invariant
    for invariant in HISTORY_INVARIANTS
    if {FACING, TIMETABLE} & set(invariant.reads)
]
"""The history invariants that read the scheduler's rows. The others are on
the dispatcher and the layout, which a test here stands in for."""


def held(bus: InProcessBus) -> None:
    """`SCHEDULERS` held on `bus` from now on, each message checked as it is
    heard."""
    layout, roster, _ = railroad("crossover-yard/meet")
    record = Record(layout, bus.last_values, roster)

    def heard(topic: str, payload: Payload) -> None:
        view = View(record.rows, layout, roster)
        found = history_breaches(record, view, topic, payload, SCHEDULERS)
        assert not found, f"at {topic} {payload}:\n" + "\n".join(found)
        record.observe(topic, payload)

    bus.subscribe("#", heard)


def test_a_turn_round_held_at_the_stop_is_applied_after_the_row_that_reads_running() -> (
    None
):
    """`express_2` arrives in `up_w` in the break, and its turn-round at
    06:02 is due as the timetable goes on: `clock_wanted`, the row that
    reads `running`, the facing row that turns it, then the row with the
    entry `ended` (#1670)."""
    first = Entry(at("06:01"), "express_2", ("up_w",))
    turn = Entry(at("06:02"), "express_2")
    bus = running(Store(evening(first, turn, trains=IN_PLACE)))
    clock(bus, "06:01")
    clock(bus, "06:02")
    stop(bus)
    run(bus, entries(bus)[0]["request"], UP)
    assert [one["state"] for one in entries(bus)] == ["ended", "held"]
    held(bus)
    seen = heard(bus, "tc49/#")

    say(bus, START_WANTED, {})

    said = [(topic, payload) for topic, payload in seen if topic != START_WANTED]
    assert [topic for topic, _ in said] == [CLOCK_WANTED, TIMETABLE, FACING, TIMETABLE]
    assert said[1][1]["phase"] == "running"
    assert said[2][1]["facing"]["express_2"] == "up_w.A-to-B"
    assert [one["state"] for one in said[3][1]["entries"]] == ["ended", "ended"]


@pytest.mark.parametrize("reads", ["off", "on"])
def test_a_turn_round_at_the_start_time_is_applied_after_a_persons_start(
    reads: str,
) -> None:
    """After a load with both trains in place and power as `reads` says:
    `clock_wanted`, the row that reads `running`, the facing row that turns
    `freight_1`, then the row with the entry `ended` (#1670)."""
    turn = Entry(at("06:00"), "freight_1")
    bus = standing(Store(evening(turn, trains=IN_PLACE)))
    load(bus)
    power(bus, reads)
    held(bus)
    seen = heard(bus, "tc49/#")

    say(bus, START_WANTED, {})

    said = [(topic, payload) for topic, payload in seen if topic != START_WANTED]
    assert [topic for topic, _ in said] == [CLOCK_WANTED, TIMETABLE, FACING, TIMETABLE]
    assert said[1][1]["phase"] == "running"
    assert said[2][1]["facing"]["freight_1"] == "yard_w.B-to-A"
    assert [one["state"] for one in said[3][1]["entries"]] == ["ended"]


def test_a_train_under_way_at_the_stop_is_not_added_when_it_goes_on() -> None:
    """Start goes on at once, and the run into `up_w` that ends after it is
    followed by nothing."""
    bus = standing(Store(evening()))
    load(bus)
    say(bus, START_WANTED, {})
    power(bus, "on")
    clock(bus, "06:00")
    drag(bus, "express_2", "up_w")
    stop(bus)
    say(bus, START_WANTED, {})
    assert row(bus)["phase"] == "running"
    seen = collect(bus, SUBMITTED)

    run(bus, MOVED, UP)

    assert seen == []
    assert "stop" not in row(bus)
