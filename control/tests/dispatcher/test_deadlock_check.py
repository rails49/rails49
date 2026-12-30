"""The deadlock check at the bus: no train is told a move that leads to trains
waiting for each other.

Scenarios 1 and 2 of #2174, the tests of rule 6 of `docs/dispatcher/RULES.md`,
difference 10, and scenario 7 of that doc. That a failure stops one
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
        self.dispatcher = Dispatcher(self.bus, layout, roster, at)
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

    def completed(self) -> list[str]:
        """The ids of the requests completed, in order."""
        return [
            payload["id"]
            for topic, payload in self._said
            if topic == "tc49/dispatch/request_completed"
        ]

    def refused(self, train: str) -> bool:
        """Whether a refusal of `train`'s request was published."""
        return bool(self.refusals(train))

    def refusals(self, train: str) -> list[tuple[str, object]]:
        """Each refusal of `train`'s request published, as reason and
        obstacles."""
        return [
            (payload["reason"], payload["obstacles"])
            for topic, payload in self._said
            if topic == "tc49/dispatch/grant_refused" and payload["id"] == f"{train}-1"
        ]


# -- rule 6: scenarios 1 and 2 of #2174 ---------------------------------------


def at_rest(length: int) -> Railroad:
    """`a`, `length` long, has run from S through X to Y, a block of 1000 mm,
    and stands at Y's far sensor with no request. `b` in V wants E, through X
    and over the transit from X to E, which crosses the one from X to Y."""
    layout = Layout.from_document(
        {
            "layout": "a-train-at-rest",
            "blocks": {
                **{block: {"length": 2000} for block in "VSPE"},
                "X": {"length": 1000},
                "Y": {"length": 1000},
            },
            "connections": {
                "s": {"transits": {"vs": ["V.B", "S.A"]}},
                "t": {"transits": {"sx": ["S.B", "X.A"]}},
                "j": {"transits": {"xy": ["X.B", "Y.A"], "xe": ["X.B", "E.A"]}},
                "k": {"transits": {"yp": ["Y.B", "P.A"]}},
            },
        }
    )
    railroad = Railroad(layout, {"a": "S", "b": "V"}, {"a": length, "b": 500})
    railroad.wants("a", "S.B", "Y.A")
    railroad.reads("S.B occupied", "X.A occupied", "S.B clear")
    railroad.reads("X.B occupied", "Y.A occupied", "X.A clear")
    assert railroad.told("a") == ["X", "Y"]
    return railroad


def goes_once_a_is_past(railroad: Railroad, *tail: str) -> None:
    """`a` is sent on to P and runs there, its tail clearing at `tail`; then
    `b` runs to E."""
    deliver(
        railroad.bus,
        REQUEST_SUBMITTED,
        {"id": "a-2", "train": "a", "depart": "Y.B", "dest": ["P.A"], "via": []},
    )
    assert railroad.told("a") == ["X", "Y", "P"]
    assert railroad.told("b") == []

    railroad.reads("P.A occupied", *tail, "Y.A clear", "Y.B clear")
    railroad.reads("V.B occupied", "S.A occupied", "V.B clear")
    railroad.reads("S.B occupied", "X.A occupied", "S.A clear")

    assert railroad.told("b") == ["S", "X", "E"]


def test_a_long_train_at_rest_with_its_tail_in_the_block_behind() -> None:
    """Scenario 1: `a`, 1500 mm, stands with its tail in X. `b` is given no
    leg, which would leave it waiting in S for X: it is refused `held`,
    naming X and `a`. It goes once `a` is past."""
    railroad = at_rest(length=1500)
    railroad.reads("Y.B occupied")

    railroad.wants("b", "V.B", "E.A")

    assert railroad.told("b") == []
    assert railroad.refusals("b") == [
        (Refusal.HELD, [{"resource": "X", "holder": "a"}])
    ]
    goes_once_a_is_past(railroad, "X.B clear")


def test_a_long_train_at_rest_with_its_tail_on_a_transit() -> None:
    """Scenario 2, difference 10: `a`, 1100 mm, stands with its tail on the
    transit from X to Y. `b` is given no leg, which would leave it waiting in
    X for the transit to E: it is refused `held`, naming that transit and
    `a`. It goes once `a` is past."""
    railroad = at_rest(length=1100)
    railroad.reads("X.B clear", "Y.B occupied")

    railroad.wants("b", "V.B", "E.A")

    assert railroad.told("b") == []
    assert railroad.refusals("b") == [
        (Refusal.HELD, [{"resource": "j.xe", "holder": "a"}])
    ]
    goes_once_a_is_past(railroad)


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
    meet it on the line. It waits `held`, naming `a`, which comes the other
    way, and starts once `a` has arrived."""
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
    assert refused["reason"] == Refusal.HELD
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
