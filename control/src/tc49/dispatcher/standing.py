"""How far ahead a train's track is kept before it is told a move, so that it
does not stop across a junction (DISPATCH.md, Locking)."""

from collections.abc import Sequence

from tc49.lib.layout import Layout, is_block


def moves_to_stand(
    layout: Layout, length: int, under: Sequence[str], ahead: Sequence[str]
) -> int:
    """How many moves of `ahead`, a transit and a block each in the order
    run, a train `length` mm long that covers `under`, tail first, makes
    before it stands across no transit that conflicts with another; all of
    them where it never does. A transit counts no length."""
    track, moves = list(under), len(ahead) // 2
    for n in range(1, moves + 1):
        track = _covered(layout, length, [*track, *ahead[2 * n - 2 : 2 * n]])
        if not any(layout.conflicting(p) for p in track if not is_block(p)):
            return n
    return moves


def _covered(layout: Layout, length: int, track: list[str]) -> list[str]:
    """The pieces at the head of `track` that a train `length` mm long covers
    with its nose at the far end of the last."""
    total = 0
    for i in range(len(track) - 1, -1, -1):
        if is_block(track[i]):
            total += layout.blocks[track[i]]
            if total >= length:
                return track[i:]
    return track
