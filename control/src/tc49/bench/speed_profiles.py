"""A train's speed in each situation `layout` drives it through.

`layout`, the scheduler and the dispatcher run on one in-process bus, on a
straight line of blocks. A model of the train stands in for the track: it runs
at the speed last written to its address and makes the sensors read.
`tc49 speed-profiles` records the runs and draws them (`speed_figure.py`).
"""

import dataclasses
import itertools
import json
from collections.abc import Callable
from dataclasses import dataclass, field

from bus.bus import InProcessBus, Payload
from bus.clock import Clock

from tc49.dispatcher import Dispatcher
from tc49.layout import LayoutInterface, momentum
from tc49.lib.layout import STOPPING_SPEED_KMH, Layout, block_of
from tc49.lib.roster import (
    FULL_POWER_PERCENT,
    LOCOMOTIVE,
    Car,
    Colour,
    Coupled,
    Roster,
    Train,
)
from tc49.lib.settings import mm_per_s
from tc49.lib.speed_curve import ASSUMED_TOP_KMH
from tc49.scheduler import Scheduler

RECORDED_PATH = "benchmarks/expected/speed-profiles.json"
FIGURE_PATH = "docs/layout/speed-profiles.svg"
PDF_PATH = "ui/public/speed-profiles.pdf"
"""Where `tc49 speed-profiles` writes the rows and the figure, inside a
checkout. The UI serves the PDF."""

SCALE = "N"
BLOCK_MM = 1200
TRANSIT_MM = 600
"""The length of a transit: the track between one block's far sensor and the
next block's entry sensor."""
TRAIN_MM = 400
ACCELERATION_KMH_S = 20.0
DECELERATION_KMH_S = 35.0
"""The example train's rates, which no fixed rate of `layout` equals."""
MAX_SPEED_KMH = 80.0

PARAMETERS: dict[str, str | float] = {
    "scale": SCALE,
    "block_mm": BLOCK_MM,
    "transit_mm": TRANSIT_MM,
    "train_mm": TRAIN_MM,
    "acceleration": ACCELERATION_KMH_S,
    "deceleration": DECELERATION_KMH_S,
    "max_speed": MAX_SPEED_KMH,
    "full_power": FULL_POWER_PERCENT,
}
"""What every scenario uses where it says nothing else."""

STEP_S = 0.02
ROW_S = 0.5
"""The time between two recorded rows."""

EXPRESS = "express"
"""The train each scenario is about."""
LOCAL = "local"
NEVER_S = 1e9
THROTTLE = "t-1"


@dataclass
class Sample:
    """`express` after one step of the model."""

    at: float
    front: float
    """mm along the line."""
    speed: float
    """The speed last written to the train, in scale km/h."""
    limit: float | None
    """None where `layout` gives the train no speed limit."""
    aspect: str
    """The aspect of the far signal ahead of the front."""
    lever: float
    braking: bool
    shunting: bool


@dataclass
class Run:
    """What one scenario recorded."""

    title: str
    note: str
    throttle: bool
    """Whether a throttle drives the train, and not `layout`."""
    blocks: dict[str, tuple[float, float]]
    """Block to where its entry sensor and its far sensor are, in mm along the
    line."""
    given: dict[str, dict[str, float | str]]
    """Block to what the scenario gives it, empty where it gives nothing."""
    stopping: dict[str, float]
    """Block to its stopping speed."""
    maximum: float
    acceleration: float
    deceleration: float
    full_power: float
    """The scenario train's maximum speed, in scale km/h, its two rates, in
    scale km/h per second, and its full-power speed, as a percentage of its
    maximum speed."""
    samples: list[Sample] = field(default_factory=list[Sample])
    passed: dict[str, float] = field(default_factory=dict[str, float])
    """Each sensor the front reached, to when."""
    ahead: list[float] = field(default_factory=list[float])
    """The speed of the train ahead at each sample, empty where there is
    none."""
    far_stop: str | None = None
    """The block the train is asked to and makes a far stop in, None where it
    makes none."""
    shares_axis: bool = False
    """Whether its distance panel has the x axis that all runs with this set
    have in common."""


