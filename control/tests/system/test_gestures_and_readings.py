"""A person's gestures and detector faults, at any moment, over the assembly.

The five properties of ARCHITECTURE.md draw placements and request sequences
and then let the railroad run. The railroad also gets a person's gestures at
any moment, and detector readings no train caused, and the bugs those inputs
made were found by review rather than by a test (#806, #836, #811, #791).
This drives them as a Hypothesis state machine over the live assembly: each
step is one gesture, one reading or one turn of the live loop, and after
every message the bus delivers the rules on kept track hold (#1042), and a
train granted a move has no permanent obstacle on what is left of its route
(#1150): a reading or a placement can leave `safe()` false, so it is not what
holds here. The invariants over what the bus shows hold too
(`tests/invariants.py`, ADR-0096), and no allocation names one block for two
trains.

A split's mark, a join and "joined" are among the gestures, over a store that
answers the dispatcher's roster calls or, as a step says, does not (#2140).
The statistics count the steps taken and how far the joins came
(`teardown`): pytest's `--hypothesis-show-statistics`.

The readings are what the layout interface publishes, standing in for
hardware that reports a block emptying under a standing train or filling
with nothing there (#1154). The simulator is the binding: the physical one
publishes the same two events.
"""

import unittest
from typing import Any, cast

from bus.bus import Payload
from hypothesis import event, note, settings
from hypothesis import strategies as st
from hypothesis.stateful import (
    RuleBasedStateMachine,
    initialize,
    precondition,
    rule,
)

from tc49.dispatcher import Incremental
from tc49.dispatcher.rules import broken
from tc49.dispatcher.strategy import state_view
from tc49.lib.layout import Layout
from tc49.lib.roster import Roster
from tc49.lib.scenario import TrainSpec
from tests.generate import ENDS, LAYOUTS, ROSTERS, fixture_yaml, scenarios
from tests.harness import (
    Assembly,
    Store,
    actives,
    assemble_live,
    events,
    press,
    settled,
    ticks,
)
from tests.invariants import check as check_invariants
from tests.kept_track import placed

ALLOCATION = "tc49/dispatch/state/allocation"
ARRIVAL_WANTED = "tc49/dispatch/arrival_wanted"
DISPUTED = "tc49/dispatch/state/disputed"

UNMINTED = "nobody-minted-this"
"""A request id no scheduler minted: a stale or forged gesture's."""

UNKNOWN_ADDR = "unknown-point"
"""A point address no railroad of the library wears. The library railroads
have no points at all, so without it the point rule would draw from nothing;
a press naming an address nobody wears is still a gesture a page can send."""


def assembled(
    layout: Layout,
    roster: Roster,
    trains: dict[str, TrainSpec],
    store: Store | None = None,
) -> tuple[Assembly, list[str]]:
    """The live assembly with `trains` standing, the rules on kept track and the
    grant's held after every message, no allocation naming one block for two
    trains, and the invariants checked; and the ids of the requests submitted
    on it, a list that grows. `store`, where given, answers the dispatcher's
    calls to a store, so a split's add lands and "joined" can end a join."""
    store = store or Store(roster)
    assembly = assemble_live(
        layout,
        roster,
        trains,
        Incremental,
        reread=store.reread,
        add_train=store.add_train,
        join=store.join,
    )
    check_invariants(assembly, Incremental, reread=store.reread)
    minted: list[str] = []

    def collect(topic: str, payload: Payload) -> None:
        minted.append(str(payload["id"]))

    def table(topic: str, payload: Payload) -> None:
        assert broken(assembly.dispatcher.state.table) == [], f"after {topic} {payload}"

    def grant(topic: str, payload: Payload) -> None:
        state = assembly.dispatcher.state
        train = str(payload["train"])
        if train in actives(state):
            _cur, rem, idle, _held = state_view(state)
            assert not set(rem[train]) & set(idle), f"after granting {payload}"

    def one_train_a_block(topic: str, payload: Payload) -> None:
        blocks = list(payload["trains"].values())
        assert len(blocks) == len(set(blocks)), f"after {payload}"

    assembly.bus.subscribe("tc49/dispatch/request_submitted", collect)
    assembly.bus.subscribe("#", table)
    assembly.bus.subscribe(ALLOCATION, one_train_a_block)
    assembly.bus.subscribe("tc49/dispatch/move_granted", grant)
    assembly.bus.drain()
    return assembly, minted


