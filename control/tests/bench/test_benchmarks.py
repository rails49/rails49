"""Golden numbers for the named scenarios (#31) and the activity runs
(docs/bench/BENCHMARKS.md).

Golden numbers are viable here, which they usually are not, for a specific
reason: every metric is in simulated seconds — the simulator's fixed
delays, never the wall clock — and the determinism property already
guarantees byte-identical traces. A makespan is exactly reproducible on any
machine, so a throughput regression fails CI with a readable diff instead of
going unnoticed.

The goldens were recorded from the first run made *after* the Hypothesis
properties (#28) and the boundary-condition tests (#29) passed, and were
reviewed by the owner before they were committed. Any later intentional
change to a golden states its reason in the commit.

To re-record after an intended change:

    TC49_REGEN_GOLDENS=1 uv run pytest tests/bench/test_benchmarks.py

then read the diff before committing it. BENCHMARKS.md has the numbers of the
activity runs in a table, which changes with them.
"""

import json
import os
from pathlib import Path

import pytest

from tc49.bench.activity import RUN_S, STATIONS, activity, run
from tc49.bench.cli import bench
from tc49.bench.metrics import Metrics, metrics
from tc49.bench.runner import run_scenario
from tc49.lib.scenario import RequestSpec, Scenario
from tests.harness import ROOT, events, load

EXPECTED = ROOT / "benchmarks" / "expected"

# Both railroads. `reversing-loops` is the one on the bench and carries the claims
# below; `reversing-loops-v0` is frozen and carries only numbers, so that the evidence
# ADR-0006, ADR-0012 and ADR-0029 cite stays reproducible rather than merely
# archived (#161). If a v0 golden ever moves, the dispatcher changed — not the
# railroad.
NAMED_SCENARIOS = [
    "crossover-yard/meet",
    "reversing-loops/meet",
    "reversing-loops/saturation",
    "reversing-loops/obstacle",
    "reversing-loops/flexibility",
    "reversing-loops/loop",
    "reversing-loops-v0/meet",
    "reversing-loops-v0/saturation",
    "reversing-loops-v0/obstacle",
    "reversing-loops-v0/flexibility",
]


def summary(m: Metrics) -> dict[str, object]:
    """The golden view of a run: throughput, and why it stopped if it stalled.

    Floats are rounded so the file diffs on a real change rather than on a
    repr, and the rounding is far finer than any regression worth catching.
    """
    return {
        "status": m.status,
        "makespan": m.makespan,
        "seconds": m.seconds,
        "completed": len(m.completed),
        "rejected": len(m.rejected),
        "mean_latency": None if m.mean_latency is None else round(m.mean_latency, 4),
        "max_latency": m.max_latency,
        "mean_utilization": round(m.mean_utilization, 4),
        "moves_per_minute": round(m.moves_per_minute, 4),
        "stalls": [
            {
                "id": s.id,
                "reason": s.reason,
                "resource": s.resource,
                "holder": s.holder,
                "obstacles": s.obstacles,
            }
            for s in m.stalls
        ],
    }


def record(scenario_id: str) -> dict[str, object]:
    _, measured = bench(scenario_id)
    return {"scenario": scenario_id, **summary(measured)}


def golden_path(scenario_id: str) -> Path:
    return EXPECTED / f"{scenario_id.replace('/', '-')}.json"


def assert_golden(path: Path, measured: dict[str, object]) -> None:
    if os.environ.get("TC49_REGEN_GOLDENS"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(measured, indent=2) + "\n")
    assert json.loads(path.read_text()) == measured


@pytest.mark.parametrize("scenario_id", NAMED_SCENARIOS)
def test_named_scenario_matches_its_golden_numbers(scenario_id: str) -> None:
    assert_golden(golden_path(scenario_id), record(scenario_id))


@pytest.mark.parametrize("layout_id", sorted(STATIONS))
def test_activity_run_matches_its_golden_numbers(layout_id: str) -> None:
    measured = activity(run(layout_id, seed=0), RUN_S)
    assert_golden(
        EXPECTED / f"activity-{layout_id}.json",
        {
            "layout": layout_id,
            "seed": 0,
            "moving": round(measured.moving, 4),
            "arrivals": measured.arrivals,
            "longest_stand": measured.longest_stand,
        },
    )


def test_batch_trace_is_pinned_byte_identical() -> None:
    """The batch loop is the research harness's ground truth: live mode (#69)
    and everything after must leave its traces byte-identical, so one full
    trace is pinned alongside the golden numbers. Regenerate like the goldens,
    with TC49_REGEN_GOLDENS=1, and read the diff before committing it."""
    layout, _roster, scenario = load("crossover-yard/meet")
    trace = run_scenario(layout, _roster, scenario)
    path = EXPECTED / "crossover-yard-meet.trace.jsonl"
    if os.environ.get("TC49_REGEN_GOLDENS"):
        path.write_text(trace)
    assert path.read_text() == trace


