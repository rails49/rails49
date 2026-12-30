"""The rules' module, each transition called directly. The railroad is a
line of blocks U, X, Y and Z, each joined to the next by one transit."""

import pytest

from tc49.dispatcher.rules import (
    Align,
    Chain,
    Disputed,
    Join,
    Kept,
    MoveEnded,
    Opened,
    Pictured,
    Placed,
    Refused,
    Removed,
    Result,
    Route,
    Table,
    Told,
    WithdrawWanted,
    asking_back,
    aspects,
    broken,
    cancelling,
    claimed_transits,
    completing,
    disputed,
    extending,
    faced,
    free,
    granting,
    in_order,
    joined,
    joining,
    keeping,
    launching,
    marking,
    moving,
    not_reporting,
    picture,
    placing,
    reaching,
    reading,
    reads_occupied,
    removing,
    restarting,
    set_listed,
    telling,
    turning,
    withdrawing,
)
from tc49.lib.layout import Layout

UX, XY, YZ = "ux.t", "xy.t", "yz.t"


def line() -> Layout:
    return Layout.from_document(
        {
            "layout": "line",
            "blocks": {b: {"length": 1000} for b in "UXYZ"},
            "connections": {
                "ux": {"transits": {"t": ["U.B", "X.A"]}},
                "xy": {"transits": {"t": ["X.B", "Y.A"]}},
                "yz": {"transits": {"t": ["Y.B", "Z.A"]}},
            },
        }
    )


def empty() -> Table:
    return Table(line())


def test_a_placement_keeps_the_named_block() -> None:
    table, results = placing(empty(), "t", "X")

    assert results == [Placed("t", "X")]
    assert table.chains["t"].pieces == ("X",)
    assert table.chains["t"].told == 1


def placed(block: str = "X") -> Table:
    return placing(empty(), "t", block)[0]


def test_a_placement_runs_the_way_its_facing_points() -> None:
    """Rule 8 and KeptTrack.tla's `Place`: `t` placed in X facing B-to-A
    keeps X with its sensors in that order. X.B reads `occupied` under the
    train, then X.A shows its nose, and nothing is disputed."""
    table, _ = placing(empty(), "t", "X", "X.B-to-A")
    _, each = read(table, "X.B occupied", "X.A occupied")

    assert table.chains["t"].sensors == ("X.B", "X.A")
    assert each == [[], []]


def test_a_facing_row_turns_a_placed_train_nothing_was_shown_of() -> None:
    """The scheduler's facing comes after the placement: a placed train
    nothing was shown of runs the way it says."""
    table, results = faced(placed(), "t", "X.B-to-A")
    _, each = read(table, "X.B occupied", "X.A occupied")

    assert results == []
    assert table.chains["t"].sensors == ("X.B", "X.A")
    assert each == [[], []]


def test_a_facing_row_leaves_a_train_whose_nose_was_shown() -> None:
    table, _ = read(placed(), "X.B occupied")
    turned, _ = faced(table, "t", "X.B-to-A")

    assert turned == table


def test_a_piece_is_kept_at_the_head_of_the_train_s_track() -> None:
    table, results = keeping(placed(), "t", XY)
    table, more = keeping(table, "t", "Y")

    assert results + more == [Kept("t", (XY,)), Align("t", XY), Kept("t", ("Y",))]
    assert table.chains["t"].pieces == ("X", XY, "Y")
    assert table.chains["t"].sensors == ("X.A", "X.B", "Y.A", "Y.B")


def test_the_first_piece_kept_turns_a_placed_block_the_way_the_train_runs() -> None:
    table, _ = keeping(placed(), "t", UX)

    assert table.chains["t"].pieces == ("X", UX)
    assert table.chains["t"].sensors == ("X.B", "X.A", "U.B")


def test_a_placed_block_turned_by_its_first_piece_voids_what_was_shown() -> None:
    """Rule 15: `t` placed in X facing B-to-A, its nose shown at X.A, keeps
    XY, which leaves by X.B. The block turns as at a reversal: nothing is
    shown of the nose, and X.A, still `occupied`, is no dispute."""
    table, _ = read(placing(empty(), "t", "X", "X.B-to-A")[0], "X.A occupied")
    table, results = keeping(table, "t", XY)

    assert results == [Kept("t", (XY,)), Align("t", XY)]
    chain = table.chains["t"]
    assert chain.sensors == ("X.A", "X.B", "Y.A")
    assert (chain.reached, chain.void, chain.beyond) == (0, True, False)


def test_a_piece_that_does_not_join_the_head_is_not_kept() -> None:
    table, _ = keeping(placed(), "t", XY)

    with pytest.raises(ValueError):
        keeping(table, "t", UX)
    with pytest.raises(ValueError):
        keeping(table, "t", "Z")


def kept_to_y() -> Table:
    """`t` placed in X, with the transit to Y and Y kept ahead."""
    table, _ = keeping(placed(), "t", XY)
    return keeping(table, "t", "Y")[0]


def test_a_placement_in_another_block_opens_everything_else_kept() -> None:
    table, results = placing(kept_to_y(), "t", "Z")

    assert results == [Opened("t", ("X", XY, "Y")), Placed("t", "Z")]
    assert table.chains["t"].pieces == ("Z",)


def test_a_placement_in_a_block_kept_for_the_train_opens_the_rest() -> None:
    _, results = placing(kept_to_y(), "t", "Y")

    assert results == [Opened("t", ("X", XY)), Placed("t", "Y")]


def test_a_removal_opens_everything_kept_for_the_train() -> None:
    table, results = removing(kept_to_y(), "t")

    assert results == [Opened("t", ("X", XY, "Y")), Removed("t")]
    assert "t" not in table.chains


def kept(table: Table, *pieces: str) -> Table:
    for piece in pieces:
        table, _ = keeping(table, "t", piece)
    return table


def clear(table: Table) -> Table:
    """Every sensor of the line read `clear`."""
    for sensor in [f"{block}.{end}" for block in "UXYZ" for end in "AB"]:
        table, _ = reading(table, sensor, False)
    return table


def test_a_train_is_told_onto_its_kept_track_up_to_a_piece() -> None:
    table, results = telling(clear(kept_to_y()), "t", "Y")

    assert results == []
    assert table.chains["t"].told == 3


def test_a_train_is_not_told_onto_a_piece_not_kept_for_it() -> None:
    with pytest.raises(ValueError):
        telling(kept_to_y(), "t", "Z")


def test_a_cancel_opens_at_once_the_pieces_the_train_was_not_told_onto() -> None:
    table, _ = telling(clear(kept(kept_to_y(), YZ, "Z")), "t", "Y")

    table, results = cancelling(table, "t")

    assert results == [WithdrawWanted("t", XY, "Y"), Opened("t", (YZ, "Z"))]
    assert table.chains["t"].pieces == ("X", XY, "Y")
    assert table.chains["t"].sensors == ("X.A", "X.B", "Y.A", "Y.B")


def test_a_cancel_opens_nothing_the_train_was_told_onto() -> None:
    table, _ = telling(clear(kept_to_y()), "t", "Y")

    after, results = cancelling(table, "t")

    assert results == [WithdrawWanted("t", XY, "Y")]
    assert after.chains["t"].pieces == ("X", XY, "Y")


def read(table: Table, *readings: str) -> tuple[Table, list[list[object]]]:
    """Each reading `<sensor> occupied` or `<sensor> clear` in turn, and the
    results of each."""
    each: list[list[object]] = []
    for line in readings:
        sensor, level = line.split()
        table, results = reading(table, sensor, level == "occupied")
        each.append(list(results))
    return table, each


def test_a_reading_is_recorded_and_its_repeat_changes_nothing() -> None:
    table, _ = reading(placed(), "X.B", True)

    assert table.readings == {"X.B": True}
    assert reading(table, "X.B", True) == (table, [])


def told_to_y() -> Table:
    """`t` placed in X between its two `clear` sensors, and told into Y."""
    table, _ = read(kept_to_y(), "X.A clear", "X.B clear", "Y.A clear", "Y.B clear")
    return telling(table, "t", "Y")[0]


def test_the_block_behind_opens_at_its_exit_sensor_s_clear_with_the_nose_ahead() -> (
    None
):
    """Rules 9, 11 and 13."""
    table, each = read(told_to_y(), "X.B occupied", "Y.A occupied", "X.B clear")

    assert each == [[], [], [Opened("t", ("X",))]]
    assert table.chains["t"].pieces == (XY, "Y")


def test_the_transit_behind_opens_at_the_entry_sensor_s_own_clear() -> None:
    """Rules 12 and 13: a train shorter than the transit, its nose shown at
    the entry sensor and at no sensor further on. The move ends with the
    whole train shown beyond the entry sensor."""
    _, each = read(
        told_to_y(), "X.B occupied", "X.B clear", "Y.A occupied", "Y.A clear"
    )

    assert each == [[], [], [Opened("t", ("X",))], [Opened("t", (XY,)), MoveEnded("t")]]


def test_a_far_sensor_s_own_clear_shows_nothing() -> None:
    """Rule 12, second sentence: the nose shown at X.B, X's far sensor, and
    X.B reading `clear` again with the nose shown nowhere further on."""
    table, each = read(told_to_y(), "X.B occupied", "X.B clear")

    assert each == [[], []]
    assert table.chains["t"].pieces == ("X", XY, "Y")


