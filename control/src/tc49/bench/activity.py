"""The activity run: how many trains move while every train keeps asking for
work (docs/bench/BENCHMARKS.md)."""

from dataclasses import dataclass
from random import Random

from bus.bus import Bus, Payload

from tc49.bench.metrics import parse
from tc49.bench.replay import REQUEST_WANTED
from tc49.bench.runner import assemble_live, find_assets, placement, railroad
from tc49.lib.layout import FACINGS
from tc49.lib.scenario import TrainSpec
from tc49.store import AssetStore

RUN_S = 3 * 3600.0
"""How long a run lasts, in simulated seconds."""

type Stations = tuple[tuple[str, ...], tuple[str, ...]]

STATIONS: dict[str, Stations] = {
    "dog-bone": (("W1", "W2", "W3"), ("E1", "E2", "E3")),
    "single-line-loops": (("N1", "N2", "N3", "N4"), ("S1", "S2", "S3", "S4")),
}
"""The tracks of the two end stations of each layout with an activity run."""


@dataclass(frozen=True)
class Activity:
    """What a run measured, each defined in docs/bench/METRICS.md."""

    moving: float
    arrivals: int
    longest_stand: float  # seconds


def activity(trace: str, seconds: float) -> Activity:
    """The metrics of a run of `seconds`. What the trace says later than that is
    not counted, and a trace that ends earlier counts as unchanged to the end."""
    lines = [line for line in parse(trace) if line["time"] <= seconds]
    pictures = [line for line in lines if line["event"] == "allocation"]
    ends = [picture["time"] for picture in pictures[1:]] + [seconds]
    moved = longest_stand = 0.0
    stood: dict[str, float] = {}  # train -> how long it has stood with a request
    for picture, end in zip(pictures, ends):
        lasted = end - picture["time"]
        if lasted == 0:  # replaced at the same moment, so it was never the case
            continue
        moved += len(picture["crossing"]) * lasted
        asking = {request["train"] for request in picture["requests"]}
        stood = {
            train: stood.get(train, 0.0) + lasted
            for train in asking - picture["crossing"].keys()
        }
        longest_stand = max([longest_stand, *stood.values()])
    arrivals = sum(line["event"] == "request_completed" for line in lines)
    return Activity(moved / seconds, arrivals, longest_stand)


def run(layout_id: str, seed: int = 0, seconds: float = RUN_S) -> str:
    """The trace of a run of `layout_id`. `seed` says where its trains start and
    which way each faces."""
    layout, roster = railroad(AssetStore(find_assets()), layout_id)
    stations = STATIONS[layout_id]
    drawn = Random(seed)
    tracks = drawn.sample([*stations[0], *stations[1]], len(roster.trains))
    trains = {
        train: TrainSpec(track, layout.one_way.get(track) or drawn.choice(FACINGS))
        for train, track in zip(roster.trains, tracks)
    }
    assembly = assemble_live(layout, roster, trains)
    Asking(assembly.bus, stations, placement(trains))
    assembly.simulator.run_live(
        seconds, sleep=lambda _: None, stop=lambda: assembly.clock.now >= seconds
    )
    return assembly.trace


class Asking:
    """Asks for every track of the other end station, for each train at the
    start and again each time its request has completed."""

    def __init__(self, bus: Bus, stations: Stations, stands: dict[str, str]) -> None:
        self._bus = bus
        # Train -> the station it is in, and the other one.
        self._stations = {
            train: stations if at in stations[0] else stations[::-1]
            for train, at in stands.items()
        }
        self._train_of: dict[str, str] = {}  # request id -> its train
        bus.subscribe("tc49/dispatch/request_submitted", self._on_submitted)
        bus.subscribe("tc49/dispatch/request_completed", self._on_completed)
        for train in stands:
            self._ask(train)

    def _ask(self, train: str) -> None:
        _, other = self._stations[train]
        self._bus.publish(REQUEST_WANTED, {"train": train, "dest": list(other)})

    def _on_submitted(self, topic: str, payload: Payload) -> None:
        self._train_of[payload["id"]] = payload["train"]

    def _on_completed(self, topic: str, payload: Payload) -> None:
        train = self._train_of.pop(payload["id"])
        left, arrived = self._stations[train]
        self._stations[train] = arrived, left
        self._ask(train)
