"""The activity run's metrics on traces written by hand (docs/bench/METRICS.md)."""

import json
from typing import Any

import pytest

from tc49.bench.activity import STATIONS, activity, run
from tests.harness import events

SHORT_S = 1200.0
"""Enough of a run for some trains to arrive and ask again."""


def trace(*lines: dict[str, Any]) -> str:
    return "".join(json.dumps(line) + "\n" for line in lines)


def picture(
    at: float, *, crossing: tuple[str, ...] = (), asking: tuple[str, ...] = ()
) -> dict[str, Any]:
    """An allocation row with `crossing`'s trains on a transit and a request of
    each of `asking`'s."""
    return {
        "time": at,
        "event": "allocation",
        "crossing": {train: "j.t" for train in crossing},
        "requests": [{"id": f"{train}-1", "train": train} for train in asking],
    }


def test_moving_is_the_trains_crossing_averaged_over_the_run() -> None:
    rows = trace(
        picture(0),
        picture(10, crossing=("a",)),
        picture(20, crossing=("a", "b")),
        picture(30),
    )
    assert activity(rows, 40).moving == 0.75


def test_a_run_that_came_to_rest_counts_as_standing_to_its_end() -> None:
    rows = trace(picture(0, crossing=("a",)), picture(30))
    assert activity(rows, 120).moving == 0.25


def test_what_a_trace_says_after_the_run_is_not_counted() -> None:
    rows = trace(picture(0), picture(20, crossing=("a",)), picture(60))
    assert activity(rows, 40).moving == 0.5


def test_arrivals_are_the_requests_completed_in_the_run() -> None:
    def completed(rid: str, at: float) -> dict[str, Any]:
        return {"time": at, "event": "request_completed", "id": rid}

    rows = trace(completed("a-1", 10), completed("b-1", 40), completed("a-2", 41))
    assert activity(rows, 40).arrivals == 2


def test_longest_stand_is_one_trains_longest_time_asking_and_not_crossing() -> None:
    rows = trace(
        picture(0, asking=("a",)),
        picture(20, asking=("a", "b"), crossing=("a",)),
        picture(50, asking=("a", "b")),
        picture(80, asking=("b",)),  # a stands on, and asks for nothing
        picture(95, asking=("b",), crossing=("b",)),
        picture(125),
    )
    assert activity(rows, 1000).longest_stand == 75  # b, from 20 to 95


def test_a_train_that_never_goes_stands_to_the_end_of_the_run() -> None:
    assert activity(trace(picture(10, asking=("a",))), 100).longest_stand == 90


def test_a_request_followed_at_once_by_the_next_does_not_end_a_stand() -> None:
    rows = trace(
        picture(0, asking=("a",)),
        picture(30),
        picture(30, asking=("a",)),
        picture(40, asking=("a",), crossing=("a",)),
    )
    assert activity(rows, 60).longest_stand == 40


type Ran = tuple[str, list[dict[str, Any]]]


@pytest.fixture(scope="module", params=sorted(STATIONS))
def ran(request: pytest.FixtureRequest) -> Ran:
    """A layout, and the events of the first `SHORT_S` of its run."""
    return request.param, events(run(request.param, seconds=SHORT_S))


def test_every_train_starts_on_a_track_of_its_own_at_an_end_station(
    ran: Ran,
) -> None:
    layout_id, lines = ran
    first = next(line for line in lines if line["event"] == "allocation")
    one, other = STATIONS[layout_id]
    stands = list(first["trains"].values())
    assert len(stands) == {"dog-bone": 5, "single-line-loops": 4}[layout_id]
    assert len(set(stands)) == len(stands)
    assert set(stands) <= {*one, *other}


def test_a_train_asks_for_the_other_end_station_at_the_start_and_on_arrival(
    ran: Ran,
) -> None:
    layout_id, lines = ran
    stations = STATIONS[layout_id]
    stands: dict[str, str] = {}
    asked = arrived = 0
    for line in lines:
        if line["event"] == "allocation":
            stands = line["trains"]
        elif line["event"] == "request_completed":
            arrived += 1
        elif line["event"] == "request_wanted":
            asked += 1
            [other] = [s for s in stations if stands[line["train"]] not in s]
            assert line["dest"] == list(other)
    assert arrived > 0
    assert asked == len(stands) + arrived


def test_every_train_on_the_dog_bone_faces_the_direction_of_travel() -> None:
    first = events(run("dog-bone", seconds=1), "facing")[0]
    assert {way.partition(".")[2] for way in first["facing"].values()} == {"A-to-B"}


def test_the_seed_decides_the_run() -> None:
    one, again, other = (run("single-line-loops", seed, SHORT_S) for seed in (3, 3, 4))
    assert one == again
    assert one != other