def test_a_reading_ahead_of_the_nose_out_of_order_disputes_its_block() -> None:
    """Rules 9 and 20: the nose shown at X.B, something on Y.B shows no nose,
    and no train explains it, until it reads `clear`."""
    table, each = read(told_to_y(), "X.B occupied", "Y.B occupied", "Y.B clear")

    assert each == [[], [Disputed(frozenset({"Y"}))], [Disputed(frozenset())]]
    assert table.chains["t"].sensors[table.chains["t"].reached] == "X.B"


def test_nothing_shown_of_the_nose_every_reading_on_the_told_track_is_explained() -> (
    None
):
    """Rules 9 and 20: just told, something on Y.A shows no nose."""
    table, each = read(told_to_y(), "Y.A occupied")

    assert each == [[]]
    assert table.chains["t"].void


def test_a_reading_on_a_sensor_no_train_keeps_disputes_its_block() -> None:
    _, each = read(placed(), "Z.B occupied")

    assert each == [[Disputed(frozenset({"Z"}))]]


def test_a_placed_train_explains_both_sensors_of_its_block() -> None:
    _, each = read(placed(), "X.A occupied", "X.B occupied")

    assert each == [[], []]


def test_a_reading_where_the_nose_was_last_shown_is_explained() -> None:
    """A train stopped at X.B, its far sensor, that reads `clear` under it
    and `occupied` again."""
    _, each = read(told_to_y(), "X.B occupied", "X.B clear", "X.B occupied")

    assert each == [[], [], []]


def test_a_reading_on_a_sensor_the_whole_train_was_shown_beyond_is_unexplained() -> (
    None
):
    """Rules 11 and 20: X.A read `clear` with the nose shown at X.B, so the
    whole train is beyond X.A."""
    _, each = read(told_to_y(), "X.B occupied", "X.A occupied")

    assert each == [[], [Disputed(frozenset({"X"}))]]


def test_a_removal_with_stock_on_a_sensor_disputes_its_block_at_once() -> None:
    table, _ = read(kept_to_y(), "X.B occupied")

    table, results = removing(table, "t")

    assert results == [
        Opened("t", ("X", XY, "Y")),
        Removed("t"),
        Disputed(frozenset({"X"})),
    ]


def test_a_placement_in_a_disputed_block_ends_its_dispute() -> None:
    table, _ = read(empty(), "Z.B occupied")

    _, results = placing(table, "t", "Z")

    assert results == [Placed("t", "Z"), Disputed(frozenset())]


def test_the_first_telling_after_a_placement_takes_the_occupied_run_as_under() -> None:
    """Rules 15 and 16: `t` placed in Y over both its sensors, its end out on
    the transit to X. Y.A counts as under the train, and the nose is due next
    at X.B, after Y.A has read `clear`."""
    table, _ = read(empty(), "X.A clear", "X.B clear", "Y.A occupied", "Y.B occupied")
    table = kept(placing(table, "t", "Y")[0], XY, "X")
    table, _ = telling(table, "t", "X")

    _, each = read(table, "Y.B clear", "Y.A clear", "X.B occupied")

    assert each == [[], [], [Opened("t", ("Y",))]]


def test_a_reversal_turns_the_track_and_voids_what_was_shown_of_the_nose() -> None:
    """Rules 15 and 16: `t` ran into Y and stands across Y.A, X opened behind
    it. Turned, Y.B is behind its new tail and Y.A is under it."""
    table, _ = read(
        told_to_y(), "X.B occupied", "Y.A occupied", "X.B clear", "Y.B occupied"
    )

    table, results = turning(table, "t")

    chain = table.chains["t"]
    assert results == []
    assert (chain.pieces, chain.sensors) == (("Y", XY), ("Y.B", "Y.A", "X.B"))
    assert (chain.reached, chain.void, chain.under) == (0, True, {"Y.A"})


def test_a_reversing_train_s_block_opens_at_the_clear_of_the_sensor_it_leaves_by() -> (
    None
):
    """Rules 9, 11, 12 and 13 after a reversal, difference 2."""
    table, _ = read(
        told_to_y(), "X.B occupied", "Y.A occupied", "X.B clear", "Y.B occupied"
    )
    table, _ = turning(table, "t")
    table, _ = telling(kept(table, "X"), "t", "X")

    _, each = read(table, "Y.B clear", "X.B occupied", "Y.A clear", "X.B clear")

    assert each == [[], [], [Opened("t", ("Y",))], [Opened("t", (XY,)), MoveEnded("t")]]


def test_while_the_nose_is_void_every_occupied_sensor_on_the_told_track_is_explained() -> (
    None
):
    """Rule 20: `t` ran wholly into Y and was told to reverse. A reading in
    Z, of `u`, shows the whole of `t` beyond Y.B, behind its new tail. Y.B
    then reads `occupied`: explained while the nose is void, unexplained
    again from the reading that shows the nose at Y.A."""
    table, _ = read(clear(empty()), "Z.B occupied")
    table, _ = placing(table, "u", "Z")
    table, _ = placing(table, "t", "X")
    table, _ = telling(kept(table, XY, "Y"), "t", "Y")
    table, _ = read(table, "X.B occupied", "Y.A occupied", "X.B clear", "Y.A clear")
    table, _ = turning(table, "t")
    table, _ = read(table, "Z.B clear")
    assert table.chains["t"].beyond

    table, while_void = read(table, "Y.B occupied")
    table, _ = telling(kept(table, XY, "X"), "t", "X")
    _, nose_shown = read(table, "Y.A occupied")

    assert while_void == [[]]
    assert nose_shown == [[Disputed(frozenset({"Y"}))]]


def test_a_piece_kept_for_another_train_is_not_kept() -> None:
    """Rule 1."""
    table, _ = placing(kept(placed(), XY), "u", "Y")

    after, results = keeping(table, "t", "Y")

    assert results == [Refused("t", "held", [{"resource": "Y", "holder": "u"}])]
    assert after == table


def oval() -> Layout:
    """W and X in a loop. `j.a` runs W.B to X.A and `j.b` X.B to W.A, through
    one connection, so they conflict."""
    return Layout.from_document(
        {
            "layout": "oval",
            "blocks": {b: {"length": 1000} for b in "WX"},
            "connections": {
                "j": {"transits": {"a": ["W.B", "X.A"], "b": ["X.B", "W.A"]}}
            },
        }
    )


def test_a_transit_that_conflicts_with_one_kept_for_the_train_is_not_kept() -> None:
    """Rule 1 for the train's own track: its tail is on `j.a`."""
    table, _ = placing(Table(oval()), "t", "W")
    table, _ = keeping(table, "t", "j.a")
    table, _ = keeping(table, "t", "X")

    _, results = keeping(table, "t", "j.b")

    assert results == [
        Refused("t", "transit_conflict", [{"resource": "j.a", "holder": ""}])
    ]


def test_a_route_back_over_a_transit_that_conflicts_with_the_one_kept_ahead_is_refused() -> (
    None
):
    """Rule 1 for the train's own track: `t` ran from U over `p.u` into S,
    stands with its nose at S.A and its tail on S.B, and `p.u` stays kept.
    Turned for a route back out over `p.d`, `p.u` is kept ahead of it."""
    points = Layout.from_document(
        {
            "layout": "points",
            "blocks": {b: {"length": 1000} for b in ("S", "U", "D")},
            "connections": {
                "p": {"transits": {"u": ["S.B", "U.A"], "d": ["S.B", "D.A"]}}
            },
        }
    )
    table = Table(points)
    for sensor in ("S.A", "S.B", "U.A", "U.B", "D.A", "D.B"):
        table, _ = reading(table, sensor, False)
    table, _ = set_listed(placing(table, "t", "U")[0], frozenset({"p.u"}))
    table, _ = launching(table, "t", "r1", Route(("U", "S"), ("p.u",)), whole=True)
    table, _ = granting(table, "t")
    table, _ = read(table, "U.A occupied", "S.B occupied", "U.A clear", "S.A occupied")
    table, _ = completing(table, "t")
    table, _ = launching(table, "t", "r2", Route(("S", "D"), ("p.d",)), whole=True)

    _, results = granting(table, "t")

    assert results == [
        Refused("t", "transit_conflict", [{"resource": "p.u", "holder": ""}])
    ]


def test_a_transit_that_conflicts_with_another_train_s_is_not_kept() -> None:
    """Rule 1."""
    table, _ = placing(Table(oval()), "t", "W")
    table, _ = placing(table, "u", "X")
    table, _ = keeping(table, "u", "j.b")

    _, results = keeping(table, "t", "j.a")

    assert results == [
        Refused("t", "transit_conflict", [{"resource": "j.b", "holder": "u"}])
    ]


def test_a_train_is_not_told_into_a_block_unless_both_its_sensors_read_clear() -> None:
    """Rule 4: something stands on Y.B."""
    table, _ = read(kept_to_y(), "X.A clear", "X.B clear", "Y.A clear", "Y.B occupied")

    after, results = telling(table, "t", "Y")

    assert results == [Refused("t", "held", [{"resource": "Y", "holder": ""}])]
    assert after == table


