"""Which way a train takes, at the bus.

Between equal ways chance decides, from the request's id.
"""

from tc49.lib.layout import Layout
from tests.dispatcher.test_stopping_places import railroad, routes
from tests.harness import press, ticks

SUBMITTED = "tc49/dispatch/request_submitted"


def station_on_a_loop(tracks: int = 2) -> Layout:
    """Station tracks S1 to S`tracks`, left by their end B onto the line L1,
    then L2, which comes back into each track by its end A."""
    names = [f"S{n}" for n in range(1, tracks + 1)]
    return Layout.from_document(
        {
            "layout": "station-on-a-loop",
            "blocks": {b: {"length": 1000} for b in (*names, "L1", "L2")},
            "connections": {
                "out": {"transits": {s.lower(): [f"{s}.B", "L1.A"] for s in names}},
                "line": {"transits": {"l": ["L1.B", "L2.A"]}},
                "in": {"transits": {s.lower(): ["L2.B", f"{s}.A"] for s in names}},
            },
        }
    )


def track_taken(rid: str) -> tuple[str, str]:
    """`t`, in S1 of a station of four tracks, asked for S2, S3 or S4 by a
    request with id `rid`. The track it took, and the trace."""
    assembly = railroad(station_on_a_loop(4), t="S1")
    press(
        assembly,
        SUBMITTED,
        {"id": rid, "train": "t", "depart": "S1.B", "dest": ["S2.A", "S3.A", "S4.A"]},
    )
    ticks(assembly, 40)
    return routes(assembly)["t"][-1], assembly.trace


def test_chance_drawn_from_the_request_id_picks_between_equal_tracks() -> None:
    """Of requests to equal tracks with different ids, more than one track is
    taken. The same run twice gives the same trace."""
    ids = [f"t-{n}" for n in range(1, 7)]
    taken = [track_taken(rid) for rid in ids]

    assert len({track for track, _ in taken}) > 1
    assert [track_taken(rid) for rid in ids] == taken
