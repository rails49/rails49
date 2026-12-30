"""A train under way that no finishing order covers waits as if it had not
started, at the bus: it goes on together with the trains in its way, and by a
longer way when nothing moves otherwise.
"""

from tc49.lib.layout import Layout
from tests.dispatcher.test_stopping_places import (
    PLACEMENT_WANTED,
    railroad,
    routes,
    wants,
)
from tests.dispatcher.test_which_trains_start import (
    CANCEL_WANTED,
    completed,
    station_on_a_loop,
)
from tests.harness import events, minted, press, ticks


def one_way_loop() -> Layout:
    """Blocks R1 to R8 in a circle, each one-way."""
    return Layout.from_document(
        {
            "layout": "one-way-loop",
            "blocks": {
                f"R{n}": {"length": 1000, "one_way": "A-to-B"} for n in range(1, 9)
            },
            "connections": {
                f"c{n}": {"transits": {"t": [f"R{n}.B", f"R{n % 8 + 1}.A"]}}
                for n in range(1, 9)
            },
        }
    )


def test_two_trains_left_out_go_on_together_once_the_track_is_free() -> None:
    """`a` and `b` each run a lap of the loop. A person places `c` between
    them, so that neither can arrive, and takes it off again. Each of the two
    stands in the other's way, and both arrive."""
    assembly = railroad(one_way_loop(), a="R1", b="R5", c=None)
    wants(assembly, "a", "R1.A")
    wants(assembly, "b", "R5.A")
    press(assembly, PLACEMENT_WANTED, {"train": "c", "block": "R4"})
    ticks(assembly, 20)
    assert completed(assembly) == set()

    press(assembly, PLACEMENT_WANTED, {"train": "c", "block": None})
    ticks(assembly, 100)

    assert completed(assembly) == {"a", "b"}


def test_a_train_left_out_goes_on_together_with_one_that_waits() -> None:
    """`a` and `b` start together to change places, and `b`'s request is
    cancelled before it has moved: `a` runs to L2 and is left there, with `b`
    on the track it asks for. `b` asks again for the track `a` came from, and
    both arrive."""
    assembly = railroad(station_on_a_loop(), a="S1", b="S2")
    wants(assembly, "a", "S2.A")
    wants(assembly, "b", "S1.A")
    press(assembly, CANCEL_WANTED, {"id": minted(assembly, "b")})
    ticks(assembly, 20)
    assert routes(assembly) == {"a": ["S1", "out.s1", "L1", "line.l", "L2"]}

    wants(assembly, "b", "S1.A")
    ticks(assembly, 100)

    assert completed(assembly) == {"a", "b"}


def two_ways_round() -> Layout:
    """A terminal track W1, a line M1, a passing station of P1 and P2, a line
    M2, then R1 or, a block longer, Q1 and Q2, a line M3 and a terminal track
    E1. Apart from them T1 to T2, by U1 or, a block longer, V1 and V2."""
    return Layout.from_document(
        {
            "layout": "two-ways-round",
            "blocks": {
                block: {"length": 1000}
                for block in (
                    *("W1", "M1", "P1", "P2", "M2", "R1", "Q1", "Q2", "M3", "E1"),
                    *("T1", "U1", "V1", "V2", "T2"),
                )
            },
            "connections": {
                "west": {"transits": {"w": ["W1.B", "M1.A"]}},
                "pw": {"transits": {"p1": ["M1.B", "P1.A"], "p2": ["M1.B", "P2.A"]}},
                "pe": {"transits": {"p1": ["P1.B", "M2.A"], "p2": ["P2.B", "M2.A"]}},
                "rw": {"transits": {"r": ["M2.B", "R1.A"], "q": ["M2.B", "Q1.A"]}},
                "q": {"transits": {"q": ["Q1.B", "Q2.A"]}},
                "re": {"transits": {"r": ["R1.B", "M3.A"], "q": ["Q2.B", "M3.A"]}},
                "east": {"transits": {"e": ["M3.B", "E1.A"]}},
                "tw": {"transits": {"u": ["T1.B", "U1.A"], "v": ["T1.B", "V1.A"]}},
                "v": {"transits": {"v": ["V1.B", "V2.A"]}},
                "te": {"transits": {"u": ["U1.B", "T2.A"], "v": ["V2.B", "T2.A"]}},
            },
        }
    )


def test_a_train_left_out_takes_a_longer_way_when_nothing_moves_otherwise() -> None:
    """`a` runs from W1 to E1, and a person places `c` in R1 ahead of it.
    Nothing else moves: `a` goes round by Q1 and Q2 and arrives."""
    assembly = railroad(two_ways_round(), a="W1", c=None)
    wants(assembly, "a", "E1.A")
    press(assembly, PLACEMENT_WANTED, {"train": "c", "block": "R1"})

    ticks(assembly, 100)

    assert completed(assembly) == {"a"}
    assert "Q1" in routes(assembly)["a"]


def test_a_train_left_out_for_good_keeps_no_other_from_a_longer_way() -> None:
    """`a` runs from W1 to E1, and a person places `c` in R1 and `d` in Q1,
    so that `a` stands in the passing station for good. `b` in T1 asks for T2,
    with a train in U1: nothing moves, and it goes by V1 and V2."""
    assembly = railroad(two_ways_round(), a="W1", b="T1", e="U1", c=None, d=None)
    wants(assembly, "a", "E1.A")
    press(assembly, PLACEMENT_WANTED, {"train": "c", "block": "R1"})
    press(assembly, PLACEMENT_WANTED, {"train": "d", "block": "Q1"})
    ticks(assembly, 20)
    assert events(assembly.trace, "move_granted")[-1]["train"] == "a"

    wants(assembly, "b", "T2.A")
    ticks(assembly, 40)

    assert completed(assembly) == {"b"}
    assert "V1" in routes(assembly)["b"]