def in_y_with_stock_on_y_b() -> Table:
    """`t` ran wholly into Y, its nose shown at Y.A and no further, with
    something on Y.B since before its nose came in. Y.B is unexplained."""
    table, _ = read(
        told_to_y(),
        "X.B occupied",
        "Y.B occupied",
        "Y.A occupied",
        "X.B clear",
        "Y.A clear",
    )
    table = kept(table, YZ, "Z")
    return read(table, "Z.A clear", "Z.B clear")[0]


def test_no_move_is_told_while_the_train_s_block_has_an_unexplained_reading() -> None:
    """Rule 5: Y.B, ahead of the train."""
    table = in_y_with_stock_on_y_b()

    after, results = telling(table, "t", "Z")

    assert results == [Refused("t", "held", [{"resource": "Y", "holder": ""}])]
    assert after == table


def in_y() -> Table:
    """`t` ran from X into Y and stands with its nose at Y.B, X and the
    transit open behind it, Z and the transit to it kept ahead, Z `clear`."""
    table, _ = read(
        told_to_y(),
        "X.B occupied",
        "Y.A occupied",
        "X.B clear",
        "Y.A clear",
        "Y.B occupied",
    )
    table = kept(table, YZ, "Z")
    return read(table, "Z.A clear", "Z.B clear")[0]


def test_a_reading_on_a_block_kept_and_not_told_shows_no_nose_and_opens_nothing() -> (
    None
):
    """Rules 9 and 20: `t` stands at Y.B, Z kept and not told. Something on
    Z.A shows no nose and disputes Z. Y.B's `clear` under the nose opens
    nothing, and the dispute ends when Z.A reads `clear`."""
    table, each = read(in_y(), "Z.A occupied", "Y.B clear", "Z.A clear")

    assert each == [[Disputed(frozenset({"Z"}))], [], [Disputed(frozenset())]]
    assert table.chains["t"].pieces == ("Y", YZ, "Z")
    assert table.chains["t"].sensors[table.chains["t"].reached] == "Y.B"


def test_a_void_nose_explains_no_reading_on_a_block_kept_and_not_told() -> None:
    """Rule 20: just told into Y, nothing shown of the nose, Z kept and not
    told. Something on Z.A disputes Z."""
    table = read(kept(told_to_y(), YZ, "Z"), "Z.A clear", "Z.B clear")[0]

    _, each = read(table, "Z.A occupied")

    assert each == [[Disputed(frozenset({"Z"}))]]


@pytest.mark.parametrize("sensor", ["Y.A", "Y.B"])
def test_no_move_is_told_while_a_sensor_of_the_train_s_block_is_unknown(
    sensor: str,
) -> None:
    """Rule 5: Y.A behind the train, Y.B ahead of it."""
    table, _ = not_reporting(in_y(), frozenset({sensor}))

    after, results = telling(table, "t", "Z")

    assert results == [Refused("t", "held", [{"resource": "Y", "holder": ""}])]
    assert after == table


@pytest.mark.parametrize(
    "unknown, occupied",
    [(("Z.B",), ("X.B",)), ((), ("X.B", "Z.B"))],
)
def test_no_move_is_told_while_a_block_kept_beyond_it_is_out_of_use_or_disputed(
    unknown: tuple[str, ...], occupied: tuple[str, ...]
) -> None:
    """Rule 5: `t` in X, its nose shown at X.B, with Y and Z kept ahead.
    Z.B is `unknown`, or reads `occupied` ahead of the nose. The move into
    Y is refused, naming X."""
    table, _ = not_reporting(clear(kept(kept_to_y(), YZ, "Z")), frozenset(unknown))
    table, _ = read(table, *(f"{sensor} occupied" for sensor in occupied))

    after, results = telling(table, "t", "Y")

    assert results == [Refused("t", "held", [{"resource": "X", "holder": ""}])]
    assert after == table


def test_a_move_ends_when_the_nose_is_shown_at_the_far_sensor() -> None:
    _, each = read(
        told_to_y(), "X.B occupied", "Y.A occupied", "X.B clear", "Y.B occupied"
    )

    assert each == [[], [], [Opened("t", ("X",))], [MoveEnded("t")]]


def test_a_train_is_not_told_to_reverse_while_a_told_move_has_not_ended() -> None:
    """Rule 14."""
    table, _ = read(told_to_y(), "X.B occupied")

    after, results = turning(table, "t")

    assert results == [Refused("t", "held", [{"resource": "Y", "holder": ""}])]
    assert after == table


def test_a_train_is_not_told_to_reverse_while_a_sensor_of_its_block_is_unknown() -> (
    None
):
    """Rule 5, at a reversal: Y.A, behind the train."""
    table, _ = read(
        told_to_y(), "X.B occupied", "Y.A occupied", "X.B clear", "Y.B occupied"
    )
    table, _ = not_reporting(table, frozenset({"Y.A"}))

    after, results = turning(table, "t")

    assert results == [Refused("t", "held", [{"resource": "Y", "holder": ""}])]
    assert after == table


def to_z() -> Route:
    return Route(("X", "Y", "Z"), (XY, YZ))


def test_a_move_is_kept_and_aligned_and_told_once_its_transit_is_set() -> None:
    """Rules 1, 2 and 3."""
    table, _ = launching(clear(placed()), "t", "r1", to_z(), whole=True)
    table, kept = granting(table, "t")
    table, waits = granting(table, "t")
    table, _ = set_listed(table, frozenset({XY}))

    table, told = granting(table, "t")

    assert kept == [Kept("t", (XY, "Y")), Align("t", XY)]
    assert waits == []
    assert told == [Told("t", "r1", XY, "Y", "caution", False)]
    assert table.chains["t"].told == 3


def test_one_request_from_its_launch_to_its_end_by_arrival() -> None:
    """Every piece is kept before the train is told onto it, every transit
    is aligned before the telling over it, and each piece opens at the
    reading rule 13 names."""
    table, _ = set_listed(clear(placed()), frozenset({XY, YZ}))
    table, launched = launching(table, "t", "r1", to_z(), whole=True)
    steps: list[tuple[str, list[object]]] = [("launch", list(launched))]

    def step(name: str, result: tuple[Table, list[Result]]) -> Table:
        steps.append((name, list(result[1])))
        return result[0]

    table = step("grant", granting(table, "t"))
    table = step("X.B occupied", reading(table, "X.B", True))
    table = step("Y.A occupied", reading(table, "Y.A", True))
    table = step("reach", reaching(table, "t"))
    table = step("X.B clear", reading(table, "X.B", False))
    table = step("grant", granting(table, "t"))
    table = step("Y.A clear", reading(table, "Y.A", False))
    table = step("Y.B occupied", reading(table, "Y.B", True))
    table = step("Z.A occupied", reading(table, "Z.A", True))
    table = step("Y.B clear", reading(table, "Y.B", False))
    table = step("Z.A clear", reading(table, "Z.A", False))
    table = step("end", completing(table, "t"))

    assert steps == [
        ("launch", []),
        (
            "grant",
            [
                Kept("t", (XY, "Y")),
                Align("t", XY),
                Told("t", "r1", XY, "Y", "caution", False),
            ],
        ),
        ("X.B occupied", []),
        ("Y.A occupied", []),
        ("reach", [Kept("t", (YZ, "Z")), Align("t", YZ)]),
        ("X.B clear", [Opened("t", ("X",))]),
        ("grant", [Told("t", "r1", YZ, "Z", "caution", True)]),
        ("Y.A clear", [Opened("t", (XY,))]),
        ("Y.B occupied", []),
        ("Z.A occupied", []),
        ("Y.B clear", [Opened("t", ("Y",))]),
        ("Z.A clear", [Opened("t", (YZ,)), MoveEnded("t")]),
        ("end", []),
    ]
    assert table.chains["t"].pieces == ("Z",)
    assert table.chains["t"].active is None
    assert table.chains["t"].departure == "Z.A"  # Z is a terminal block


def first_stretch() -> Table:
    """`t` in X on request r1, whose route so far ends in Y and goes on from
    there. Both transits are set."""
    table, _ = set_listed(clear(placed()), frozenset({XY, YZ}))
    return launching(table, "t", "r1", Route(("X", "Y"), (XY,)), whole=False)[0]


def test_a_request_does_not_end_where_its_route_so_far_ends() -> None:
    """The move into Y is not the last, and `t` at rest there with its move
    ended is not at the end of its request."""
    table, told = granting(first_stretch(), "t")
    table, each = read(
        table, "X.B occupied", "Y.A occupied", "X.B clear", "Y.A clear", "Y.B occupied"
    )

    assert told[-1] == Told("t", "r1", XY, "Y", "caution", False)
    assert each[3] == [Opened("t", (XY,)), MoveEnded("t")]
    with pytest.raises(ValueError):
        completing(table, "t")


def test_a_route_grows_with_the_train_at_rest_at_its_end() -> None:
    """`t` stands in Y, its move ended, and is given the rest of its route.
    The move into Z is the last, and the request completes in Z."""
    table, _ = granting(first_stretch(), "t")
    table, _ = read(
        table, "X.B occupied", "Y.A occupied", "X.B clear", "Y.A clear", "Y.B occupied"
    )

    table, grown = extending(table, "t", Route(("Y", "Z"), (YZ,)), whole=True)
    table, told = granting(table, "t")
    with pytest.raises(ValueError):
        completing(table, "t")
    table, _ = read(table, "Z.A occupied", "Y.B clear", "Z.A clear")
    table, _ = completing(table, "t")

    assert grown == []
    assert told == [
        Kept("t", (YZ, "Z")),
        Align("t", YZ),
        Told("t", "r1", YZ, "Z", "caution", True),
    ]
    assert table.chains["t"].pieces == ("Z",)
    assert table.chains["t"].active is None


