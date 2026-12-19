"""What track a running dispatcher keeps for a train.

Every test that drives a dispatcher reads its locks, the blocks its trains are
recorded in, what they occupy and what they cross through these functions, and
not off the dispatcher's state. A test that builds a `Table` or a `State`
itself reads what it built.
"""

from tc49.dispatcher import Dispatcher


def kept_for(dispatcher: Dispatcher, piece: str) -> str | None:
    """The train the block or transit `piece` is locked to, or `None`."""
    return dispatcher.state.locks.get(piece)


def kept(dispatcher: Dispatcher) -> dict[str, str]:
    """Every locked block and transit with its train."""
    return dict(dispatcher.state.locks)


def placed_in(dispatcher: Dispatcher, train: str) -> str | None:
    """The block `train` is recorded in, or `None`."""
    return dispatcher.state.block_of.get(train)


def placed(dispatcher: Dispatcher) -> dict[str, str]:
    """Every placed train with its block."""
    return dict(dispatcher.state.block_of)


def occupied_by(dispatcher: Dispatcher, train: str) -> list[str]:
    """What `train` occupies, tail to head. Empty for a train that occupies
    nothing."""
    return list(dispatcher.state.occupied.get(train, ()))


def crossing(dispatcher: Dispatcher, train: str) -> str | None:
    """The transit `train` is crossing, or `None`."""
    return dispatcher.state.crossing.get(train)


def crossings(dispatcher: Dispatcher) -> dict[str, str]:
    """Every crossing train with its transit."""
    return dict(dispatcher.state.crossing)
