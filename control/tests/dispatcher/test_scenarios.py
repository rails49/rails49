"""The named scenarios of `docs/dispatcher/RULES.md`, run on the rules'
module. Each lays the track out as a strip in mm, puts stock on it, feeds
the readings the stock makes as it runs, in the order it makes them, and
asserts which piece opens at which reading. Scenario 7 asserts what the
deadlock check is told at each question a strategy puts to it."""

from dataclasses import dataclass
from typing import Any

import pytest

from tc49.dispatcher.dispatch import Request
from tc49.dispatcher.rules import (
    Align,
    Disputed,
    Kept,
    Move,
    MoveEnded,
    Opened,
    Placed,
    Refused,
    Removed,
    Result,
    Route,
    Table,
    Told,
    completing,
    disputed,
    granting,
    keeping,
    launching,
    not_reporting,
    placing,
    reaching,
    reading,
    removing,
    set_listed,
    telling,
    turning,
)
from tc49.dispatcher.safety import safe
from tc49.dispatcher.strategy import Incremental, Launched
from tc49.dispatcher.strategy import Refused as StrategyRefused
from tc49.lib.layout import Layout, is_block, piece_ends
from tests.dispatcher.test_strategy import Stand


@dataclass
class Stock:
    """A train, or cars a hand left, `length` mm long with its nose at `head`,
    running towards higher mm where `direction` is 1."""

    head: float
    length: float
    direction: int = 1

    @property
    def tail(self) -> float:
        return self.head - self.direction * self.length

    def covers(self, at: float) -> bool:
        return min(self.head, self.tail) <= at <= max(self.head, self.tail)


