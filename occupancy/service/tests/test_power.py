"""Pausing the L1 loop, and following control's track power to do it."""

import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fake_l1 import (
    Clock,
    FakeChecks,
    FakeDetector,
    FakeScorer,
    FakeSource,
    UnstalledSettings,
    loaded,
    picture,
    step,
    step_each,
    wait_for,
    write_archive,
)
from paho.mqtt import client as paho
from paho.mqtt.enums import CallbackAPIVersion
from rails49_testing.broker import Broker

from occupancy_service.l1 import L1Entry, L1Loop, L1Result
from occupancy_service.power import PowerGate, PowerSettings, is_off

SENSORS = {"s1": (160.0, 120.0)}
OCCUPIED = {"s1": L1Entry("occupied", confidence=0.9)}
POWER_OFF = {"s1": L1Entry("unknown", reason="track power off")}
TOPIC = "tc49/layout/state/power"


def _archive(tmp_path: Path) -> Path:
    """An archive with a reference image, so that the drift check reads frames."""
    folder = write_archive(tmp_path / "archive", SENSORS)
    (folder / "first.png").write_bytes(picture())
    return folder


def _loop(
    tmp_path: Path,
    source: FakeSource,
    scorer: FakeScorer | None = None,
    checks: FakeChecks | None = None,
    detector: FakeDetector | None = None,
    clock: Callable[[], float] = time.monotonic,
    **settings: Any,
) -> L1Loop:
    """A loop with no thread, whose detector and drift check take a frame at each step."""
    settings = {"drift_every": 0, "detect_every": 0, **settings}
    return loaded(
        L1Loop(
            UnstalledSettings(_archive(tmp_path), **settings),
            source,
            scorer or FakeScorer({"s1": 0.9}),
            make_drift_check=checks or FakeChecks(),
            detector=detector or FakeDetector(),
            clock=clock,
        )
    )


def test_while_paused_nothing_is_scored_detected_or_checked_for_drift(tmp_path: Path) -> None:
    source = FakeSource()
    source.show(picture())
    scorer, checks, detector = FakeScorer({"s1": 0.9}), FakeChecks(), FakeDetector()
    loop = _loop(tmp_path, source, scorer, checks, detector)
    assert step_each(loop).l1 == OCCUPIED
    assert (scorer.calls, checks.reads, detector.runs) == (1, 1, 1)

    loop.pause(True)
    result = loop.latest()
    assert result.l1 == POWER_OFF
    assert not result.scores
    source.show(picture())
    assert {name: step(loop, name) for name in loop.steps()} == dict.fromkeys(("l1", "l0", "drift"))
    assert (scorer.calls, checks.reads, detector.runs) == (1, 1, 1)
    assert loop.latest().l1 == POWER_OFF


def test_after_a_pause_the_reason_stands_until_the_first_result(tmp_path: Path) -> None:
    source = FakeSource()
    source.show(picture())
    scorer = FakeScorer({"s1": 0.9})
    loop = _loop(tmp_path, source, scorer)
    step(loop)
    loop.pause(True)
    loop.pause(False)

    frame = source.show(picture())
    during: list[L1Result] = []
    scorer.meanwhile = lambda: during.append(loop.latest())
    step(loop)
    result = loop.latest()

    assert [read.l1 for read in during] == [POWER_OFF]
    assert (result.frame, result.l1) == (frame, OCCUPIED)


def test_a_scorer_that_hangs_after_a_pause_reads_scoring_stalled(tmp_path: Path) -> None:
    clock = Clock()
    source = FakeSource(clock)
    source.show(picture())
    scorer = FakeScorer({"s1": 0.9})
    loop = _loop(tmp_path, source, scorer, clock=clock, stalled_after=1)
    step(loop)
    loop.pause(True)
    clock.now += 5
    loop.pause(False)  # The time until a stall counts from here.
    read: list[dict[str, L1Entry]] = []

    def hang() -> None:
        for seconds in (1, 0.001):
            clock.now += seconds
            read.append(dict(loop.latest().l1))

    scorer.meanwhile = hang
    source.show(picture())
    step(loop)
    assert read == [POWER_OFF, {"s1": L1Entry("unknown", reason="scoring stalled")}]