class Line:
    """The apps on a line of blocks, each entered at `.A` and left at `.B`,
    and the model of the trains on it."""

    def __init__(
        self,
        title: str,
        note: str,
        blocks: dict[str, dict[str, float | str]],
        standing: dict[str, str],
        stock: dict[str, dict[str, float]] | None = None,
        driving: str = "automatic",
        transit_mm: float = TRANSIT_MM,
        mid_block: bool = False,
    ) -> None:
        """`blocks` is each block to what it gives, a length of `BLOCK_MM`
        where it gives none. `standing` is train to the block it stands in,
        its front just past that block's far sensor. With `mid_block`
        `express` stands in the middle of its block. `stock` is train to the
        fields of its locomotive that differ from `PARAMETERS`."""
        self._names = list(blocks)
        layout = Layout.from_document(
            {
                "layout": "line",
                "blocks": {
                    name: {"length": BLOCK_MM, **given}
                    for name, given in blocks.items()
                },
                "connections": {
                    f"{here}{there}": {"transits": {"t": [f"{here}.B", f"{there}.A"]}}
                    for here, there in itertools.pairwise(self._names)
                },
            }
        )
        self._sensors: dict[str, float] = {}
        spans: dict[str, tuple[float, float]] = {}
        entry = 0.0
        for name in self._names:
            far = entry + layout.blocks[name]
            self._sensors[f"{name}.A"], self._sensors[f"{name}.B"] = entry, far
            spans[name] = (entry, far)
            entry = far + transit_mm
        self._layout = layout

        self._by_addr = {str(3 + nth): train for nth, train in enumerate(standing)}
        cars = {
            train: dataclasses.replace(
                Car(
                    "model",
                    LOCOMOTIVE,
                    TRAIN_MM,
                    addr=addr,
                    acceleration=ACCELERATION_KMH_S,
                    deceleration=DECELERATION_KMH_S,
                    max_speed=MAX_SPEED_KMH,
                ),
                **(stock or {}).get(train, {}),
            )
            for addr, train in self._by_addr.items()
        }
        roster = Roster(
            "line",
            {
                train: Train((Coupled(car),), colour=Colour.ORANGE)
                for train, car in cars.items()
            },
        )
        express = cars[EXPRESS]
        self._run = Run(
            title,
            note,
            driving == "manual",
            spans,
            blocks,
            {
                name: layout.stopping_speed.get(name, STOPPING_SPEED_KMH)
                for name in self._names
            },
            express.max_speed,
            express.acceleration,
            express.deceleration,
            express.full_power,
        )
        self._length = express.length
        self._front = {
            train: self._sensors[f"{block}.B"] + 5.0
            for train, block in standing.items()
        }
        self._speed = dict.fromkeys(standing, 0.0)
        self._readings: dict[str, str] = {}
        after = self._names.index(standing[EXPRESS]) + 1
        if mid_block:
            entry, far = spans[standing[EXPRESS]]
            self._front[EXPRESS] = entry + (far - entry + express.length) / 2
            after -= 1
        self._next = self._names[min(after, len(self._names) - 1)]
        """The block whose far signal is the next ahead of `express`'s front."""
        self._lever = 0.0
        self._braking = False
        self._shunting = False
        self._now = 0.0

        self._clock = Clock()
        self._bus = InProcessBus(self._clock)
        self._app = LayoutInterface(
            self._bus,
            layout,
            roster,
            self._clock,
            throttle_silence_s=NEVER_S,
            position=dict(standing),
            sensor_silence_s=NEVER_S,
            arrival_allowance_s=NEVER_S,
            scale=SCALE,
        )
        Scheduler(
            self._bus,
            layout,
            {train: f"{block}.A-to-B" for train, block in standing.items()},
            nonce="speed",
        )
        Dispatcher(self._bus, layout, roster, dict(standing))
        self._bus.subscribe("tc49/layout/state/wanted/traction/#", self._written)
        self._say("tc49/layout/driving_wanted", {"driving": driving})
        self._say("tc49/layout/power_wanted", {"power": "on"})
        self._say("tc49/layout/state/device/track", {"power": "on"})
        self._sense(first=True)
        self._clock.advance(self._clock.now + 1.0)
        self._act()
        self._start = self._clock.now

    def _say(self, topic: str, payload: Payload) -> None:
        self._bus.publish(topic, payload)
        self._bus.drain()

    def _act(self) -> None:
        self._app.settle()
        self._bus.drain()

    def _written(self, _topic: str, payload: Payload) -> None:
        train = self._by_addr[str(payload["addr"])]
        self._speed[train] = abs(float(payload["speed"])) * ASSUMED_TOP_KMH

    def _sense(self, first: bool = False) -> None:
        """Each sensor says what the trains make it read, where that changed."""
        for end, at in self._sensors.items():
            over = [
                train
                for train, front in self._front.items()
                if front - TRAIN_MM <= at <= front
            ]
            reading = "occupied" if over else "clear"
            if self._readings.get(end) == reading:
                continue
            self._readings[end] = reading
            self._say("tc49/layout/sensor", {"addr": end, "occupancy": reading})
            if first or EXPRESS not in over:
                continue
            self._run.passed[end] = self._now
            after = self._names.index(block_of(end)) + 1
            if end.endswith(".B") and after < len(self._names):
                self._next = self._names[after]

    def _sample(self) -> None:
        speeds = self._bus.last_values.get("tc49/layout/state/speeds", {})
        aspects = self._bus.last_values.get("tc49/dispatch/state/aspects", {})
        self._run.samples.append(
            Sample(
                self._now,
                self._front[EXPRESS],
                self._speed[EXPRESS],
                speeds.get("speeds", {}).get(EXPRESS, {}).get("limit"),
                str(aspects.get("aspects", {}).get(f"{self._next}.B", "stop")),
                self._lever,
                self._braking,
                self._shunting,
            )
        )
        if LOCAL in self._speed:
            self._run.ahead.append(self._speed[LOCAL])

    def requests(self, train: str, dest: str) -> None:
        self._say("tc49/schedule/request_wanted", {"train": train, "dest": [dest]})
        block = block_of(dest)
        centered = self._layout.stops_centered(
            block, self._length, self._layout.blocks[block]
        )
        if train == EXPRESS and not centered:
            self._run.far_stop = block

    def takes(self) -> None:
        """The throttle takes `express`."""
        self._say("tc49/layout/take_wanted", {"train": EXPRESS, "throttle": THROTTLE})

    def lever(
        self, speed: float, *, shunting: bool = False, braking: bool = False
    ) -> None:
        """The throttle's lever goes to `speed`. `more` is `shunting` or
        `braking`."""
        self._say(
            "tc49/layout/throttle_wanted",
            {
                "train": EXPRESS,
                "speed": speed,
                "throttle": THROTTLE,
                "shunting": shunting,
                "braking": braking,
            },
        )
        self._lever = float(speed)
        self._braking = braking
        self._shunting = shunting

    def runs(
        self, seconds: float, events: dict[float, Callable[[], None]] | None = None
    ) -> Run:
        """`seconds` pass: the trains move, the sensors read and `layout`
        acts. `events` is seconds from the start to what happens then."""
        due = {round(after / STEP_S): act for after, act in (events or {}).items()}
        self._sample()
        for step in range(round(seconds / STEP_S)):
            if step in due:
                due[step]()
            self._now = (step + 1) * STEP_S
            self._clock.advance(self._start + self._now)
            for train, speed in self._speed.items():
                self._front[train] += mm_per_s(speed, SCALE) * STEP_S
            self._sense()
            self._act()
            self._sample()
        return self._run