class Strip:
    """A railroad laid out in a row, its stock and the rules' table. Pieces
    are given in the order they lie, each with its length in mm; a block also
    with the end at its low side. A piece named "" is track the layout does
    not name."""

    def __init__(self, layout: Layout, pieces: list[tuple[str, int, str]]) -> None:
        self.table = Table(layout)
        self.sensors: dict[str, float] = {}
        at = 0
        for piece, length, low in pieces:
            if piece and is_block(piece):
                ends = piece_ends(layout, piece, f"{piece}.{low}")
                assert ends is not None
                self.sensors[ends[0]] = at
                self.sensors[ends[1]] = at + length
            at += length
        self.stock: dict[str, Stock] = {}
        self.levels: dict[str, bool] = {}

    def put(self, name: str, head: float, length: float, direction: int = 1) -> None:
        self.stock[name] = Stock(head, length, direction)

    def level(self, sensor: str) -> bool:
        return any(each.covers(self.sensors[sensor]) for each in self.stock.values())

    def start(self) -> None:
        """Every sensor's first reading."""
        for sensor in self.sensors:
            self.read(sensor, self.level(sensor))

    def read(self, sensor: str, occupied: bool) -> list[Result]:
        self.levels[sensor] = occupied
        self.table, results = reading(self.table, sensor, occupied)
        return results

    def place(self, train: str, block: str) -> list[Result]:
        self.table, results = placing(self.table, train, block)
        return results

    def remove(self, train: str) -> list[Result]:
        self.table, results = removing(self.table, train)
        return results

    def keep(self, train: str, *pieces: str) -> None:
        for piece in pieces:
            self.table, _ = keeping(self.table, train, piece)

    def tell(self, train: str, upto: str) -> None:
        self.table, _ = telling(self.table, train, upto)

    def set(self, *transits: str) -> None:
        """`state/set` lists `transits`."""
        self.table, _ = set_listed(self.table, frozenset(transits))

    def launch(self, train: str, request: str, route: Route) -> list[Result]:
        self.table, results = launching(self.table, train, request, route)
        return results

    def grant(self, train: str) -> list[Result]:
        self.table, results = granting(self.table, train)
        return results

    def reach(self, train: str) -> list[Result]:
        self.table, results = reaching(self.table, train)
        return results

    def complete(self, train: str) -> None:
        self.table, _ = completing(self.table, train)

    def turn(self, train: str) -> None:
        stock = self.stock[train]
        stock.head, stock.direction = stock.tail, -stock.direction
        self.table, _ = turning(self.table, train)

    def advance(self, name: str, to: float) -> list[tuple[str, list[Result]]]:
        """`name` runs until its nose is at `to`. Each sensor it changes is
        one reading, in the order they come, with the results of each."""
        stock = self.stock[name]
        head, tail, d = stock.head, stock.tail, stock.direction
        run = (to - head) * d
        changes: list[tuple[float, int, str]] = []
        for sensor, at in self.sensors.items():
            reach = (at - head) * d
            if 0 < reach <= run:
                changes.append((reach, 0, sensor))
            leave = (at - tail) * d + 1
            if 0 < leave <= run and (at - tail) * d >= 0:
                changes.append((leave, 1, sensor))
        said: list[tuple[str, list[Result]]] = []
        for distance, _, sensor in sorted(changes):
            stock.head = head + d * distance
            occupied = self.level(sensor)
            if occupied != self.levels[sensor]:
                level = "occupied" if occupied else "clear"
                said.append((f"{sensor} {level}", self.read(sensor, occupied)))
        stock.head = to
        return said

    def back(self, name: str, to: float) -> list[tuple[str, list[Result]]]:
        """A throttle backs `name` until its tail is at `to`. The rules' module
        is told nothing of it."""
        stock = self.stock[name]
        stock.head, stock.direction = stock.tail, -stock.direction
        said = self.advance(name, to)
        stock.head, stock.direction = stock.tail, -stock.direction
        return said

    def fail(self, sensor: str) -> None:
        """`sensor` stops reporting. It goes on settling, and the rules'
        module holds what it settles at."""
        unknown = self.table.unknown_sensors | {sensor}
        self.table, _ = not_reporting(self.table, unknown)

    def report(self, sensor: str) -> list[Result]:
        """`sensor` reports again."""
        unknown = self.table.unknown_sensors - {sensor}
        self.table, results = not_reporting(self.table, unknown)
        return results

    def lift(self, name: str) -> list[tuple[str, list[Result]]]:
        """A hand lifts the stock off the rails. Each sensor it covered reads
        `clear`."""
        del self.stock[name]
        return [
            (f"{sensor} clear", self.read(sensor, False))
            for sensor in self.sensors
            if self.levels[sensor] and not self.level(sensor)
        ]


def opens(said: list[tuple[str, list[Result]]]) -> list[tuple[str, tuple[str, ...]]]:
    """Each reading at which a piece opens, with the pieces."""
    return [
        (line, result.pieces)
        for line, results in said
        for result in results
        if isinstance(result, Opened)
    ]


def line() -> Layout:
    """U, X, Y and Z in a row, each joined to the next by one transit."""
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


UX, XY, YZ = "ux.t", "xy.t", "yz.t"


def test_a_450_mm_train_over_one_move() -> None:
    """Scenario 1. The train is longer than the 300 mm between X's exit
    sensor and Y's entry sensor, and shorter than a block."""
    strip = Strip(line(), [("X", 1000, "A"), (XY, 300, ""), ("Y", 1000, "A")])
    strip.put("t", 700, 450)
    strip.start()
    strip.place("t", "X")
    strip.keep("t", XY, "Y")
    strip.tell("t", "Y")

    said = strip.advance("t", 2310)

    assert [line for line, _ in said] == [
        "X.B occupied",
        "Y.A occupied",
        "X.B clear",
        "Y.A clear",
        "Y.B occupied",
    ]
    assert opens(said) == [("X.B clear", ("X",)), ("Y.A clear", (XY,))]
    assert strip.table.chains["t"].pieces == ("Y",)