def test_a_route_grows_while_its_last_move_runs() -> None:
    """`t` runs from U to Z, and each stretch after the first is given while
    the move before it runs. The next block is kept at once, so the signal
    shows `clear`. Only the move into Z is the last, and the request
    completes only there."""
    table, _ = set_listed(clear(placed("U")), frozenset({UX, XY, YZ}))
    table, _ = launching(table, "t", "r1", Route(("U", "X"), (UX,)), whole=False)
    told: list[object] = []

    def tell(table: Table) -> Table:
        table, results = granting(table, "t")
        told.extend(each for each in results if isinstance(each, Told))
        return table

    table, _ = read(tell(table), "U.B occupied")
    table, _ = extending(table, "t", Route(("X", "Y"), (XY,)), whole=False)
    table, ahead = reaching(table, "t")
    signal = aspects(table, "on", frozenset())["U.B"]
    table, _ = read(table, "X.A occupied", "U.B clear", "X.A clear")
    table, _ = read(tell(table), "X.B occupied")
    table, _ = extending(table, "t", Route(("Y", "Z"), (YZ,)), whole=True)
    table, _ = read(table, "Y.A occupied", "X.B clear", "Y.A clear")
    with pytest.raises(ValueError):
        completing(table, "t")
    table, _ = read(tell(table), "Y.B occupied", "Z.A occupied", "Y.B clear")
    table, _ = read(table, "Z.A clear")
    table, _ = completing(table, "t")

    assert ahead == [Kept("t", (XY, "Y")), Align("t", XY)]
    assert signal == "clear"
    assert told == [
        Told("t", "r1", UX, "X", "caution", False),
        Told("t", "r1", XY, "Y", "caution", False),
        Told("t", "r1", YZ, "Z", "caution", True),
    ]
    assert table.chains["t"].active is None


def test_the_end_a_train_leaves_by_is_settled_again_as_its_route_grows() -> None:
    """Y is left by Y.B, and Z, a terminal block, by Z.A."""
    table, _ = granting(first_stretch(), "t")
    grown, _ = extending(table, "t", Route(("Y", "Z"), (YZ,)), whole=True)

    assert table.chains["t"].departure == "Y.B"
    assert grown.chains["t"].departure == "Z.A"


def test_a_route_grows_only_under_way_not_yet_whole_and_from_its_end() -> None:
    on_to_z = Route(("Y", "Z"), (YZ,))
    whole, _ = extending(first_stretch(), "t", on_to_z, whole=True)

    with pytest.raises(ValueError, match="no request under way"):
        extending(placed("Y"), "t", on_to_z, whole=True)
    with pytest.raises(ValueError, match="whole"):
        extending(whole, "t", Route(("Z", "Y"), (YZ,)), whole=True)
    with pytest.raises(ValueError, match="X is not where"):
        extending(first_stretch(), "t", to_z(), whole=True)


def test_a_train_at_the_end_of_a_route_not_whole_waits_with_its_request() -> None:
    """`t` stops at Y.B with its tail still on X.B. It keeps X and the
    transit as it does at the end of a request, and has no next move."""
    table, _ = granting(first_stretch(), "t")
    table, each = read(table, "X.B occupied", "Y.A occupied", "Y.B occupied")

    assert each == [[], [], [MoveEnded("t")]]
    assert table.chains["t"].pieces == ("X", XY, "Y")
    assert picture(table)["requests"] == {
        "r1": {"route": ["X", XY, "Y"], "standing": 2}
    }
    with pytest.raises(ValueError, match="no next move"):
        granting(table, "t")
    with pytest.raises(ValueError, match="no next move"):
        reaching(table, "t")


def test_a_cancel_after_the_route_has_grown_opens_what_was_kept_and_not_told() -> None:
    """Rule 7, first sentence: `t` runs into Y, its route grown to Z and Z
    kept ahead."""
    table, _ = granting(first_stretch(), "t")
    table, _ = extending(table, "t", Route(("Y", "Z"), (YZ,)), whole=True)
    table, _ = reaching(table, "t")

    table, results = cancelling(table, "t")

    assert results == [WithdrawWanted("t", XY, "Y"), Opened("t", (YZ, "Z"))]
    assert table.chains["t"].pieces == ("X", XY, "Y")
    assert table.chains["t"].active is None


def told_on_request() -> Table:
    """`t` on request r1 to Z, told into Y, with the transit to Z and Z kept
    ahead."""
    table, _ = set_listed(clear(placed()), frozenset({XY, YZ}))
    table, _ = launching(table, "t", "r1", to_z(), whole=True)
    table, _ = granting(table, "t")
    table, _ = reaching(table, "t")
    return table


def test_a_cancel_ends_the_request_and_asks_the_told_move_back() -> None:
    """Rule 7, first sentence: the pieces not told open at once, and the
    told ones stay kept."""
    table, results = cancelling(told_on_request(), "t")

    assert results == [WithdrawWanted("t", XY, "Y"), Opened("t", (YZ, "Z"))]
    assert table.chains["t"].pieces == ("X", XY, "Y")
    assert table.chains["t"].active is None


def test_the_told_pieces_of_a_cancel_open_at_the_move_taken_back() -> None:
    """Rule 7, second sentence. The train has no request by then."""
    table, _ = cancelling(told_on_request(), "t")

    table, results = withdrawing(table, "t", XY, "Y")

    assert results == [Opened("t", (XY, "Y"))]
    assert table.chains["t"].pieces == ("X",)


def test_a_move_taken_back_that_was_not_asked_back_opens_nothing() -> None:
    table = told_on_request()

    assert withdrawing(table, "t", XY, "Y") == (table, [])


def test_a_move_is_asked_back_once() -> None:
    table, first = asking_back(told_on_request(), "t")

    assert first == [WithdrawWanted("t", XY, "Y")]
    assert asking_back(table, "t") == (table, [])


def test_a_reversing_request_is_refused_while_a_told_move_has_not_ended() -> None:
    """Rule 14, checked at the launch: the request to Z was cancelled with
    `t` still running into Y."""
    table, _ = cancelling(told_on_request(), "t")

    after, results = launching(table, "t", "r2", Route(("Y", "X"), (XY,)), whole=True)

    assert results == [Refused("t", "held", [{"resource": "Y", "holder": ""}])]
    assert after == table


def arrived_across_x_and_y() -> Table:
    """`t` ran from X on request r1 and arrived in Y with its nose at Y.B and
    its tail still on X.B, so X stays kept behind it."""
    table, _ = set_listed(clear(placed()), frozenset({UX, XY}))
    table, _ = launching(table, "t", "r1", Route(("X", "Y"), (XY,)), whole=True)
    table, _ = granting(table, "t")
    table, _ = read(table, "X.B occupied", "Y.A occupied", "Y.B occupied")
    return completing(table, "t")[0]


def test_no_move_is_told_while_a_sensor_of_the_block_kept_behind_is_unknown() -> None:
    """Rule 5: X.A, of X kept behind `t` in Y."""
    table, _ = not_reporting(
        kept(arrived_across_x_and_y(), YZ, "Z"), frozenset({"X.A"})
    )

    after, results = telling(table, "t", "Z")

    assert results == [Refused("t", "held", [{"resource": "Y", "holder": ""}])]
    assert after == table


def test_a_route_back_is_refused_while_a_sensor_of_the_block_kept_behind_is_unknown() -> (
    None
):
    """Rule 5, at a reversal: X.A, of X kept behind `t` in Y, is a sensor of
    the track the route back runs along."""
    table, _ = not_reporting(arrived_across_x_and_y(), frozenset({"X.A"}))

    after, results = launching(
        table, "t", "r2", Route(("Y", "X", "U"), (XY, UX)), whole=True
    )

    assert results == [Refused("t", "held", [{"resource": "Y", "holder": ""}])]
    assert after == table


def test_a_route_back_runs_along_the_track_kept_behind_and_is_told_beyond_it() -> None:
    """After a reversal the train is next told from the kept block furthest
    the new way. X is kept already, so the first move told is into U."""
    table, launched = launching(
        arrived_across_x_and_y(),
        "t",
        "r2",
        Route(("Y", "X", "U"), (XY, UX)),
        whole=True,
    )

    _, told = granting(table, "t")

    assert launched == []
    assert told == [
        Kept("t", (UX, "U")),
        Align("t", UX),
        Told("t", "r2", UX, "U", "caution", True),
    ]


def test_a_route_back_that_ends_on_the_track_kept_behind_is_refused() -> None:
    table = arrived_across_x_and_y()

    after, results = launching(table, "t", "r2", Route(("Y", "X"), (XY,)), whole=True)

    assert results == [Refused("t", "held", [{"resource": "X", "holder": ""}])]
    assert after == table