def blocks(
    names: str, **given: dict[str, float | str]
) -> dict[str, dict[str, float | str]]:
    """A block for each letter of `names`, with what `given` says of it."""
    return {name: given.get(name, {}) for name in names}


def four_blocks(
    title: str,
    note: str,
    seconds: float,
    *,
    transit_mm: float = TRANSIT_MM,
    mid_block: bool = False,
    **given: dict[str, float | str],
) -> Run:
    """`express` asked from a to d with nothing else on the line. `given` is
    as in `blocks`."""
    line = Line(
        title,
        note,
        blocks("abcd", **given),
        {EXPRESS: "a"},
        transit_mm=transit_mm,
        mid_block=mid_block,
    )
    line.requests(EXPRESS, "d.A")
    run = line.runs(seconds)
    run.shares_axis = True
    return run


def clear_road() -> Run:
    return four_blocks(
        "1. Clear road",
        "Asked from a to d, each block with the defaults. The train runs at its"
        " maximum speed and makes a far stop in d.",
        56,
    )


def first_block_passing() -> Run:
    return four_blocks(
        "2. The first block gives a passing speed",
        "Asked from a to d. b gives a passing speed of 20: the train speeds up"
        " toward 80 in the transit to b, slows to 20 in b and speeds up to 80"
        " from b's far sensor.",
        95,
        b={"passing_speed": 20},
    )


