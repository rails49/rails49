"""Each invariant of `tc49.lib.invariants` over literal rows: one view where it
holds and one where it is breached, on a railroad of the library; and each
history invariant over a literal message sequence, one where it holds and one
where it is breached (ADR-0096). The rules over `layout`'s rows run on the
bench railroad of `tests/layout/railroad.py`, which has points and addressed
locomotives where the library's railroads have neither."""

from collections.abc import Callable
from copy import deepcopy
from typing import Any

import pytest
from bus.bus import Payload

from tc49.lib.invariants import (
    ALIGN,
    ALLOCATION,
    ASPECTS,
    CANCEL_WANTED,
    DEVICE_LINK,
    DEVICE_POINT,
    DEVICE_TRACK,
    DRIVING,
    FACING,
    HISTORY_INVARIANTS,
    INVARIANTS,
    LEADING_END_WANTED,
    MOVE,
    MOVE_GRANTED,
    MOVING,
    OVERDUE,
    POWER,
    POWER_WANTED,
    QUIET,
    RAILROAD,
    REQUEST_CANCELLED,
    REQUEST_COMPLETED,
    REQUEST_REJECTED,
    REQUEST_SUBMITTED,
    ROUTE_CHOSEN,
    SET,
    SETTINGS,
    TAKEN,
    TIMETABLE,
    TRACK_KEPT,
    TRACK_OPENED,
    TRAIN_PLACED,
    TRAIN_REMOVED,
    UNFIT,
    UNKNOWN_SENSORS,
    WANTED_POINT,
    WANTED_TRACK,
    WANTED_TRACTION,
    WITHDRAW_WANTED,
    Record,
    View,
    adr_0001_pass_through,
    adr_0002_route_is_fixed,
    adr_0006_no_conflicting_transits,
    adr_0007_route_ends_at_an_arrival,
    adr_0019_facing_and_leading_name_the_same_trains,
    adr_0019_facing_turns_on_a_move,
    adr_0019_leading_end_changes_only_with_a_turn,
    adr_0022_points_set_for_the_crossing,
    adr_0025_grant_shows_its_aspect,
    adr_0025_move_follows_its_grant,
    adr_0026_two_blocks_ahead,
    adr_0029_block_with_its_transit,
    adr_0031_move_follows_its_align,
    adr_0039_unplaced_has_no_facing,
    adr_0047_no_grant_while_crossing,
    adr_0049_no_grant_after_cancel,
    adr_0049_placed_has_no_request,
    adr_0054_traction_zeroed_at_start,
    adr_0060_new_railroad_only_while_off,
    adr_0062_drain_ends_at_a_stand,
    adr_0062_moving_while_crossing,
    adr_0063_power_follows_the_hardware,
    adr_0069_removed_is_stopped,
    adr_0071_placed_in_the_drawing,
    adr_0071_unfit_is_not_placed,
    adr_0074_comes_up_off,
    adr_0076_crossing_is_placed,
    adr_0076_kept_to_the_nose_for_one_train,
    adr_0076_placed_holds_its_block,
    adr_0077_not_into_occupied,
    adr_0077_placement_releases_its_own,
    adr_0078_cut_leaves_the_railroad_at_rest,
    adr_0078_nothing_commits_without_power,
    adr_0079_holder_changes_by_release,
    adr_0079_removal_releases,
    adr_0080_after_follows,
    adr_0080_listed_by_priority,
    adr_0084_sign_changes_through_zero,
    adr_0089_one_train_a_throttle,
    adr_0093_points_asked_for_a_proceed,
    adr_0093_points_had_their_gap,
    adr_0093_stop_before_a_release,
    adr_0093_stop_without_power,
    cross_app,
)
from tc49.lib.layout import Layout
from tc49.lib.payload import KeptTrack
from tc49.store import AssetStore
from tests.generate import LAYOUTS, ROSTERS
from tests.harness import ASSETS
from tests.layout.railroad import document, railroad, stock

MEET = "single-track-meet"
YARD = "crossover-yard"
BENCH = "bench"
REPORTING = "bench-reporting"
LOOPS = "reversing-loops"


def reporting() -> Layout:
    """The bench railroad with point 12 reported (ADR-0097)."""
    drawn = deepcopy(document())
    for way in drawn["connections"]["crossover"]["points"].values():
        for entry in way:
            if entry["addr"] == "12":
                entry["reported"] = True
    return Layout.from_document(drawn)


def loops() -> Layout:
    """The bench's railroad with a reversing loop: `CW.A` joins both ends of
    `A1`, so a route comes to `CW` twice."""
    layout = AssetStore(ASSETS).get(LOOPS)
    assert isinstance(layout, Layout)
    return layout


RAILROADS = {
    **LAYOUTS,
    BENCH: railroad(),
    REPORTING: reporting(),
    LOOPS: loops(),
}
STOCK = {
    **ROSTERS,
    BENCH: stock(),
    REPORTING: stock(),
    LOOPS: AssetStore(ASSETS).roster(LOOPS),
}

# single-track-meet, terminal to terminal across the loop: west_1, w_main,
# loop_up, e_main, east_1, arriving by east_1.A.
ROUTE = [
    "west_1",
    "west_throat.from_1",
    "w_main",
    "west_switch.to_up",
    "loop_up",
    "east_switch.from_up",
    "e_main",
    "east_throat.to_1",
    "east_1",
]

Rows = dict[str, Payload]

ROUTE_SET: Rows = {SET: {"transits": sorted(e for e in ROUTE if "." in e)}}
"""Every transit of ROUTE set (#1425)."""


def allocation(
    trains: dict[str, str] | None = None,
    crossing: dict[str, str] | None = None,
    locks: dict[str, str] | None = None,
    requests: list[dict[str, Any]] | None = None,
    kept: dict[str, tuple[list[str], int]] | None = None,
) -> Payload:
    """`kept` gives each train's kept track as the picture states it: its
    pieces in the order the train runs, and how many of them it was told
    onto. `locks` gives each train's kept track as a map of each piece to its
    train, its pieces in the order given, all of them told."""
    tracks: dict[str, list[str]] = {}
    for piece, train in (locks or {}).items():
        tracks.setdefault(train, []).append(piece)
    return {
        "trains": trains or {},
        "crossing": crossing or {},
        "kept": {
            train: {"pieces": pieces, "told": len(pieces)}
            for train, pieces in tracks.items()
        }
        | {
            train: {"pieces": pieces, "told": told}
            for train, (pieces, told) in (kept or {}).items()
        },
        "requests": requests or [],
    }


def request(
    rid: str = "r1",
    train: str = "t1",
    route: list[str] | None = None,
    dest: list[str] | None = None,
    after: str | None = None,
    standing: int = 0,
) -> dict[str, Any]:
    """A request entry; one with a `route` stands at index `standing` of it."""
    return {
        "id": rid,
        "train": train,
        "depart": None if after else "west_1.B",
        "dest": dest or ["east_1.A"],
        **({} if after is None else {"after": after}),
        **({} if route is None else {"route": route, "standing": standing}),
    }


def started(
    locks: dict[str, str],
    route: list[str] | None = None,
    dest: list[str] | None = None,
) -> Rows:
    """t1 in west_1 on ROUTE, or `route`, holding `locks`, with every
    transit of ROUTE set."""
    return {
        ALLOCATION: allocation(
            {"t1": "west_1"},
            locks=locks,
            requests=[request(route=route or ROUTE, dest=dest)],
        )
    } | ROUTE_SET


AHEAD_TWO = {
    "west_1": "t1",
    "west_throat.from_1": "t1",
    "w_main": "t1",
    "west_switch.to_up": "t1",
    "loop_up": "t1",
}


def traction(addr: str) -> str:
    return f"{WANTED_TRACTION}/{addr}"


def point(addr: str) -> str:
    return f"{WANTED_POINT}/{addr}"


def report(addr: str) -> str:
    return f"{DEVICE_POINT}/{addr}"


# The bench railroad: `single`, one locomotive on address 3, standing in up_w
# and crossing to dn_e over `crossover.to_dn`, which throws points 12 and 13.
CROSSING: Rows = {
    ALLOCATION: allocation(
        {"single": "up_w"},
        crossing={"single": "crossover.to_dn"},
        locks={"up_w": "single", "crossover.to_dn": "single", "dn_e": "single"},
    )
}

TO_DN_LOCKED: Rows = {
    ALLOCATION: allocation(
        {"single": "up_w"},
        locks={"up_w": "single", "crossover.to_dn": "single", "dn_e": "single"},
        requests=[
            request(
                train="single",
                route=["up_w", "crossover.to_dn", "dn_e"],
                dest=["dn_e.A"],
            )
        ],
    )
}
"""`single` standing in up_w with the way over the crossover to dn_e kept
to it, on the bench railroad."""

PROCEEDING: Rows = TO_DN_LOCKED | {
    ASPECTS: {"aspects": {"up_w.B": "caution"}},
    point("12"): {"addr": "12", "position": "thrown"},
    point("13"): {"addr": "13", "position": "thrown"},
    report("12"): {"addr": "12", "position": "thrown"},
}
"""up_w.B at `caution` over `crossover.to_dn`, both its points wanted
thrown and the reported one, 12, reporting thrown."""