def test_a_route_back_that_leaves_the_track_kept_behind_is_refused() -> None:
    """`t` ran from U over `p.u` into S with its tail still on U.A. A route
    back out over `p.d` does not take `p.u`."""
    points = Layout.from_document(
        {
            "layout": "points",
            "blocks": {b: {"length": 1000} for b in ("S", "U", "D")},
            "connections": {
                "p": {"transits": {"u": ["S.B", "U.A"], "d": ["S.B", "D.A"]}}
            },
        }
    )
    table = Table(points)
    for sensor in ("S.A", "S.B", "U.A", "U.B", "D.A", "D.B"):
        table, _ = reading(table, sensor, False)
    table, _ = set_listed(placing(table, "t", "U")[0], frozenset({"p.u"}))
    table, _ = launching(table, "t", "r1", Route(("U", "S"), ("p.u",)), whole=True)
    table, _ = granting(table, "t")
    table, _ = read(table, "U.A occupied", "S.B occupied", "S.A occupied")
    table, _ = completing(table, "t")

    after, results = launching(
        table, "t", "r2", Route(("S", "D"), ("p.d",)), whole=True
    )

    assert results == [Refused("t", "held", [{"resource": "p.u", "holder": ""}])]
    assert after == table


def wholly_in_y() -> Table:
    """`t` ran from X on request r1 wholly into Y, short of Y.B, and was
    shown beyond Y.A. Its request has ended."""
    table, _ = set_listed(clear(placed()), frozenset({XY, YZ}))
    table, _ = launching(table, "t", "r1", Route(("X", "Y"), (XY,)), whole=True)
    table, _ = granting(table, "t")
    table, _ = read(table, "X.B occupied", "Y.A occupied", "X.B clear", "Y.A clear")
    return completing(table, "t")[0]


def test_a_route_back_is_refused_with_cars_on_the_sensor_behind_the_train() -> None:
    """Rule 5, at a reversal: cars on Y.A, which the whole train was shown
    beyond."""
    table, _ = read(wholly_in_y(), "Y.A occupied")

    after, results = launching(table, "t", "r2", Route(("Y", "X"), (XY,)), whole=True)

    assert results == [Refused("t", "held", [{"resource": "Y", "holder": ""}])]
    assert after == table


def test_no_move_is_told_with_cars_on_the_sensor_behind_the_train() -> None:
    """Rule 5: cars on Y.A, which the whole train was shown beyond, and the
    move on into Z."""
    table, _ = read(kept(wholly_in_y(), YZ, "Z"), "Y.A occupied")

    after, results = telling(table, "t", "Z")

    assert results == [Refused("t", "held", [{"resource": "Y", "holder": ""}])]
    assert after == table


def test_a_block_is_free_when_kept_for_no_other_train_and_on_no_other_route() -> None:
    """Property 10."""
    table, _ = launching(clear(placed()), "t", "r1", to_z(), whole=True)

    assert [free(table, block) for block in "UXYZ"] == [True, False, False, False]
    assert [free(table, block, "t") for block in "UXYZ"] == [True, True, True, True]


def test_a_block_reads_occupied_where_either_sensor_does() -> None:
    table, _ = read(empty(), "X.B occupied", "Y.A occupied", "Y.A clear")

    assert [reads_occupied(table, block) for block in "XY"] == [True, False]


def test_a_sensor_that_has_settled_no_level_counts_as_clear() -> None:
    """Rule 4 and RULES.md's notes: `t` is told into Y whose sensors have
    settled no level. A sensor on the list of `unknown` sensors does not
    count as `clear`."""
    table, _ = set_listed(placed(), frozenset({XY, YZ}))
    table, _ = launching(table, "t", "r1", to_z(), whole=True)
    blind, _ = not_reporting(table, frozenset({"Y.A"}))

    _, told = granting(table, "t")
    _, refused = granting(blind, "t")

    assert [type(each) for each in told if isinstance(each, Told)] == [Told]
    assert not [each for each in refused if isinstance(each, Told)]


def test_a_train_is_moving_from_its_telling_until_the_move_ends() -> None:
    told = told_on_request()
    arrived, _ = read(told, "X.B occupied", "Y.A occupied", "X.B clear", "Y.B occupied")
    stopped, _ = not_reporting(told, frozenset({"Y.A", "Y.B"}))
    nobody = frozenset[str]()

    assert moving(told, nobody, nobody)
    assert not moving(arrived, nobody, nobody)
    assert not moving(told, frozenset({"t"}), nobody)  # on `state/overdue`
    assert not moving(stopped, nobody, nobody)
    assert moving(stopped, nobody, frozenset({"t"}))  # a throttle holds it


def test_a_train_left_on_a_cancelled_join_s_last_move_is_moving() -> None:
    """Property 11 and ADR-0062: `t`, told over the transit into Y on its
    join's last move, is not counted while the join is under way: a person
    drives it (BUS.md). The join cancelled, `t` is still crossing, and so
    moving. Both of Y's sensors `unknown` and no throttle holding `t`, it is
    not. Placed again, it is at rest."""
    told, _ = joining(joins_u(), "t")
    cancelled, _ = cancelling(told, "t")
    stopped, _ = not_reporting(cancelled, frozenset({"Y.A", "Y.B"}))
    placed_again, _ = placing(cancelled, "t", "X")
    nobody = frozenset[str]()

    assert not moving(joins_u(), nobody, nobody)
    assert not moving(told, nobody, nobody)
    assert moving(cancelled, nobody, nobody)
    assert not moving(stopped, nobody, nobody)
    assert moving(stopped, nobody, frozenset({"t"}))
    assert not moving(placed_again, nobody, nobody)


def test_a_void_nose_explains_no_reading_beyond_a_kept_transit_at_the_head() -> None:
    """Rule 20: while what was shown of `t`'s nose is void, every `occupied`
    sensor on the track it was told onto is explained. Y.A, ahead of the
    transit told at the head, is beyond X.B, the far sensor of X."""
    chain = Chain(("X", XY), ("X.A", "X.B", "Y.A"), told=2, void=True)
    table = Table(line(), chains={"t": chain})

    table, _ = read(clear(table), "Y.A occupied")

    assert disputed(table) == {"Y"}


def test_a_piece_kept_for_two_trains_breaks_the_table() -> None:
    def alone(block: str) -> Chain:
        return Chain((block,), (f"{block}.A", f"{block}.B"), told=1)

    table = Table(line(), chains={"t": alone("X"), "u": alone("X")})

    assert broken(told_on_request()) == []
    assert broken(table) == ["X is kept for t and u"]


def test_a_placement_ends_the_request_and_keeps_the_end_the_train_leaves_by() -> None:
    table, _ = placing(told_on_request(), "t", "U")

    assert table.chains["t"].active is None
    assert table.chains["t"].departure == "Z.A"


def test_a_train_is_not_told_into_a_block_with_a_sensor_that_is_unknown() -> None:
    """Rule 4: `unknown` is not `clear`."""
    table, _ = not_reporting(clear(kept_to_y()), frozenset({"Y.B"}))

    _, results = telling(table, "t", "Y")

    assert results == [Refused("t", "held", [{"resource": "Y", "holder": ""}])]


def u_ran_into_y() -> Table:
    """`u` placed in X and run into Y, its nose shown at Y.B and the whole
    train shown beyond Y.A, X and the transit open behind it. Every other
    sensor of the line reads `clear`."""
    table, _ = placing(clear(empty()), "u", "X")
    table, _ = keeping(table, "u", XY)
    table, _ = keeping(table, "u", "Y")
    table, _ = telling(table, "u", "Y")
    table, _ = reading(table, "X.B", True)
    table, _ = reading(table, "Y.A", True)
    table, _ = reading(table, "X.B", False)
    table, _ = reading(table, "Y.A", False)
    table, _ = reading(table, "Y.B", True)
    return table


def joins_u() -> Table:
    """`t` placed in X, behind `u` in Y, on request r1 whose join takes it
    over the transit into Y to join `u`. The transit is set."""
    table, _ = placing(u_ran_into_y(), "t", "X")
    table, _ = set_listed(table, frozenset({XY}))
    route = Route(("X",), ())
    return launching(table, "t", "r1", route, Join(XY, "Y", "u"), whole=True)[0]


def test_a_join_tells_the_train_into_the_block_kept_for_the_standing_train() -> None:
    """Rule 17: `t` is told into Y at `caution`. Y stays kept for `u`, the
    readings `t` makes on Y's sensors are explained, and nothing opens on
    the last move. "Joined" leaves Y kept for `t` and nothing for `u`."""
    table, told = joining(joins_u(), "t")
    kept_for_u = table.chains["u"].pieces

    table, each = read(table, "X.B occupied", "Y.A occupied", "X.B clear")
    table, results = joined(table, "t")

    assert told == [
        Kept("t", (XY,)),
        Align("t", XY),
        Told("t", "r1", XY, "Y", "caution", True),
    ]
    assert kept_for_u == ("Y",)
    assert each == [[], [], []]
    assert results == [Opened("t", ("X", XY)), Removed("u"), Placed("t", "Y")]
    assert "u" not in table.chains
    assert table.chains["t"].pieces == ("Y",)


def u_removed_on_the_join() -> tuple[Table, list[Result]]:
    """`t` on its join's last move, its nose shown at X.B and Y.A reading
    `occupied` under it, and `u` removed; and the removal's results."""
    table, _ = joining(joins_u(), "t")
    table, _ = read(table, "X.B occupied", "Y.A occupied")
    return removing(table, "u")


