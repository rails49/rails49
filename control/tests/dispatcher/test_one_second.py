"""The search for a finishing order ends 1 s after the decision began, at the
bus.

The dispatcher is handed a stopwatch the test sets. When the time is up, a leg
that is not the next one of the kept order is refused `unsafe` with no
obstacles, and the train waits until a later decision has time. The trains
under way go on by the order kept.
"""

from bus.inventory import OFF, ON, Refusal

from tc49.bench.runner import Assembly, assemble_live
from tc49.lib.layout import Layout
from tc49.lib.roster import Roster
from tc49.lib.scenario import TrainSpec
from tests.dispatcher.test_stopping_places import REQUEST_WANTED, routes, wants
from tests.dispatcher.test_which_trains_start import completed, station_on_a_loop
from tests.harness import events, minted, power, press, stock, ticks, train
from tests.invariants import check
from tests.track_plans import dog_bone, single_line

PLACEMENT_WANTED = "tc49/dispatch/placement_wanted"


class Stopwatch:
    """A stopwatch the test sets: each look at it gives `step` seconds more
    than the one before. A step of 0 stands still; a step of 1 s has the time
    up at the first look of every decision."""

    def __init__(self) -> None:
        self.seconds = 0.0
        self.step = 0.0

    def __call__(self) -> float:
        self.seconds += self.step
        return self.seconds


def railroad(layout: Layout, stopwatch: Stopwatch, **at: str | None) -> Assembly:
    """`layout` with a train of 400 mm in each block of `at`, facing B, or off
    the layout where the block is None, under the invariants, its dispatcher
    on `stopwatch`."""
    assembly = assemble_live(
        layout,
        stock(**dict.fromkeys(at, 400)),
        {
            train: TrainSpec(block, "A-to-B")
            for train, block in at.items()
            if block is not None
        },
        stopwatch=stopwatch,
    )
    check(assembly)
    return assembly


def refusals(assembly: Assembly, train: str) -> list[tuple[str, list[object]]]:
    """Each refusal of `train`'s first request: its reason and obstacles."""
    rid = minted(assembly, train)
    return [
        (line["reason"], line["obstacles"])
        for line in events(assembly.trace, "grant_refused")
        if line["id"] == rid
    ]


def under_way_when_the_time_runs_out(stopwatch: Stopwatch) -> Assembly:
    """`a` in S1 asks for S2, on a loop through a station of four tracks,
    while the stopwatch stands: it is given its legs to L1 and L2. Then the
    time is up at every decision, and `b` in S3 asks for S4. `b` waits for
    `a`'s tail to leave L1 for three readings, refused for that."""
    assembly = railroad(station_on_a_loop(4), stopwatch, a="S1", b="S3")
    wants(assembly, "a", "S2.A")
    assert routes(assembly) == {"a": ["S1", "out.s1", "L1", "line.l", "L2"]}
    stopwatch.step = 1.0
    wants(assembly, "b", "S4.A")
    ticks(assembly, 3)
    return assembly


def test_with_the_time_up_a_waiting_train_waits_and_the_trains_under_way_arrive() -> (
    None
):
    """`b` stays waiting, refused `unsafe` with no obstacles once `a` is out
    of its way. `a` is given its last leg, the next one of the order kept,
    and arrives."""
    stopwatch = Stopwatch()
    assembly = under_way_when_the_time_runs_out(stopwatch)

    ticks(assembly, 60)

    assert completed(assembly) == {"a"}
    assert routes(assembly)["a"][-1] == "S2"
    assert "b" not in routes(assembly)
    said = refusals(assembly, "b")
    assert said[-1] == (Refusal.UNSAFE, [])
    assert all(
        obstacles == [] for reason, obstacles in said if reason == Refusal.UNSAFE
    )


def test_once_the_stopwatch_gives_time_the_next_reading_starts_the_train_that_waited() -> (
    None
):
    """The stopwatch stands again while `a` is under way: the reading that
    follows starts `b`."""
    stopwatch = Stopwatch()
    assembly = under_way_when_the_time_runs_out(stopwatch)
    assert refusals(assembly, "b")[-1] == (Refusal.UNSAFE, [])
    assert "b" not in routes(assembly)
    stopwatch.step = 0.0

    ticks(assembly, 1)

    assert routes(assembly)["b"][:3] == ["S3", "out.s3", "L1"]


def two_lines() -> Layout:
    """Station tracks S1 and S2, left by their end B onto either of the lines
    L1 and K1, which meet in L2, which comes back into each track by its end
    A."""
    return Layout.from_document(
        {
            "layout": "two-lines",
            "blocks": {b: {"length": 1000} for b in ("S1", "S2", "L1", "K1", "L2")},
            "connections": {
                "out": {
                    "transits": {
                        "s1l": ["S1.B", "L1.A"],
                        "s1k": ["S1.B", "K1.A"],
                        "s2l": ["S2.B", "L1.A"],
                        "s2k": ["S2.B", "K1.A"],
                    }
                },
                "join": {"transits": {"l": ["L1.B", "L2.A"], "k": ["K1.B", "L2.A"]}},
                "in": {"transits": {"s1": ["L2.B", "S1.A"], "s2": ["L2.B", "S2.A"]}},
            },
        }
    )