def test_a_result_scored_as_the_pause_came_is_dropped(tmp_path: Path) -> None:
    source = FakeSource()
    source.show(picture())
    scorer = FakeScorer({"s1": 0.9})
    loop = _loop(tmp_path, source, scorer)
    scorer.meanwhile = lambda: loop.pause(True)
    step(loop)

    result = loop.latest()
    assert scorer.calls == 1
    assert result.l1 == POWER_OFF
    assert not result.scores


def test_a_lost_camera_reads_no_frames_while_paused(tmp_path: Path) -> None:
    source = FakeSource()
    source.show(picture())
    loop = _loop(tmp_path, source)
    step(loop)
    loop.pause(True)

    source.state = "lost"
    assert loop.latest().l1["s1"].reason == "no frames"
    source.state = "ok"
    assert loop.latest().l1 == POWER_OFF


@pytest.mark.parametrize(
    ("payload", "off"),
    [
        (b'{"power": "off"}', True),
        (b'{"power": "off", "stamp": 3}', True),
        (b'{"power": "on"}', False),
        (b'{"power": "draining"}', False),
        (b'{"power": "OFF"}', False),
        (b'{"power": "off"', False),
        (b'["off"]', False),
        (b"off", False),
        (b"", False),
        (b"\xff", False),
    ],
)
def test_only_power_off_reads_off(payload: bytes, off: bool) -> None:
    assert is_off(payload) is off


class Pauses:
    """Stands in for the loop, and keeps whether it is paused."""

    def __init__(self) -> None:
        self.paused = False

    def pause(self, paused: bool) -> None:
        self.paused = paused


def publish(broker: Broker, payload: bytes) -> None:
    """``payload`` on the power topic, retained as control's row is."""
    client = paho.Client(CallbackAPIVersion.VERSION2, protocol=paho.MQTTv311)
    client.connect("127.0.0.1", broker.port)
    client.loop_start()
    try:
        client.publish(TOPIC, payload, qos=1, retain=True).wait_for_publish(5)
    finally:
        client.disconnect()
        client.loop_stop()


@pytest.fixture
def gate(broker: Broker) -> Iterator[tuple[PowerGate, Pauses]]:
    loop = Pauses()
    gate = PowerGate(PowerSettings(TOPIC, "127.0.0.1", broker.port), loop)
    gate.start()
    yield gate, loop
    gate.stop()


def test_a_retained_off_pauses_the_loop_on_connect(broker: Broker) -> None:
    publish(broker, b'{"power": "off"}')
    loop = Pauses()
    gate = PowerGate(PowerSettings(TOPIC, "127.0.0.1", broker.port), loop)
    gate.start()
    try:
        wait_for(lambda: loop.paused)
    finally:
        gate.stop()


@pytest.mark.parametrize("payload", [b'{"power": "on"}', b'{"power": "draining"}', b"?"])
def test_anything_but_off_resumes_the_loop(
    broker: Broker, gate: tuple[PowerGate, Pauses], payload: bytes
) -> None:
    _, loop = gate
    publish(broker, b'{"power": "off"}')
    wait_for(lambda: loop.paused)

    publish(broker, payload)
    wait_for(lambda: not loop.paused)


def test_a_lost_broker_resumes_the_loop_and_a_new_one_is_followed(
    broker: Broker, gate: tuple[PowerGate, Pauses]
) -> None:
    _, loop = gate
    publish(broker, b'{"power": "off"}')
    wait_for(lambda: loop.paused)

    broker.kill()
    wait_for(lambda: not loop.paused)

    broker.start()
    publish(broker, b'{"power": "off"}')
    wait_for(lambda: loop.paused)