def test_a_removal_of_the_standing_train_leaves_the_join_s_block_kept() -> None:
    """Rule 8: Y, which `t`'s join's last move is told into, stays kept at the
    removal of `u`, now for `t`, told into it. Its readings on Y stay
    explained."""
    table, results = u_removed_on_the_join()
    chain = table.chains["t"]

    assert results == [Opened("u", ()), Removed("u"), Kept("t", ("Y",))]
    assert "u" not in table.chains
    assert chain.pieces == ("X", XY, "Y")
    assert chain.sensors == ("X.A", "X.B", "Y.A", "Y.B")
    assert chain.told == 3
    assert chain.joining == "Y"
    assert disputed(table) == frozenset()


def test_a_join_cancelled_at_the_standing_train_s_removal_keeps_its_block() -> None:
    """The join cancelled `no_join` as the dispatcher cancels it: nothing
    opens and nothing is asked back. `t` counts as moving until a person
    places it, and its placement in Y, its tail off X.B, opens the rest."""
    table, _ = u_removed_on_the_join()
    nobody = frozenset[str]()

    cancelled, results = cancelling(table, "t")
    off_x, _ = read(cancelled, "X.B clear")
    placed_again, opened = placing(off_x, "t", "Y")

    assert results == []
    assert cancelled.chains["t"].pieces == ("X", XY, "Y")
    assert cancelled.chains["t"].active is None
    assert moving(cancelled, nobody, nobody)
    assert opened == [Opened("t", ("X", XY)), Placed("t", "Y")]
    assert placed_again.chains["t"].joining is None
    assert not moving(placed_again, nobody, nobody)


def test_a_third_train_is_not_told_into_a_join_s_block_after_the_removal() -> None:
    """`t` on its join's last move runs wholly into Y, between its two
    `clear` sensors, and `u` is removed. With the join cancelled, `v` asks
    for Y from Z. Y is kept for `t`, so `v` is refused (rule 1)."""
    table, _ = joining(joins_u(), "t")
    table, _ = read(table, "X.B occupied", "Y.A occupied", "X.B clear", "Y.A clear")
    table, _ = removing(table, "u")
    table, _ = cancelling(table, "t")
    table, _ = placing(table, "v", "Z", "Z.A")
    table, _ = read(table, "Z.A clear", "Z.B clear")
    table, _ = set_listed(table, frozenset({XY, YZ}))
    table, _ = launching(table, "v", "r2", Route(("Z", "Y"), (YZ,)), whole=True)

    after, results = granting(table, "v")

    assert results == [Refused("v", "held", [{"resource": "Y", "holder": "t"}])]
    assert after == table


def test_the_joining_train_runs_on_in_the_join_s_block_after_the_removal() -> None:
    """With Y kept for `t`, rules 9 to 13 hold for it there: once `u` is
    off Y.B, Y.B shows `t`'s nose, and X and the transit open behind it."""
    table, _ = u_removed_on_the_join()

    table, each = read(table, "Y.B clear", "Y.B occupied", "X.B clear", "Y.A clear")

    assert each == [[], [], [Opened("t", ("X",))], [Opened("t", (XY,))]]
    assert table.chains["t"].pieces == ("Y",)


def test_a_standing_train_marked_split_leaves_the_join_s_block_to_its_cars() -> None:
    """`u`, marked "Split" in Y, is removed on `t`'s join's last move: rule
    18 keeps Y for the cars it left there, and Y does not pass to `t`."""
    table, _ = marking(joins_u(), "u", True)
    table, _ = joining(table, "t")

    table, results = removing(table, "u")

    assert results == [Removed("u"), Placed("u cars", "Y")]
    assert table.chains["u cars"].pieces == ("Y",)
    assert table.chains["t"].pieces == ("X", XY)


def test_a_join_s_block_two_trains_are_told_into_opens_at_the_removal() -> None:
    """`t` from X and `v` from Z on their joins' last moves into Y, and `u`
    removed: neither train takes Y, and it opens."""
    table, _ = joining(joins_u(), "t")
    table, _ = placing(table, "v", "Z", "Z.A")
    table, _ = set_listed(table, frozenset({XY, YZ}))
    table, _ = launching(
        table, "v", "r2", Route(("Z",), ()), Join(YZ, "Y", "u"), whole=True
    )
    table, told = joining(table, "v")
    assert told[-1] == Told("v", "r2", YZ, "Y", "caution", True)

    table, results = removing(table, "u")

    assert results == [Opened("u", ("Y",)), Removed("u")]
    assert table.chains["t"].pieces == ("X", XY)
    assert table.chains["v"].pieces == ("Z", YZ)


def test_a_removal_of_the_joining_train_leaves_the_standing_train_its_block() -> None:
    """Rule 8: `t` removed on its join's last move opens everything kept for
    it. `u` keeps Y."""
    table, _ = joining(joins_u(), "t")

    table, results = removing(table, "t")

    assert results == [Opened("t", ("X", XY)), Removed("t")]
    assert table.chains["u"].pieces == ("Y",)


def test_a_join_whose_last_move_leaves_the_other_way_turns_the_train() -> None:
    """`u` stands in Y, its nose at Y.B, and joins `t` in X over the transit
    out of Y.A, with no route before it: the launch turns `u` (rule 15), and
    the last move is kept at the head of its track and told."""
    table, _ = placing(u_ran_into_y(), "t", "X")
    table, _ = set_listed(table, frozenset({XY}))
    table, _ = launching(
        table, "u", "r1", Route(("Y",), ()), Join(XY, "X", "t"), whole=True
    )

    table, told = joining(table, "u")

    assert told == [
        Kept("u", (XY,)),
        Align("u", XY),
        Told("u", "r1", XY, "X", "caution", True),
    ]
    assert table.chains["u"].pieces == ("Y", XY)


def test_the_move_into_the_block_before_a_join_s_held_block_is_not_the_last() -> None:
    """The request goes on into the held block, so the telling into the
    block before does not end it (BUS.md, `move`)."""
    table, _ = placing(u_ran_into_y(), "t", "U")
    table, _ = set_listed(table, frozenset({UX, XY}))
    route = Route(("U", "X"), (UX,))
    table, _ = launching(table, "t", "r1", route, Join(XY, "Y", "u"), whole=True)

    _, results = granting(table, "t")

    assert Told("t", "r1", UX, "X", "caution", False) in results


def test_a_join_s_last_move_is_given_with_the_last_stretch_of_the_route() -> None:
    """`t` runs from U to join `u` in Z. The move into Y ends the route, and
    the request goes on into Z. `t` leaves Z, a terminal block, by Z.A."""
    table, _ = placing(clear(placed("U")), "u", "Z")
    table, _ = set_listed(table, frozenset({UX, XY, YZ}))
    table, _ = launching(table, "t", "r1", Route(("U", "X"), (UX,)), whole=False)
    table, _ = granting(table, "t")
    table, _ = read(table, "U.B occupied", "X.A occupied", "U.B clear", "X.A clear")

    last = Join(YZ, "Z", "u")
    table, _ = extending(table, "t", Route(("X", "Y"), (XY,)), whole=True, join=last)
    table, into_y = granting(table, "t")
    table, _ = read(table, "X.B occupied", "Y.A occupied", "X.B clear", "Y.A clear")
    table, into_z = joining(table, "t")

    assert into_y[-1] == Told("t", "r1", XY, "Y", "caution", False)
    assert into_z[-1] == Told("t", "r1", YZ, "Z", "caution", True)
    assert table.chains["t"].departure == "Z.A"


def test_a_join_s_last_move_is_not_told_while_the_route_is_not_whole() -> None:
    table, _ = placing(u_ran_into_y(), "t", "X")
    table, _ = set_listed(table, frozenset({XY}))
    last = Join(XY, "Y", "u")
    table, _ = launching(table, "t", "r1", Route(("X",), ()), last, whole=False)

    assert joining(table, "t") == (table, [])


@pytest.mark.parametrize(
    "unknown, occupied, block",
    [
        ((), ("Y.A",), "Y"),  # the held block disputed: `u` was shown beyond Y.A
        (("Y.B",), (), "Y"),  # the held block out of use
        (("X.A",), (), "X"),  # rule 5: the block before out of use
        ((), ("X.B", "X.A"), "X"),  # rule 5: `t` was shown beyond X.A
    ],
)
def test_a_join_s_last_move_is_refused_where_a_block_is_disputed_or_out_of_use(
    unknown: tuple[str, ...], occupied: tuple[str, ...], block: str
) -> None:
    table, _ = not_reporting(joins_u(), frozenset(unknown))
    for sensor in occupied:
        table, _ = reading(table, sensor, True)

    after, results = joining(table, "t")

    assert results == [Refused("t", "held", [{"resource": block, "holder": ""}])]
    assert after == table


def test_the_standing_train_s_sensors_do_not_refuse_a_join_s_last_move() -> None:
    """Rule 5 reads the track kept for `t`. Y is kept for `u`, which stands
    on Y.B."""
    table = joins_u()
    assert table.readings["Y.B"] is True

    _, told = joining(table, "t")

    assert told[-1] == Told("t", "r1", XY, "Y", "caution", True)