def facing_pair() -> tuple[Assembly, list[str]]:
    """`t1` in east and `t2` in west on `facing-pair`, with a store."""
    layout_id = "facing-pair"
    return assembled(
        LAYOUTS[layout_id],
        ROSTERS[layout_id],
        {"t1": TrainSpec("east", "B-to-A"), "t2": TrainSpec("west", "B-to-A")},
    )


JOIN_T1: Payload = {"train": "t2", "dest": ["east"], "join": "t1"}


def test_on_joined_with_two_joins_chained_after_it() -> None:
    """`t2` is dropped on east to join `t1` three times: the first join is
    granted its last move at once, and the other two are chained after it.
    "Joined" cancelled the first chained join `no_join` with the one chained
    after it, and then cancelled that one again, which was no longer listed
    (#2140). Found by the state machine below."""
    assembly, minted = facing_pair()
    for _ in range(3):
        press(assembly, "tc49/schedule/request_wanted", JOIN_T1)

    press(assembly, ARRIVAL_WANTED, {"id": minted[0]})

    assert assembly.bus.last_values[ALLOCATION]["requests"] == []
    assert assembly.bus.last_values[ALLOCATION]["trains"] == {"t2": "east"}


def test_on_a_join_granted_its_last_move_before_it_was_listed() -> None:
    """`t1` is dropped on west to join `t2` and placed back in east, which
    ends that join. `t2` is then dropped on east to join `t1`: it stands in
    the block before, so its last move is granted before any allocation
    lists the join. The invariants knew a join only from the allocation, took
    the move for one the readings end, and read `moving: false` as a breach
    (#2140). Found by the state machine below."""
    assembly, minted = facing_pair()
    press(
        assembly,
        "tc49/schedule/request_wanted",
        {"train": "t1", "dest": ["west"], "join": "t2"},
    )
    press(assembly, "tc49/dispatch/placement_wanted", {"train": "t1", "block": "east"})

    press(assembly, "tc49/schedule/request_wanted", JOIN_T1)

    [row] = assembly.bus.last_values[ALLOCATION]["requests"]
    assert (row["id"], row["join_granted"]) == (minted[-1], True)


def test_on_removing_a_marked_train_a_join_names() -> None:
    """`t2` is dropped on east to join `t1` and granted its last move, and
    `t1` is marked split and removed. The block passes to `t1 cars` while it
    is still the end of `t2`'s join, which is cancelled `no_join` after. The
    invariants took the end of a join for a claim of its train (#2140).
    Found by the state machine below."""
    assembly, minted = facing_pair()
    press(assembly, "tc49/schedule/request_wanted", JOIN_T1)
    press(assembly, "tc49/dispatch/split_wanted", {"train": "t1", "split": True})

    press(assembly, "tc49/dispatch/placement_wanted", {"train": "t1", "block": None})

    [cancelled] = events(assembly.trace, "request_cancelled", rid=minted[0])
    assert cancelled["reason"] == "no_join"
    assert assembly.bus.last_values[ALLOCATION]["trains"]["t1 cars"] == "east"


def test_on_joined_with_another_join_naming_the_same_train() -> None:
    """On `single-track-meet`, `t1` in east_1 and `t2` in east_2 are both
    dropped on e_main to join `t3`. `t1` is granted its last move and said
    to have joined. `t1` is placed in e_main while it is still the end of
    `t2`'s join, which is cancelled `no_join` after. The invariants took the
    end of a join for a claim of its train (#2140). Found by the state
    machine below."""
    layout_id = "single-track-meet"
    assembly, minted = assembled(
        LAYOUTS[layout_id],
        ROSTERS[layout_id],
        {
            "t1": TrainSpec("east_1", "B-to-A"),
            "t2": TrainSpec("east_2", "B-to-A"),
            "t3": TrainSpec("e_main", "B-to-A"),
        },
    )
    for train in ("t1", "t2"):
        press(
            assembly,
            "tc49/schedule/request_wanted",
            {"train": train, "dest": ["e_main"], "join": "t3"},
        )

    press(assembly, ARRIVAL_WANTED, {"id": minted[0]})

    [cancelled] = events(assembly.trace, "request_cancelled", rid=minted[1])
    assert cancelled["reason"] == "no_join"
    assert assembly.bus.last_values[ALLOCATION]["trains"]["t1"] == "e_main"