CASES: list[tuple[Callable[[View], list[str]], str, Rows, Rows]] = [
    (
        adr_0001_pass_through,
        MEET,
        started(AHEAD_TWO),
        # Into w_main by A and back out by A, to west_2.
        started(
            AHEAD_TWO,
            route=["west_1", "west_throat.from_1", "w_main", "west_throat.from_2"]
            + ["west_2"],
        ),
    ),
    (
        adr_0006_no_conflicting_transits,
        YARD,
        # `dn_straight` and `up_straight` are listed concurrent.
        {
            ALLOCATION: allocation(
                kept={
                    "a": (["crossover.dn_straight"], 1),
                    "b": (["crossover.up_straight"], 1),
                }
            )
        },
        {
            ALLOCATION: allocation(
                kept={
                    "a": (["crossover.dn_straight"], 1),
                    "b": (["crossover.dn_to_up"], 1),
                }
            )
        },
    ),
    (
        adr_0007_route_ends_at_an_arrival,
        MEET,
        started(AHEAD_TWO),
        started(AHEAD_TWO, dest=["east_2.A", "east_1.B"]),
    ),
    (
        adr_0019_facing_and_leading_name_the_same_trains,
        MEET,
        {FACING: {"facing": {"t1": "w_main.A-to-B"}, "leading": {"t1": "head"}}},
        {FACING: {"facing": {"t1": "w_main.A-to-B"}, "leading": {}}},
    ),
    (
        adr_0022_points_set_for_the_crossing,
        BENCH,
        CROSSING
        | {
            point("12"): {"addr": "12", "position": "thrown"},
            point("13"): {"addr": "13", "position": "thrown"},
        },
        CROSSING
        | {
            point("12"): {"addr": "12", "position": "thrown"},
            point("13"): {"addr": "13", "position": "closed"},
        },
    ),
    (
        adr_0026_two_blocks_ahead,
        MEET,
        started(AHEAD_TWO),
        started(AHEAD_TWO | {"east_switch.from_up": "t1", "e_main": "t1"}),
    ),
    (
        adr_0029_block_with_its_transit,
        MEET,
        started(AHEAD_TWO),
        started({k: v for k, v in AHEAD_TWO.items() if k != "west_switch.to_up"}),
    ),
    (
        adr_0039_unplaced_has_no_facing,
        MEET,
        {
            ALLOCATION: allocation({"t1": "w_main"}),
            FACING: {"facing": {"t1": "w_main.A-to-B"}, "leading": {"t1": "head"}},
        },
        {
            ALLOCATION: allocation(),
            FACING: {"facing": {"t1": "w_main.A-to-B"}, "leading": {"t1": "head"}},
        },
    ),
    (
        adr_0062_moving_while_crossing,
        MEET,
        {
            ALLOCATION: allocation(
                {"t1": "west_1"}, crossing={"t1": "west_throat.from_1"}
            ),
            MOVING: {"moving": True},
        },
        {
            ALLOCATION: allocation(
                {"t1": "west_1"}, crossing={"t1": "west_throat.from_1"}
            ),
            MOVING: {"moving": False},
        },
    ),
    (
        adr_0063_power_follows_the_hardware,
        BENCH,
        {
            POWER: {"power": "on"},
            DEVICE_TRACK: {"power": "on"},
            f"{DEVICE_LINK}/dccex": {"id": "dccex", "link": "up"},
        },
        {
            POWER: {"power": "on"},
            DEVICE_TRACK: {"power": "on"},
            f"{DEVICE_LINK}/dccex": {"id": "dccex", "link": "down"},
        },
    ),
    (
        adr_0071_placed_in_the_drawing,
        BENCH,
        # `lit` is 1800 long and up_w 1000: a train longer than its block, as
        # one routed in while the settings say `short_blocks`, holds (#1287).
        {ALLOCATION: allocation({"lit": "up_w", "single": "up_e"})},
        {ALLOCATION: allocation({"lit": "up_w", "single": "nowhere"})},
    ),
    (
        adr_0071_unfit_is_not_placed,
        MEET,
        {
            ALLOCATION: allocation({"t1": "w_main"}),
            UNFIT: {"trains": [{"train": "t2", "block": "gone", "why": "gone"}]},
        },
        {
            ALLOCATION: allocation({"t2": "w_main"}),
            UNFIT: {"trains": [{"train": "t2", "block": "gone", "why": "gone"}]},
        },
    ),
    (
        adr_0076_placed_holds_its_block,
        MEET,
        {ALLOCATION: allocation({"t1": "w_main"}, kept={"t1": (["w_main"], 1)})},
        {ALLOCATION: allocation({"t1": "w_main"}, kept={"t2": (["w_main"], 1)})},
    ),
    (
        adr_0076_crossing_is_placed,
        MEET,
        {
            ALLOCATION: allocation(
                {"t1": "west_1"}, crossing={"t1": "west_throat.from_1"}
            )
        },
        {ALLOCATION: allocation(crossing={"t1": "west_throat.from_1"})},
    ),
    (
        adr_0076_kept_to_the_nose_for_one_train,
        MEET,
        # Ahead of t1's nose loop_up is t1's to keep; t2's stands behind it.
        {
            ALLOCATION: allocation(
                {"t1": "w_main"},
                kept={
                    "t1": (["w_main", "west_switch.to_up", "loop_up"], 1),
                    "t2": (["loop_up"], 1),
                },
            )
        },
        {
            ALLOCATION: allocation(
                {"t1": "w_main"},
                kept={"t1": (["w_main"], 1), "t2": (["w_main"], 1)},
            )
        },
    ),
    (
        adr_0080_after_follows,
        MEET,
        {ALLOCATION: allocation(requests=[request("r1"), request("r2", after="r1")])},
        {ALLOCATION: allocation(requests=[request("r2", after="r1"), request("r1")])},
    ),
    (
        adr_0089_one_train_a_throttle,
        BENCH,
        {TAKEN: {"taken": {"single": "t-1", "topped": "t-2"}}},
        {TAKEN: {"taken": {"single": "t-1", "topped": "t-1"}}},
    ),
    (
        adr_0093_stop_without_power,
        MEET,
        {
            POWER: {"power": "draining"},
            ASPECTS: {"aspects": {"west_1.B": "stop", "w_main.B": "stop"}},
        },
        {
            POWER: {"power": "off"},
            ASPECTS: {"aspects": {"west_1.B": "clear", "w_main.B": "stop"}},
        },
    ),
    (
        adr_0093_points_asked_for_a_proceed,
        REPORTING,
        PROCEEDING,
        {k: v for k, v in PROCEEDING.items() if k != point("13")},
    ),
]


def view(layout_id: str, rows: Rows) -> View:
    return View(rows, RAILROADS[layout_id], STOCK[layout_id])


@pytest.mark.parametrize(
    "breaches, layout_id, holds, breached",
    CASES,
    ids=[case[0].__name__ for case in CASES],
)
def test_an_invariant_holds_and_is_breached(
    breaches: Callable[[View], list[str]], layout_id: str, holds: Rows, breached: Rows
) -> None:
    assert breaches(view(layout_id, holds)) == []
    assert len(breaches(view(layout_id, breached))) == 1


@pytest.mark.parametrize(
    ("row", "line"),
    [
        (
            {"facing": {"t1": "w_main.A-to-B"}},
            "t1 has a facing and no leading end",
        ),
        (
            {"facing": {}, "leading": {"t1": "rear"}},
            "t1 has a leading end and no facing",
        ),
        (
            {"facing": {"t1": "w_main.A-to-B"}, "leading": {"t1": "front"}},
            "t1 has the leading end 'front'",
        ),
    ],
    ids=["in facing only", "in leading only", "a leading end of front"],
)
def test_a_train_the_two_maps_of_the_facing_row_disagree_on_is_a_breach(
    row: Payload, line: str
) -> None:
    """The row's two maps are read as they are. `kept_facing` leaves such a
    train out, so no other rule reads it (#1510)."""
    found = adr_0019_facing_and_leading_name_the_same_trains(view(MEET, {FACING: row}))
    assert found == [line]


def test_a_facing_row_naming_no_train_and_no_facing_row_hold() -> None:
    held = adr_0019_facing_and_leading_name_the_same_trains
    assert held(view(MEET, {FACING: {"facing": {}, "leading": {}}})) == []
    assert held(view(MEET, {})) == []


def test_every_invariant_has_its_cases() -> None:
    assert [invariant.breaches for invariant in INVARIANTS] == [
        case[0] for case in CASES
    ]


def test_each_function_is_named_for_its_adr() -> None:
    for invariant in INVARIANTS:
        assert invariant.breaches.__name__.startswith(f"adr_{invariant.adr}_")


def test_an_unreadable_row_breaks_no_reader() -> None:
    topics = (ALLOCATION, ASPECTS, FACING, MOVING, POWER, UNFIT, DRIVING, TAKEN)
    rows: Rows = {
        topic: {"trains": 7, "kept": "x", "requests": [None, {"route": 3}]}
        for topic in (*topics, DEVICE_TRACK, f"{DEVICE_LINK}/x", traction("3"))
    }
    for invariant in INVARIANTS:
        invariant.breaches(view(MEET, rows))
        invariant.breaches(view(BENCH, rows))


def test_a_crossing_with_both_sensors_unknown_is_not_moving() -> None:
    """`layout` stopped it, so the row reads false with the crossing still on
    the picture. Only with both sensors listed, and only for a move a route says
    (#1152, #1171)."""
    rows = started({"west_1": "t1", "west_throat.from_1": "t1", "w_main": "t1"}) | {
        MOVING: {"moving": False}
    }
    rows[ALLOCATION] = {**rows[ALLOCATION], "crossing": {"t1": "west_throat.from_1"}}
    listed = {
        UNKNOWN_SENSORS: {"sensors": [{"sensor": "w_main.A"}, {"sensor": "w_main.B"}]}
    }
    entry = {UNKNOWN_SENSORS: {"sensors": [{"sensor": "w_main.A"}]}}
    far = {UNKNOWN_SENSORS: {"sensors": [{"sensor": "w_main.B"}]}}

    assert adr_0062_moving_while_crossing(view(MEET, rows | listed)) == []
    assert adr_0062_moving_while_crossing(view(MEET, rows | entry))
    assert adr_0062_moving_while_crossing(view(MEET, rows | far))
    assert adr_0062_moving_while_crossing(view(MEET, rows))


def test_a_crossing_train_listed_overdue_is_not_moving() -> None:
    """`layout` stopped it for not arriving within the allowance, and only a
    person can end its move (#1191)."""
    rows = started({"west_1": "t1", "west_throat.from_1": "t1", "w_main": "t1"}) | {
        MOVING: {"moving": False}
    }
    rows[ALLOCATION] = {**rows[ALLOCATION], "crossing": {"t1": "west_throat.from_1"}}
    late = {OVERDUE: {"trains": [{"train": "t1", "into": "w_main", "reason": "x"}]}}

    assert adr_0062_moving_while_crossing(view(MEET, rows | late)) == []
    assert adr_0062_moving_while_crossing(view(MEET, rows))


def test_a_train_on_a_joins_last_move_is_not_moving() -> None:
    """A person drives it, and its request's row says so (#2134)."""
    rows = started({"west_1": "t1", "west_throat.from_1": "t1", "w_main": "t1"}) | {
        MOVING: {"moving": False}
    }
    rows[ALLOCATION] = {**rows[ALLOCATION], "crossing": {"t1": "west_throat.from_1"}}
    joining = {**request(route=ROUTE), "join": "t2", "join_granted": True}
    granted = {ALLOCATION: {**rows[ALLOCATION], "requests": [joining]}}

    assert adr_0062_moving_while_crossing(view(MEET, rows | granted)) == []
    assert adr_0062_moving_while_crossing(view(MEET, rows))


