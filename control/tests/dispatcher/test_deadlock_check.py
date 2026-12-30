"""The deadlock check at the bus: no train is told a move that leads to trains
waiting for each other.

Scenarios 1 and 2 of #2174, the tests of rule 6 of `docs/dispatcher/RULES.md`,
differences 9 and 10, and scenario 7 of that doc. That a failure stops one
train and not the others is in `test_out_of_use.py` and
`tests/system/test_safety_conditions.py`.
"""

from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import ON, Refusal

from tc49.bench.runner import assemble_live
from tc49.dispatcher import Dispatcher
from tc49.dispatcher.dispatch import SETTINGS
from tc49.lib.layout import Layout
from tc49.lib.scenario import TrainSpec
from tests.dispatcher.test_lock_rules import (
    REQUEST_SUBMITTED,
    SET,
    deliver,
    every_transit,
)
from tests.harness import POWER, events, press, settled, stock, ticks
from tests.invariants import check, checked


class Railroad:
    """A dispatcher on a bus of its own, with every sensor `clear`, every
    transit set, the power on and `short_blocks` on. No `layout` and no
    simulator, which knows no train lengths: the test gives the readings.
    The invariants are checked."""

    def __init__(
        self, layout: Layout, at: dict[str, str], lengths: dict[str, int]
    ) -> None:
        roster = stock(**lengths)
        self.bus = InProcessBus(Clock())
        self._said: list[tuple[str, Payload]] = []
        Dispatcher(self.bus, layout, roster, at)
        self.bus.subscribe(
            "tc49/dispatch/#",
            lambda topic, payload: self._said.append((topic, payload)),
        )
        checked(self.bus, layout, roster)
        deliver(self.bus, SETTINGS, {"short_blocks": True})
        self.reads(*(f"{b}.{end} clear" for b in sorted(layout.blocks) for end in "AB"))
        deliver(self.bus, SET, {"transits": every_transit(layout)})
        deliver(self.bus, POWER, {"power": ON})

    def wants(self, train: str, depart: str, dest: str, *via: str) -> None:
        deliver(
            self.bus,
            REQUEST_SUBMITTED,
            {
                "id": f"{train}-1",
                "train": train,
                "depart": depart,
                "dest": [dest],
                "via": [[end] for end in via],
            },
        )

    def reads(self, *readings: str) -> None:
        """Each reading `<sensor> occupied` or `<sensor> clear` in turn."""
        for reading in readings:
            sensor, level = reading.split()
            deliver(self.bus, *settled(sensor, level == "occupied"))

    def told(self, train: str) -> list[str]:
        """The blocks `train` was told into, in order."""
        return [
            payload["into"]
            for topic, payload in self._said
            if topic == "tc49/dispatch/move_granted" and payload["train"] == train
        ]

    def refused(self, train: str) -> bool:
        """Whether a refusal of `train`'s request was published."""
        return any(
            topic == "tc49/dispatch/grant_refused" and payload["id"] == f"{train}-1"
            for topic, payload in self._said
        )


# -- rule 6: scenarios 1 and 2 of #2174 ---------------------------------------


def a_block_behind(length: int) -> Railroad:
    """`a`, `length` long, on its way from X by Y and Z to P, told into Y with
    its nose in. `b` in W is to run through Z to X. `c`, on its way from D to
    E, has its tail on the transit that crosses the one from Y to Z, so `a` is
    not told into Z though Z is open."""
    layout = Layout.from_document(
        {
            "layout": "a-block-behind",
            "blocks": {
                **{block: {"length": 2000} for block in "XZPWDE"},
                "Y": {"length": 1000},
            },
            "connections": {
                "j": {
                    "transits": {
                        "xy": ["X.B", "Y.A"],
                        "yz": ["Y.B", "Z.A"],
                        "zx": ["Z.A", "X.A"],
                        "de": ["D.B", "E.A"],
                    },
                    "concurrent": [["xy", "yz"], ["xy", "zx"], ["xy", "de"]],
                },
                "k": {"transits": {"zp": ["Z.B", "P.A"], "wz": ["W.B", "Z.B"]}},
            },
        }
    )
    railroad = Railroad(
        layout, {"a": "X", "b": "W", "c": "D"}, {"a": length, "b": 500, "c": 500}
    )
    railroad.wants("c", "D.B", "E.A")
    railroad.reads("D.B occupied", "E.A occupied", "D.B clear")
    railroad.wants("a", "X.B", "P.A", "Y.A")
    railroad.reads("X.B occupied", "Y.A occupied")
    assert railroad.told("a") == ["Y"]
    return railroad