def test_a_join_s_last_move_is_refused_where_its_transit_conflicts_with_a_kept_one() -> (
    None
):
    """Rule 1: `t` in W joins `u` in X over `j.a`, and `u` keeps `j.b`."""
    table, _ = placing(Table(oval()), "t", "W")
    table, _ = placing(table, "u", "X")
    table, _ = keeping(table, "u", "j.b")
    table, _ = launching(
        table, "t", "r1", Route(("W",), ()), Join("j.a", "X", "u"), whole=True
    )

    after, results = joining(table, "t")

    assert results == [
        Refused("t", "transit_conflict", [{"resource": "j.b", "holder": "u"}])
    ]
    assert after == table


def test_a_join_s_last_move_is_told_only_once_state_set_lists_its_transit() -> None:
    """Rule 3: the transit is kept and aligned, and the train is told once
    the transit is set."""
    table, _ = set_listed(joins_u(), frozenset())

    table, first = joining(table, "t")
    table, again = joining(table, "t")
    table, _ = set_listed(table, frozenset({XY}))
    table, told = joining(table, "t")

    assert first == [Kept("t", (XY,)), Align("t", XY)]
    assert again == []
    assert told == [Told("t", "r1", XY, "Y", "caution", True)]


def marked_and_told(table: Table) -> Table:
    """`t` placed in X of `table`, marked "Split" there, and told into Y."""
    table, _ = placing(clear(table), "t", "X")
    table = kept(table, XY, "Y")
    table, _ = marking(table, "t", True)
    return telling(table, "t", "Y")[0]


def test_a_marked_block_that_would_open_is_kept_for_a_new_train() -> None:
    """Rule 18: X would open at X.B's `clear` with the nose in Y."""
    table, each = read(
        marked_and_told(empty()), "X.B occupied", "Y.A occupied", "X.B clear"
    )

    assert each == [[], [], [Placed("t cars", "X")]]
    assert table.chains["t cars"].pieces == ("X",)
    assert table.chains["t"].pieces == (XY, "Y")


def test_a_split_s_new_train_takes_the_first_name_not_in_use() -> None:
    """Rule 18 at a removal: "t cars" is on the roster."""
    table, _ = placing(Table(line(), names=frozenset({"t cars"})), "t", "X")
    table, _ = marking(table, "t", True)

    table, results = removing(table, "t")

    assert results == [Removed("t"), Placed("t cars (2)", "X")]
    assert table.split == {}


def test_only_a_train_at_rest_is_marked() -> None:
    table = told_to_y()

    assert marking(table, "t", True) == (table, [])


def test_joined_drops_the_split_mark_of_the_train_joined() -> None:
    table, _ = marking(joins_u(), "u", True)
    table, _ = joining(table, "t")

    table, results = joined(table, "t")

    assert results == [Opened("t", ("X", XY)), Removed("u"), Placed("t", "Y")]
    assert table.split == {}


def test_joined_places_the_new_train_of_a_split_before_the_joining_train() -> None:
    """BUS.md's order at "joined": what the joining train gives up comes
    first, the train joined goes, the new train its marked block passes to
    is placed (rule 18), and the joining train's placement comes last."""
    table, _ = marking(joins_u(), "t", True)
    table, _ = joining(table, "t")

    table, results = joined(table, "t")

    assert results == [
        Opened("t", (XY,)),
        Removed("u"),
        Placed("t cars", "X"),
        Placed("t", "Y"),
    ]
    assert table.split == {}


def test_a_restart_keeps_the_told_pieces_and_asks_each_told_move_back() -> None:
    """Rule 19: `t` was told into Y, with the transit to Z and Z kept
    ahead. The told pieces stay kept, the rest do not, and nothing shown of
    the nose counts. The move taken back opens the told pieces by rule 7."""
    pictured = Pictured("X", ("X", XY, "Y", YZ, "Z"), 3)

    table, results = restarting(clear(empty()), {"t": pictured})
    chain = table.chains["t"]
    table, taken = withdrawing(table, "t", XY, "Y")

    assert results == [WithdrawWanted("t", XY, "Y"), Kept("t", ("X", XY, "Y"))]
    assert (chain.pieces, chain.void, chain.active) == (("X", XY, "Y"), True, None)
    assert taken == [Opened("t", (XY, "Y"))]
    assert table.chains["t"].pieces == ("X",)


def test_a_restart_of_a_join_s_last_move_leaves_the_train_crossing_and_moving() -> None:
    """Rule 19 and GLOSSARY.md's Moving: `t` was told over the transit
    into Y on its join's last move, Y kept for `u`. Restarted, the request
    is gone and `t` comes up in X crossing the transit: a restored
    crossing, which counts as moving. No reading ends it."""
    nobody = frozenset[str]()

    table, _ = placing(clear(empty()), "u", "Y")
    table, results = restarting(table, {"t": Pictured("X", ("X", XY), 2)})
    table, _ = read(table, "X.A clear", "X.B clear")

    assert results == [Kept("t", ("X", XY))]
    assert picture(table)["crossing"] == {"t": XY}
    assert moving(table, nobody, nobody)


def test_a_restart_takes_the_sensors_under_a_train_whose_move_ended() -> None:
    """Rule 19 with rules 15 and 16: `t`'s move into Y ended with its nose
    at Y.B and its tail over X.B. Restarted with those levels known, X.B,
    Y.A and Y.B are under the train and nothing is disputed: the readings
    no train explained before the restart are explained now. The told move
    is asked back as at a cancel, and its later readings dispute nothing."""
    table, _ = read(clear(empty()), "Y.B occupied", "X.B occupied", "Y.A occupied")

    table, results = restarting(table, {"t": Pictured("Y", ("X", XY, "Y"), 3)})
    chain = table.chains["t"]
    _, each = read(table, "Y.B clear", "Y.B occupied")

    assert results == [
        WithdrawWanted("t", XY, "Y"),
        Kept("t", ("X", XY, "Y")),
        Disputed(frozenset()),
    ]
    assert chain.under == {"X.B", "Y.A", "Y.B"}
    assert (chain.ended, chain.asked_back) == (False, True)
    assert disputed(table) == frozenset()
    assert each == [[], []]


def test_a_restart_asks_back_a_move_whose_block_behind_has_opened() -> None:
    """Rule 19: `t` was told into Y and is still running, its tail on the
    transit, so X has opened. Restarted, the told move is asked back as at
    a cancel, the train is moving, and its nose at Y.B ends the move."""
    nobody = frozenset[str]()
    table, _ = read(clear(empty()), "Y.A occupied")

    table, results = restarting(table, {"t": Pictured("Y", (XY, "Y"), 2)})
    still = moving(table, nobody, nobody)
    _, each = read(table, "Y.B occupied")

    assert results == [
        WithdrawWanted("t", XY, "Y"),
        Kept("t", (XY, "Y")),
        Disputed(frozenset()),
    ]
    assert still
    assert each == [[MoveEnded("t")]]


def test_a_move_withdrawn_is_not_taken_where_the_block_it_left_has_opened() -> None:
    """Rule 7, second sentence: `layout` takes a move back only with the
    train still in the block it left. That block is no longer kept for `t`,
    so the train has left it."""
    table, _ = read(clear(empty()), "Y.A occupied")
    table, _ = restarting(table, {"t": Pictured("Y", (XY, "Y"), 2)})

    assert withdrawing(table, "t", XY, "Y") == (table, [])


def test_a_restart_records_the_train_in_the_picture_s_block() -> None:
    """The picture had `t` in Y, told onto X, the transit and Y. Restarted,
    it is recorded in Y, and nothing is shown of its nose (rule 19): a
    reading on X is explained, and the nose is next shown in order."""
    pictured = Pictured("Y", ("X", XY, "Y"), 3)

    table, _ = restarting(clear(empty()), {"t": pictured})
    read_x, _ = read(table, "X.B occupied")

    assert picture(table)["trains"] == {"t": "Y"}
    assert table.chains["t"].void
    assert disputed(read_x) == frozenset()


def test_a_restart_with_a_pictured_piece_the_railroad_lacks_places_the_train() -> None:
    """Rule 19 and rule 8: the drawing lost the transit to Q."""
    pictured = Pictured("X", ("X", "xq.t", "Q"), 3)

    table, results = restarting(clear(empty()), {"t": pictured})

    assert results == [Placed("t", "X")]
    assert table.chains["t"].pieces == ("X",)


def test_a_restart_with_a_pictured_piece_another_train_has_places_the_train() -> None:
    """Rule 19 and rule 8: `u` came up in Y first."""
    pictured = {"u": Pictured("Y", ("Y",), 1), "t": Pictured("X", ("X", XY, "Y"), 3)}

    table, results = restarting(clear(empty()), pictured)

    assert results == [Kept("u", ("Y",)), Placed("t", "X")]
    assert table.chains["t"].pieces == ("X",)
    assert table.chains["u"].pieces == ("Y",)


def test_a_join_s_last_move_is_refused_where_the_block_before_is_disputed() -> None:
    """`t`'s nose is shown at X.B with X.A `clear`, so the whole train is
    beyond X.A, and something on X.A disputes X."""
    table, _ = read(joins_u(), "X.B occupied", "X.A occupied")

    after, results = joining(table, "t")

    assert results == [Refused("t", "held", [{"resource": "X", "holder": ""}])]
    assert after == table