def second_block_passing() -> Run:
    return four_blocks(
        "3. The second block gives a passing speed",
        "Asked from a to d. c gives a passing speed of 20: the train runs at 80"
        " up to c, slows to 20 in c and speeds up to 80 in the transit to d.",
        94,
        c={"passing_speed": 20},
    )


def lower_passing() -> Run:
    return four_blocks(
        "4. A passing speed, then a lower one",
        "Asked from a to d. b gives a passing speed of 40 and c one of 20: the"
        " train slows to 40 in b, runs at 40 in the transit before c and slows"
        " to 20 in c.",
        108,
        b={"passing_speed": 40},
        c={"passing_speed": 20},
    )


def higher_passing() -> Run:
    return four_blocks(
        "5. A passing speed, then a higher one",
        "Asked from a to d. b gives a passing speed of 20 and c one of 40: the"
        " train slows to 20 in b and speeds up from 20 to 40 in the transit"
        " before c.",
        107,
        b={"passing_speed": 20},
        c={"passing_speed": 40},
    )


def centered() -> Run:
    return four_blocks(
        "6. A centered stop, at the block's stopping speed",
        "Asked from a to d, whose stop position is centered and stopping speed"
        " 40. The train slows to 40 in d, holds it until its tail is in, then"
        " brakes for the middle of the block.",
        48,
        d={"stop_position": "centered", "stopping_speed": 40},
    )


def comes_in_slowly() -> Run:
    return four_blocks(
        "7. A far stop, coming in below the block's stopping speed",
        "Asked from a to d, with transits of 50 mm, a passing speed of 20 in c and"
        " a stopping speed of 40 in d. The train slows to 20 in c, comes into d"
        " at about 37, speeds up to 40 and makes a far stop from there.",
        81,
        transit_mm=50,
        c={"passing_speed": 20},
        d={"stopping_speed": 40},
    )


def from_mid_block() -> Run:
    return four_blocks(
        "8. Starting from mid-block, in a block that gives a passing speed",
        "Asked from a to d, standing centered in a, which gives a passing speed"
        " of 20. The train runs at 20 to a's far sensor, then speeds up to 80.",
        68,
        mid_block=True,
        a={"passing_speed": 20},
    )


