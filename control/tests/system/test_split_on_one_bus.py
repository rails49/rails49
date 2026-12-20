"""A split from the mark to the new train's placement (#2128), on one bus
with `tc49.lib.invariants` held after every message: once with the
dispatcher, the scheduler and `layout`, the sensors told what the steel would
make them read, as `test_far_sensor_stop.py` has them; and once with the
dispatcher, the scheduler and the simulator.

No allocation row names one block for two trains, and the scheduler gives
the new train the facing `B-to-A` and the leading end `head`.
"""

from bus.bus import Payload

from tests.dispatcher.test_split import run_out
from tests.harness import events, kept_pieces
from tests.layout.railroad import heard
from tests.system.test_far_sensor_stop import TRAIN, Railroad

SPLIT_WANTED = "tc49/dispatch/split_wanted"
ALLOCATION = "tc49/dispatch/state/allocation"
FACING = "tc49/schedule/state/facing"
TRAIN_PLACED = "tc49/dispatch/train_placed"
CARS = f"{TRAIN} cars"


def one_train_a_block(trains: dict[str, str]) -> None:
    blocks = list(trains.values())
    assert len(blocks) == len(set(blocks)), trains


def test_the_cars_a_marked_train_leaves_become_a_train_of_their_own() -> None:
    """`freight`, in `a` nose to `a.B`, runs out to `b`. Its cars stay on
    `a.A`."""
    railroad = Railroad()
    railroad.read("a.A")
    said: list[tuple[str, Payload]] = heard(railroad.bus, "tc49/#")
    railroad.bus.publish(SPLIT_WANTED, {"train": TRAIN, "split": True})
    railroad.bus.drain()

    railroad.requests("b.A")
    railroad.read("b.A")
    railroad.read("a.B", "clear")
    railroad.read("b.A", "clear")
    railroad.read("b.B")
    railroad.arrives()

    placed = [payload for topic, payload in said if topic == TRAIN_PLACED]
    assert placed == [{"train": CARS, "block": "a"}]
    for topic, payload in said:
        if topic == ALLOCATION:
            one_train_a_block(payload["trains"])
    last = railroad.bus.last_values
    assert last[ALLOCATION]["trains"] == {TRAIN: "b", CARS: "a"}
    assert kept_pieces(last[ALLOCATION])["a"] == CARS
    assert last[FACING]["facing"][CARS] == "a.B-to-A"
    assert last[FACING]["leading"][CARS] == "head"


def test_the_simulator_runs_a_marked_train_out() -> None:
    """`freight_1` runs out of `yard_w` on `crossover-yard`."""
    assembly = run_out()

    for row in events(assembly.trace, "allocation"):
        one_train_a_block(row["trains"])
    facing = assembly.bus.last_values[FACING]
    assert facing["facing"]["freight_1 cars"] == "yard_w.B-to-A"
    assert facing["leading"]["freight_1 cars"] == "head"