def station_c() -> Layout:
    """The four blocks of the run of #2155."""
    return Layout.from_document(
        {
            "layout": "station-c",
            "blocks": {b: {"length": 1000} for b in ("C3b", "C3a", "CW", "A1")},
            "connections": {
                "j3": {"transits": {"C3a_A__C3b_B": ["C3a.A", "C3b.B"]}},
                "j4": {"transits": {"C3a_B__CW_B": ["C3a.B", "CW.B"]}},
                "j1": {"transits": {"A1_A__CW_A": ["A1.A", "CW.A"]}},
            },
        }
    )


J3, J4, J1 = "j3.C3a_A__C3b_B", "j4.C3a_B__CW_B", "j1.A1_A__CW_A"


def test_a_train_longer_than_its_block_opens_the_block_behind() -> None:
    """Scenario 2, the run of #2155: a 1741 mm train from C3b into C3a, which
    it does not fit, then on over CW to A1. Each piece opens as the tail
    leaves it, C3b while the train stands across C3a."""
    strip = Strip(
        station_c(),
        [
            ("", 1300, ""),
            ("C3b", 550, "A"),
            (J3, 400, ""),
            ("C3a", 1060, "A"),
            (J4, 400, ""),
            ("CW", 1500, "B"),
            (J1, 350, ""),
            ("A1", 2000, "A"),
        ],
    )
    strip.put("Zug", 1830, 1741)
    strip.start()
    strip.place("Zug", "C3b")
    strip.keep("Zug", J3, "C3a")
    strip.tell("Zug", "C3a")
    said = strip.advance("Zug", 3320)
    strip.keep("Zug", J4, "CW")
    strip.tell("Zug", "CW")
    said += strip.advance("Zug", 5220)
    strip.keep("Zug", J1, "A1")
    strip.tell("Zug", "A1")
    said += strip.advance("Zug", 7570)

    assert opens(said) == [
        ("C3b.B clear", ("C3b",)),
        ("C3a.A clear", (J3,)),
        ("C3a.B clear", ("C3a",)),
        ("CW.B clear", (J4,)),
        ("CW.A clear", ("CW",)),
        ("A1.A clear", (J1,)),
    ]
    assert strip.table.chains["Zug"].pieces == ("A1",)


def test_a_reversal_out_of_a_block_through_its_entry_end() -> None:
    """Scenario 3: a 900 mm train runs into Y, 700 mm long, and stands across
    Y.A. It is turned and sent back to X through Y.A. Y opens when Y.A reads
    `clear` with the nose in X, and the transit when the train is wholly in
    X."""
    strip = Strip(
        line(),
        [
            ("U", 500, "A"),
            (UX, 300, ""),
            ("X", 1000, "A"),
            (XY, 300, ""),
            ("Y", 700, "A"),
        ],
    )
    strip.put("t", 1750, 900)
    strip.start()
    strip.place("t", "X")
    strip.keep("t", XY, "Y")
    strip.tell("t", "Y")
    said = strip.advance("t", 2810)
    strip.turn("t")
    strip.keep("t", "X")
    strip.tell("t", "X")
    back = strip.advance("t", 790)

    assert opens(said) == [("X.B clear", ("X",))]
    assert [line for line, _ in back] == [
        "Y.B clear",
        "X.B occupied",
        "Y.A clear",
        "X.B clear",
        "X.A occupied",
    ]
    assert opens(back) == [("Y.A clear", ("Y",)), ("X.B clear", (XY,))]
    assert strip.table.chains["t"].pieces == ("X",)


def test_a_150_mm_loco_between_two_clear_sensors() -> None:
    """Scenario 4: the loco stops on the points with every sensor `clear`,
    and X, the transit and Y stay kept. It goes on and stops in the middle
    of Y, which stays kept."""
    strip = Strip(line(), [("X", 1000, "A"), (XY, 300, ""), ("Y", 1000, "A")])
    strip.put("loco", 600, 150)
    strip.start()
    strip.place("loco", "X")
    strip.keep("loco", XY, "Y")
    strip.tell("loco", "Y")

    on_the_points = strip.advance("loco", 1200)
    kept_there = strip.table.chains["loco"].pieces
    in_y = strip.advance("loco", 1900)

    assert opens(on_the_points) == []
    assert kept_there == ("X", XY, "Y")
    assert opens(in_y) == [("Y.A occupied", ("X",)), ("Y.A clear", (XY,))]
    assert strip.table.chains["loco"].pieces == ("Y",)