def test_a_held_crossing_with_both_sensors_unknown_is_moving() -> None:
    """`layout` stops no train a throttle holds, so it runs on between two
    unknown sensors and `moving` is owed (#1187)."""
    rows = started({"west_1": "t1", "west_throat.from_1": "t1", "w_main": "t1"}) | {
        MOVING: {"moving": False},
        UNKNOWN_SENSORS: {"sensors": [{"sensor": "w_main.A"}, {"sensor": "w_main.B"}]},
    }
    rows[ALLOCATION] = {**rows[ALLOCATION], "crossing": {"t1": "west_throat.from_1"}}
    held = {TAKEN: {"taken": {"t1": "throttle-1"}}}

    assert adr_0062_moving_while_crossing(view(MEET, rows | held))
    assert adr_0062_moving_while_crossing(view(MEET, rows)) == []


# reversing-loops, from C1 round the loop through A1 and on to CE1: CW at
# index 2 and again at index 6.
LOOP = [
    "C1",
    "j4.C1_B__CW_B",
    "CW",
    "j1.A1_A__CW_A",
    "A1",
    "j1.A1_B__CW_A",
    "CW",
    "j4.C3a_B__CW_B",
    "C3a",
    "j3.C3a_A__C3b_B",
    "C3b",
    "j5.C3b_A__CE1_A",
    "CE1",
]
FIRST, SECOND = 2, 6
"""The indices in LOOP of t1's two visits to CW."""

ON_FROM_CW = LOOP[SECOND - 2 :]
"""LOOP from A1 on: CW once, at index 2."""

C3A_LOCKED = {"CW": "t1", "j4.C3a_B__CW_B": "t1", "C3a": "t1"}
"""t1's own block and the next one on from CW's second visit, with the
transit into it."""

TWO_ON = C3A_LOCKED | {"j3.C3a_A__C3b_B": "t1", "C3b": "t1"}


def looped(
    standing: int,
    locks: dict[str, str],
    route: list[str] | None = None,
    trains: dict[str, str] | None = None,
    kept: list[str] | None = None,
) -> Rows:
    """t1 recorded in the block at index `standing` of LOOP, or of `route`,
    its cars in that block, holding `locks`, or with `kept` its kept track,
    every piece told, with every transit of LOOP set and power on."""
    route = route or LOOP
    trains = trains or {"t1": route[standing]}
    return {
        ALLOCATION: {
            **allocation(
                trains,
                locks=locks,
                requests=[request(route=route, dest=["CE1.A"], standing=standing)],
                kept=None if kept is None else {"t1": (kept, len(kept))},
            ),
        },
        SET: {"transits": sorted(e for e in LOOP if "." in e)},
        POWER: {"power": "on"},
    }


def test_every_invariant_holds_at_a_second_visit_as_on_a_route_without_one() -> None:
    """t1 in CW the second time round, two ahead kept and the signals lit
    for them, breaches nothing, as on the route that reaches CW once."""
    lit = {
        ASPECTS: {"aspects": {"CW.B": "clear", "C3a.A": "caution"}},
        point("107"): {"addr": "107", "position": "closed"},
        point("108"): {"addr": "108", "position": "thrown"},
        point("112"): {"addr": "112", "position": "closed"},
    }
    looping = looped(SECOND, TWO_ON) | lit
    once = looped(2, TWO_ON, route=ON_FROM_CW) | lit

    for invariant in INVARIANTS:
        assert invariant.breaches(view(LOOPS, looping)) == []
        assert invariant.breaches(view(LOOPS, once)) == []
    for history in HISTORY_INVARIANTS:
        assert breaches_over(history.breaches, LOOPS, looping, []) == []
        assert breaches_over(history.breaches, LOOPS, once, []) == []


BEHIND_CW = LOOP[SECOND - 2 : SECOND + 5]
"""t1's kept track from A1, behind CW at its second visit, on to C3b."""


def test_two_blocks_ahead_counts_from_the_block_the_train_is_recorded_in() -> None:
    """A1, on t1's kept track behind CW, is kept for its own cars and not
    ahead of it (#1230): C3a and C3b are two ahead. Recorded in A1, t1 has
    CW, C3a and C3b, three, kept ahead. Kept on to CE1 from CW, three."""
    on_to_ce1 = LOOP[SECOND:]

    assert (
        adr_0026_two_blocks_ahead(view(LOOPS, looped(SECOND, {}, kept=BEHIND_CW))) == []
    )
    assert adr_0026_two_blocks_ahead(view(LOOPS, looped(4, {}, kept=BEHIND_CW))) == [
        "t1 has ['CW', 'C3a', 'C3b'] kept ahead"
    ]
    assert adr_0026_two_blocks_ahead(view(LOOPS, looped(SECOND, {}, kept=on_to_ce1)))


def test_a_block_with_its_transit_counts_from_the_block_the_train_is_recorded_in() -> (
    None
):
    """A1, on t1's kept track behind CW with no transit kept between them, is
    kept for its own cars and needs no transit (#1230). Recorded in A1, t1
    has CW kept ahead without the transit into it. C3a without its transit
    is kept ahead of CW."""
    behind = ["A1", *BEHIND_CW[2:]]

    assert (
        adr_0029_block_with_its_transit(view(LOOPS, looped(SECOND, {}, kept=behind)))
        == []
    )
    assert adr_0029_block_with_its_transit(view(LOOPS, looped(4, {}, kept=behind))) == [
        "t1 has CW kept ahead without j1.A1_B__CW_A"
    ]
    assert adr_0029_block_with_its_transit(
        view(LOOPS, looped(SECOND, {}, kept=["CW", "C3a"]))
    )


def test_a_piece_is_kept_for_a_train_on_a_block_reading_occupied_only_to_its_nose() -> (
    None
):
    """t1 stands in west_1 with w_main kept ahead. Both blocks read occupied.
    west_1 is on its kept track up to its nose, so keeping it again is no
    breach; w_main is ahead of its nose (ADR-0077)."""
    rows = {
        ALLOCATION: allocation(
            {"t1": "west_1"},
            kept={"t1": (["west_1", "west_throat.from_1", "w_main"], 1)},
        )
    }
    heard: Messages = [read("west_1"), read("w_main"), (QUIET, {})]

    def kept(pieces: list[str]) -> tuple[str, Payload]:
        return (TRACK_KEPT, {"train": "t1", "pieces": pieces})

    assert (
        breaches_over(
            adr_0077_not_into_occupied, MEET, rows, [*heard, kept(["west_1"])]
        )
        == []
    )
    assert breaches_over(
        adr_0077_not_into_occupied, MEET, rows, [*heard, kept(["w_main"])]
    ) == ["w_main kept for t1, which reads occupied"]


def test_the_last_block_of_a_joins_route_may_read_occupied() -> None:
    """r1 takes t1 from west_1 to w_main, where t2 stands, and carries a join.
    The grant into w_main and w_main kept for t1 at t2's removal are no
    breach. Without the join, the keeping is (ADR-0077)."""

    def rows(join: dict[str, str]) -> Rows:
        route = request(route=["west_1", "west_throat.from_1", "w_main"]) | join
        return {
            ALLOCATION: allocation(
                {"t1": "west_1", "t2": "w_main"},
                locks={"west_1": "t1", "w_main": "t2"},
                requests=[route],
            )
        }

    heard: Messages = [read("w_main"), (QUIET, {})]
    removed = (TRAIN_REMOVED, {"train": "t2"})
    kept = (TRACK_KEPT, {"train": "t1", "pieces": ["w_main"]})
    joining = rows({"join": "t2"})

    assert (
        breaches_over(adr_0077_not_into_occupied, MEET, joining, [*heard, GRANT]) == []
    )
    assert (
        breaches_over(
            adr_0077_not_into_occupied, MEET, joining, [*heard, removed, kept]
        )
        == []
    )
    assert breaches_over(
        adr_0077_not_into_occupied, MEET, rows({}), [*heard, removed, kept]
    ) == ["w_main kept for t1, which reads occupied"]


def test_a_crossing_is_into_the_block_its_position_on_the_route_names() -> None:
    """t1 leaves C1 into CW, round the loop through A1 and back over the same
    transit into C1. Crossing it the first time with both of CW's sensors
    listed, it is not moving; with both of C1's listed, it is."""
    out = "j4.C1_B__CW_B"
    there_and_back = [*LOOP[:7], out, "C1"]
    rows = looped(0, {"C1": "t1", out: "t1", "CW": "t1"}, route=there_and_back)
    rows[MOVING] = {"moving": False}
    rows[ALLOCATION] = {**rows[ALLOCATION], "crossing": {"t1": out}}
    into_cw = dict([listing("CW.A", "CW.B")])
    into_c1 = dict([listing("C1.A", "C1.B")])

    assert adr_0062_moving_while_crossing(view(LOOPS, rows | into_cw)) == []
    assert adr_0062_moving_while_crossing(view(LOOPS, rows | into_c1))


@pytest.mark.parametrize(
    "standing",
    [None, "6", True, 5, 14, -2],
    ids=["missing", "a string", "a boolean", "a transit", "past the end", "negative"],
)
def test_a_request_with_a_route_and_no_readable_standing_is_passed_over(
    standing: object,
) -> None:
    """Its route arrives by CE1.A, which it does not name; it is not read, so
    nothing says so."""
    entry = request(route=LOOP, dest=["CE1.B"], standing=SECOND)
    if standing is None:
        del entry["standing"]
    else:
        entry["standing"] = standing
    rows = {ALLOCATION: allocation({"t1": "CW"}, requests=[entry])}

    assert adr_0007_route_ends_at_an_arrival(view(LOOPS, rows)) == []
    entry["standing"] = SECOND
    assert adr_0007_route_ends_at_an_arrival(view(LOOPS, rows))


@pytest.mark.parametrize(
    "rows",
    [
        PROCEEDING | {point("12"): {"addr": "12", "position": "closed"}},
        PROCEEDING | {report("12"): {"addr": "12", "position": "closed"}},
        {k: v for k, v in PROCEEDING.items() if k != report("12")},
    ],
    ids=["wanted elsewhere", "reported elsewhere", "not reported"],
)
def test_a_point_not_set_under_a_proceed_is_a_breach(rows: Rows) -> None:
    """Point 12 wanted at the other position, reporting the other position,
    or not reporting at all: each is one breach (#1427)."""
    assert len(adr_0093_points_asked_for_a_proceed(view(REPORTING, rows))) == 1