def test_grants_are_pinned_where_nothing_has_failed() -> None:
    """What the dispatcher grants and refuses over the most contended
    scenario, recorded before the deadlock check left out a train that
    cannot finish (#1150): with no failure, every active train can finish and
    the search never runs, so not one grant may move. Recorded again when the
    dispatcher came to follow a train by its sensors (#1171), which moves the
    grants, the search still not running, when a grant came to wait for
    its transit to be set (#1425), when chance drawn from the request's id
    came to pick between equal legs, and when trains that want each other's
    tracks came to start together (#2293). Regenerate like the goldens, with
    TC49_REGEN_GOLDENS=1, and read the diff before committing it."""
    layout, roster, scenario = load("reversing-loops/saturation")
    trace = run_scenario(layout, roster, scenario)
    grants = "".join(
        f"{json.dumps(line)}\n"
        for line in events(trace)
        if line["event"] in ("move_granted", "track_kept", "grant_refused")
    )
    path = EXPECTED / "reversing-loops-saturation.grants.jsonl"
    if os.environ.get("TC49_REGEN_GOLDENS"):
        path.write_text(grants)
    assert path.read_text() == grants


STATION_C = ("C1.A", "C1.B", "C2.A", "C2.B", "C3a.B", "C3b.A")
STATION_A = ("A1.A", "A1.B", "A2.A", "A2.B", "A3.A", "A3.B")
"""The ends of each station's tracks a train from the other station arrives
at."""


def test_saturation_widened_to_six_arrival_ends_completes_sixteen_of_eighteen() -> None:
    """The `|dest| = 6, k = 2` criterion of #33 and #34, met in two steps and
    given back by ADR-0080.

    Before congestion-aware costing (#33) the widened workload stalled
    outright — every train tried `station_c_1` then `station_c_2`, both occupied,
    and the rotation never started (0 of 15 workings, dead at once).
    Costing started the rotation but left it at 11 of 15: the last station-A
    slots went to older trains parking there for good, because no candidate
    ordering can stop an older pending request from taking a free slot.
    That is queue order, and the aging rule (#34) finishes the job — the
    starved through-traffic outranks the fresher final parks once its
    refusals accumulate, and the workload drains.
    The committed scenario stays at `|dest| = 2`.

    That account is `reversing-loops-v0`'s history and its counts are v0's.
    ADR-0080 retired the aging rule: the waiting requests are a list a person
    orders, and the person is the bound refusal counts were. A batch run has
    nobody to order it. Trains that want each other's tracks start
    together, so two trains parked in the two halves of track 3 no longer
    hold each other up. Between equal tracks chance decides, drawn from the
    requests' ids: `t4` parks in `C3b`, and `t1` ends its last working, the
    shunt, in `C3a`, in front of it. `t4`'s next working leaves through
    `C3a`, where `t1`, with no request, stands for good. The widened
    workload completes sixteen of its eighteen workings. A stall and
    not a deadlock: no train is part-way along its route.

    Two of the eighteen workings are the track-3 shunt, `C3b` to `C3a`, which
    the rotation cannot avoid — station-C has four station tracks and station-A three,
    so a cycle through all seven has one station-C-to-station-C hop. A shunt has no
    `|dest|` axis: it arrives at `C3a.A`, an end that faces only the other half
    of track 3 and is not a station-to-station arrival end at all. Widening it
    would replace it with ends it cannot mean, turning the shunt into a line
    working and dissolving the rotation this test is about. So the sixteen line
    workings widen and the two shunts are left alone.
    """
    layout, _roster, scenario = load("reversing-loops/saturation")

    def widen(req: RequestSpec) -> RequestSpec:
        resolved = {
            end
            for arrival in req.arrivals
            for end in (
                (arrival,) if "." in arrival else (f"{arrival}.A", f"{arrival}.B")
            )
        }
        for station in (STATION_C, STATION_A):
            if resolved <= set(station):
                return RequestSpec(req.train, req.depart, station)
        return req  # a shunt; see above

    widened = Scenario(
        scenario.name,
        scenario.layout,
        scenario.trains,
        tuple(widen(req) for req in scenario.requests),
    )
    assert sum(a is not b for a, b in zip(scenario.requests, widened.requests)) == 16
    m = metrics(run_scenario(layout, _roster, widened))
    assert m.status == "stalled"
    assert len(m.completed) == 16
    assert [(stall.id, stall.resource, stall.holder) for stall in m.stalls] == [
        ("t4-2", "C3a", "t1"),
        ("t4-3", "", ""),
    ]


def test_the_obstacle_scenario_stalls_and_names_the_obstacle() -> None:
    """`stranded` departs `C3b.A`, which blue 1 alone serves, so the departure
    end fixes the line and the widest arrival set on the layout changes
    nothing.

    Track 3's east end is `C3b.A` and there is no other: `C3a` has no east end,
    and from `C3a.B` the yellow is available, which would dissolve the premise.
    """
    _, m = bench("reversing-loops/obstacle")
    assert m.status == "stalled"
    assert m.makespan is None  # excluded from makespan aggregates
    [stall] = m.stalls
    assert stall.id == "stranded-1"
    assert (stall.resource, stall.holder) == ("CE1", "stock")


def test_flexibility_is_the_difference_between_stalling_and_finishing() -> None:
    """Two station-A -> station-C workings against one obstruction, differing only in
    how many arrival ends each names."""
    _, m = bench("reversing-loops/flexibility")
    assert m.status == "stalled"
    assert m.completed == ("flexible-1",)  # |dest| = 6 finishes
    [stall] = m.stalls
    assert stall.id == "fixed-1"  # |dest| = 1 does not
    assert (stall.resource, stall.holder) == ("C2", "resident")
