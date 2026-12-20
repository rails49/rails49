"""What track a running dispatcher keeps for a train.

Every test that drives a dispatcher reads the track kept for each train, the
blocks its trains are recorded in, what they occupy and what they cross
through these functions, and not off the dispatcher's state. They read the
rules' table (`rules.picture`). A test that builds a `Table` itself reads
what it built.
"""

from tc49.dispatcher import Dispatcher
from tc49.dispatcher.rules import picture


def kept_for(dispatcher: Dispatcher, piece: str) -> str | None:
    """The train the block or transit `piece` is kept for, or `None`."""
    return kept(dispatcher).get(piece)


def kept(dispatcher: Dispatcher) -> dict[str, str]:
    """Every kept block and transit with its train."""
    return {
        piece: train
        for train, chain in dispatcher.state.table.chains.items()
        for piece in chain.pieces
    }


def placed_in(dispatcher: Dispatcher, train: str) -> str | None:
    """The block `train` is recorded in, or `None`."""
    return placed(dispatcher).get(train)


def placed(dispatcher: Dispatcher) -> dict[str, str]:
    """Every placed train with its block."""
    return dict(picture(dispatcher.state.table)["trains"])


def occupied_by(dispatcher: Dispatcher, train: str) -> list[str]:
    """What `train` occupies, tail to head: its kept track up to the block it
    is recorded in, and the transit it is crossing. Empty for a train that
    occupies nothing."""
    chain = dispatcher.state.table.chains.get(train)
    if chain is None:
        return []
    at = chain.pieces.index(placed(dispatcher)[train])
    on = list(chain.pieces[: at + 1])
    transit = crossing(dispatcher, train)
    return on if transit is None else [*on, transit]


def crossing(dispatcher: Dispatcher, train: str) -> str | None:
    """The transit `train` is crossing, or `None`."""
    return crossings(dispatcher).get(train)


def crossings(dispatcher: Dispatcher) -> dict[str, str]:
    """Every crossing train with its transit."""
    return dict(picture(dispatcher.state.table)["crossing"])