def test_a_point_at_stop_or_unreported_asks_nothing() -> None:
    """At `stop` nothing is asked of the points past the end, and on a railroad
    whose points report nothing no `device/point` is asked for (#1427)."""
    stopped = TO_DN_LOCKED | {ASPECTS: {"aspects": {"up_w.B": "stop"}}}
    unreported = {k: v for k, v in PROCEEDING.items() if k != report("12")}

    assert adr_0093_points_asked_for_a_proceed(view(REPORTING, stopped)) == []
    assert adr_0093_points_asked_for_a_proceed(view(BENCH, unreported)) == []


def test_an_invariant_over_one_apps_topics_is_not_cross_app() -> None:
    by_name = {invariant.breaches.__name__: invariant for invariant in INVARIANTS}
    assert not cross_app(by_name["adr_0076_placed_holds_its_block"])
    assert cross_app(by_name["adr_0062_moving_while_crossing"])
    assert cross_app(by_name["adr_0039_unplaced_has_no_facing"])
    assert not cross_app(by_name["adr_0019_facing_and_leading_name_the_same_trains"])
    assert cross_app(by_name["adr_0093_stop_without_power"])
    assert not cross_app(by_name["adr_0089_one_train_a_throttle"])
    assert cross_app(by_name["adr_0022_points_set_for_the_crossing"])
    assert cross_app(by_name["adr_0093_points_asked_for_a_proceed"])


# -- the history invariants ---------------------------------------------------

Messages = list[tuple[str, Payload]]
Breaches = Callable[[Record, View, str, Payload], list[str]]

ON: Rows = {POWER: {"power": "on"}}
PLACED: Rows = {ALLOCATION: allocation({"t1": "west_1"}, locks={"west_1": "t1"})}
GRANT: tuple[str, Payload] = (
    MOVE_GRANTED,
    {
        "id": "r1",
        "train": "t1",
        "transit": "west_throat.from_1",
        "into": "w_main",
        "aspect": "caution",
    },
)
ONWARD: tuple[str, Payload] = (
    MOVE_GRANTED,
    {
        "id": "r1",
        "train": "t1",
        "transit": "west_switch.to_up",
        "into": "loop_up",
        "aspect": "caution",
    },
)
LEFT: tuple[str, Payload] = (
    TRACK_OPENED,
    {"train": "t1", "pieces": ["west_1", "west_throat.from_1"]},
)
CHOSEN: tuple[str, Payload] = (ROUTE_CHOSEN, {"id": "r1", "route": ROUTE})
FRONT_AT_OTHER_END: tuple[str, Payload] = (LEADING_END_WANTED, {"train": "t1"})


def faced(run: str, leading: str) -> tuple[str, Payload]:
    """A facing row naming t1 alone, facing `run` and led by its `leading`."""
    return (FACING, {"facing": {"t1": run}, "leading": {"t1": leading}})


def sensor(end: str, occupied: bool = True) -> tuple[str, Payload]:
    """A sensor's settled level (#1168)."""
    return (
        f"tc49/layout/state/settled/sensor/{end}",
        {"addr": end, "occupancy": "occupied" if occupied else "clear"},
    )


def reported(end: str, occupied: bool = True) -> tuple[str, Payload]:
    """A sensor's report, before its level has stood."""
    return (
        "tc49/layout/sensor",
        {"addr": end, "occupancy": "occupied" if occupied else "clear"},
    )


def read(block: str, occupied: bool = True) -> tuple[str, Payload]:
    """The level of the sensor at the block's `A` end, for a rule about the
    block and not about which end."""
    return sensor(f"{block}.A", occupied)


def listing(*ends: str) -> tuple[str, Payload]:
    """`state/unknown_sensors`, naming these."""
    return (
        "tc49/layout/state/unknown_sensors",
        {"sensors": [{"sensor": end, "reason": "x", "reported": True} for end in ends]},
    )


def placed(train: str, block: str) -> tuple[str, Payload]:
    return (TRAIN_PLACED, {"train": train, "block": block})


STANDING: Rows = {
    ALLOCATION: allocation({"single": "up_w"}, locks={"up_w": "single"}),
    FACING: {"facing": {"single": "up_w.A-to-B"}, "leading": {"single": "head"}},
    POWER: {"power": "on"},
    DRIVING: {"driving": "automatic"},
    TAKEN: {"taken": {}},
}
"""`single` standing in up_w, nose to its B end, on a live railroad in
`automatic`."""

TO_DN: tuple[str, Payload] = (
    MOVE_GRANTED,
    {
        "id": "r1",
        "train": "single",
        "transit": "crossover.to_dn",
        "into": "dn_e",
        "aspect": "caution",
    },
)
ALIGNED: tuple[str, Payload] = (
    ALIGN,
    {
        "connection": "crossover",
        "transit": "to_dn",
        "points": [
            {"addr": "12", "position": "thrown", "reported": False},
            {"addr": "13", "position": "thrown", "reported": False},
        ],
    },
)


def moved(last: bool = True) -> tuple[str, Payload]:
    """The `move` of `TO_DN`, its request ending in dn_e unless `last` says
    it goes on (#1681)."""
    return (
        MOVE,
        {
            "train": "single",
            "connection": "crossover",
            "transit": "to_dn",
            "into": "dn_e",
            "last": last,
        },
    )


def wrote(addr: str, speed: float) -> tuple[str, Payload]:
    return (traction(addr), {"addr": addr, "speed": speed})


REPORTED: tuple[str, Payload] = (
    ALIGN,
    {
        "connection": "crossover",
        "transit": "to_dn",
        "points": [
            {"addr": "12", "position": "thrown", "reported": True},
            {"addr": "13", "position": "thrown", "reported": False},
        ],
    },
)
"""The same way with point 12 reported (ADR-0097)."""


def lies(addr: str, position: str) -> tuple[str, Payload]:
    return (
        f"tc49/layout/state/device/point/{addr}",
        {"addr": addr, "position": position},
    )


def faces(facing: str, leading: str) -> Rows:
    """The facing row with `single` facing `facing`, led by its `leading`."""
    return {FACING: {"facing": {"single": facing}, "leading": {"single": leading}}}


RUNNING: Rows = STANDING | {traction("3"): {"addr": "3", "speed": 0.3}}
STARTED: Messages = [TO_DN, ALIGNED, moved(), wrote("3", 0.3)]

GAPPED: Rows = TO_DN_LOCKED | {
    SETTINGS: {"point_gap": 0.5},
    ASPECTS: {"aspects": {"up_w.B": "stop"}},
}
"""The way to dn_e kept for `single` with up_w.B at `stop`, and a point gap
of half a second."""


def thrown(addr: str, at: float, position: str = "thrown") -> tuple[str, Payload]:
    """`layout` writing a point, stamped `at`."""
    return (point(addr), {"at": at, "addr": addr, "position": position})


def proceed(at: float) -> tuple[str, Payload]:
    """up_w.B leaving `stop`, stamped `at`."""
    return (ASPECTS, {"at": at, "aspects": {"up_w.B": "caution"}})


AHEAD: Rows = started({"west_1": "t1", "west_throat.from_1": "t1", "w_main": "t1"}) | {
    ASPECTS: {"aspects": {"west_1.B": "caution"}}
}
"""t1 in west_1 with w_main kept ahead, and west_1.B at `caution` over
the transit into it."""

GIVEN_UP: tuple[str, Payload] = (
    TRACK_OPENED,
    {"train": "t1", "pieces": ["west_throat.from_1", "w_main"]},
)
"""t1's cancel opening the track ahead of it."""

STOPPED: tuple[str, Payload] = (ASPECTS, {"aspects": {}})


