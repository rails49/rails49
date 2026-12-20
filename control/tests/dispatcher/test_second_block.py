"""A train's second block is asked for while its move runs (#2093).

The dispatcher of `reversing-loops` on a bus of its own, with the power on and
no `layout` or simulator: the test says which transits are set and what each
sensor reads. Three trains, each 250 long, meet at the block `CW`:

- `r` stands in `CW` and leaves it for `A1`, so `CW` is held until its tail
  leaves.
- `p` runs from `C3b` through `C3a` and `CW` to `A2`: its move into `C3a` has
  `CW` as its second block.
- `q` runs from `CE1` through `C2` and `CW` to `A3`: its move into `C2` has
  `CW` as its second block, and its next move needs `CW`.
"""

from collections.abc import Mapping

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import OFF, ON

from tc49.bench.runner import DEFAULT_K, reported
from tc49.dispatcher import Dispatcher, Incremental
from tc49.lib.layout import Layout
from tc49.lib.roster import Roster
from tc49.store import AssetStore
from tests.dispatcher.test_lock_rules import deliver, every_transit
from tests.harness import ASSETS, POWER, settled, train
from tests.invariants import POINTS_BEHIND_A_PROCEED, checked

ALIGN = "tc49/layout/align"
ASPECTS = "tc49/dispatch/state/aspects"
CANCEL_WANTED = "tc49/dispatch/cancel_wanted"
OVERDUE = "tc49/layout/state/overdue"
REQUEST_SUBMITTED = "tc49/dispatch/request_submitted"
SET = "tc49/layout/state/set"
UNKNOWN_SENSORS = "tc49/layout/state/unknown_sensors"

NO_WANTED_POINT = POINTS_BEHIND_A_PROCEED | {"adr_0022_points_set_for_the_crossing"}
"""The invariants on the points a train runs over: no `layout` here writes
`wanted/point`."""

P_INTO_CW = "j4.C3a_B__CW_B"
Q_INTO_CW = "j4.C2_B__CW_B"

ROUTES = {
    "r": ("CW.A", "A1.A"),
    "p": ("C3b.B", "A2.A"),
    "q": ("CE1.A", "A3.A"),
}
"""Each train's departure end and arrival end."""

PLACED = {"r": "CW", "p": "C3b", "q": "CE1"}

LEAVES = {"r": ("CW.A", "A1.A"), "p": ("C3b.B", "C3a.A"), "q": ("CE1.A", "C2.A")}
"""For each train's first move, the sensor it leaves by and the one it enters
by."""


