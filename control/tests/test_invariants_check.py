"""Tests of `tests/invariants.py`: when each invariant is asserted, and the
history invariants on which bus (ADR-0096)."""

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock

from tc49.lib.invariants import (
    ALLOCATION,
    ASPECTS,
    MOVING,
    POWER,
    ROUTE_CHOSEN,
)
from tests.generate import LAYOUTS, ROSTERS
from tests.harness import settled
from tests.interleaving import InterleavingBus
from tests.invariants import checked

MEET = "single-track-meet"


def bus(interleaving: bool = False) -> InProcessBus:
    """A bus being checked, which already says nothing is moving: a missing
    `moving` row reads as true (`payload.moving`). `interleaving` makes it an
    `InterleavingBus` delivering in the order things were queued."""
    watched = (
        InterleavingBus(Clock(), lambda n: 0) if interleaving else InProcessBus(Clock())
    )
    watched.publish(MOVING, {"moving": False})
    checked(watched, LAYOUTS[MEET], ROSTERS[MEET])
    watched.drain()
    return watched


def placed(holder: str) -> Payload:
    """t1 in w_main, with w_main kept for `holder`."""
    return {
        "trains": {"t1": "w_main"},
        "crossing": {},
        "kept": {holder: {"pieces": ["w_main"], "told": 1}},
    }


def test_one_apps_invariant_fails_at_the_message_that_breaks_it() -> None:
    watched = bus()
    watched.publish(ALLOCATION, placed("t2"))
    with pytest.raises(AssertionError, match="ADR-0076"):
        watched.drain()


def test_a_cross_app_invariant_waits_for_nothing_left_to_deliver() -> None:
    watched = bus()
    seen: list[str] = []
    watched.subscribe("#", lambda topic, payload: seen.append(topic))
    # Power off before the aspects follow is a moment, not a breach.
    watched.publish(ASPECTS, {"aspects": {"w_main.B": "clear"}})
    watched.publish(POWER, {"power": "off"})
    with pytest.raises(AssertionError, match="with nothing left to deliver"):
        watched.drain()
    assert seen == [MOVING, ASPECTS, POWER]


def test_a_history_invariant_fails_at_the_message_that_breaks_it() -> None:
    watched = bus()
    watched.publish(ASPECTS, {"aspects": {}})
    watched.publish(POWER, {"power": "on"})
    watched.publish(ROUTE_CHOSEN, {"id": "r1", "route": ["west_1"]})
    watched.publish(ROUTE_CHOSEN, {"id": "r1", "route": ["w_main"]})
    with pytest.raises(
        AssertionError, match="(?s)at tc49/dispatch/route_chosen.*ADR-0002"
    ):
        watched.drain()


def test_a_history_invariant_on_one_apps_topics_is_checked_under_interleaving() -> None:
    watched = bus(interleaving=True)
    watched.publish(ROUTE_CHOSEN, {"id": "r1", "route": ["west_1"]})
    with pytest.raises(AssertionError, match="ADR-0002"):
        watched.publish(ROUTE_CHOSEN, {"id": "r1", "route": ["w_main"]})


def test_a_cross_app_history_invariant_is_not_checked_under_interleaving() -> None:
    watched = bus(interleaving=True)
    watched.publish(ASPECTS, {"aspects": {}})
    watched.publish(POWER, {"power": "on"})
    watched.publish(*settled("loop_up.A"))
    watched.drain()