HISTORY_CASES: list[tuple[Breaches, str, Rows, Messages, Messages]] = [
    (
        adr_0002_route_is_fixed,
        MEET,
        {},
        [CHOSEN, (ALLOCATION, allocation(requests=[request(route=ROUTE)]))],
        [CHOSEN, (ALLOCATION, allocation(requests=[request(route=ROUTE[:3])]))],
    ),
    (
        adr_0019_facing_turns_on_a_move,
        MEET,
        {FACING: {"facing": {"t1": "west_1.A-to-B"}, "leading": {"t1": "head"}}},
        [
            GRANT,
            (FACING, {"facing": {"t1": "w_main.A-to-B"}, "leading": {"t1": "head"}}),
        ],
        [
            CHOSEN,
            (FACING, {"facing": {"t1": "w_main.A-to-B"}, "leading": {"t1": "head"}}),
        ],
    ),
    (
        adr_0019_leading_end_changes_only_with_a_turn,
        MEET,
        {FACING: {"facing": {"t1": "west_1.A-to-B"}, "leading": {"t1": "head"}}},
        [FRONT_AT_OTHER_END, faced("west_1.A-to-B", "rear")],
        [
            FRONT_AT_OTHER_END,
            faced("west_1.A-to-B", "rear"),
            faced("west_1.A-to-B", "head"),
        ],
    ),
    (
        adr_0025_grant_shows_its_aspect,
        MEET,
        ON,
        [GRANT, (ASPECTS, {"aspects": {"west_1.B": "caution"}})],
        [GRANT, (ASPECTS, {"aspects": {"west_1.B": "clear"}})],
    ),
    (
        adr_0025_move_follows_its_grant,
        BENCH,
        STANDING,
        [TO_DN, moved(), TO_DN, moved()],
        [TO_DN, moved(), moved()],
    ),
    (
        adr_0031_move_follows_its_align,
        BENCH,
        STANDING,
        [ALIGNED, moved()],
        [moved(), ALIGNED],
    ),
    (
        adr_0047_no_grant_while_crossing,
        MEET,
        PLACED,
        [GRANT, LEFT, ONWARD],
        [GRANT, ONWARD],
    ),
    (
        adr_0049_placed_has_no_request,
        MEET,
        {ALLOCATION: allocation({"t1": "west_1"}, requests=[request()])},
        [
            (REQUEST_CANCELLED, {"id": "r1", "reason": "displaced"}),
            placed("t1", "w_main"),
        ],
        [placed("t1", "w_main")],
    ),
    (
        adr_0049_no_grant_after_cancel,
        MEET,
        PLACED,
        [GRANT, LEFT, ONWARD, (CANCEL_WANTED, {"id": "r1"})],
        [GRANT, (CANCEL_WANTED, {"id": "r1"}), LEFT, ONWARD],
    ),
    (
        adr_0054_traction_zeroed_at_start,
        BENCH,
        {traction("3"): {"addr": "3", "speed": 0.3}},
        [(RAILROAD, {"name": "bench", "built": True}), wrote("3", 0.0), moved()],
        [(RAILROAD, {"name": "bench", "built": True}), moved()],
    ),
    (
        adr_0060_new_railroad_only_while_off,
        BENCH,
        {RAILROAD: {"name": "bench", "built": True}, POWER: {"power": "on"}},
        [(POWER, {"power": "off"}), (RAILROAD, {"name": "yard", "built": True})],
        [(RAILROAD, {"name": "yard", "built": True})],
    ),
    (
        adr_0062_drain_ends_at_a_stand,
        MEET,
        {POWER: {"power": "draining"}, MOVING: {"moving": True}},
        [(MOVING, {"moving": False}), (WANTED_TRACK, {"power": "off"})],
        [(WANTED_TRACK, {"power": "off"})],
    ),
    (
        adr_0069_removed_is_stopped,
        BENCH,
        RUNNING,
        [(TRAIN_REMOVED, {"train": "single"}), wrote("3", 0.0)],
        [(TRAIN_REMOVED, {"train": "single"})],
    ),
    (
        adr_0074_comes_up_off,
        BENCH,
        {},
        [
            (RAILROAD, {"name": "bench", "built": True}),
            (WANTED_TRACK, {"power": "off"}),
            (POWER, {"power": "off"}),
        ],
        [
            (RAILROAD, {"name": "bench", "built": True}),
            (WANTED_TRACK, {"power": "off"}),
            (POWER, {"power": "on"}),
        ],
    ),
    (
        adr_0077_not_into_occupied,
        MEET,
        PLACED,
        # The first: a reading still in flight when the grant was made.
        [read("w_main"), GRANT],
        [read("w_main"), (QUIET, {}), GRANT],
    ),
    (
        adr_0077_placement_releases_its_own,
        MEET,
        # A broken table: t1 stands in a block kept for t2.
        {ALLOCATION: allocation({"t1": "west_1"}, kept={"t2": (["west_1"], 1)})},
        [
            placed("t1", "w_main"),
            (
                ALLOCATION,
                allocation(
                    {"t1": "w_main"},
                    kept={"t1": (["w_main"], 1), "t2": (["west_1"], 1)},
                ),
            ),
        ],
        [
            placed("t1", "w_main"),
            (ALLOCATION, allocation({"t1": "w_main"}, kept={"t1": (["w_main"], 1)})),
        ],
    ),
    (
        adr_0078_nothing_commits_without_power,
        MEET,
        {POWER: {"power": "off"}} | PLACED,
        [(POWER, {"power": "on"}), GRANT],
        [GRANT],
    ),
    (
        adr_0078_cut_leaves_the_railroad_at_rest,
        BENCH,
        RUNNING | {WANTED_TRACK: {"power": "on"}},
        [
            (POWER_WANTED, {"power": "off"}),
            wrote("3", 0.0),
            (WANTED_TRACK, {"power": "off"}),
            (POWER, {"power": "off"}),
        ],
        [
            (POWER_WANTED, {"power": "off"}),
            (WANTED_TRACK, {"power": "off"}),
            (POWER, {"power": "off"}),
        ],
    ),
    (
        adr_0079_holder_changes_by_release,
        BENCH,
        {TAKEN: {"taken": {"single": "t-1"}}},
        [(TAKEN, {"taken": {}}), (TAKEN, {"taken": {"single": "t-2"}})],
        [(TAKEN, {"taken": {"single": "t-2"}})],
    ),
    (
        adr_0079_removal_releases,
        BENCH,
        {TAKEN: {"taken": {"single": "t-1"}}},
        [(TRAIN_REMOVED, {"train": "single"}), (TAKEN, {"taken": {}})],
        [(TRAIN_REMOVED, {"train": "single"})],
    ),
    (
        adr_0080_listed_by_priority,
        MEET,
        # Every train of the library roster has the same priority.
        {ALLOCATION: allocation(requests=[request("r1")])},
        [
            (
                ALLOCATION,
                allocation(requests=[request("r1"), request("r2", train="t2")]),
            )
        ],
        [
            (
                ALLOCATION,
                allocation(requests=[request("r2", train="t2"), request("r1")]),
            )
        ],
    ),
    (
        adr_0084_sign_changes_through_zero,
        BENCH,
        {},
        [wrote("3", 0.3), wrote("3", 0.0), wrote("3", -0.3)],
        [wrote("3", 0.3), wrote("3", -0.3)],
    ),
    (
        adr_0093_points_had_their_gap,
        BENCH,
        GAPPED,
        # 13 was written last, at 1.5, so up_w.B may leave `stop` from 2.0.
        [thrown("12", 1.0), thrown("13", 1.5), proceed(2.0)],
        [thrown("12", 1.0), thrown("13", 1.5), proceed(1.8)],
    ),
    (
        adr_0093_stop_before_a_release,
        MEET,
        AHEAD,
        [STOPPED, GIVEN_UP],
        [GIVEN_UP, STOPPED],
    ),
]


def breaches_over(
    breaches: Breaches, layout_id: str, rows: Rows, messages: Messages
) -> list[str]:
    """What `breaches` finds over `messages` from `rows`, as the helper runs
    it: each message before the record observes it, then `QUIET`."""
    record = Record(RAILROADS[layout_id], rows, STOCK[layout_id])
    found: list[str] = []
    for topic, payload in [*messages, (QUIET, {})]:
        seen = View(record.rows, record.layout, record.roster)
        found += breaches(record, seen, topic, payload)
        record.observe(topic, payload)
    return found


@pytest.mark.parametrize(
    "breaches, layout_id, rows, holds, breached",
    HISTORY_CASES,
    ids=[case[0].__name__ for case in HISTORY_CASES],
)
def test_a_history_invariant_holds_and_is_breached(
    breaches: Breaches, layout_id: str, rows: Rows, holds: Messages, breached: Messages
) -> None:
    assert breaches_over(breaches, layout_id, rows, holds) == []
    assert len(breaches_over(breaches, layout_id, rows, breached)) == 1


def test_a_move_after_a_grant_at_stop_breaks_the_move_invariant() -> None:
    """A grant at `stop` is no permission to move, so no `move` follows it
    (#1664)."""
    at_stop = (TO_DN[0], {**TO_DN[1], "aspect": "stop"})
    assert breaches_over(
        adr_0025_move_follows_its_grant, BENCH, STANDING, [at_stop, moved()]
    ) == ["single moves over crossover.to_dn on a grant at stop"]


def test_a_move_for_another_transit_than_its_grant_breaks_the_move_invariant() -> None:
    """The `move` names the train and the transit its grant named (#1664)."""
    other = (MOVE, {**moved()[1], "connection": "west_ladder", "transit": "to_dn"})
    assert (
        len(
            breaches_over(
                adr_0025_move_follows_its_grant, BENCH, STANDING, [TO_DN, other]
            )
        )
        == 1
    )


HELD: Rows = STANDING | {TAKEN: {"taken": {"single": "t-1"}}}


# -- momentum: a speed changing in steps (rails49/.github#90, #1471) ----------


# -- a train slowed at its far sensor (#1687) ---------------------------------


FACES: Rows = {FACING: {"facing": {"t1": "west_1.A-to-B"}, "leading": {"t1": "head"}}}
TURNED: tuple[str, Payload] = (
    FACING,
    {"facing": {"t1": "west_1.B-to-A"}, "leading": {"t1": "head"}},
)
WITH_NO_MOVE = ["t1 turned from west_1.A-to-B to west_1.B-to-A with no move"]


def turn_round(
    train: str = "t1", state: str = "later", phase: str = "running"
) -> Payload:
    """A timetable row whose one entry is a turn-round of `train`."""
    return {
        "timetable": "evening",
        "phase": phase,
        "record": False,
        "start": "06:00",
        "repeat": "1d00:00",
        "trains": {},
        "entries": [{"at": "06:08", "train": train, "turn": True, "state": state}],
    }


@pytest.mark.parametrize("state", ["later", "held"])
def test_a_train_a_running_timetable_has_a_turn_round_for_may_be_turned(
    state: str,
) -> None:
    """The scheduler applies a timetable's turn-round with no gesture, so the
    row that lists the entry as not yet applied is what allows the facing to
    change (#1353). The row is read as a retained value and as a message."""
    row = turn_round(state=state)
    retained = FACES | {TIMETABLE: row}
    assert (
        breaches_over(adr_0019_facing_turns_on_a_move, MEET, retained, [TURNED]) == []
    )
    said: Messages = [(TIMETABLE, row), TURNED]
    assert breaches_over(adr_0019_facing_turns_on_a_move, MEET, FACES, said) == []


@pytest.mark.parametrize(
    "row",
    [
        {"timetable": None},
        turn_round(train="t2"),
        turn_round(state="ended"),
        turn_round(phase="starting"),
        turn_round()
        | {
            "entries": [
                {"at": "06:08", "train": "t1", "to": ["e_main"], "state": "later"}
            ]
        },
    ],
    ids=[
        "no timetable loaded",
        "the turn-round is another train's",
        "the turn-round was applied",
        "the timetable is loaded and not started",
        "the entry is no turn-round",
    ],
)
def test_a_turn_no_turn_round_entry_allows_is_reported(row: Payload) -> None:
    retained = FACES | {TIMETABLE: row}
    found = breaches_over(adr_0019_facing_turns_on_a_move, MEET, retained, [TURNED])
    assert found == WITH_NO_MOVE


def test_the_facing_invariant_reads_state_timetable() -> None:
    """It allows a turn the timetable row lists, so it names the topic among
    its reads. The scheduler writes it, so the classification is unchanged
    (#1353)."""
    by_name = {
        invariant.breaches.__name__: invariant for invariant in HISTORY_INVARIANTS
    }
    facing = by_name["adr_0019_facing_turns_on_a_move"]
    assert TIMETABLE in facing.reads
    assert cross_app(facing)


AT_THE_BUFFER: Rows = {FACING: faced("west_1.B-to-A", "head")[1]}
"""t1 in the terminal block west_1 with its nose at the buffer, west_1.A."""


def test_a_train_facing_a_buffer_is_turned_at_rest_when_its_move_out_is_granted() -> (
    None
):
    """The scheduler turns a train that faces the buffer of a terminal block
    once a move out is granted: the facing names the same block and the other
    run, and the leading end changes with it (#1509). The grant still owes the
    facing change of the arrival."""
    out: Messages = [
        GRANT,
        faced("west_1.A-to-B", "rear"),
        faced("w_main.A-to-B", "rear"),
    ]
    found = breaches_over(adr_0019_facing_turns_on_a_move, MEET, AT_THE_BUFFER, out)
    assert found == []


