"""The threads of the scoring loop, the detector's loop and the drift check: what wakes each, that a
stop ends each wait, and that a slow drift check delays no L1. What one step of them does is in the
tests of each."""

import threading
from collections.abc import Callable
from pathlib import Path

import pytest
from fake_l1 import (
    Clock,
    FakeChecks,
    FakeDetector,
    FakeScorer,
    FakeSource,
    UnstalledSettings,
    picture,
    running,
    wait_for,
    write_archive,
)

from occupancy_service import l1
from occupancy_service.l1 import L1Entry, L1Loop
from occupancy_service.l1_changes import L1Change

SENSORS = {"s1": (160.0, 120.0)}
LOOPS = ["l1", "l0", "drift"]


class Loops:
    """An ``L1Loop`` with a detector and a drift check, which each wait a minute after a run."""

    def __init__(self, tmp_path: Path) -> None:
        self.folder = write_archive(tmp_path / "a", SENSORS)
        (self.folder / "first.png").write_bytes(picture())
        self.clock = Clock()
        self.source = FakeSource(self.clock)
        self.wakes = self.source.wakes
        self.scorer = FakeScorer({"s1": 0.9})
        self.detector = FakeDetector()
        self.checks = FakeChecks()
        self.loop = L1Loop(
            UnstalledSettings(self.folder, drift_every=60, detect_every=60),
            self.source,
            self.scorer,
            self.checks,
            self.detector,
            clock=self.clock,
        )
        self.loop.load()

    def took_one(self, name: str) -> bool:
        """Waits until that loop has taken a frame, one more at each call."""
        fakes = {"l1": self.scorer, "l0": self.detector, "drift": self.checks}
        return fakes[name].started.acquire(timeout=5)

    def taken(self, name: str) -> int:
        """The frames that loop has taken."""
        return {"l1": self.scorer.calls, "l0": self.detector.runs, "drift": self.checks.reads}[name]

    def name_a_reference(self, name: str) -> None:
        """Reload with ``name`` as the reference image."""
        write_archive(self.folder, SENSORS, reference=name)
        self.loop.reload()


@pytest.mark.parametrize("name", LOOPS)
def test_a_frame_that_comes_as_a_loop_goes_to_sleep_wakes_it(tmp_path: Path, name: str) -> None:
    loops = Loops(tmp_path)
    loops.wakes.asleep[name] = loops.source.show
    with running(loops.loop):
        assert loops.took_one(name)


def test_one_frame_wakes_every_loop(tmp_path: Path) -> None:
    loops = Loops(tmp_path)
    asleep = threading.Semaphore(0)
    loops.wakes.asleep = dict.fromkeys(LOOPS, asleep.release)
    with running(loops.loop):
        for _ in LOOPS:
            assert asleep.acquire(timeout=5)
        loops.source.show()
        assert [loops.took_one(name) for name in LOOPS] == [True] * 3


def track_power(loop: L1Loop, paused: bool) -> None:
    loop.pause(paused)


def classifier(loop: L1Loop, paused: bool) -> None:
    loop.set_classifier_paused(paused)


def detector(loop: L1Loop, paused: bool) -> None:
    assert loop.set_detector_paused(paused)


@pytest.mark.parametrize(
    ("name", "pause"),
    [
        ("l1", track_power),
        ("l1", classifier),
        ("l0", track_power),
        ("l0", detector),
        ("drift", track_power),
    ],
)
def test_a_resume_that_comes_as_a_loop_goes_to_sleep_wakes_it(
    tmp_path: Path, name: str, pause: Callable[[L1Loop, bool], None]
) -> None:
    loops = Loops(tmp_path)
    loops.source.show()
    if name != "l1":
        classifier(loops.loop, True)  # So that no result wakes the loop.
    pause(loops.loop, True)
    loops.wakes.asleep[name] = lambda: pause(loops.loop, False)
    with running(loops.loop):
        assert loops.took_one(name)


def test_a_reload_that_names_a_reference_image_wakes_the_drift_check(tmp_path: Path) -> None:
    loops = Loops(tmp_path)
    loops.source.show()
    classifier(loops.loop, True)  # So that no result wakes the check.
    loops.name_a_reference("absent.png")
    loops.wakes.asleep["drift"] = lambda: loops.name_a_reference("first.png")
    with running(loops.loop):
        assert loops.took_one("drift")


