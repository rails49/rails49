"""A train keeps the track it will stand on, at the bus.

It is told a move only once the track is kept up to where it next stands
across no transit that conflicts with another. A train longer than its via or
destination takes the block behind it as well.
"""

from bus.inventory import Refusal

from tc49.lib.layout import Layout
from tests.dispatcher.test_deadlock_check import Railroad
from tests.kept_track import kept_for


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