def test_results_go_in_one_order_whatever_order_they_come_in() -> None:
    """A telling taken back, a piece opened, a piece kept, an `Align`, a
    telling. A removal goes with the pieces opened and a placement with the
    pieces kept, each kind in the order it came. The end of a move comes
    after the telling, and the blocks disputed last."""
    results: list[Result] = [
        Disputed(frozenset({"Z"})),
        MoveEnded("u"),
        Told("t", "r1", XY, "Y", "caution", False),
        Align("t", XY),
        Kept("t", (XY, "Y")),
        Placed("v", "U"),
        Opened("u", (YZ,)),
        Removed("w"),
        Opened("v", ("Z",)),
        WithdrawWanted("u", YZ, "Z"),
    ]

    assert in_order(results) == [
        WithdrawWanted("u", YZ, "Z"),
        Opened("u", (YZ,)),
        Removed("w"),
        Opened("v", ("Z",)),
        Kept("t", (XY, "Y")),
        Placed("v", "U"),
        Align("t", XY),
        Told("t", "r1", XY, "Y", "caution", False),
        MoveEnded("u"),
        Disputed(frozenset({"Z"})),
    ]


def test_the_picture_follows_one_run_step_by_step() -> None:
    """`crossing` names the transit from the telling until the nose is shown
    in the next block, and `trains` names that block from then."""
    table, _ = set_listed(clear(empty()), frozenset({XY}))
    steps: list[tuple[str, object, object, object]] = []

    def step(name: str, result: tuple[Table, list[Result]]) -> Table:
        shown = picture(result[0])
        steps.append((name, shown["kept"], shown["trains"], shown["crossing"]))
        return result[0]

    table = step("placement", placing(table, "t", "X"))
    table = step(
        "launch", launching(table, "t", "r1", Route(("X", "Y"), (XY,)), whole=True)
    )
    table = step("telling", granting(table, "t"))
    table = step("X.B occupied", reading(table, "X.B", True))
    table = step("Y.A occupied", reading(table, "Y.A", True))
    table = step("X.B clear", reading(table, "X.B", False))
    table = step("Y.A clear", reading(table, "Y.A", False))
    table = step("end", completing(table, "t"))

    alone = {"t": {"pieces": ["X"], "told": 1}}
    told = {"t": {"pieces": ["X", XY, "Y"], "told": 3}}
    assert steps == [
        ("placement", alone, {"t": "X"}, {}),
        ("launch", alone, {"t": "X"}, {}),
        ("telling", told, {"t": "X"}, {"t": XY}),
        ("X.B occupied", told, {"t": "X"}, {"t": XY}),
        ("Y.A occupied", told, {"t": "Y"}, {}),
        ("X.B clear", {"t": {"pieces": [XY, "Y"], "told": 2}}, {"t": "Y"}, {}),
        ("Y.A clear", {"t": {"pieces": ["Y"], "told": 1}}, {"t": "Y"}, {}),
        ("end", {"t": {"pieces": ["Y"], "told": 1}}, {"t": "Y"}, {}),
    ]


def test_the_picture_gives_each_request_its_route_and_the_block_its_train_is_in() -> (
    None
):
    """`standing` is the index in `route` of the block `trains` names: X
    while the train crosses to Y, Y from its nose shown there."""
    told = told_on_request()
    in_y, _ = read(told, "X.B occupied", "Y.A occupied")

    route = ["X", XY, "Y", YZ, "Z"]
    assert picture(told)["requests"] == {"r1": {"route": route, "standing": 0}}
    assert picture(in_y)["requests"] == {"r1": {"route": route, "standing": 2}}
    assert picture(placed())["requests"] == {}


def test_the_picture_gives_a_join_its_whole_route_and_marks_its_last_move() -> None:
    """The route ends in the join's transit and held block. On the last move
    the train stays recorded in X, crossing the transit."""
    table = joins_u()
    granted, _ = joining(table, "t")

    assert picture(table)["requests"] == {
        "r1": {"route": ["X", XY, "Y"], "standing": 0}
    }
    assert picture(granted)["requests"] == {
        "r1": {"route": ["X", XY, "Y"], "standing": 0, "join_granted": True}
    }
    assert (picture(granted)["trains"], picture(granted)["crossing"]) == (
        {"t": "X", "u": "Y"},
        {"t": XY},
    )


def test_a_train_turned_with_its_tail_over_the_transit_behind_is_not_crossing() -> None:
    """`t` ran from X into Y and stopped at Y.B with its tail still over X.B.
    Turned, the transit is still kept for it, now ahead in the way it runs,
    but nothing told it over the transit: the picture names no crossing, and
    `standing` is the index of Y (BUS.md, `crossing` runs from the grant
    until the nose is in)."""
    table, _ = set_listed(clear(placed()), frozenset({XY}))
    table, _ = launching(table, "t", "r1", Route(("X", "Y"), (XY,)), whole=True)
    table, _ = granting(table, "t")
    table, _ = read(table, "X.B occupied", "Y.A occupied", "Y.B occupied")
    table, _ = completing(table, "t")
    table, _ = turning(table, "t")

    assert picture(table)["trains"] == {"t": "Y"}
    assert picture(table)["crossing"] == {}


def test_the_picture_lists_the_trains_marked_split() -> None:
    table, _ = placing(placed(), "u", "Z")
    table, _ = marking(table, "u", True)
    table, _ = marking(table, "t", True)

    assert picture(table)["split"] == ["t", "u"]


def test_a_throw_is_dropped_on_a_kept_transit_and_on_a_route_ahead() -> None:
    """`t` on a route from U to Z, told into X. A cancel leaves the told
    transit kept and no route. Run on, the transit behind it opens and is
    dropped from what a throw is dropped for."""
    table, _ = set_listed(clear(empty()), frozenset({UX, XY, YZ}))
    table, _ = placing(table, "t", "U")
    table, _ = launching(
        table, "t", "r1", Route(("U", "X", "Y", "Z"), (UX, XY, YZ)), whole=True
    )
    told, _ = granting(table, "t")
    cancelled, _ = cancelling(told, "t")
    ran, _ = read(told, "U.B occupied", "X.A occupied", "U.B clear", "X.A clear")

    assert claimed_transits(told) == {UX, XY, YZ}
    assert claimed_transits(cancelled) == {UX}
    assert claimed_transits(ran) == {XY, YZ}


STOP = {end: "stop" for end in ("U.B", "X.A", "X.B", "Y.A", "Y.B", "Z.A")}


def test_a_signal_shows_better_than_stop_only_into_track_kept_for_its_train() -> None:
    """Property 7: `t`, told into Y with Z kept ahead, both transits set, is
    recorded in X. The power not `on`, or the train's request refused, every
    end shows `stop`."""
    table = told_on_request()

    assert aspects(table, "on", frozenset()) == {
        **STOP,
        "X.B": "clear",
        "Y.B": "caution",
    }
    assert aspects(table, "draining", frozenset()) == STOP
    assert aspects(table, "on", frozenset({"t"})) == STOP


def test_how_far_ahead_the_aspect_says_counts_only_blocks_over_a_set_transit() -> None:
    """Property 7: Z is kept for `t`, but its transit is not set."""
    unset, _ = set_listed(told_on_request(), frozenset({XY}))

    assert aspects(unset, "on", frozenset()) == {**STOP, "X.B": "caution"}


@pytest.mark.parametrize(
    "unknown, occupied",
    [
        (("X.A",), ()),
        (("X.B",), ()),
        (("Y.A",), ()),
        (("Z.B",), ()),
        ((), ("X.B", "Z.B")),
    ],
)
def test_every_signal_over_a_train_rule_5_refuses_shows_stop(
    unknown: tuple[str, ...], occupied: tuple[str, ...]
) -> None:
    """Rule 5: a sensor of a block kept for `t` is `unknown`, or Z.B reads
    `occupied` ahead of its nose. No move is told, and every signal over its
    kept track shows `stop` (ADR-0093)."""
    table, _ = not_reporting(told_on_request(), frozenset(unknown))
    table, _ = read(table, *(f"{sensor} occupied" for sensor in occupied))

    assert aspects(table, "on", frozenset()) == STOP


def test_a_join_s_last_move_shows_caution_into_the_block_kept_for_the_standing_train() -> (
    None
):
    """Property 7, by design: Y is kept for `u`. Once `state/set` no longer
    lists the transit, X.B shows `stop`."""
    table, _ = joining(joins_u(), "t")
    unset, _ = set_listed(table, frozenset())

    assert aspects(joins_u(), "on", frozenset()) == STOP
    assert aspects(table, "on", frozenset()) == {**STOP, "X.B": "caution"}
    assert aspects(unset, "on", frozenset()) == STOP


def test_the_aspects_of_a_table_show_stop_onto_each_piece_it_opened() -> None:
    """X.B showed `clear` and Y.B `caution`. A move taken back opens the
    transit X.B leads onto, with the request still under way. A cancel
    opens the transit Y.B leads onto. The aspects of the table each
    transition returned show `stop` at both."""
    asked, _ = asking_back(told_on_request(), "t")
    taken, opened = withdrawing(asked, "t", XY, "Y")
    cancelled, also = cancelling(told_on_request(), "t")

    assert opened == [Opened("t", (XY, "Y", YZ, "Z"))]
    assert aspects(taken, "on", frozenset()) == STOP
    assert Opened("t", (YZ, "Z")) in also
    assert aspects(cancelled, "on", frozenset()) == STOP