class Railroad:
    """The dispatcher of `reversing-loops` with `placed` standing, each train
    of the priority `priorities` gives it, or none, and every transit set but
    `unset`. Everything it publishes is kept, with each `align`, and the
    invariants are checked throughout, but for those on the points."""

    def __init__(
        self,
        placed: Mapping[str, str] = PLACED,
        priorities: Mapping[str, int] | None = None,
        unset: tuple[str, ...] = (),
    ) -> None:
        layout = AssetStore(ASSETS).get("reversing-loops")
        assert isinstance(layout, Layout)
        ranks = priorities or {}
        roster = Roster("test", {name: train(250, ranks.get(name)) for name in placed})
        self.bus = reported(InProcessBus(Clock()), layout)
        self._said: list[tuple[str, Payload]] = []
        Dispatcher(
            self.bus, layout, roster, dict(placed), Incremental(layout, DEFAULT_K)
        )
        for topic in ("tc49/dispatch/#", ALIGN):
            self.bus.subscribe(
                topic, lambda topic, payload: self._said.append((topic, payload))
            )
        checked(self.bus, layout, roster, without=NO_WANTED_POINT)
        deliver(self.bus, POWER, {"power": ON})
        self.transits = [t for t in every_transit(layout) if t not in unset]
        self.set()

    def set(self, *more: str) -> None:
        """`state/set` listing every transit set so far and `more`."""
        self.transits += more
        deliver(self.bus, SET, {"transits": sorted(self.transits)})

    def power(self, state: str) -> None:
        deliver(self.bus, POWER, {"power": state})

    def wants(self, name: str, depart: str | None = None) -> None:
        """`name` asks for its route (`ROUTES`), as request `<name>-1`,
        departing by `depart` where given."""
        stated, arrival = ROUTES[name]
        depart = depart or stated
        deliver(
            self.bus,
            REQUEST_SUBMITTED,
            {"id": f"{name}-1", "train": name, "depart": depart, "dest": [arrival]},
        )

    def reads(self, *sensors: str, occupied: bool = True) -> None:
        """Each of `sensors` settling in turn, occupied or clear."""
        for sensor in sensors:
            deliver(self.bus, *settled(sensor, occupied))

    def head_in(self, name: str) -> None:
        """`name`'s first move: the sensor it leaves by, then the one it
        enters by, read occupied."""
        self.reads(*LEAVES[name])

    def cancels(self, name: str) -> None:
        deliver(self.bus, CANCEL_WANTED, {"id": f"{name}-1"})

    def overdue(self, *names: str) -> None:
        """`state/overdue` listing `names`."""
        trains = [
            {"train": name, "into": "C3a", "reason": "no arrival"} for name in names
        ]
        deliver(self.bus, OVERDUE, {"trains": trains})

    def not_reporting(self, *sensors: str) -> None:
        """`state/unknown_sensors` listing `sensors`."""
        listed = [
            {"sensor": sensor, "reason": "no report for 10 s", "reported": True}
            for sensor in sensors
        ]
        deliver(self.bus, UNKNOWN_SENSORS, {"sensors": listed})

    def frees_cw(self) -> None:
        """`r` runs into `A1`, and its tail leaves `CW`."""
        self.reads(*LEAVES["r"])
        self.reads("CW.A", occupied=False)

    def said(self, leaf: str) -> list[Payload]:
        """Each `tc49/dispatch/<leaf>` the dispatcher published, in order."""
        return [p for t, p in self._said if t == f"tc49/dispatch/{leaf}"]

    def locked(self, name: str) -> list[list[str]]:
        """What each `track_kept` to `name` named."""
        return [p["pieces"] for p in self.said("track_kept") if p["train"] == name]

    def granted(self, name: str) -> list[tuple[str, str]]:
        """Each `move_granted` to `name`: the block it enters and its aspect."""
        return [
            (p["into"], p["aspect"])
            for p in self.said("move_granted")
            if p["train"] == name
        ]

    def refused(self, name: str) -> list[Payload]:
        return [p for p in self.said("grant_refused") if p["id"] == f"{name}-1"]

    def aligned(self) -> list[str]:
        """The transit each `align` named, in order."""
        return [
            f"{p['connection']}.{p['transit']}" for t, p in self._said if t == ALIGN
        ]

    def shows(self, end: str) -> str:
        return self.bus.last_values[ASPECTS]["aspects"][end]


def test_a_second_block_held_at_the_grant_is_given_when_it_is_released() -> None:
    """`p` is granted its move into `C3a` at `caution`, `CW` being held by `r`.
    `r` runs into `A1`, and `p` is given nothing until the reading that shows
    `r`'s tail out of `CW`. In that reading's sweep `p` is given `CW` while
    its move runs: the transit into it is locked and aligned. Once that
    transit is set the signal out of `C3a` leaves `stop`."""
    railroad = Railroad(unset=(P_INTO_CW,))
    railroad.wants("r")
    railroad.wants("p")
    assert railroad.granted("p") == [("C3a", "caution")]
    railroad.head_in("r")
    assert [P_INTO_CW, "CW"] not in railroad.locked("p")
    assert P_INTO_CW not in railroad.aligned()

    railroad.reads("CW.A", occupied=False)

    assert railroad.locked("p")[-1] == [P_INTO_CW, "CW"]
    assert railroad.aligned()[-1] == P_INTO_CW
    assert railroad.granted("p") == [("C3a", "caution")]
    assert railroad.shows("C3a.B") == "stop"

    railroad.set(P_INTO_CW)

    assert railroad.shows("C3b.B") == "clear"
    assert railroad.shows("C3a.B") == "caution"


def started_waiting_for_points(first: str) -> Railroad:
    """`r` under way out of `CW`. `p` and `q` started, `first` admitted before
    the other, each with no move outstanding: `p` waits for its points in
    `C3b`, and `q` is in `C2`, refused `CW`. The power is then off while `r`
    frees `CW` and `p`'s points are set, so the sweep that turns it on offers
    `p` and `q` their moves together."""
    railroad = Railroad(unset=("j3.C3a_A__C3b_B",))
    railroad.wants("r")
    for name in (first, "q" if first == "p" else "p"):
        railroad.wants(name)
    railroad.head_in("q")
    assert railroad.granted("p") == []
    assert railroad.refused("q")[-1]["obstacles"] == [{"resource": "CW", "holder": "r"}]
    railroad.power(OFF)
    railroad.frees_cw()
    railroad.set("j3.C3a_A__C3b_B")
    return railroad