def test_a_removal_with_stock_over_two_sensors() -> None:
    """Scenario 5, differences 4 and 17: a 600 mm train is removed while it
    stands across the points. Everything kept for it opens, the transit
    included, and the readings it leaves dispute X and Y at once. Each
    dispute ends as its sensor reads `clear`. A loco between Z's two `clear`
    sensors is removed and disputes nothing."""
    strip = Strip(
        line(),
        [
            ("X", 1000, "A"),
            (XY, 300, ""),
            ("Y", 1000, "A"),
            (YZ, 300, ""),
            ("Z", 1000, "A"),
        ],
    )
    strip.put("freight", 800, 600)
    strip.put("loco", 3200, 150)
    strip.start()
    strip.place("loco", "Z")
    strip.place("freight", "X")
    strip.keep("freight", XY, "Y")
    strip.tell("freight", "Y")
    strip.advance("freight", 1500)

    removed = strip.remove("freight")
    lifted = strip.lift("freight")

    assert removed == [
        Opened("freight", ("X", XY, "Y")),
        Removed("freight"),
        Disputed(frozenset({"X", "Y"})),
    ]
    assert lifted == [
        ("X.B clear", [Disputed(frozenset({"Y"}))]),
        ("Y.A clear", [Disputed(frozenset())]),
    ]
    assert strip.remove("loco") == [Opened("loco", ("Z",)), Removed("loco")]


def yard() -> Layout:
    """C5 and C6, joined by one transit."""
    return Layout.from_document(
        {
            "layout": "yard",
            "blocks": {b: {"length": 1000} for b in ("C5", "C6")},
            "connections": {"j": {"transits": {"t": ["C5.B", "C6.A"]}}},
        }
    )


def test_a_placement_where_a_removed_train_stood() -> None:
    """Scenario 6, the placement of #2153: cars placed in C6 over C6.B are
    removed and left on the rails. C6 opens and is disputed. A loco placed
    in C6 against the cars keeps C6, and the dispute ends."""
    strip = Strip(yard(), [("C5", 1000, "A"), ("j.t", 300, ""), ("C6", 1000, "A")])
    strip.put("Zug 2", 2300, 400)
    strip.put("Lok", 700, 200)
    strip.start()
    strip.place("Lok", "C5")
    strip.place("Zug 2", "C6")

    removed = strip.remove("Zug 2")
    strip.put("Köf", 1890, 180, -1)
    placed = strip.place("Köf", "C6")

    assert removed == [
        Opened("Zug 2", ("C6",)),
        Removed("Zug 2"),
        Disputed(frozenset({"C6"})),
    ]
    assert placed == [Placed("Köf", "C6"), Disputed(frozenset())]


def single_line() -> Layout:
    """Two stations of two tracks each, W1 and W2, E1 and E2, joined by a
    single line of three blocks, M1, M2 and M3."""
    return Layout.from_document(
        {
            "layout": "single-line",
            "blocks": {
                b: {"length": 1000} for b in ("W1", "W2", "M1", "M2", "M3", "E1", "E2")
            },
            "connections": {
                "west": {"transits": {"w1": ["W1.B", "M1.A"], "w2": ["W2.B", "M1.A"]}},
                "m12": {"transits": {"t": ["M1.B", "M2.A"]}},
                "m23": {"transits": {"t": ["M2.B", "M3.A"]}},
                "east": {"transits": {"e1": ["M3.B", "E1.A"], "e2": ["M3.B", "E2.A"]}},
            },
        }
    )


Inputs = tuple[dict[str, str], dict[str, list[str]], list[str], dict[str, list[str]]]