def signal_clears() -> Run:
    line = Line(
        "9. Behind a slower train: the far signal leaves stop",
        "Asked from a to d, while a train in d leaves for f at 12 km/h. c gives a"
        " passing speed of 20 and is one-way, so a train may wait there: the"
        " train slows for c's far signal, and goes to 20 once the train ahead is"
        " out of d and the signal leaves stop.",
        blocks("abcdef", c={"passing_speed": 20, "one_way": "A-to-B"}),
        {EXPRESS: "a", LOCAL: "d"},
        stock={LOCAL: {"max_speed": 12.0}},
    )
    line.requests(LOCAL, "f.A")
    line.requests(EXPRESS, "d.A")
    return line.runs(67)


def short_block() -> Run:
    line = Line(
        "10. A short block",
        "Asked from a to c, 450 mm long, with a deceleration of 10 km/h per"
        " second. The train slows at the rate the distance needs: its own"
        " deceleration does not enter a far stop.",
        blocks("abcd", c={"length": 450}),
        {EXPRESS: "a"},
        stock={EXPRESS: {"deceleration": 10.0}},
    )
    line.requests(EXPRESS, "c.A")
    return line.runs(32)


def lever() -> Run:
    line = Line(
        "11. A throttle: lever, coasting and brake",
        "Manual driving, no move. Lever to 80, down to 40, brake held and"
        " released, lever to 0.",
        blocks("ab", b={"length": 200000}),
        {EXPRESS: "a"},
        driving="manual",
    )
    line.takes()
    return line.runs(
        40,
        {
            1: lambda: line.lever(80),
            10: lambda: line.lever(40),
            21: lambda: line.lever(40, braking=True),
            24: lambda: line.lever(40),
            29: lambda: line.lever(0),
        },
    )


def shunting() -> Run:
    speed = momentum.SHUNTING_SPEED_KMH
    line = Line(
        "12. A throttle in shunting",
        f"Manual driving. Shunting on: lever to {speed:g} and to 0. Shunting off:"
        f" lever to {speed:g} and to 0.",
        blocks("ab", b={"length": 200000}),
        {EXPRESS: "a"},
        driving="manual",
    )
    line.takes()
    return line.runs(
        24,
        {
            1: lambda: line.lever(speed, shunting=True),
            6: lambda: line.lever(0, shunting=True),
            10: lambda: line.lever(speed),
            15: lambda: line.lever(0),
        },
    )


def profiles() -> list[Run]:
    """The twelve scenarios, run, in the figure's order."""
    return [
        clear_road(),
        first_block_passing(),
        second_block_passing(),
        lower_passing(),
        higher_passing(),
        centered(),
        comes_in_slowly(),
        from_mid_block(),
        signal_clears(),
        short_block(),
        lever(),
        shunting(),
    ]


def rows(run: Run) -> list[list[float | str | None]]:
    """One row each `ROW_S`: `[seconds, front, speed, limit, aspect]`, or
    `[seconds, speed, lever]` where a throttle drives the train."""
    kept = run.samples[:: round(ROW_S / STEP_S)]
    if run.throttle:
        return [
            [round(sample.at, 1), round(sample.speed, 1), round(sample.lever, 1)]
            for sample in kept
        ]
    return [
        [
            round(sample.at, 1),
            round(sample.front),
            round(sample.speed, 1),
            None if sample.limit is None else round(sample.limit, 1),
            sample.aspect,
        ]
        for sample in kept
    ]


def recorded(runs: list[Run]) -> str:
    """The text of `speed-profiles.json`: `PARAMETERS` and each run's title,
    note and rows, one row a line."""
    parameters = ",\n".join(
        f"    {json.dumps(name)}: {json.dumps(value)}"
        for name, value in PARAMETERS.items()
    )
    scenarios = ",\n".join(
        "    {\n"
        f'      "title": {json.dumps(run.title)},\n'
        f'      "note": {json.dumps(run.note)},\n'
        '      "rows": [\n'
        + ",\n".join(f"        {json.dumps(row)}" for row in rows(run))
        + "\n      ]\n    }"
        for run in runs
    )
    return (
        f'{{\n  "parameters": {{\n{parameters}\n  }},\n'
        f'  "scenarios": [\n{scenarios}\n  ]\n}}\n'
    )