@pytest.mark.parametrize("first", ["p", "q"])
def test_a_move_takes_a_block_before_another_train_takes_it_as_its_second(
    first: str,
) -> None:
    """`p` is due its move into `C3a`, with `CW` its second block, and `q`
    its move into `CW`, in one sweep: `q` gets `CW`, whichever was admitted
    first, and `p` moves at `caution`."""
    railroad = started_waiting_for_points(first)

    railroad.power(ON)

    assert [into for into, _ in railroad.granted("q")] == ["C2", "CW"]
    assert railroad.granted("p") == [("C3a", "caution")]
    assert [Q_INTO_CW, "CW"] in railroad.locked("q")
    assert [P_INTO_CW, "CW"] not in railroad.locked("p")


def test_a_waiting_request_starts_before_a_running_train_takes_its_block() -> None:
    """`q` waits in `C2` for `CW`, which `r` holds, while `p` waits for its
    points. In the sweep that grants `p` its move into `C3a`, with `CW` its
    second block, `q` starts with `CW`."""
    railroad = Railroad(placed={**PLACED, "q": "C2"}, unset=("j3.C3a_A__C3b_B",))
    railroad.wants("r")
    railroad.wants("p")
    railroad.wants("q", depart="C2.B")
    assert railroad.refused("q")[-1]["obstacles"] == [{"resource": "CW", "holder": "r"}]
    railroad.power(OFF)
    railroad.frees_cw()
    railroad.set("j3.C3a_A__C3b_B")

    railroad.power(ON)

    assert railroad.locked("q")[:2] == [["C2"], [Q_INTO_CW, "CW"]]
    assert railroad.granted("p") == [("C3a", "caution")]
    assert [P_INTO_CW, "CW"] not in railroad.locked("p")


PRIORITIES = pytest.mark.parametrize(
    ("priorities", "winner"),
    [
        ({"p": 2, "q": 1}, "q"),
        ({"p": 1, "q": 1}, "p"),
        ({}, "p"),
        ({"q": 1}, "q"),
    ],
    ids=["higher-admitted-later", "equal", "none", "none-loses-to-one"],
)
"""`p` is admitted before `q`. The higher priority, the lower number, wins;
between equal priorities, or none, the one admitted first."""

INTO_CW = {"p": P_INTO_CW, "q": Q_INTO_CW}


def both_refused_cw(priorities: Mapping[str, int]) -> Railroad:
    """`r` under way out of `CW`, and `p` and `q`, `p` admitted first, each
    with its move into the block before `CW` granted, `CW` held as its second
    block."""
    railroad = Railroad(priorities=priorities)
    railroad.wants("r")
    railroad.wants("p")
    railroad.wants("q")
    assert railroad.granted("p") == [("C3a", "caution")]
    assert railroad.granted("q") == [("C2", "caution")]
    return railroad


@PRIORITIES
def test_two_trains_wanting_one_block_for_their_moves_by_priority(
    priorities: Mapping[str, int], winner: str
) -> None:
    """`p` in `C3a` and `q` in `C2`, each refused its move into `CW`, which
    `r` holds. The reading that frees `CW` grants it to one of them."""
    railroad = both_refused_cw(priorities)
    railroad.head_in("p")
    railroad.head_in("q")

    railroad.frees_cw()

    loser = "q" if winner == "p" else "p"
    assert railroad.granted(winner)[-1][0] == "CW"
    assert [INTO_CW[winner], "CW"] in railroad.locked(winner)
    assert all("CW" not in each for each in railroad.locked(loser))


@PRIORITIES
def test_two_trains_wanting_one_block_as_their_second_by_priority(
    priorities: Mapping[str, int], winner: str
) -> None:
    """`p` and `q` each with its move outstanding, each refused `CW` as its
    second block. The reading that frees `CW` gives it to one of them."""
    railroad = both_refused_cw(priorities)

    railroad.frees_cw()

    loser = "q" if winner == "p" else "p"
    assert railroad.locked(winner)[-1] == [INTO_CW[winner], "CW"]
    assert all("CW" not in each for each in railroad.locked(loser))
    assert railroad.refused(winner) == railroad.refused(loser) == []


def p_waiting_for_cw() -> Railroad:
    """`r` under way out of `CW`, and `p` with its move into `C3a`
    outstanding, refused `CW` as its second block."""
    railroad = Railroad(placed={"r": "CW", "p": "C3b"})
    railroad.wants("r")
    railroad.wants("p")
    assert railroad.locked("p") == [["C3b"], ["j3.C3a_A__C3b_B", "C3a"]]
    return railroad