def test_what_the_deadlock_check_is_told_for_two_trains_on_a_single_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Scenario 7: `a` stands in W1 and `b` in E2, 400 mm each. `a` is
    launched to E1, told into M1 and keeps M2 ahead. `b`'s launch to W2 is
    refused: it would meet `a` on the single line. Once `a` is in E1 with
    its request ended, `b` is launched. Each question put to the check,
    with what it is told by rule 6, and its answer."""
    told: list[tuple[Inputs, bool]] = []

    def check(*inputs: Any) -> bool:
        answer = safe(*inputs)
        told.append(((inputs[0], inputs[1], sorted(inputs[2]), inputs[3]), answer))
        return answer

    monkeypatch.setattr("tc49.dispatcher.strategy.safe", check)
    layout = single_line()
    pieces = [("W1", 1000, "A"), ("west.w1", 300, "")]
    for block, transit in (("M1", "m12.t"), ("M2", "m23.t"), ("M3", "east.e1")):
        pieces += [(block, 1000, "A"), (transit, 300, "")]
    strip = Strip(layout, [*pieces, ("E1", 1000, "A")])
    strip.put("a", 700, 400)
    strip.start()
    strip.place("b", "E2")
    strip.place("a", "W1")
    strip.set("west.w1", "west.w2", "m12.t", "m23.t", "east.e1", "east.e2")
    strategy = Incremental(layout, 2)

    def state() -> Stand:
        return Stand(strip.table, {"a": 400, "b": 400})

    to_w2 = Request("b-1", "b", "E2.A", ("W2.B",), 0)
    to_e1 = strategy.launch(
        Request("a-1", "a", "W1.B", ("E1.A",), 0), "W1", "W1.B", state()
    )
    assert isinstance(to_e1, Launched)
    strip.launch("a", "a-1", to_e1.route)
    assert isinstance(strategy.grant("a", state()), Move)
    strip.grant("a")
    assert strategy.reach_ahead("a", state()) == ["m12.t", "M2"]
    strip.reach("a")
    assert strategy.launch(to_w2, "E2", "E2.A", state()) == StrategyRefused(
        "unsafe", [{"resource": "M2", "holder": "a"}]
    )
    asked = list(told)

    for far in (2310, 3610):
        strip.advance("a", far)
        strip.grant("a")
        strip.reach("a")
    strip.advance("a", 4910)
    strip.grant("a")
    strip.advance("a", 6100)
    strip.complete("a")
    del told[:]
    launched = strategy.launch(to_w2, "E2", "E2.A", state())

    a_ahead = ["m12.t", "M2", "m23.t", "M3", "east.e1", "E1"]
    in_m1 = ({"a": "M1"}, {"a": a_ahead}, ["E2"])
    assert asked == [
        ((*in_m1, {"a": ["W1", "west.w1", "west.w2"]}), True),
        ((*in_m1, {"a": ["W1", "west.w1", "west.w2"]}), True),
        ((*in_m1, {"a": ["W1", "west.w1", "west.w2", "m12.t", "M2"]}), True),
        (
            (
                {"a": "M1", "b": "M3"},
                {"a": a_ahead, "b": ["m23.t", "M2", "m12.t", "M1", "west.w2", "W2"]},
                [],
                {
                    "a": ["W1", "west.w1", "west.w2", "m12.t", "M2"],
                    "b": ["E2", "east.e2", "east.e1"],
                },
            ),
            False,
        ),
    ]
    assert strip.table.chains["a"].pieces == ("E1",)
    assert isinstance(launched, Launched)
    assert told == [
        (
            (
                {"b": "M3"},
                {"b": ["m23.t", "M2", "m12.t", "M1", "west.w2", "W2"]},
                ["E1"],
                {"b": ["E2", "east.e2", "east.e1"]},
            ),
            True,
        )
    ]


def five_blocks() -> Layout:
    """Blocks b0 to b4 in a row, each joined to the next by one transit."""
    return Layout.from_document(
        {
            "layout": "five",
            "blocks": {f"b{n}": {"length": 1000} for n in range(5)},
            "connections": {
                f"j{n}": {"transits": {"t": [f"b{n}.B", f"b{n + 1}.A"]}}
                for n in range(4)
            },
        }
    )


def test_a_1300_mm_train_two_blocks_out_and_one_back() -> None:
    """Scenario 8: blocks of 1000 mm and transits of 200 mm. The train is
    placed in b0, told on one block at a time from rest at each far sensor,
    turned in b2 with its tail in b1, and told back into b0. Each piece opens
    as the tail leaves it, and b1 stays kept, the train still over b1.A."""
    pieces: list[tuple[str, int, str]] = []
    for n in range(5):
        pieces += [(f"b{n}", 1000, "A"), (f"j{n}.t", 200, "")]
    strip = Strip(five_blocks(), pieces[:-1])
    strip.put("t", 1010, 1300)
    strip.start()
    strip.place("t", "b0")
    strip.keep("t", "j0.t", "b1")
    strip.tell("t", "b1")
    said = strip.advance("t", 2210)
    strip.keep("t", "j1.t", "b2")
    strip.tell("t", "b2")
    said += strip.advance("t", 3410)
    strip.turn("t")
    strip.keep("t", "j0.t", "b0")
    strip.tell("t", "b0")
    back = strip.advance("t", -10)

    assert opens(said) == [("b0.B clear", ("b0",)), ("b1.A clear", ("j0.t",))]
    assert [line for line, _ in back] == [
        "b2.B clear",
        "b1.A occupied",
        "b2.A clear",
        "b0.B occupied",
        "b1.B clear",
        "b0.A occupied",
    ]
    assert opens(back) == [("b2.A clear", ("b2",)), ("b1.B clear", ("j1.t",))]
    assert strip.table.chains["t"].pieces == ("b1", "j0.t", "b0")


def test_backing_onto_a_sensor_wholly_passed_disputes_the_block() -> None:
    """Scenario 13, difference 16: a 450 mm train runs wholly into Y, and a
    throttle backs it onto Y.A, which it has been shown wholly beyond. Y is
    disputed until Y.A reads `clear` again or a person places the train."""
    strip = Strip(line(), [("X", 1000, "A"), (XY, 300, ""), ("Y", 1000, "A")])
    strip.put("t", 700, 450)
    strip.start()
    strip.place("t", "X")
    strip.keep("t", XY, "Y")
    strip.tell("t", "Y")
    strip.advance("t", 2000)

    backed = strip.back("t", 1250)

    assert backed == [("Y.A occupied", [Disputed(frozenset({"Y"}))])]
    assert strip.place("t", "Y") == [Placed("t", "Y"), Disputed(frozenset())]


def test_a_transit_passed_over_an_unknown_entry_sensor_opens_at_its_clear() -> None:
    """Scenario 9, difference 3: Y.A stops reporting before a 450 mm train
    reaches it. Y.B's `occupied` shows the nose, and X opens at it, X.B
    reading `clear`. The transit opens when Y.A reports again, `clear`."""
    strip = Strip(line(), [("X", 1000, "A"), (XY, 300, ""), ("Y", 1000, "A")])
    strip.put("t", 700, 450)
    strip.start()
    strip.place("t", "X")
    strip.keep("t", XY, "Y")
    strip.tell("t", "Y")
    strip.fail("Y.A")

    said = strip.advance("t", 2310)
    reported = strip.report("Y.A")

    assert opens(said) == [("Y.B occupied", ("X",))]
    assert opens([("Y.A reports", reported)]) == [("Y.A reports", (XY,))]
    assert strip.table.chains["t"].pieces == ("Y",)


def wholly_in_y() -> Strip:
    """A 450 mm train runs on request r1 from X wholly into Y, short of Y.B.
    The move ends at Y.A's `clear`, and so does the request."""
    strip = Strip(
        line(),
        [
            ("X", 1000, "A"),
            (XY, 300, ""),
            ("Y", 1000, "A"),
            (YZ, 300, ""),
            ("Z", 1000, "A"),
        ],
    )
    strip.put("t", 700, 450)
    strip.start()
    strip.place("t", "X")
    strip.set(XY, YZ)
    strip.launch("t", "r1", Route(("X", "Y"), (XY,)))
    strip.grant("t")
    said = strip.advance("t", 2000)
    assert said[-1] == ("Y.A clear", [Opened("t", (XY,)), MoveEnded("t")])
    strip.complete("t")
    return strip


