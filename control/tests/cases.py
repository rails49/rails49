"""Drawn cases: a railroad, its trains and the work they are given.

`tests/generate.py` draws the work alone, over the library railroads and their
own rosters. Here the layout is drawn too (`tests/track_plans.py`), with the
train types some blocks admit and each train's length, kind and priority. The
requests are drawn so that trains meet, follow each other, turn, change places
and wait: most name the tracks of a station, the block another train stands in,
or the train's own.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

import yaml
from hypothesis import strategies as st

from tc49.lib.layout import Layout, block_of
from tc49.lib.roster import LOCOMOTIVE, Car, Colour, Coupled, Roster, Train
from tc49.lib.scenario import Scenario, validate_scenario
from tests.generate import LAYOUTS
from tests.track_plans import LONGEST, Plan, dog_bone, single_line

DOG_BONE = "dog bone"
BRANCH = "dog bone with a branch"
SINGLE_LINE = "single line"
LIBRARY = "library"
KINDS = (DOG_BONE, BRANCH, SINGLE_LINE, LIBRARY)
"""The kinds of layout a case is drawn on."""

STATIONS = {
    "single-track-meet": (
        ("loop_dn", "loop_up"),
        ("west_1", "west_2"),
        ("east_1", "east_2"),
    ),
    "crossover-yard": (("up_w", "dn_w"), ("up_e", "dn_e"), ("yard_w",), ("yard_e",)),
    "facing-pair": (("west",), ("east",)),
}
"""The tracks of each station of the library railroads."""

LENGTHS = (400, 700, LONGEST)
TRAIN_TYPES: tuple[str, ...] = ("passenger", "freight", "mixed", "special")
HAULED = {
    "light engine": (),
    "passenger": ("passenger",),
    "freight": ("freight",),
    "mixed": ("passenger", "freight"),
    "special": ("special",),
}
"""Each train kind, and what a train of it hauls."""


@dataclass(frozen=True)
class Case:
    """A drawn case. `text` is the whole of it, for a failure to show."""

    layout: Layout
    roster: Roster
    scenario: Scenario
    text: str


def _train(kind: str, length: int, priority: int | None) -> Train:
    """A train of `kind`, `length` mm long: a locomotive and what it hauls."""
    hauled = HAULED[kind]
    each = length // (len(hauled) + 1)
    cars = [Car("hauled", what, each) for what in hauled]
    engine = Car("engine", LOCOMOTIVE, length - each * len(hauled))
    return Train(
        tuple(Coupled(car) for car in (engine, *cars)), priority, colour=Colour.ORANGE
    )


def _more(draw: st.DrawFn, most: int) -> int:
    """A number from 1 to `most`, each as many times as likely as 1."""
    return draw(st.sampled_from([n for n in range(1, most + 1) for _ in range(n)]))


def _plan(draw: st.DrawFn, kind: str) -> Plan:
    if kind == SINGLE_LINE:
        return single_line(_more(draw, 3), _more(draw, 3), draw(st.integers(1, 2)))
    stations = draw(st.integers(2, 3))
    return dog_bone(stations, _more(draw, 3), draw(st.integers(1, 3)), kind == BRANCH)


def _railroad(
    draw: st.DrawFn, kind: str
) -> tuple[Layout, tuple[tuple[str, ...], ...], dict[str, Any]]:
    """A layout of `kind`, with the train types up to two of its blocks admit,
    the tracks of each of its stations, and what it was drawn from."""

    def admitted(blocks: tuple[str, ...]) -> dict[str, list[str]]:
        types = st.lists(st.sampled_from(TRAIN_TYPES), min_size=1, unique=True)
        return draw(st.dictionaries(st.sampled_from(blocks), types, max_size=2))

    if kind == LIBRARY:
        # Two blocks let no train past another, so they come less often.
        name = draw(st.sampled_from((*STATIONS, *tuple(STATIONS)[:2])))
        admits = admitted(tuple(sorted(LAYOUTS[name].blocks)))
        kinds = {block: frozenset(types) for block, types in admits.items()}
        layout = replace(LAYOUTS[name], admits=kinds)
        return layout, STATIONS[name], {"layout": name, "admits": admits}
    plan = _plan(draw, kind)
    # Mostly tracks: a line block closed to a train often closes the line.
    document = plan.document(admitted((*plan.tracks * 3, *plan.lines)))
    return Layout.from_document(document), plan.stations, document


@st.composite
def cases(draw: st.DrawFn, kind: str, max_trains: int = 4, max_vias: int = 1) -> Case:
    """One case on a layout of `kind`: the layout, then the trains and where
    they stand, then the requests of each, all of which go in at the start of
    the run."""
    layout, stations, railroad = _railroad(draw, kind)
    blocks = sorted(layout.blocks)
    tracks = [track for station in stations for track in station]

    # Most often every train stands in a station, so that the lines are open.
    in_stations = len(tracks) > 2 and draw(st.sampled_from((True, True, True, False)))
    standing = tracks if in_stations else blocks
    most = 3 if kind == LIBRARY else max_trains
    count = _more(draw, min(most, len(standing) - 1))
    at = draw(
        st.lists(st.sampled_from(standing), min_size=count, max_size=count, unique=True)
    )
    stock: dict[str, dict[str, Any]] = {
        f"t{i + 1}": {
            "kind": draw(st.sampled_from(tuple(HAULED))),
            "length": draw(st.sampled_from(LENGTHS)),
            "priority": draw(st.none() | st.integers(1, 2)),
        }
        for i in range(count)
    }
    roster = Roster(
        layout.name,
        {
            train: _train(each["kind"], each["length"], each["priority"])
            for train, each in stock.items()
        },
    )

    def some(among: Sequence[str]) -> list[str]:
        """Up to three of the ends trains come into `among` by."""
        ends = [
            end
            for block in among
            for end in (f"{block}.A", f"{block}.B")
            if end in layout.end_connection and layout.may_enter(end)
        ]
        each = st.sampled_from(ends)
        return sorted(draw(st.lists(each, min_size=1, max_size=3, unique=True)))

    def destination(train: int, stands: set[str]) -> list[str]:
        """Where `train` is to go from whichever block of `stands` it stands
        in. A layout with terminal blocks has no way back into them."""
        loops = not layout.terminal_blocks
        others = [s for s in stations if loops or not stands & set(s)]
        whats = ["station"] * 3 + ["another's"] * 2 + ["ends", "any"] + ["own"] * loops
        what = draw(st.sampled_from(whats))
        if what == "station":
            return list(draw(st.sampled_from(others or stations)))
        if what == "another's":
            return [at[(train + draw(st.integers(1, count))) % count]]
        if what == "own":
            return [at[train]]
        return some(tracks if what == "ends" else blocks)

    through = [s for s in stations if not layout.terminal_blocks & set(s)]

    def vias() -> list[list[str]]:
        """Mostly none, and otherwise up to `max_vias`, each of tracks of one
        station."""
        found: list[list[str]] = []
        some_vias = (0, 0, *range(1, max_vias + 1))
        for _ in range(draw(st.sampled_from(some_vias)) if through else 0):
            station = draw(st.sampled_from(through))
            found.append(list(station) if draw(st.booleans()) else some(station))
        return found

    def leaving(stands: set[str]) -> str:
        """The letter of an end by which a train may leave whichever block of
        `stands` it stands in, or of either end where there is none."""

        def open_at(end: str) -> bool:
            one_way = block_of(end) in layout.one_way
            return end in layout.end_connection and not (
                one_way and layout.may_enter(end)
            )

        letters = [
            letter
            for letter in ("B", "A")
            if all(open_at(f"{block}.{letter}") for block in stands)
        ]
        return draw(st.sampled_from(letters or ["B", "A"]))

    requests: list[dict[str, Any]] = []
    for i, block in enumerate(at):
        stands = {block}
        for working in range(draw(st.integers(1, 3))):
            out = leaving(stands)
            to = destination(i, stands)
            requests.append(
                {
                    "train": f"t{i + 1}",
                    # Where the request before leaves the train is not known.
                    "from": f"{block}.{out}" if working == 0 else out,
                    "to": to,
                    "via": vias(),
                }
            )
            stands = {block_of(end) for end in to}
    doc = {
        "scenario": "drawn",
        "layout": layout.name,
        "trains": {
            f"t{i + 1}": {"at": block, "facing": "A-to-B"} for i, block in enumerate(at)
        },
        "requests": requests,
    }
    text = {"railroad": railroad, "roster": stock, "scenario": doc}
    return Case(
        layout,
        roster,
        validate_scenario(doc, layout, roster),
        yaml.safe_dump(text, sort_keys=False, default_flow_style=None),
    )
