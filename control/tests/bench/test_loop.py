"""`reversing-loops/loop`: a benchmark whose route comes to a block twice
(#2106).

`t1` leaves C1 by its B end, turns round the loop through A1 and comes back
through CW to C3a, so its route comes to CW twice. `t2` runs from A2 to C2
across the same junction at station-A, so one finishing order covers it and
the legs by which `t1` comes to CW again. Every run here is checked against
the invariants.
"""

from typing import Any

from tc49.bench.replay import Replay
from tc49.bench.runner import Assembly, assemble, assemble_live
from tests.harness import events, load
from tests.invariants import POINTS_BEHIND_A_PROCEED, check

SCENARIO = "reversing-loops/loop"

NO_WANTED_POINT = POINTS_BEHIND_A_PROCEED | {"adr_0022_points_set_for_the_crossing"}
"""The invariants on `wanted/point`, which the simulator does not write.
`reversing-loops`'s points carry addresses, so these are left out."""

ROUND_THE_LOOP = (
    [
        "C1",
        "j4.C1_B__CW_B",
        "CW",
        "j1.A1_A__CW_A",
        "A1",
        "j1.A1_B__CW_A",
        "CW",
        "j4.C3a_B__CW_B",
        "C3a",
    ],
    [
        "C1",
        "j4.C1_B__CW_B",
        "CW",
        "j1.A1_B__CW_A",
        "A1",
        "j1.A1_A__CW_A",
        "CW",
        "j4.C3a_B__CW_B",
        "C3a",
    ],
)
"""`t1`'s route round the loop through A1, one way or the other: chance
drawn from the request's id picks between the two."""


def assembled() -> Assembly:
    """The scenario handed to the apps, run to quiescence."""
    assembly = assemble(*load(SCENARIO))
    check(assembly, NO_WANTED_POINT)
    assembly.simulator.run()
    return assembly


def routes(assembly: Assembly) -> dict[str, list[str]]:
    """Each train's chosen route."""
    submitted = {
        line["id"]: line["train"]
        for line in events(assembly.trace, "request_submitted")
    }
    return {
        submitted[line["id"]]: line["route"]
        for line in events(assembly.trace, "route_chosen")
    }


def outcomes(assembly: Assembly) -> list[tuple[str, Any]]:
    return [
        (line["event"], line.get("reason"))
        for line in events(assembly.trace)
        if line["event"] in ("request_completed", "request_rejected")
    ]


def test_the_route_comes_to_cw_twice_and_both_trains_finish() -> None:
    run = assembled()

    assert routes(run)["t1"] in ROUND_THE_LOOP
    assert outcomes(run) == [("request_completed", None)] * 2


def test_replayed_as_gestures_it_comes_to_cw_twice_too() -> None:
    """A gesture's id is not the scenario's, so chance may take the loop
    the other way round."""
    layout, roster, scenario = load(SCENARIO)
    replay = assemble_live(layout, roster)
    check(replay, NO_WANTED_POINT)
    Replay(replay.bus, scenario)
    ticks = 0

    def done() -> bool:
        nonlocal ticks
        ticks += 1
        return len(events(replay.trace, "request_completed")) == 2 or ticks > 60

    replay.simulator.run_live(3600.0, sleep=lambda _: None, stop=done)

    assert routes(replay)["t1"] in ROUND_THE_LOOP
    assert outcomes(replay) == [("request_completed", None)] * 2