def test_a_train_in_a_disputed_block_leaves_by_the_other_end() -> None:
    """Scenario 10, difference 5: cars are put on Y.A behind the train, which
    the whole train was shown beyond. Y is disputed, and the train is told
    out of Y by Y.B."""
    strip = wholly_in_y()
    strip.put("cars", 1350, 100)

    disputes = strip.read("Y.A", True)
    strip.launch("t", "r2", Route(("Y", "Z"), (YZ,)))
    told = strip.grant("t")

    assert disputes == [Disputed(frozenset({"Y"}))]
    assert told == [
        Kept("t", (YZ, "Z")),
        Align("t", YZ),
        Told("t", "r2", YZ, "Z", "caution", True),
    ]


def test_a_train_is_not_turned_onto_cars_behind_it() -> None:
    """The run of #2204: cars are put on Y.A behind the train, which the
    whole train was shown beyond, and Y is disputed. A request for a route
    that leaves Y by Y.A is refused before the train is turned, and Y stays
    disputed."""
    strip = wholly_in_y()
    strip.put("cars", 1350, 100)
    strip.read("Y.A", True)
    before = strip.table

    launched = strip.launch("t", "r2", Route(("Y", "X"), (XY,)))

    assert launched == [Refused("t", "held", [{"resource": "Y", "holder": ""}])]
    assert strip.table == before
    assert strip.table.chains["t"].sensors == ("Y.A", "Y.B")
    assert disputed(strip.table) == {"Y"}