def test_a_cancelled_train_is_given_no_second_block() -> None:
    railroad = p_waiting_for_cw()
    railroad.cancels("p")

    railroad.frees_cw()

    assert railroad.locked("p") == [["C3b"], ["j3.C3a_A__C3b_B", "C3a"]]


def test_an_overdue_train_is_given_its_second_block_at_the_sweep_after_it() -> None:
    """Listed on `state/overdue`, `p` is given no `CW` in the sweep that frees
    it. The row leaving it out sweeps nothing, and the next sweep, here the
    reading of `p`'s exit, gives it `CW`."""
    railroad = p_waiting_for_cw()
    railroad.overdue("p")
    railroad.frees_cw()
    railroad.overdue()

    assert railroad.locked("p") == [["C3b"], ["j3.C3a_A__C3b_B", "C3a"]]

    railroad.reads("C3b.B")

    assert railroad.locked("p")[-1] == [P_INTO_CW, "CW"]


def test_a_train_entering_a_block_out_of_use_is_given_its_second_block_after() -> None:
    """`C3a` is out of use while `CW` is freed, so `p` is given no `CW`. The
    sensor reporting again gives it `CW`."""
    railroad = p_waiting_for_cw()
    railroad.not_reporting("C3a.B")
    railroad.frees_cw()

    assert railroad.locked("p") == [["C3b"], ["j3.C3a_A__C3b_B", "C3a"]]

    railroad.not_reporting()

    assert railroad.locked("p")[-1] == [P_INTO_CW, "CW"]


def test_a_train_entering_a_disputed_block_is_given_its_second_block_after() -> None:
    """`C3a`'s far sensor, which has read clear, reads occupied before `p`'s
    nose is in, which no train explains, so `C3a` is disputed while `CW` is
    freed and `p` is given no `CW`. The sensor reading clear ends the dispute
    and gives it `CW`."""
    railroad = p_waiting_for_cw()
    railroad.reads("C3a.B", occupied=False)
    railroad.reads("C3b.B", "C3a.B")
    assert railroad.bus.last_values["tc49/dispatch/state/disputed"]["blocks"] == ["C3a"]
    railroad.frees_cw()

    assert railroad.locked("p") == [["C3b"], ["j3.C3a_A__C3b_B", "C3a"]]

    railroad.reads("C3a.B", occupied=False)

    assert railroad.locked("p")[-1] == [P_INTO_CW, "CW"]


def test_a_second_block_is_kept_from_a_train_of_higher_priority() -> None:
    """`p` holds `CW` as its second block. `q`, of a higher priority, comes
    into `C2` and is refused `CW`, held by `p`, which keeps it."""
    railroad = Railroad(placed={"p": "C3b", "q": "CE1"}, priorities={"q": 1})
    railroad.wants("p")
    assert railroad.locked("p")[-1] == [P_INTO_CW, "CW"]
    railroad.wants("q")
    railroad.head_in("q")

    assert railroad.refused("q")[-1]["obstacles"][0]["holder"] == "p"
    assert all("CW" not in p["pieces"] for p in railroad.said("track_opened"))


def test_a_second_block_refused_publishes_nothing_and_no_third_is_taken() -> None:
    """`p`'s second block is refused in every sweep while `r` holds `CW`, with
    no `grant_refused`. Once given `CW`, `p` takes nothing beyond it while the
    move runs."""
    railroad = p_waiting_for_cw()
    railroad.reads("C3b.B")
    railroad.reads(*LEAVES["r"])

    assert railroad.refused("p") == []

    railroad.reads("CW.A", occupied=False)
    railroad.reads("A1.A", occupied=False)

    assert railroad.locked("p") == [
        ["C3b"],
        ["j3.C3a_A__C3b_B", "C3a"],
        [P_INTO_CW, "CW"],
    ]
    assert railroad.refused("p") == []


def test_a_grant_shows_clear_where_its_second_block_is_locked_in_the_sweep() -> None:
    """With every transit set, `p`'s launch and the move after it each lock
    the second block in the sweep that grants the move, and each grant says
    `clear`, as the signal it leaves by then shows."""
    railroad = Railroad(placed={"p": "C3b"})
    railroad.wants("p")

    assert railroad.granted("p") == [("C3a", "clear")]

    railroad.head_in("p")

    assert railroad.granted("p") == [("C3a", "clear"), ("CW", "clear")]
    assert railroad.shows("C3a.B") == "clear"