@pytest.mark.parametrize(
    ("rows", "messages", "line"),
    [
        (
            AT_THE_BUFFER,
            [GRANT, faced("west_1.A-to-B", "head"), faced("w_main.A-to-B", "head")],
            "t1 turned from west_1.A-to-B to w_main.A-to-B with no move",
        ),
        (
            {FACING: faced("west_1.A-to-B", "head")[1]},
            [GRANT, faced("west_1.B-to-A", "rear"), faced("w_main.B-to-A", "rear")],
            "t1 turned from west_1.B-to-A to w_main.B-to-A with no move",
        ),
        (
            {FACING: faced("w_main.B-to-A", "head")[1]},
            [ONWARD, faced("w_main.A-to-B", "rear"), faced("loop_up.A-to-B", "rear")],
            "t1 turned from w_main.A-to-B to loop_up.A-to-B with no move",
        ),
    ],
    ids=[
        "the leading end did not change",
        "the nose was not at the buffer",
        "the block has two connected ends",
    ],
)
def test_one_grant_allows_one_facing_change_bar_a_turn_out_of_a_terminal_block(
    rows: Rows, messages: Messages, line: str
) -> None:
    """A first change that is no turn at rest out of a terminal block is the
    one the grant allows, so the change on arrival is reported."""
    found = breaches_over(adr_0019_facing_turns_on_a_move, MEET, rows, messages)
    assert found == [line]


def test_a_train_facing_a_buffer_is_not_turned_with_no_move_granted() -> None:
    turn: Messages = [faced("west_1.A-to-B", "rear")]
    found = breaches_over(adr_0019_facing_turns_on_a_move, MEET, AT_THE_BUFFER, turn)
    assert found == ["t1 turned from west_1.B-to-A to west_1.A-to-B with no move"]


def test_a_train_facing_a_buffer_is_not_turned_on_arrival() -> None:
    """The grant outstanding is the move into the terminal block, not one out
    of it (#1518): t1 is recorded in west_1 with its nose at the buffer and
    then turned before its far sensor settles."""
    into = (
        MOVE_GRANTED,
        {
            "id": "r1",
            "train": "t1",
            "transit": "west_throat.from_1",
            "into": "west_1",
            "aspect": "caution",
        },
    )
    rows: Rows = {FACING: faced("w_main.B-to-A", "head")[1]}
    arrival: Messages = [
        into,
        faced("west_1.B-to-A", "head"),
        faced("west_1.A-to-B", "rear"),
    ]
    found = breaches_over(adr_0019_facing_turns_on_a_move, MEET, rows, arrival)
    assert found == ["t1 turned from west_1.B-to-A to west_1.A-to-B with no move"]


def starting(at: str = "west_1", run: str = "B-to-A") -> Payload:
    """A loaded timetable's row recording that t1 starts in `at` facing
    `run`."""
    return {
        "timetable": "evening",
        "phase": "starting",
        "record": False,
        "start": "06:00",
        "repeat": "1d00:00",
        "trains": {"t1": {"at": at, "facing": run}},
        "entries": [],
    }


TO_ITS_START = faced("west_1.B-to-A", "rear")
"""From `FACES`: t1 turned at rest in west_1."""


def test_a_train_in_its_timetable_start_block_is_turned_to_the_recorded_facing() -> (
    None
):
    """The scheduler turns a train that stands in its start block facing the
    other way than the timetable records, with no gesture and no grant
    (#1509). The row is read as a retained value and as a message."""
    retained = FACES | {TIMETABLE: starting()}
    assert (
        breaches_over(adr_0019_facing_turns_on_a_move, MEET, retained, [TO_ITS_START])
        == []
    )
    said: Messages = [(TIMETABLE, starting()), TO_ITS_START]
    assert breaches_over(adr_0019_facing_turns_on_a_move, MEET, FACES, said) == []


@pytest.mark.parametrize(
    ("row", "turn"),
    [
        (starting(run="A-to-B"), TO_ITS_START),
        (starting(at="w_main"), TO_ITS_START),
        (starting(), TURNED),
    ],
    ids=[
        "the row records the other facing",
        "the row names another start block",
        "the leading end did not change",
    ],
)
def test_a_turn_the_recorded_start_does_not_allow_is_reported(
    row: Payload, turn: tuple[str, Payload]
) -> None:
    retained = FACES | {TIMETABLE: row}
    found = breaches_over(adr_0019_facing_turns_on_a_move, MEET, retained, [turn])
    assert found == WITH_NO_MOVE


def stopped_at(at: str = "west_1", run: str = "B-to-A", train: str = "t1") -> Payload:
    """`starting()` with a `stop` that puts `train` in `at` facing `run`."""
    return starting() | {
        "stop": {"at": "0d06:12", "trains": {train: {"at": at, "facing": run}}}
    }


@pytest.mark.parametrize(
    "row",
    [
        stopped_at() | {"phase": "stopped"},
        stopped_at(),
    ],
    ids=["stopped", "starting"],
)
def test_a_train_is_turned_to_the_facing_it_had_at_the_stop(row: Payload) -> None:
    """With `stop` in the row a train's start block is the block and facing
    `stop.trains` gives it (#1672)."""
    retained: Rows = FACES | {TIMETABLE: row | {"trains": {}}}
    found = breaches_over(
        adr_0019_facing_turns_on_a_move, MEET, retained, [TO_ITS_START]
    )
    assert found == []


@pytest.mark.parametrize(
    "row",
    [
        stopped_at(run="A-to-B"),
        stopped_at(at="w_main"),
        stopped_at(train="t2"),
    ],
    ids=[
        "the stop records the other facing",
        "the stop records another block",
        "the stop does not name the train",
    ],
)
def test_with_a_stop_the_row_s_trains_allow_no_turn(row: Payload) -> None:
    """The row's `trains` records the turn, and `stop.trains` does not."""
    retained = FACES | {TIMETABLE: row}
    found = breaches_over(
        adr_0019_facing_turns_on_a_move, MEET, retained, [TO_ITS_START]
    )
    assert found == WITH_NO_MOVE


def test_an_unreachable_rejection_allows_no_turn_at_rest() -> None:
    """A turn at rest after an `unreachable` rejection is reported."""
    said: Messages = [
        (REQUEST_SUBMITTED, {"id": "r1", "train": "t1", "dest": ["west_1.A"]}),
        (REQUEST_REJECTED, {"id": "r1", "reason": "unreachable"}),
        TO_ITS_START,
    ]
    found = breaches_over(adr_0019_facing_turns_on_a_move, MEET, FACES, said)
    assert found == WITH_NO_MOVE


def test_a_leading_end_changes_in_a_turn_at_rest() -> None:
    """The facing names the same block and the other run in the same message.
    Whether the turn is allowed is the facing rule's question."""
    turn: Messages = [faced("west_1.B-to-A", "rear")]
    found = breaches_over(
        adr_0019_leading_end_changes_only_with_a_turn, MEET, FACES, turn
    )
    assert found == []


def test_a_leading_end_changed_with_no_turn_and_no_gesture_is_reported() -> None:
    changed: Messages = [faced("west_1.A-to-B", "rear")]
    found = breaches_over(
        adr_0019_leading_end_changes_only_with_a_turn, MEET, FACES, changed
    )
    assert found == [
        (
            "t1's leading end changed from head to rear with no turn at rest and"
            " no leading_end_wanted"
        )
    ]


@pytest.mark.parametrize(
    "heard", [[], [FRONT_AT_OTHER_END]], ids=["no gesture", "a leading_end_wanted"]
)
def test_a_leading_end_never_changes_on_a_move(heard: Messages) -> None:
    """A message that moves the facing to another block and changes the
    leading end is a breach, whatever was heard."""
    moved_on: Messages = [*heard, GRANT, faced("w_main.A-to-B", "rear")]
    found = breaches_over(
        adr_0019_leading_end_changes_only_with_a_turn, MEET, FACES, moved_on
    )
    assert found == [
        (
            "t1's leading end changed from head to rear as its facing moved from"
            " west_1.A-to-B to w_main.A-to-B"
        )
    ]


@pytest.mark.parametrize(
    "rows",
    [
        {},
        {FACING: {"facing": {}, "leading": {}}},
        {FACING: {"facing": {"t1": "west_1.A-to-B"}}},
    ],
    ids=["no facing row", "a row naming no train", "a row with no leading end for it"],
)
def test_a_train_the_facing_row_did_not_name_gains_a_leading_end_unjudged(
    rows: Rows,
) -> None:
    """A train placed from off the layout, or given a facing as its granted
    move is recorded, gains both facts. That is no change of a leading end."""
    gained: Messages = [faced("west_1.A-to-B", "rear")]
    found = breaches_over(
        adr_0019_leading_end_changes_only_with_a_turn, MEET, rows, gained
    )
    assert found == []


def _carried_into_loop_up() -> Record:
    """A record of `single` driven out of west_1 into w_main and on into
    loop_up, its head short of w_main.B."""
    rows: Rows = {
        ALLOCATION: allocation({"single": "west_1"}),
        FACING: {"facing": {"single": "west_1.A-to-B"}, "leading": {"single": "head"}},
    }
    record = Record(RAILROADS[MEET], rows, STOCK[BENCH])
    onward: Messages = [
        (
            MOVE,
            {
                "train": "single",
                "connection": "west_throat",
                "transit": "from_1",
                "into": "w_main",
                "last": False,
            },
        ),
        wrote("3", 0.3),
        (
            FACING,
            {"facing": {"single": "w_main.A-to-B"}, "leading": {"single": "head"}},
        ),
        (
            MOVE,
            {
                "train": "single",
                "connection": "west_switch",
                "transit": "to_up",
                "into": "loop_up",
                "last": True,
            },
        ),
        wrote("3", 0.3),
    ]
    for topic, payload in onward:
        record.observe(topic, payload)
    return record


def test_a_further_move_owes_nothing_for_the_block_it_passed() -> None:
    """A further move replaces what was started, so the far sensor it passes
    owes no stop; the block it now enters does (#1169)."""
    record = _carried_into_loop_up()
    record.observe(*sensor("w_main.B"))

    assert record.arrived == {}
    record.observe(*sensor("loop_up.A"))
    record.observe(*sensor("loop_up.B"))
    assert record.arrived == {"3": "single"}