def test_a_train_with_an_unknown_sensor_behind_it_is_told_out() -> None:
    """Scenario 11, difference 6: Y.A stops reporting behind the train, and
    the train is told out of Y by Y.B."""
    strip = wholly_in_y()
    strip.fail("Y.A")

    strip.launch("t", "r2", Route(("Y", "Z"), (YZ,)))
    told = strip.grant("t")

    assert told == [
        Kept("t", (YZ, "Z")),
        Align("t", YZ),
        Told("t", "r2", YZ, "Z", "caution", True),
    ]


def two_blocks() -> Layout:
    """X and Y in an oval: `xy.t` runs from X.B to Y.A and `yx.t` from Y.B
    back to X.A."""
    return Layout.from_document(
        {
            "layout": "oval",
            "blocks": {b: {"length": 1000} for b in "XY"},
            "connections": {
                "xy": {"transits": {"t": ["X.B", "Y.A"]}},
                "yx": {"transits": {"t": ["Y.B", "X.A"]}},
            },
        }
    )


def test_an_oval_of_two_blocks_keeps_the_block_ahead_once_the_tail_has_left() -> None:
    """Scenario 12, difference 11: a 600 mm train runs from X around the oval
    back to X. X is not kept ahead of it while it is kept behind it. It opens
    at X.B's `clear` with the nose in Y, and is then kept ahead."""
    strip = Strip(two_blocks(), [("X", 1000, "A"), ("xy.t", 300, ""), ("Y", 1000, "A")])
    strip.put("t", 900, 600)
    strip.start()
    strip.place("t", "X")
    strip.set("xy.t", "yx.t")
    strip.launch("t", "r1", Route(("X", "Y", "X"), ("xy.t", "yx.t")))
    told = strip.grant("t")

    behind = strip.reach("t")
    said = strip.advance("t", 1700)
    ahead = strip.reach("t")

    assert told[-1] == Told("t", "r1", "xy.t", "Y", "caution", False)
    assert behind == [Refused("t", "held", [{"resource": "X", "holder": ""}])]
    assert opens(said) == [("X.B clear", ("X",))]
    assert ahead == [Kept("t", ("yx.t", "X")), Align("t", "yx.t")]