def test_an_order_a_placement_broke_is_looked_for_again_once_there_is_time() -> None:
    """`a` in S1 and `b` in S2 change places: they start together, `a` is
    given its legs by K1 to L2, and the order kept has `b` wait in L1 while
    `a` goes into S2. With the time up, `c` is placed in L1: the order kept
    no longer holds, and no other is found in the time. `a` and `b` are not
    left out of the order for that. Once the stopwatch stands, the next
    reading finds an order by K1, and both arrive."""
    stopwatch = Stopwatch()
    assembly = railroad(two_lines(), stopwatch, a="S1", b="S2", c=None)
    wants(assembly, "a", "S2.A")
    wants(assembly, "b", "S1.A")
    assert routes(assembly) == {"a": ["S1", "out.s1k", "K1", "join.k", "L2"]}
    stopwatch.step = 1.0

    press(assembly, PLACEMENT_WANTED, {"train": "c", "block": "L1"})

    placed = events(assembly.trace, "train_placed")[-1]
    assert (placed["train"], placed["block"]) == ("c", "L1")
    stopwatch.step = 0.0
    ticks(assembly, 40)

    assert completed(assembly) == {"a", "b"}
    assert routes(assembly)["b"][:3] == ["S2", "out.s2k", "K1"]


def one_track_too_few(trains: int, looks: int) -> list[tuple[str, list[object]]]:
    """`trains` trains in the tracks of a station each ask for the tracks of
    the next, one fewer than the trains, the last of them with a priority, so
    that it is tried first: there is no track for it. The stopwatch gives a
    second in `looks` looks. Every other train arrives. The refusals of the
    last one for the check."""
    names = [f"t{n}" for n in range(trains)]
    first, last = names[:-1], names[-1]
    stopwatch = Stopwatch()
    assembly = assemble_live(
        Layout.from_document(dog_bone(stations=2, tracks=trains, line=1).document({})),
        Roster("test", {t: train(400, 1 if t == last else None) for t in names}),
        {t: TrainSpec(f"s0_{n}", "A-to-B") for n, t in enumerate(names)},
        stopwatch=stopwatch,
    )
    check(assembly)
    for each in first:
        wants(assembly, each, *(f"s1_{n}.A" for n in range(trains - 1)))
    stopwatch.step = 1 / looks
    wants(assembly, last, *(f"s1_{n}.A" for n in range(trains - 1)))

    ticks(assembly, 40 * trains)

    assert completed(assembly) == set(first)
    return [each for each in refusals(assembly, last) if each[0] == Refusal.UNSAFE]


def test_the_time_ends_too_while_it_is_worked_out_whether_the_tracks_suffice() -> None:
    """Of 8 trains, whether the tracks suffice for those still to go takes more
    than 20 looks: the last train is refused with no obstacles."""
    assert one_track_too_few(trains=8, looks=20)[0] == (Refusal.UNSAFE, [])


def test_the_time_is_enough_to_work_out_whether_the_tracks_suffice() -> None:
    """For 12 trains it takes no more than 16,000 looks: each refusal names
    the trains in the way."""
    said = one_track_too_few(trains=12, looks=16_000)

    assert said and all(obstacles for _, obstacles in said)


def four_on_a_single_line(looks: int) -> Assembly:
    """Four trains on a single line with two passing stations, a second given
    in `looks` looks, and a request for each. No order covers all four; one
    covers `b`, `c` and `d`."""
    stopwatch = Stopwatch()
    assembly = assemble_live(
        Layout.from_document(single_line(passing=2, tracks=2, line=1).document({})),
        stock(a=400, b=400, c=400, d=400),
        {
            "a": TrainSpec("p1_0", "A-to-B"),
            "b": TrainSpec("l0_0", "A-to-B"),
            "c": TrainSpec("s0_0", "A-to-B"),
            "d": TrainSpec("l1_0", "B-to-A"),
        },
        stopwatch=stopwatch,
    )
    check(assembly)
    stopwatch.step = 1 / looks
    passing = ["p0_0.A", "p0_0.B", "p0_1.A", "p0_1.B"]
    for train_, dest, via in (
        ("a", ["l1_0.A", "p0_0.A", "p1_1.A"], []),
        ("b", passing, [["p0_0.A", "p0_0.B", "p0_1.B"]]),
        ("c", ["l2_0.B", "s1_1.A"], []),
        ("d", passing, [["p0_0.A"]]),
    ):
        press(assembly, REQUEST_WANTED, {"train": train_, "dest": dest, "via": via})
    return assembly


def test_a_search_that_found_nothing_leaves_the_time_to_the_ones_after_it() -> None:
    """To see that no order covers all four takes some 25,000 looks. With
    64,000 a pass, the pass that found it out goes on to the trains that can
    start."""
    assembly = four_on_a_single_line(looks=64_000)

    ticks(assembly, 100)

    assert completed(assembly) == {"b", "c", "d"}


def test_a_search_the_time_cut_off_goes_on_where_it_stopped() -> None:
    """With 8,000 looks a pass no pass sees that no order covers all four, and
    no train starts. The passes after it, one each time the power comes on,
    go on with the search, and the three start."""
    assembly = four_on_a_single_line(looks=8_000)
    assert routes(assembly) == {}

    for _ in range(8):
        press(assembly, *power(OFF))
        press(assembly, *power(ON))
    ticks(assembly, 100)

    assert completed(assembly) == {"b", "c", "d"}
