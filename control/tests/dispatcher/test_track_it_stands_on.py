"""A train keeps the track it will stand on, at the bus.

It is told a move only once the track is kept up to where it next stands
across no transit that conflicts with another. A train longer than its via or
destination takes the block behind it as well.
"""

import pytest
from bus.inventory import Refusal

from tc49.lib.layout import Layout
from tests.dispatcher.test_deadlock_check import Railroad
from tests.kept_track import kept, kept_for


def junction_then_short_block() -> Layout:
    """W, Y of 600 mm and Z in a line to D. The transit from W to Y crosses
    the one from V to E, and the transit from Y to Z the one from Q to R. The
    other blocks are 2000 mm."""
    blocks: dict[str, dict[str, int]] = {b: {"length": 2000} for b in "WZDVEQR"}
    blocks["Y"] = {"length": 600}
    return Layout.from_document(
        {
            "layout": "junction-then-short-block",
            "blocks": blocks,
            "connections": {
                "j": {"transits": {"wy": ["W.B", "Y.A"], "ve": ["V.B", "E.A"]}},
                "k": {"transits": {"yz": ["Y.B", "Z.A"], "qr": ["Q.B", "R.A"]}},
                "m": {"transits": {"zd": ["Z.B", "D.A"]}},
            },
        }
    )


def test_a_long_train_is_not_told_onto_a_junction_until_the_block_after_is_kept() -> (
    None
):
    """`a`, 1500 mm, wants D from W. Stopped in Y, its tail would stand on
    the transit from W, which crosses the one from V to E. While `c` is told
    over the transit from Q to R, which crosses the one from Y to Z, `a` waits
    in W, refused as for its next block, and `b` crosses from V to E. Once
    `c` has passed, `a` is told into Y with Z kept, and on into Z before its
    nose reaches Y's far sensor."""
    railroad = Railroad(
        junction_then_short_block(),
        {"a": "W", "b": "V", "c": "Q"},
        {"a": 1500, "b": 500, "c": 500},
    )
    railroad.wants("c", "Q.B", "R.A")
    assert railroad.told("c") == ["R"]

    railroad.wants("a", "W.B", "D.A")

    assert railroad.told("a") == []
    assert railroad.refusals("a")[-1] == (
        Refusal.TRANSIT_CONFLICT,
        [{"resource": "k.qr", "holder": "c"}],
    )
    assert kept_for(railroad.dispatcher, "j.wy") is None

    railroad.wants("b", "V.B", "E.A")
    assert railroad.told("b") == ["E"]
    railroad.reads("V.B occupied", "E.A occupied", "V.B clear", "E.A clear")
    assert railroad.told("a") == []

    railroad.reads("Q.B occupied", "R.A occupied", "Q.B clear", "R.A clear")

    assert railroad.told("a") == ["Y"]
    assert kept_for(railroad.dispatcher, "Z") == "a"
    railroad.reads("W.B occupied", "Y.A occupied")
    assert railroad.told("a") == ["Y", "Z"]


def test_with_the_track_open_a_long_train_runs_through_without_a_stop() -> None:
    """`a`, 1500 mm, wants D from W with nothing in its way. It is told into
    Y with Z kept, into Z before its nose reaches Y's far sensor, and into D
    before it reaches Z's."""
    railroad = Railroad(junction_then_short_block(), {"a": "W"}, {"a": 1500})
    railroad.wants("a", "W.B", "D.A")

    assert railroad.told("a") == ["Y"]
    assert kept_for(railroad.dispatcher, "Z") == "a"
    railroad.reads("W.B occupied", "Y.A occupied")
    assert railroad.told("a") == ["Y", "Z"]
    railroad.reads("Y.B occupied", "Z.A occupied")
    assert railroad.told("a") == ["Y", "Z", "D"]


def kept_by(railroad: Railroad, train: str) -> list[str]:
    """The pieces kept for `train`, tail first."""
    return [piece for piece, each in kept(railroad.dispatcher).items() if each == train]


def short_terminal() -> Layout:
    """W and P join U, which ends in V, a terminal track of 600 mm. S, the
    other terminal track, leads to P. The other blocks are 2000 mm."""
    blocks: dict[str, dict[str, int]] = {b: {"length": 2000} for b in "WSPU"}
    blocks["V"] = {"length": 600}
    return Layout.from_document(
        {
            "layout": "short-terminal",
            "blocks": blocks,
            "connections": {
                "c": {"transits": {"sp": ["S.B", "P.A"]}},
                "j": {"transits": {"wu": ["W.B", "U.A"], "pu": ["P.B", "U.A"]}},
                "k": {"transits": {"uv": ["U.B", "V.A"]}},
            },
        }
    )


