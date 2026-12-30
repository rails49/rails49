"""A request always moves its train, at the bus (#2294).

A request that names the train's own block sends it round and back. Where no
way leads back, the request is rejected `unreachable`.
"""

from tc49.bench.runner import Assembly
from tc49.lib.layout import Layout
from tc49.lib.rejection import Reason
from tests.dispatcher.test_stopping_places import (
    passing_station,
    railroad,
    reversing_loop,
    routes,
    wants,
)
from tests.dispatcher.test_which_trains_start import completed
from tests.harness import events, ticks


def one_way_loop(blocks: int = 8) -> Layout:
    """A loop of `blocks` one-way blocks B1, B2, … run from A to B, each block
    B joined to the next block's A."""
    names = [f"B{n}" for n in range(1, blocks + 1)]
    return Layout.from_document(
        {
            "layout": "one-way-loop",
            "blocks": {b: {"length": 1000, "one_way": "A-to-B"} for b in names},
            "connections": {
                f"c{n}": {"transits": {"on": [f"{b}.B", f"{names[n % blocks]}.A"]}}
                for n, b in enumerate(names, 1)
            },
        }
    )


def moving(assembly: Assembly) -> int:
    """The most trains told a move at one time: told and not yet arrived."""
    most, told = 0, set[str]()
    for line in events(assembly.trace):
        if line["event"] == "move":
            told.add(line["train"])
        elif line["event"] == "move_ended":
            told.discard(line["train"])
        most = max(most, len(told))
    return most


def test_five_trains_on_a_one_way_loop_of_eight_blocks_each_run_a_lap() -> None:
    """Trains in B1, B2, B4, B5 and B7 each ask for their own block. All
    start, move up one behind the other, and arrive each in its own block."""
    at = {"a": "B1", "b": "B2", "c": "B4", "d": "B5", "e": "B7"}
    assembly = railroad(one_way_loop(), **at)
    for train, block in at.items():
        wants(assembly, train, f"{block}.A")

    ticks(assembly, 400)

    assert completed(assembly) == set(at)
    route = routes(assembly)
    assert {train: route[train][-1] for train in at} == at
    assert all(len(route[train]) == 17 for train in at)
    assert moving(assembly) > 1


def test_a_train_asking_for_its_own_block_among_others_takes_the_nearest() -> None:
    """`a` in B1 asks for B1 or B5. B5 is four blocks on, B1 a lap of eight:
    it goes to B5."""
    assembly = railroad(one_way_loop(), a="B1")
    wants(assembly, "a", "B1.A", "B5.A")

    ticks(assembly, 60)

    assert completed(assembly) == {"a"}
    assert routes(assembly)["a"][-1] == "B5"


def test_a_train_out_of_a_reversing_loop_comes_back_into_its_block_by_the_end_it_left_by() -> (
    None
):
    """`a` in T1 leaves by T1.B and asks for T1 by that end. It runs through
    L, round the loop either way, back through L and into T1 by T1.B."""
    assembly = railroad(reversing_loop(), a="T1")
    wants(assembly, "a", "T1.B")

    ticks(assembly, 40)

    route = routes(assembly)["a"]
    assert route[:3] == ["T1", "west.t1", "L"]
    assert route[3:6] in (["loop.ra", "R", "loop.rb"], ["loop.rb", "R", "loop.ra"])
    assert route[6:] == ["L", "west.t1", "T1"]
    assert completed(assembly) == {"a"}


def test_a_train_in_a_terminal_block_with_no_loop_beyond_is_rejected() -> None:
    """`a` in W1 of a single line with no loop asks for W1: no way leads
    back, and the request is rejected `unreachable`. Nothing moves."""
    assembly = railroad(passing_station(), a="W1")
    wants(assembly, "a", "W1.B")

    ticks(assembly, 10)

    [rejected] = events(assembly.trace, "request_rejected")
    assert rejected["reason"] == Reason.UNREACHABLE
    assert events(assembly.trace, "move") == []


def test_an_own_block_with_no_way_back_is_pruned_and_the_other_ends_kept() -> None:
    """`a` in W1 asks for W1 or E1. W1 is pruned `unreachable`, and `a` runs
    to E1."""
    assembly = railroad(passing_station(), a="W1")
    wants(assembly, "a", "W1.B", "E1.A")

    ticks(assembly, 40)

    [admitted] = events(assembly.trace, "request_admitted")
    assert admitted["dest"] == ["E1.A"]
    assert admitted["pruned"] == [{"end": "W1.B", "reason": Reason.UNREACHABLE}]
    assert completed(assembly) == {"a"}
    assert routes(assembly)["a"][-1] == "E1"