def test_on_a_join_with_a_reading_on_the_next_blocks_sensor() -> None:
    """On `single-track-meet`, `t1` in west_1 is dropped on east_1 to join
    `blocker`, e_main.A reads `occupied`, and `t1` runs to w_main.B. Then
    loop_dn.A reads `occupied`: the dispatcher takes it for `t1`'s nose by
    rule 9, and disputes e_main alone. The invariants' record judged loop_dn
    disputed as well (#2221)."""
    layout_id = "single-track-meet"
    assembly, _minted = assembled(
        LAYOUTS[layout_id], ROSTERS[layout_id], {"t1": TrainSpec("west_1", "B-to-A")}
    )
    press(
        assembly,
        "tc49/dispatch/placement_wanted",
        {"train": "blocker", "block": "east_1"},
    )
    press(
        assembly,
        "tc49/schedule/request_wanted",
        {"train": "t1", "dest": ["east_1"], "join": "blocker"},
    )
    press(assembly, *settled("e_main.A"))
    ticks(assembly, 3)

    press(assembly, *settled("loop_dn.A"))

    assert assembly.bus.last_values[DISPUTED]["blocks"] == ["e_main"]


@settings(deadline=None, stateful_step_count=40)
class GesturesAndReadings(RuleBasedStateMachine):
    """One live run, driven one gesture, reading or turn at a time."""

    assembly: Assembly
    layout: Layout
    roster: Roster
    layout_id: str
    minted: list[str]
    store: Store
    reached: set[str]

    @initialize(case=scenarios(), data=st.data())
    def come_up(
        self, case: tuple[dict[str, Any], Any, Any, Any], data: st.DataObject
    ) -> None:
        doc, layout, roster, scenario = case
        note(fixture_yaml(doc))
        self.layout = layout
        self.roster = roster
        self.layout_id = doc["layout"]
        # The scenario's trains stand where it puts them; its requests are not
        # used, every request here being a drag drawn by the rules.
        self.store = Store(roster)
        self.reached = set()
        self.assembly, self.minted = assembled(
            layout, roster, scenario.trains, self.store
        )
        # Where two stand, a run may start with one dropped on the other's
        # block: from nothing, few of 40 steps take a join as far as "joined".
        standing = sorted(scenario.trains.items())
        if len(standing) > 1 and data.draw(st.booleans()):
            (train, _), (joined, spec) = standing[:2]
            self.press(
                "tc49/schedule/request_wanted",
                {"train": train, "dest": [spec.at], "join": joined},
            )

    def press(self, topic: str, payload: Payload) -> None:
        note(f"{topic} {payload}")
        press(self.assembly, topic, payload)
        self.store.landed()
        self.progress()

    def progress(self) -> None:
        """How far the joins of this run have come, in `reached`."""
        requests = self.assembly.bus.last_values[ALLOCATION]["requests"]
        for row in requests:
            if "join" in row and "route" in row:
                self.reached.add("a join under way")
            if row.get("join_granted"):
                self.reached.add("a join granted its last move")
        if self.store.joined:
            self.reached.add("joined, the store answering")
        if self.store.refused:
            self.reached.add("joined, the store not answering")

    def joins(self) -> list[str]:
        """The ids of the joins "joined" can end: those granted their last
        move."""
        requests = self.assembly.bus.last_values[ALLOCATION]["requests"]
        return [str(row["id"]) for row in requests if row.get("join_granted")]

    def trains(self) -> st.SearchStrategy[str]:
        """A train of the roster, the ones standing on the layout first: the
        library rosters hold far more trains than a case places, and a train
        off the layout goes nowhere, so drawn evenly most drags would move
        nothing."""
        on_layout = sorted(placed(self.assembly.dispatcher))
        everyone = st.sampled_from(sorted(self.roster.trains))
        return st.sampled_from(on_layout) | everyone if on_layout else everyone

    def ids(self) -> st.SearchStrategy[str]:
        return st.sampled_from([*self.minted, UNMINTED])

    def blocks(self) -> st.SearchStrategy[str]:
        return st.sampled_from(sorted(self.layout.blocks))

    @rule(data=st.data())
    def drag(self, data: st.DataObject) -> None:
        dest = data.draw(
            st.lists(
                st.sampled_from(ENDS[self.layout_id]),
                min_size=1,
                max_size=2,
                unique=True,
            )
        )
        train = data.draw(self.trains())
        self.press("tc49/schedule/request_wanted", {"train": train, "dest": dest})

    @rule(data=st.data())
    def cancel(self, data: st.DataObject) -> None:
        self.press("tc49/dispatch/cancel_wanted", {"id": data.draw(self.ids())})

    @rule(data=st.data())
    def reorder(self, data: st.DataObject) -> None:
        self.press(
            "tc49/dispatch/reorder_wanted",
            {
                "id": data.draw(self.ids()),
                "before": data.draw(st.none() | self.ids()),
            },
        )

    @rule(data=st.data())
    def point(self, data: st.DataObject) -> None:
        addrs = sorted(
            {
                point.addr
                for connection in self.layout.connections.values()
                for way in connection.points.values()
                for point in way
            }
        )
        self.press(
            "tc49/dispatch/point_wanted",
            {
                "addr": data.draw(st.sampled_from([*addrs, UNKNOWN_ADDR])),
                "position": data.draw(st.sampled_from(["closed", "thrown"])),
            },
        )

    @rule(data=st.data())
    def arrived(self, data: st.DataObject) -> None:
        self.press(ARRIVAL_WANTED, {"id": data.draw(self.ids())})

    @rule(data=st.data(), split=st.booleans())
    def split(self, data: st.DataObject, split: bool) -> None:
        event("step: split_wanted")
        self.press(
            "tc49/dispatch/split_wanted",
            {"train": data.draw(self.trains()), "split": split},
        )

    @precondition(lambda self: len(placed(self.assembly.dispatcher)) > 1)
    @rule(data=st.data())
    def join(self, data: st.DataObject) -> None:
        """A train dropped on a block another train stands in."""
        event("step: a join")
        standing = placed(self.assembly.dispatcher)
        joined = data.draw(st.sampled_from(sorted(standing)))
        train = data.draw(st.sampled_from(sorted(set(standing) - {joined})))
        self.press(
            "tc49/schedule/request_wanted",
            {"train": train, "dest": [standing[joined]], "join": joined},
        )

    @precondition(lambda self: bool(self.joins()))
    @rule(data=st.data(), answers=st.booleans())
    def joined(self, data: st.DataObject, answers: bool) -> None:
        """ "Joined" said for a join it can end, the store answering or not."""
        event("step: joined")
        self.store_answers(answers)
        self.press(ARRIVAL_WANTED, {"id": data.draw(st.sampled_from(self.joins()))})

    @rule(answers=st.booleans())
    def store_answers(self, answers: bool) -> None:
        note(f"the store {'answers' if answers else 'does not answer'}")
        self.store.answers = answers
        self.store.landed()

    @rule(power=st.sampled_from(["on", "draining", "off"]))
    def power(self, power: str) -> None:
        self.press("tc49/layout/power_wanted", {"power": power})

    @rule(data=st.data())
    def placement(self, data: st.DataObject) -> None:
        self.press(
            "tc49/dispatch/placement_wanted",
            {
                "train": data.draw(self.trains()),
                "block": data.draw(st.none() | self.blocks()),
            },
        )

    @precondition(lambda self: bool(placed(self.assembly.dispatcher)))
    @rule(data=st.data())
    def dropout(self, data: st.DataObject) -> None:
        held = sorted(set(placed(self.assembly.dispatcher).values()))
        self.press(*settled(f"{data.draw(st.sampled_from(held))}.A", False))

    @rule(data=st.data())
    def reading(self, data: st.DataObject) -> None:
        self.press(*settled(f"{data.draw(self.blocks())}.A"))

    @rule()
    def time_passes(self) -> None:
        note("a turn of the live loop")
        ticks(self.assembly, 1)
        self.store.landed()
        self.progress()

    def teardown(self) -> None:
        for reached in sorted(self.reached):
            event(f"reached: {reached}")


# Hypothesis builds the class at run time, so it is untyped to pyright.
TestGesturesAndReadings = cast(
    type[unittest.TestCase],
    GesturesAndReadings.TestCase,  # pyright: ignore[reportUnknownMemberType]
)