def on_its_way_to_v(length: int) -> Railroad:
    """`a`, `length` long, runs from W to V and is told into V. `b` in S then
    asks for U by way of P."""
    railroad = Railroad(short_terminal(), {"a": "W", "b": "S"}, {"a": length, "b": 400})
    railroad.wants("a", "W.B", "V.A")
    railroad.reads("W.B occupied", "U.A occupied")
    assert railroad.told("a") == ["U", "V"]
    railroad.wants("b", "S.B", "U.A", "P.A")
    return railroad


def test_a_train_longer_than_its_destination_keeps_the_block_behind() -> None:
    """`a`, 1500 mm, is longer than V and takes U as well. `b` is not sent to
    U: it is refused `unsafe`, naming `a`. `a` arrives with its tail in U, and
    U stays kept for it."""
    railroad = on_its_way_to_v(1500)

    assert railroad.told("b") == []
    assert railroad.refusals("b")[-1] == (
        Refusal.UNSAFE,
        [{"resource": "U", "holder": "a"}],
    )

    railroad.reads("W.B clear", "U.B occupied", "V.A occupied", "U.A clear")
    railroad.reads("V.B occupied")

    assert railroad.completed() == ["a-1"]
    assert railroad.told("b") == []
    assert kept_by(railroad, "a") == ["U", "k.uv", "V"]


def test_a_train_that_fits_its_destination_keeps_that_block_alone() -> None:
    """`a`, 500 mm, fits V. `b` is sent on to P at once. Once `a`'s tail is
    in V, V is all that is kept for it."""
    railroad = on_its_way_to_v(500)

    assert railroad.told("b") == ["P"]

    railroad.reads("W.B clear", "U.B occupied", "V.A occupied", "U.A clear")
    railroad.reads("U.B clear", "V.B occupied", "V.A clear")

    assert railroad.completed() == ["a-1"]
    assert kept_by(railroad, "a") == ["V"]


def station_track() -> Layout:
    """A station track of S1 and S2, 600 mm each, between W and E, terminal
    tracks of 2000 mm."""
    blocks: dict[str, dict[str, int]] = {b: {"length": 2000} for b in ("W", "E")}
    blocks |= {b: {"length": 600} for b in ("S1", "S2")}
    return Layout.from_document(
        {
            "layout": "station-track",
            "blocks": blocks,
            "connections": {
                "w": {"transits": {"t": ["W.B", "S1.A"]}},
                "s": {"transits": {"t": ["S1.B", "S2.A"]}},
                "e": {"transits": {"t": ["S2.B", "E.A"]}},
            },
        }
    )


@pytest.mark.parametrize(
    ("start", "depart", "dest", "readings"),
    [
        (
            "W",
            "W.B",
            "S2.A",
            ("W.B occupied", "S1.A occupied", "W.B clear", "S1.B occupied")
            + ("S2.A occupied", "S1.A clear", "S2.B occupied"),
        ),
        (
            "E",
            "E.A",
            "S1.B",
            ("E.A occupied", "S2.B occupied", "E.A clear", "S2.A occupied")
            + ("S1.B occupied", "S2.B clear", "S1.A occupied"),
        ),
    ],
)
def test_a_long_train_sent_to_either_block_of_a_station_track_stands_on_both(
    start: str, depart: str, dest: str, readings: tuple[str, ...]
) -> None:
    """`a`, 1000 mm, sent to S2 by its end towards S1, or to S1 by its end
    towards S2, stands on both."""
    railroad = Railroad(station_track(), {"a": start}, {"a": 1000})
    railroad.wants("a", depart, dest)
    railroad.reads(*readings)

    assert railroad.completed() == ["a-1"]
    assert sorted(kept_by(railroad, "a")) == ["S1", "S2", "s.t"]


def test_a_long_train_keeps_three_blocks_ahead_where_two_short_ones_come_first() -> (
    None
):
    """`a`, 1500 mm, wants D from W over Y and X, 600 mm each, and Z. Each
    transit into and out of Y crosses another. It is told into Y with X and
    Z kept."""
    blocks: dict[str, dict[str, int]] = {b: {"length": 2000} for b in "WZDVEQR"}
    blocks |= {b: {"length": 600} for b in "YX"}
    layout = Layout.from_document(
        {
            "layout": "two-short-blocks",
            "blocks": blocks,
            "connections": {
                "j": {"transits": {"wy": ["W.B", "Y.A"], "ve": ["V.B", "E.A"]}},
                "k": {"transits": {"yx": ["Y.B", "X.A"], "qr": ["Q.B", "R.A"]}},
                "m": {"transits": {"xz": ["X.B", "Z.A"]}},
                "n": {"transits": {"zd": ["Z.B", "D.A"]}},
            },
        }
    )
    railroad = Railroad(layout, {"a": "W"}, {"a": 1500})
    railroad.wants("a", "W.B", "D.A")

    assert railroad.told("a") == ["Y"]
    assert kept_by(railroad, "a") == ["W", "j.wy", "Y", "k.yx", "X", "m.xz", "Z"]