def test_a_long_train_at_rest_with_its_tail_in_the_block_behind() -> None:
    """Scenario 1: `a` stands at Y's far sensor with its tail in X. `b` is not
    told into Z, where it would wait for X and `a` for Z. It goes once `a` is
    past."""
    railroad = a_block_behind(length=1500)
    railroad.reads("Y.B occupied")

    railroad.wants("b", "W.B", "X.A")

    assert railroad.told("b") == []
    assert railroad.refused("b")

    railroad.reads("E.A clear")

    assert railroad.told("a") == ["Y", "Z"]
    assert railroad.told("b") == []

    railroad.reads("Z.A occupied", "X.B clear", "Y.A clear", "Z.B occupied")
    railroad.reads("Y.B clear", "Z.A clear", "P.A occupied", "Z.B clear", "P.A clear")

    assert railroad.told("a") == ["Y", "Z", "P"]
    assert railroad.told("b") == ["Z"]


def test_a_long_train_at_rest_with_its_tail_on_a_transit() -> None:
    """Scenario 2, difference 10: `a` stands at Y's far sensor with its tail on
    the transit from X, which conflicts with the one from W to V. `b` is not
    told into W, where it would wait for that transit and `a` for W. It goes
    once `a` is past. `c` holds `a` in Y as in scenario 1."""
    layout = Layout.from_document(
        {
            "layout": "a-transit-behind",
            "blocks": {
                **{block: {"length": 2000} for block in "XWVPRDE"},
                "Y": {"length": 1000},
            },
            "connections": {
                "c": {
                    "transits": {
                        "xy": ["X.B", "Y.A"],
                        "wv": ["W.B", "V.A"],
                        "wp": ["W.B", "P.A"],
                    },
                    "concurrent": [["xy", "wp"]],
                },
                "w": {
                    "transits": {
                        "yw": ["Y.B", "W.A"],
                        "rw": ["R.B", "W.A"],
                        "de": ["D.B", "E.A"],
                    },
                    "concurrent": [["rw", "de"]],
                },
            },
        }
    )
    railroad = Railroad(
        layout, {"a": "X", "b": "R", "c": "D"}, {"a": 1100, "b": 500, "c": 500}
    )
    railroad.wants("c", "D.B", "E.A")
    railroad.reads("D.B occupied", "E.A occupied", "D.B clear")
    railroad.wants("a", "X.B", "P.A", "Y.A")
    railroad.reads("X.B occupied", "Y.A occupied", "X.B clear", "Y.B occupied")
    assert railroad.told("a") == ["Y"]

    railroad.wants("b", "R.B", "V.A")

    assert railroad.told("b") == []
    assert railroad.refused("b")

    railroad.reads("E.A clear")

    assert railroad.told("a") == ["Y", "W"]
    assert railroad.told("b") == []

    railroad.reads("Y.A clear", "W.A occupied", "Y.B clear", "W.A clear")
    railroad.reads("W.B occupied", "P.A occupied", "W.B clear", "P.A clear")

    assert railroad.told("a") == ["Y", "W", "P"]
    assert railroad.told("b") == ["W"]


def test_the_block_behind_a_train_on_a_move_is_told_until_it_opens() -> None:
    """Difference 9: `a` is on its move into Y, and `b` is not told into Z
    while X is kept behind `a`. X opens at X.B's `clear` with the nose in Y."""
    railroad = a_block_behind(length=500)
    railroad.wants("b", "W.B", "X.A")

    assert railroad.told("b") == []

    railroad.reads("X.B clear")

    assert railroad.told("b") == ["Z"]


# -- scenario 7 ---------------------------------------------------------------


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


def test_two_trains_on_a_single_line() -> None:
    """Scenario 7: `a` runs from W1 to E1. `b`, to run from E2 to W2, would
    meet it on the line. It waits `unsafe`, naming `a`, and starts once `a`
    has arrived."""
    assembly = assemble_live(
        single_line(),
        stock(a=400, b=400),
        {"a": TrainSpec("W1", "A-to-B"), "b": TrainSpec("E2", "B-to-A")},
    )
    check(assembly)
    for train, dest in (("a", "E1.A"), ("b", "W2.B")):
        press(
            assembly,
            "tc49/schedule/request_wanted",
            {"train": train, "dest": [dest]},
        )

    refused = events(assembly.trace, "grant_refused")[-1]
    assert refused["reason"] == Refusal.UNSAFE
    assert {each["holder"] for each in refused["obstacles"]} == {"a"}

    ticks(assembly, 60)

    said = events(assembly.trace)
    arrived = [
        at for at, line in enumerate(said) if line["event"] == "request_completed"
    ]
    started = next(
        at
        for at, line in enumerate(said)
        if line["event"] == "move_granted" and line["train"] == "b"
    )
    assert len(arrived) == 2
    assert arrived[0] < started
