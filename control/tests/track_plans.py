"""The track plans the property suite draws: a one-way dog bone, with or
without a single-track branch, and a single line with a reversing loop at each
end. They are those of #2280.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

LENGTH = 1200
"""How long a block is, in mm."""

MAX_TRAIN_LENGTH = 1000
"""The maximum train length, in mm."""


@dataclass(frozen=True)
class Plan:
    """A track plan: the tracks of each station, reversing loops and passing
    stations included, the blocks between the stations, those of all of these
    that are one-way, each run from A to B, and the ends each connection's
    transits join."""

    stations: tuple[tuple[str, ...], ...]
    lines: tuple[str, ...]
    one_way: frozenset[str]
    connections: Mapping[str, Sequence[tuple[str, str]]]

    @property
    def tracks(self) -> tuple[str, ...]:
        """The tracks of every station."""
        return tuple(track for station in self.stations for track in station)

    def document(self, admits: Mapping[str, Sequence[str]]) -> dict[str, Any]:
        """The layout document, with each block of `admits` open to those train
        kinds alone."""
        return {
            "layout": "drawn",
            "max_train_length": MAX_TRAIN_LENGTH,
            "blocks": {
                block: {
                    "length": LENGTH,
                    **({"one_way": "A-to-B"} if block in self.one_way else {}),
                    **({"admits": list(admits[block])} if block in admits else {}),
                }
                for block in (*self.tracks, *self.lines)
            },
            "connections": {
                name: {
                    "transits": {f"t{n}": list(ends) for n, ends in enumerate(pairs)}
                }
                for name, pairs in self.connections.items()
            },
        }


def dog_bone(stations: int, tracks: int, line: int, branch: bool = False) -> Plan:
    """One-way traffic round `stations` stations of `tracks` tracks, with
    `line` blocks from each to the next. The branch is a single track of two
    blocks. It leaves the line behind station 0, ends in a reversing loop of
    two tracks, and comes back into the line towards station 1."""
    tracks_of = [
        tuple(f"s{i}_{track}" for track in range(tracks)) for i in range(stations)
    ]
    lines = [f"l{i}_{n}" for i in range(stations) for n in range(line)]
    one_way = {*lines, *(track for station in tracks_of for track in station)}
    connections: dict[str, list[tuple[str, str]]] = {}
    for i, station in enumerate(tracks_of):
        after = (i + 1) % stations
        connections[f"out{i}"] = [(f"{track}.B", f"l{i}_0.A") for track in station]
        connections[f"in{after}"] = [
            (f"l{i}_{line - 1}.B", f"{track}.A") for track in tracks_of[after]
        ]
        for n in range(line - 1):
            connections[f"l{i}_{n}"] = [(f"l{i}_{n}.B", f"l{i}_{n + 1}.A")]
    if branch:
        connections["out0"] += [(f"{track}.B", "b_0.A") for track in tracks_of[0]]
        connections["out0"] += [("b_0.A", "l0_0.A")]
        connections["b"] = [("b_0.B", "b_1.A")]
        connections["x"] = [("b_1.B", f"x_{n}.{end}") for n in range(2) for end in "AB"]
        tracks_of.append(("x_0", "x_1"))
        lines += ["b_0", "b_1"]
    return Plan(tuple(tracks_of), tuple(lines), frozenset(one_way), connections)


def single_line(passing: int, tracks: int, line: int) -> Plan:
    """A single line with a station of `tracks` tracks in a reversing loop at
    each end, `passing` stations of two tracks between them, and `line` blocks
    between neighbours."""
    connections: dict[str, list[tuple[str, str]]] = {}
    lines = [f"l{i}_{n}" for i in range(passing + 1) for n in range(line)]
    for i in range(passing + 1):
        for n in range(line - 1):
            connections[f"l{i}_{n}"] = [(f"l{i}_{n}.B", f"l{i}_{n + 1}.A")]
    between = [(f"p{i}_0", f"p{i}_1") for i in range(passing)]
    for i, station in enumerate(between):
        connections[f"west{i}"] = [
            (f"l{i}_{line - 1}.B", f"{track}.A") for track in station
        ]
        connections[f"east{i}"] = [(f"{track}.B", f"l{i + 1}_0.A") for track in station]
    ends = [tuple(f"s{i}_{track}" for track in range(tracks)) for i in range(2)]
    for i, end in enumerate(("l0_0.A", f"l{passing}_{line - 1}.B")):
        connections[f"loop{i}"] = [
            (end, f"{track}.{side}") for track in ends[i] for side in "AB"
        ]
    return Plan(
        (ends[0], *between, ends[1]), tuple(lines), frozenset[str](), connections
    )
