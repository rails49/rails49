"""candidates(): the route chooser (DISPATCH.md, route selection).

Routes to every surviving arrival end are merged into one list, filtered to
those whose every block fits the train and none beyond the origin is out of use
(#1152), closed to the train, or a one-way block entered against its direction,
ordered by transit count, then by how many route blocks are congested
(#33), then by lexicographically smallest block-id sequence, and capped by the
single `k` budget. A route passes one end of each via in order, entering its
block by that end. Between two consecutive points (the origin, each via, the
arrival) no block or transit comes twice. The caller names the congested blocks
and the blocks out of use, so the answer is a function of `(layout, state)` and
stays deterministic. While the railroad's settings say `short_blocks` the
caller passes it, and the fit filter is lifted: a route may end in or pass
through a block shorter than the train (#1287).
"""

from collections.abc import Sequence
from collections.abc import Set as AbstractSet

from tc49.dispatcher.rules import Route
from tc49.lib.layout import Layout, block_of, opposite_end
from tc49.lib.roster import LIGHT_ENGINE


def closed_to(
    layout: Layout, kind: str | None, named: AbstractSet[str]
) -> frozenset[str]:
    """The blocks no route of a train of `kind` takes: those that do not admit
    it, but for the ones its request has `named`. A light engine goes
    anywhere."""
    if kind == LIGHT_ENGINE:
        return frozenset()
    return frozenset(
        block
        for block, kinds in layout.admits.items()
        if kind not in kinds and block not in named
    )


def candidates(
    layout: Layout,
    origin: str,
    depart_end: str,
    arrivals: tuple[str, ...],
    train_length: int,
    k: int,
    congested: AbstractSet[str] = frozenset(),
    out_of_use: AbstractSet[str] = frozenset(),
    *,
    vias: Sequence[AbstractSet[str]] = (),
    short_blocks: bool = False,
    closed: AbstractSet[str] = frozenset(),
) -> list[Route]:
    """`vias` in route order, each a set of block ends; empty means none.
    `closed` is what `closed_to` gives for the train's request."""
    points = (*vias, frozenset(arrivals))
    routes: dict[Route, None] = {}  # drops a route found twice, keeps found order

    def extend(
        exit_end: str,
        blocks: tuple[str, ...],
        transits: tuple[str, ...],
        point: int,
        start: int,
    ) -> None:
        """`point` indexes the point the route heads for from the last one,
        and `start` the block of that last point."""
        for transit, end_across in layout.transits_at(exit_end):
            block_across = block_of(end_across)
            arrives = end_across in points[point]
            closes = bool(vias) and arrives and block_across == blocks[start]
            if transit in transits[start:]:
                continue  # none twice between two consecutive points
            if block_across in blocks[start:] and not closes:
                continue  # ... but with a via, may end in the block it began in
            if block_across in closed or not layout.may_enter(end_across):
                continue
            if not short_blocks and layout.blocks[block_across] < train_length:
                continue  # the train must fit every block of the route
            if block_across in out_of_use:
                continue  # left out before `k` is spent, so another is found
            path = (blocks + (block_across,), transits + (transit,))
            onward = opposite_end(end_across)
            if arrives:
                if point == len(points) - 1:
                    routes[Route(*path)] = None
                else:
                    extend(onward, *path, point + 1, len(blocks))
            if not closes:
                extend(onward, *path, point, start)

    extend(depart_end, (origin,), (), 0, 0)
    return sorted(
        routes,
        key=lambda r: (
            len(r.transits),
            len(set(r.blocks[1:]) & congested),
            r.blocks,
        ),
    )[:k]