def test_the_entry_sensor_with_the_head_short_of_the_exit_is_not_the_train() -> None:
    """Nor is the far sensor after it: the head is not in (#1492). Once the
    exit sensor reports, the head may come in."""
    record = _carried_into_loop_up()
    for end in ("loop_up.A", "loop_up.B"):
        record.observe(*sensor(end))
    assert record.arrived == {}

    record.observe(*reported("w_main.B"))
    for end in ("loop_up.B", "loop_up.A"):
        record.observe(*sensor(end, False))
    for end in ("loop_up.A", "loop_up.B"):
        record.observe(*sensor(end))
    assert record.arrived == {"3": "single"}


def _heard(*messages: tuple[str, Payload]) -> Record:
    """A record of `single` on the bench, having heard these."""
    record = Record(RAILROADS[BENCH], STANDING, STOCK[BENCH])
    for topic, payload in messages:
        record.observe(topic, payload)
    return record


def test_a_move_is_under_way_from_the_grant_to_its_far_sensor() -> None:
    """Rule 11: past the entry sensor and past the tail it is still going.
    The far sensor ends it only once the head is in: before that, its
    reading is not the train (#1492)."""
    assert not _heard().under_way("single")
    assert _heard(TO_DN).under_way("single")
    assert _heard(TO_DN, sensor("dn_e.A")).under_way("single")
    assert _heard(TO_DN, sensor("dn_e.A"), sensor("dn_e.A", False)).under_way("single")
    assert _heard(TO_DN, sensor("dn_e.A", False)).under_way("single")
    assert _heard(TO_DN, sensor("dn_e.B")).under_way("single")
    assert not _heard(TO_DN, sensor("dn_e.A"), sensor("dn_e.B")).under_way("single")


def test_a_move_reading_nothing_at_its_far_sensor_ends_on_its_entry_sensor() -> None:
    """With the far sensor listed the tail clearing is the arrival, whichever
    comes first; with it listed and the tail not in, it goes on."""
    head = sensor("dn_e.A")
    tail = sensor("dn_e.A", False)
    gone = listing("dn_e.B")

    assert _heard(TO_DN, gone, head).under_way("single")
    assert not _heard(TO_DN, gone, head, tail).under_way("single")
    assert not _heard(TO_DN, head, tail, gone).under_way("single")
    assert _heard(TO_DN, gone, tail).under_way("single")
    assert _heard(TO_DN, head, tail, listing("dn_e.A")).under_way("single")


def test_a_move_stops_being_under_way_on_a_placement_or_a_removal() -> None:
    assert not _heard(TO_DN, placed("single", "up_e")).under_way("single")
    assert not _heard(TO_DN, (TRAIN_REMOVED, {"train": "single"})).under_way("single")


BACK: tuple[str, Payload] = (
    MOVE,
    {
        "train": "single",
        "connection": "crossover",
        "transit": "to_dn",
        "into": "up_w",
        "last": True,
    },
)
"""`single` asked back out by the end it came into dn_e at."""


def test_a_move_held_for_reversing_is_not_started_by_a_change_at_the_entry_sensor() -> (
    None
):
    """A speed written with it held is a change to the speed limit at the
    entry sensor, on the move under way: only
    the arrival lets the held move start, from the train's `0` there
    (#1169)."""
    record = _heard(*STARTED, sensor("dn_e.A"), BACK)

    assert record.starts("3") == []
    record.observe(*wrote("3", 0.3))
    assert "single" in record.commanded

    record.observe(*sensor("dn_e.B"))
    record.observe(*wrote("3", 0.0))
    assert [train for train, _commanded in record.starts("3")] == ["single"]


def test_a_move_out_through_the_far_end_is_not_held() -> None:
    onward: tuple[str, Payload] = (
        MOVE,
        {
            "train": "single",
            "connection": "crossover",
            "transit": "straight",
            "into": "up_e",
            "last": True,
        },
    )
    at_rest = _heard(*STARTED, wrote("3", 0.0), onward)
    assert [train for train, _ in at_rest.starts("3")] == ["single"]


def test_reported_points_are_checked_until_the_tail_is_in() -> None:
    """Its entry sensor occupied then clear, and the train is past the points
    whatever the block behind says (ADR-0097, #1169)."""
    aligned: tuple[str, Payload] = (
        ALIGN,
        {
            "connection": "crossover",
            "transit": "to_dn",
            "points": [{"addr": "12", "position": "thrown", "reported": True}],
        },
    )
    at_point: tuple[str, Payload] = (
        "tc49/layout/state/device/point/12",
        {"addr": "12", "position": "thrown"},
    )
    run = [TO_DN, aligned, at_point, moved(), wrote("3", 0.3)]
    assert _heard(*run, sensor("dn_e.A")).started["single"].reported == (
        ("12", "thrown"),
    )
    assert (
        _heard(*run, sensor("dn_e.A"), sensor("dn_e.A", False))
        .started["single"]
        .reported
        == ()
    )


def test_a_move_a_person_ran_past_its_entry_sensor_has_no_start_left() -> None:
    """Released after its head is in, the train has left its near end, so the
    speed it is given next is no start from there (#1169)."""
    moving = [TO_DN, ALIGNED, (TAKEN, {"taken": {"single": "t-1"}}), moved()]
    record = _heard(*moving, sensor("dn_e.A"))

    assert record.commanded == {}
    assert record.started["single"].far == "dn_e.B"


def test_a_move_held_for_a_reported_point_has_not_begun_at_its_entry_sensor() -> None:
    """A person ran the train in while `layout` holds the move for a point not
    yet reported (ADR-0097, decision 6): released then it is owed a 0, the move
    having not started, until the point says where it lies (#1170)."""
    aligned: tuple[str, Payload] = (
        ALIGN,
        {
            "connection": "crossover",
            "transit": "to_dn",
            "points": [{"addr": "12", "position": "thrown", "reported": True}],
        },
    )
    moving = [TO_DN, aligned, (TAKEN, {"taken": {"single": "t-1"}}), moved()]
    record = _heard(*moving, sensor("dn_e.A"))

    assert record.started == {}
    assert record.waits("single")
    assert record.under_way("single")


THROTTLED: Rows = RUNNING | {TAKEN: {"taken": {"single": "t-1"}}}
"""`single` running under a person's throttle."""


def test_a_report_begins_nothing_for_a_train_no_throttle_holds() -> None:
    """This app drives it, so its speed write is what begins the move."""
    record = _heard(TO_DN, REPORTED, moved(), sensor("dn_e.A"), lies("12", "thrown"))

    assert record.started == {}
    assert "single" in record.commanded


def test_a_report_begins_no_move_held_for_reversing() -> None:
    """The move under way goes on owing its stop at its own far sensor."""
    record = Record(RAILROADS[BENCH], THROTTLED, STOCK[BENCH])
    for topic, payload in [
        TO_DN,
        ALIGNED,
        moved(),
        sensor("dn_e.A"),
        REPORTED,
        BACK,
        sensor("up_w.B"),
        lies("12", "thrown"),
    ]:
        record.observe(topic, payload)

    assert record.started["single"].far == "dn_e.B"
    assert "single" in record.commanded


def test_a_report_of_another_position_begins_nothing() -> None:
    """The move still waits for the position its `align` asked."""
    record = Record(RAILROADS[BENCH], THROTTLED, STOCK[BENCH])
    for topic, payload in [
        TO_DN,
        REPORTED,
        moved(),
        sensor("dn_e.A"),
        lies("12", "closed"),
    ]:
        record.observe(topic, payload)

    assert record.started == {}
    assert record.waits("single")


def test_a_report_begins_nothing_before_the_head_is_in() -> None:
    record = Record(RAILROADS[BENCH], THROTTLED, STOCK[BENCH])
    for topic, payload in [TO_DN, REPORTED, moved(), lies("12", "thrown")]:
        record.observe(topic, payload)

    assert record.started == {}
    assert "single" in record.commanded


def test_a_write_of_the_position_a_point_has_starts_no_gap() -> None:
    """12 is written thrown again a moment before up_w.B leaves `stop`. It
    moves nothing, so the gap runs from its first write (#1427)."""
    again = [thrown("12", 1.0), thrown("13", 1.0), thrown("12", 1.9), proceed(2.0)]
    moved = [thrown("12", 1.0), thrown("13", 1.0), thrown("12", 1.9, "closed")]

    assert breaches_over(adr_0093_points_had_their_gap, BENCH, GAPPED, again) == []
    assert breaches_over(
        adr_0093_points_had_their_gap,
        BENCH,
        GAPPED,
        [*moved, thrown("12", 1.95), proceed(2.0)],
    )


def test_a_release_under_a_proceed_names_the_end() -> None:
    """The old order: the track ahead of t1 released while west_1.B still
    shows `caution` onto it (#2195)."""
    assert breaches_over(adr_0093_stop_before_a_release, MEET, AHEAD, [GIVEN_UP]) == [
        "west_1.B shows caution as t1's track ['west_throat.from_1', 'w_main'] opens"
    ]


def test_a_release_after_the_aspects_row_breaches_nothing() -> None:
    """The aspects row first, west_1.B at `stop`, then the release (#2195)."""
    assert (
        breaches_over(adr_0093_stop_before_a_release, MEET, AHEAD, [STOPPED, GIVEN_UP])
        == []
    )


def test_a_release_behind_is_judged_at_the_visit_ahead() -> None:
    """t1 in A1 releases CW behind it, which its route comes to again next.
    A1.B, whose aspect counts that visit, at `stop` breaches nothing; at
    `caution` it does (#2195)."""
    rows = looped(4, {"A1": "t1", "CW": "t1"})
    behind = [(TRACK_OPENED, {"train": "t1", "pieces": ["CW"]})]
    stopped = {ASPECTS: {"aspects": {"A1.B": "stop"}}}
    caution = {ASPECTS: {"aspects": {"A1.B": "caution"}}}
    released = adr_0093_stop_before_a_release

    assert breaches_over(released, LOOPS, rows | stopped, behind) == []
    assert breaches_over(released, LOOPS, rows | caution, behind) == [
        "A1.B shows caution as t1's track ['CW'] opens"
    ]


def test_a_release_by_a_train_with_no_request_breaches_nothing() -> None:
    """A train with no request has no route whose aspects count a release
    (#2195)."""
    idle = AHEAD | {ALLOCATION: allocation({"t1": "west_1"}, locks=AHEAD_TWO)}

    assert breaches_over(adr_0093_stop_before_a_release, MEET, idle, [GIVEN_UP]) == []


def test_every_history_invariant_has_its_cases() -> None:
    assert [invariant.breaches for invariant in HISTORY_INVARIANTS] == [
        case[0] for case in HISTORY_CASES
    ]