def test_a_shorter_interval_wakes_the_detector_from_its_wait(tmp_path: Path) -> None:
    loops = Loops(tmp_path)
    loops.source.show()
    classifier(loops.loop, True)  # So that no result wakes the loop.

    def shorter() -> None:
        loops.clock.now += 1
        assert loops.loop.detect_every(1)

    loops.detector.meanwhile = loops.source.show
    loops.wakes.asleep["l0"] = shorter
    with running(loops.loop):
        assert loops.took_one("l0")  # On the first frame, while the second comes.
        assert loops.took_one("l0")


def test_a_lost_camera_is_told_with_no_frame_and_no_read(tmp_path: Path) -> None:
    loops = Loops(tmp_path)
    loops.source.show()
    with running(loops.loop):
        wait_for(lambda: loops.loop.latest().l1["s1"].state == "occupied")
        subscription = loops.loop.subscribe()
        loops.source.state = "lost"
        change = subscription.get(5)
    assert change == L1Change("s1", L1Entry("unknown", reason="no frames"))


def test_a_slow_drift_check_does_not_delay_l1(tmp_path: Path) -> None:
    loops = Loops(tmp_path)
    release = loops.checks.gate = threading.Event()
    with running(loops.loop):
        try:
            loops.source.show()
            assert loops.took_one("drift") and loops.took_one("l1")
            for _ in range(3):  # The check is still on its one reading.
                loops.source.show()
                assert loops.took_one("l1")
                wait_for(lambda: loops.loop.latest().frame == loops.source.frame)
                assert loops.loop.latest().l1["s1"].state == "occupied"
            assert loops.taken("drift") == 1
        finally:
            release.set()  # Before the loop stops, which waits for the check.


def no_frame(loops: Loops) -> None:
    """Nothing to take."""


def a_frame(loops: Loops) -> None:
    """One for each loop. The detector and the drift check then wait out their interval."""
    loops.source.show()


def power_off(loops: Loops) -> None:
    loops.source.show()
    loops.loop.pause(True)


def detector_paused(loops: Loops) -> None:
    loops.source.show()
    detector(loops.loop, True)


def no_reference(loops: Loops) -> None:
    loops.source.show()
    loops.name_a_reference("absent.png")


@pytest.mark.parametrize("name", LOOPS)
@pytest.mark.parametrize("given", [no_frame, a_frame, power_off, detector_paused, no_reference])
def test_a_stop_that_comes_as_a_loop_goes_to_sleep_ends_it(
    tmp_path: Path, name: str, given: Callable[[Loops], None]
) -> None:
    loops = Loops(tmp_path)
    given(loops)
    stop = threading.Thread(target=loops.loop.stop)
    started = threading.Event()
    asleep: list[tuple[threading.Thread, int]] = []

    def stop_now() -> None:
        assert started.wait(5)
        count = loops.wakes.count
        stop.start()
        wait_for(lambda: loops.wakes.count > count)
        asleep.append((threading.current_thread(), loops.taken(name)))

    loops.wakes.asleep[name] = stop_now
    loops.loop.start()
    started.set()
    ((thread, taken),) = wait_for(lambda: asleep)
    stop.join(5)
    thread.join(5)
    assert not thread.is_alive()
    assert loops.taken(name) == taken


def test_a_loop_that_hangs_as_it_is_stopped_ends_once_it_is_free_with_another_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(l1, "_JOIN_WAIT", 0)  # How long a stop waits for a thread that hangs.
    loops = Loops(tmp_path)
    release = loops.scorer.gate = threading.Event()
    before = set(threading.enumerate())
    try:
        loops.source.show()
        loops.loop.start()
        assert loops.took_one("l1")  # It hangs in the scorer.
        (hung,) = [t for t in set(threading.enumerate()) - before if t.name == "l1"]
        loops.loop.stop()
        loops.loop.start()
    finally:
        release.set()
    hung.join(5)
    assert not hung.is_alive()
    loops.source.show()
    assert loops.took_one("l1")
    loops.loop.stop()