def test_each_history_function_is_named_for_its_adr() -> None:
    for invariant in HISTORY_INVARIANTS:
        assert invariant.breaches.__name__.startswith(f"adr_{invariant.adr}_")


def test_an_unreadable_message_breaks_no_history_reader() -> None:
    junk: list[Payload] = [
        {"trains": 7, "kept": "x", "requests": [None, {"route": 3}]},
        {"id": 3, "train": None, "pieces": "x", "block": 4, "route": 5},
    ]
    topics = {topic for invariant in HISTORY_INVARIANTS for topic in invariant.reads}
    for invariant in HISTORY_INVARIANTS:
        for payload in junk:
            for layout_id in (MEET, BENCH):
                breaches_over(
                    invariant.breaches,
                    layout_id,
                    {topic: payload for topic in topics if "/state/" in topic},
                    [(topic, payload) for topic in sorted(topics)],
                )


def test_which_history_invariants_are_cross_app() -> None:
    by_name = {
        invariant.breaches.__name__: invariant for invariant in HISTORY_INVARIANTS
    }
    assert not cross_app(by_name["adr_0002_route_is_fixed"])
    assert cross_app(by_name["adr_0019_facing_turns_on_a_move"])
    assert not cross_app(by_name["adr_0019_leading_end_changes_only_with_a_turn"])
    assert not cross_app(by_name["adr_0084_sign_changes_through_zero"])
    assert not cross_app(by_name["adr_0078_cut_leaves_the_railroad_at_rest"])
    assert cross_app(by_name["adr_0069_removed_is_stopped"])
    assert cross_app(by_name["adr_0093_points_had_their_gap"])


def test_the_moving_invariant_reads_state_taken() -> None:
    """It counts a train `state/taken` names as moving between two unknown
    sensors, so it names the topic among its reads and in its rule; the
    classification is unchanged (#1201)."""
    by_name = {invariant.breaches.__name__: invariant for invariant in INVARIANTS}
    invariant = by_name["adr_0062_moving_while_crossing"]
    assert TAKEN in invariant.reads
    assert "`state/taken`" in invariant.states
    assert cross_app(invariant)


def test_a_retained_railroad_handed_again_is_no_start() -> None:
    """A late subscriber on `#` is handed `state/railroad` and then
    `state/power` as they stand, which is not `layout` coming up."""
    rows: Rows = {
        RAILROAD: {"name": "bench", "built": True},
        POWER: {"power": "on"},
        traction("3"): {"addr": "3", "speed": 0.3},
    }
    replayed: Messages = [
        (RAILROAD, {"name": "bench", "built": True}),
        (POWER, {"power": "on"}),
    ]
    for breaches in (adr_0074_comes_up_off, adr_0054_traction_zeroed_at_start):
        assert breaches_over(breaches, BENCH, rows, [*replayed, moved()]) == []


TO_DN_BACK: Payload = {"train": "single", "transit": "crossover.to_dn", "into": "dn_e"}
WITHDRAWN: Messages = [
    TO_DN,
    (CANCEL_WANTED, {"id": "r1"}),
    (WITHDRAW_WANTED, TO_DN_BACK),
    ("tc49/layout/move_withdrawn", TO_DN_BACK),
]
"""`single`'s move granted, cancelled and asked back, and taken back before
its `move` came (#1080)."""


def test_the_record_keeps_each_train_s_kept_track_as_the_picture_gives_it() -> None:
    """Nothing but the picture says what is kept: a `track_kept`, a
    `track_opened`, a placement and a removal change nothing of it until the
    next allocation."""
    record = Record(RAILROADS[MEET], PLACED)
    for topic, payload in [
        (TRACK_KEPT, {"train": "t1", "pieces": ["west_throat.from_1", "w_main"]}),
        (TRACK_OPENED, {"train": "t1", "pieces": ["west_1"]}),
        placed("t2", "east_1"),
        (TRAIN_REMOVED, {"train": "t1"}),
    ]:
        record.observe(topic, payload)
        assert record.kept == {"t1": KeptTrack(("west_1",), 1)}, topic

    record.observe(
        ALLOCATION, allocation({"t2": "east_1"}, kept={"t2": (["east_1"], 1)})
    )
    assert record.kept == {"t2": KeptTrack(("east_1",), 1)}


def test_a_placement_clears_a_withdrawal_waiting_for_its_move() -> None:
    record = Record(RAILROADS[BENCH], STANDING, STOCK[BENCH])
    for topic, payload in [*WITHDRAWN, placed("single", "up_w"), moved()]:
        record.observe(topic, payload)

    assert list(record.commanded) == ["single"]


INTO_W_MAIN: Payload = {
    "train": "t1",
    "transit": "west_throat.from_1",
    "into": "w_main",
}
ASKED_BACK: tuple[str, Payload] = (WITHDRAW_WANTED, INTO_W_MAIN)
TAKEN_BACK: tuple[str, Payload] = ("tc49/layout/move_withdrawn", INTO_W_MAIN)
"""The dispatcher's ask for the move `GRANT` grants, and `layout`'s answer."""


def test_a_move_the_dispatcher_asked_back_ends_at_its_move_withdrawn() -> None:
    """The request is not cancelled: the move was asked back for an
    unexplained reading ahead of the train (#1499). Its train is no longer
    crossing, so the move is granted again."""
    assert (
        breaches_over(
            adr_0047_no_grant_while_crossing,
            MEET,
            PLACED,
            [GRANT, ASKED_BACK, TAKEN_BACK, GRANT],
        )
        == []
    )


def test_a_move_withdrawn_that_nobody_asked_for_leaves_the_move_standing() -> None:
    """The dispatcher drops such an answer, and so does the record: with no
    ask, and with an ask that names another block."""
    elsewhere = (WITHDRAW_WANTED, INTO_W_MAIN | {"into": "west_1"})

    for asked in ([], [elsewhere]):
        assert breaches_over(
            adr_0047_no_grant_while_crossing,
            MEET,
            PLACED,
            [GRANT, *asked, TAKEN_BACK, GRANT],
        )


NEXT_GRANT: tuple[str, Payload] = (MOVE_GRANTED, {**GRANT[1], "id": "r2"})
"""The move of `GRANT` told again, for t1's next request."""


def test_a_move_withdrawn_after_a_cancel_is_taken_as_asked() -> None:
    """The cancel ends r1 at once and asks its move back (difference 19).
    `layout`'s answer comes for a train with no request, and t1 is no longer
    crossing."""
    cancelled = [
        GRANT,
        (CANCEL_WANTED, {"id": "r1"}),
        (REQUEST_CANCELLED, {"id": "r1"}),
    ]

    assert (
        breaches_over(
            adr_0047_no_grant_while_crossing,
            MEET,
            PLACED,
            [*cancelled, ASKED_BACK, TAKEN_BACK, NEXT_GRANT],
        )
        == []
    )
    assert breaches_over(
        adr_0047_no_grant_while_crossing,
        MEET,
        PLACED,
        [*cancelled, TAKEN_BACK, NEXT_GRANT],
    ) == ["t1 granted west_throat.from_1 while crossing west_throat.from_1"]


def test_a_move_withdrawn_after_a_restart_is_taken_as_asked() -> None:
    """The dispatcher comes up with t1 told onto west_throat.from_1 and asks
    that move back (rule 19). The record follows no move of t1, and takes
    `layout`'s answer to the ask."""
    restarted = {
        ALLOCATION: allocation(
            {"t1": "west_1"},
            {"t1": "west_throat.from_1"},
            kept={"t1": (["west_1", "west_throat.from_1", "w_main"], 3)},
        )
    }

    assert (
        breaches_over(
            adr_0047_no_grant_while_crossing,
            MEET,
            restarted,
            [ASKED_BACK, TAKEN_BACK, NEXT_GRANT],
        )
        == []
    )
    assert breaches_over(
        adr_0047_no_grant_while_crossing, MEET, restarted, [TAKEN_BACK, NEXT_GRANT]
    ) == ["t1 granted west_throat.from_1 while crossing west_throat.from_1"]


def test_a_move_withdrawn_with_its_head_in_ends_the_crossing() -> None:
    """The sensors show t1's head in w_main when `layout` answers the ask,
    and t1 is no longer crossing."""
    head_in = [sensor("west_1.B"), sensor("w_main.A")]

    assert (
        breaches_over(
            adr_0047_no_grant_while_crossing,
            MEET,
            PLACED,
            [GRANT, *head_in, ASKED_BACK, TAKEN_BACK, GRANT],
        )
        == []
    )


def test_a_cancel_counts_after_its_moves_readings_have_ended() -> None:
    """r1's move into w_main is over and its track opened when the cancel
    comes. The request has not ended, so a further grant breaches."""
    assert breaches_over(
        adr_0049_no_grant_after_cancel,
        MEET,
        PLACED,
        [GRANT, LEFT, (CANCEL_WANTED, {"id": "r1"}), ONWARD],
    ) == ["r1 was granted a move after it was cancelled"]


def test_the_crossing_invariant_reads_both_topics_of_a_move_taken_back() -> None:
    """It reads what the record keeps of a train's moves, which a
    `withdraw_wanted` and the `move_withdrawn` that answers it change."""
    by_name = {
        invariant.breaches.__name__: invariant for invariant in HISTORY_INVARIANTS
    }
    crossing = by_name["adr_0047_no_grant_while_crossing"]
    assert WITHDRAW_WANTED in crossing.reads
    assert "tc49/layout/move_withdrawn" in crossing.reads


# -- the last move of a join (#2130) ------------------------------------------


def test_a_train_placed_at_joined_keeps_its_chained_request() -> None:
    """ "Joined" completes r1 and places t1 in the route's last block while r2,
    chained after it, is still listed with no route. A request that is no join
    has no such placement."""
    chained = request("r2", after="r1", dest=["w_main.B"])
    plain = request(route=ROUTE, standing=6)
    join = {**plain, "join": "t2", "join_granted": True}
    joined = [(REQUEST_COMPLETED, {"id": "r1"}), placed("t1", "east_1")]

    def listing(first: dict[str, Any]) -> Rows:
        trains = {"t1": "e_main", "t2": "east_1"}
        return {ALLOCATION: allocation(trains, requests=[first, chained])}

    assert (
        breaches_over(adr_0049_placed_has_no_request, MEET, listing(join), joined) == []
    )
    assert breaches_over(
        adr_0049_placed_has_no_request, MEET, listing(plain), joined
    ) == ["t1 is placed with r2 left"]
