"""The detector in the L1 loop: its own loop, L0, and L1 from the classifier and the detector.
Every test uses a fake detector: CI installs no AGPL package."""

import subprocess
import sys
import threading
import time
import types
from pathlib import Path
from typing import Any

import pytest
from fake_l1 import (
    Clock,
    FakeDetector,
    FakeScorer,
    FakeSource,
    UnstalledSettings,
    detection,
    running,
    wait_for,
    write_archive,
)

from occupancy_service.l0 import Detection, DetectorSays
from occupancy_service.l1 import (
    DetectorState,
    L1Entry,
    L1Loop,
    L1Result,
    combine,
)

ROOT = Path(__file__).parent.parent
OCCUPIED = DetectorSays(True, 0.8)
CLEAR = DetectorSays(False)
# The reasons the detector never answers.
STANDING = [
    "no frames",
    "scoring stalled",
    "wrong frame size",
    "DPT unresolved",
    "outside the frame",
]


@pytest.mark.parametrize(
    "detector, expected",
    [
        (OCCUPIED, L1Entry("occupied", confidence=0.8)),
        (DetectorSays(True, 0.3), L1Entry("occupied", confidence=0.6)),
        (CLEAR, L1Entry("occupied", confidence=0.6)),
        (None, L1Entry("occupied", confidence=0.6)),
    ],
)
def test_row_occupied_with_any_answer_is_occupied_with_the_higher_confidence(
    detector: DetectorSays | None, expected: L1Entry
) -> None:
    assert combine(L1Entry("occupied", confidence=0.6), detector) == expected


@pytest.mark.parametrize(
    "classifier",
    [
        L1Entry("clear"),
        L1Entry("unknown", reason="no track"),
        L1Entry("unknown", reason="no model"),
    ],
)
def test_row_the_detector_occupied_makes_any_answer_but_the_last_rows_occupied(
    classifier: L1Entry,
) -> None:
    assert combine(classifier, OCCUPIED) == L1Entry("occupied", confidence=0.8)


@pytest.mark.parametrize("detector", [CLEAR, None])
def test_row_clear_with_clear_or_no_fresh_l0_is_clear(detector: DetectorSays | None) -> None:
    assert combine(L1Entry("clear"), detector) == L1Entry("clear")


@pytest.mark.parametrize("reason", ["no track", "no model"])
def test_row_no_track_or_no_model_with_the_detector_clear_is_clear(reason: str) -> None:
    assert combine(L1Entry("unknown", reason=reason), CLEAR) == L1Entry("clear")


@pytest.mark.parametrize("reason", ["no track", "no model"])
def test_row_no_track_or_no_model_with_no_fresh_l0_is_unknown_with_that_reason(
    reason: str,
) -> None:
    entry = L1Entry("unknown", reason=reason)
    assert combine(entry, None) == entry


@pytest.mark.parametrize("reason", STANDING)
@pytest.mark.parametrize("detector", [OCCUPIED, CLEAR, None])
def test_row_the_last_rows_reasons_stand_whatever_the_detector_says(
    reason: str, detector: DetectorSays | None
) -> None:
    entry = L1Entry("unknown", reason=reason)
    assert combine(entry, detector) == entry


def newest(loop: L1Loop, test: Any) -> L1Result:
    """Wait until the newest result passes ``test``."""

    def found() -> L1Result | None:
        result = loop.latest()
        return result if test(result) else None

    return wait_for(found)


def test_a_car_the_detector_finds_makes_a_clear_sensor_occupied(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120), "s2": (60, 120)})
    source = FakeSource()
    frame = source.show()
    detector = FakeDetector([detection(160, 120, confidence=0.7)])
    scorer = FakeScorer({"s1": 0.1, "s2": 0.1})

    settings = UnstalledSettings(archive, combine_l0=True)

    with running(L1Loop(settings, source, scorer, detector=detector)) as loop:
        result = newest(loop, lambda r: r.frame == frame and r.l0 is not None)
        _, stats = loop.read()

    assert result.l1 == {"s1": L1Entry("occupied", confidence=0.7), "s2": L1Entry("clear")}
    assert result.l0 is not None and result.l0.frame == frame
    assert detector.dpts == [pytest.approx(16.494, abs=0.001)]
    assert stats.detector is not None and stats.detector.state == "ok"
    assert stats.l0 is not None and stats.l0.detect_ms is not None and stats.l0.age_ms is not None


def test_with_combine_l0_off_l1_is_the_classifiers_and_l0_is_served(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120), "s2": (60, 120)})
    source = FakeSource()
    frame = source.show()
    detector = FakeDetector([detection(160, 120, confidence=0.7)])
    scorer = FakeScorer({"s1": 0.1, "s2": 0.1})

    with running(L1Loop(UnstalledSettings(archive), source, scorer, detector=detector)) as loop:
        result = newest(loop, lambda r: r.frame == frame and r.l0 is not None)

    assert result.l1 == {"s1": L1Entry("clear"), "s2": L1Entry("clear")}
    assert result.l0 is not None and result.l0.frame == frame


def test_a_car_the_detector_finds_leaves_a_sensor_whose_patch_crosses_the_edge_unknown(
    tmp_path: Path,
) -> None:
    # The patch reaches 49.5 pixels each way along the track, to 349.5, past the frame's 320.
    archive = write_archive(tmp_path / "a", {"s1": (300, 120)})
    source = FakeSource()
    frame = source.show()
    detector = FakeDetector([detection(300, 120)])
    scorer = FakeScorer({"s1": 0.1})

    settings = UnstalledSettings(archive, combine_l0=True)

    with running(L1Loop(settings, source, scorer, detector=detector)) as loop:
        result = newest(loop, lambda r: r.frame == frame and r.l0 is not None)

    assert result.l1 == {"s1": L1Entry("unknown", reason="outside the frame")}


def test_l0_has_its_own_frame_when_the_detector_is_slower(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    first = source.show()
    detector = FakeDetector([detection(160, 120)])
    settings = UnstalledSettings(archive, detect_every=60, combine_l0=True)

    with running(L1Loop(settings, source, FakeScorer({"s1": 0.1}), detector=detector)) as loop:
        newest(loop, lambda r: r.frame is not None and r.l0 is not None)
        later = source.show()
        result = newest(loop, lambda r: r.frame == later)

    assert result.l0 is not None and result.l0.frame == first
    assert result.l1["s1"].state == "occupied"
    assert detector.runs == 1


class DetectorClock(Clock):
    """``looks`` counts the readings of the detector's thread alone."""

    def __call__(self) -> float:
        now = self.now
        if threading.current_thread().name == "l0":
            self.looks += 1
        return now


def starts_a_run(detector: FakeDetector, clock: DetectorClock) -> bool:
    """Whether the detector's thread, looking at ``clock`` as it stands, starts a run on a frame
    that waits for it. Of three more looks the first may have begun before this call, and the third
    shows what came of the second."""
    runs, looks = detector.runs, clock.looks
    wait_for(lambda: detector.runs > runs or clock.looks >= looks + 3)
    return detector.runs > runs


def runs_while_paused(loop: L1Loop, source: FakeSource, detector: FakeDetector) -> int:
    """The detector's runs while the classifier scores ten new frames."""
    runs = detector.runs
    for _ in range(10):
        source.show()
        newest(loop, lambda r: r.frame == source.frame)
    return detector.runs - runs


@pytest.mark.parametrize("before", [60, 0.02], ids=["shorter", "longer"])
def test_a_new_interval_applies_to_the_detector_waiting_at_once(
    tmp_path: Path, before: float
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.show()
    detector = FakeDetector()
    clock = DetectorClock()
    settings = UnstalledSettings(archive, detect_every=before)

    with running(
        L1Loop(settings, source, FakeScorer({"s1": 0.1}), detector=detector, clock=clock)
    ) as loop:
        wait_for(lambda: clock.looks >= 3)  # As the run ends, as the wait starts, and in it.
        source.show()
        assert loop.detect_every(0.1)
        assert not starts_a_run(detector, clock)
        clock.now += 0.09
        assert not starts_a_run(detector, clock)
        clock.now += 0.02
        assert starts_a_run(detector, clock)


def test_a_very_large_interval_gives_one_run(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.show()
    detector = FakeDetector()
    clock = DetectorClock()
    settings = UnstalledSettings(archive, detect_every=1e300)

    with running(
        L1Loop(settings, source, FakeScorer({"s1": 0.1}), detector=detector, clock=clock)
    ) as loop:
        assert detector.started.acquire(timeout=5)
        source.show()
        clock.now += 1e9
        looks = clock.looks
        # Each call has the detector's thread look at the clock again.
        wait_for(lambda: loop.detect_every(1e300) and clock.looks >= looks + 5)
        runs = detector.runs
        assert loop.detect_every(0.01)
        clock.now += 1
        assert detector.started.acquire(timeout=5)

    assert runs == 1


def test_the_interval_in_use_is_in_the_detectors_state(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    settings = UnstalledSettings(archive, detect_every=60)

    with running(
        L1Loop(settings, FakeSource(), FakeScorer({"s1": 0.1}), detector=FakeDetector())
    ) as loop:
        given = loop.stats().detector
        loop.detect_every(2.5)
        changed = loop.stats().detector

    assert given is not None and given.every_s == 60
    assert changed is not None and changed.every_s == 2.5


def test_with_no_detector_the_interval_cannot_be_set(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})

    with running(L1Loop(UnstalledSettings(archive), FakeSource(), FakeScorer({"s1": 0.1}))) as loop:
        assert not loop.detect_every(1)
        assert loop.stats().detector is None


def test_a_paused_detector_makes_no_runs_and_its_l0_and_detections_go_at_once(
    tmp_path: Path,
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.show()
    detector = FakeDetector([detection(160, 120)])
    settings = UnstalledSettings(archive, detect_every=0, combine_l0=True)

    with running(L1Loop(settings, source, FakeScorer({"s1": 0.1}), detector=detector)) as loop:
        newest(loop, lambda r: r.l0 is not None and r.l1["s1"].state == "occupied")
        assert loop.set_detector_paused(True)
        result = loop.latest()
        runs = runs_while_paused(loop, source, detector)
        stats = loop.stats()

    assert result.l0 is None
    assert result.l1["s1"] == L1Entry("clear")
    assert runs == 0
    assert stats.detector is not None and stats.detector.paused
    assert stats.l0 is None


def test_a_run_in_progress_as_the_detector_pauses_keeps_no_l0(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.show()
    release = threading.Event()
    detector = FakeDetector([detection(160, 120)], gate=release)
    settings = UnstalledSettings(archive, detect_every=60, combine_l0=True)

    try:
        with running(L1Loop(settings, source, FakeScorer({"s1": 0.1}), detector=detector)) as loop:
            assert detector.started.acquire(timeout=5)
            assert loop.set_detector_paused(True)
            release.set()
            time.sleep(0.1)
            result = loop.latest()
            stats = loop.stats()
    finally:
        release.set()

    assert result.l0 is None
    assert stats.l0 is None


def test_a_run_that_a_pause_and_resume_came_during_keeps_no_l0_and_no_timings(
    tmp_path: Path,
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.show()
    release = threading.Event()
    detector = FakeDetector([detection(160, 120)], gate=release)
    settings = UnstalledSettings(archive, detect_every=60)

    try:
        with running(L1Loop(settings, source, FakeScorer({"s1": 0.1}), detector=detector)) as loop:
            assert detector.started.acquire(timeout=5)
            assert loop.set_detector_paused(True)
            assert loop.set_detector_paused(False)
            release.set()
            time.sleep(0.1)
            result = loop.latest()
            stats = loop.stats()
    finally:
        release.set()

    assert result.l0 is None
    assert stats.l0 is None


def test_a_paused_detector_makes_no_run_as_it_stops(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    detector = FakeDetector()
    loop = L1Loop(
        UnstalledSettings(archive, detect_every=60),
        source,
        FakeScorer({"s1": 0.1}),
        detector=detector,
    )

    with running(loop):
        assert loop.set_detector_paused(True)
        frame = source.show()
        newest(loop, lambda r: r.frame == frame)
        time.sleep(0.05)  # The detector's thread has the frame, and waits while paused.
    time.sleep(0.1)

    assert detector.runs == 0


def test_a_resumed_detector_runs_on_the_newest_frame_at_once_and_its_timings_come_back(
    tmp_path: Path,
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.show()
    release = threading.Event()
    detector = FakeDetector(gate=release)
    settings = UnstalledSettings(archive, detect_every=60)

    try:
        with running(L1Loop(settings, source, FakeScorer({"s1": 0.1}), detector=detector)) as loop:
            assert detector.started.acquire(timeout=5)
            release.set()
            wait_for(lambda: loop.latest().l0 is not None)
            release.clear()
            assert loop.set_detector_paused(True)
            newest_frame = source.show()
            assert loop.set_detector_paused(False)
            assert detector.started.acquire(timeout=5)
            before_the_run_ends = loop.stats()
            release.set()
            result = newest(loop, lambda r: r.l0 is not None)
            after = loop.stats()
    finally:
        release.set()

    assert result.l0 is not None and result.l0.frame == newest_frame
    assert before_the_run_ends.l0 is None
    assert before_the_run_ends.detector is not None and not before_the_run_ends.detector.paused
    assert after.l0 is not None and after.l0.detect_ms is not None


def test_a_frame_that_arrives_while_paused_is_run_on_at_once_after_resuming(
    tmp_path: Path,
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    settings = UnstalledSettings(archive, detect_every=60)
    detector = FakeDetector()

    with running(L1Loop(settings, source, FakeScorer({"s1": 0.1}), detector=detector)) as loop:
        assert loop.set_detector_paused(True)
        frame = source.show()
        newest(loop, lambda r: r.frame == frame)
        time.sleep(0.1)
        runs_paused = detector.runs
        assert loop.set_detector_paused(False)
        result = newest(loop, lambda r: r.l0 is not None)

    assert runs_paused == 0
    assert result.l0 is not None and result.l0.frame == frame


def test_an_interval_set_while_paused_is_used_once_the_detector_runs_again(
    tmp_path: Path,
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.show()
    detector = FakeDetector()
    clock = DetectorClock()
    settings = UnstalledSettings(archive, detect_every=60)

    with running(
        L1Loop(settings, source, FakeScorer({"s1": 0.1}), detector=detector, clock=clock)
    ) as loop:
        assert detector.started.acquire(timeout=5)
        assert loop.set_detector_paused(True)
        assert loop.detect_every(0.1)
        state = loop.stats().detector
        clock.now += 100
        paused_runs = runs_while_paused(loop, source, detector)
        assert loop.set_detector_paused(False)
        assert detector.started.acquire(timeout=5)
        source.show()
        assert not starts_a_run(detector, clock)
        clock.now += 0.09
        assert not starts_a_run(detector, clock)
        clock.now += 0.02
        assert starts_a_run(detector, clock)

    assert paused_runs == 0
    assert state is not None and state.paused and state.every_s == 0.1


def test_with_no_detector_it_cannot_be_paused(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})

    with running(L1Loop(UnstalledSettings(archive), FakeSource(), FakeScorer({"s1": 0.1}))) as loop:
        assert not loop.set_detector_paused(True)
        assert loop.stats().detector is None


def test_a_hung_detector_leaves_the_classifier_running_and_its_l0_uncombined_past_the_limit(
    tmp_path: Path,
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.show()
    release = threading.Event()
    detector = FakeDetector([detection(160, 120)])
    scorer = FakeScorer({"s1": 0.1})
    settings = UnstalledSettings(archive, detect_every=0, combine_l0=True, l0_limit=0.5)

    try:
        with running(L1Loop(settings, source, scorer, detector=detector)) as loop:
            # A new frame at each look, so that there is an L0 within the limit on a busy machine.
            newest(loop, lambda r: (source.show(), r.l1["s1"].state == "occupied")[1])
            newest(loop, lambda r: r.l0 is not None and r.l0.frame == source.frame)
            runs = detector.runs  # None is under way: the last frame has its L0.
            detector.gate = release
            source.show()
            wait_for(lambda: detector.runs > runs)  # It now hangs.

            newest(loop, lambda r: r.frame == source.frame)
            calls, shown = scorer.calls, 0

            def stale() -> L1Result | None:
                nonlocal shown
                frame = source.show()
                shown += 1
                result = newest(loop, lambda r: r.frame == frame)
                return result if result.l1["s1"] == L1Entry("clear") else None

            result = wait_for(stale)
            stats = loop.stats()
    finally:
        release.set()

    assert scorer.calls - calls == shown  # Every new frame is scored.
    assert result.frame is not None
    assert result.l0 is not None and result.l0.frame != result.frame
    assert result.l1["s1"] == L1Entry("clear")
    assert stats.l0 is not None and stats.l0.age_ms is not None and stats.l0.age_ms > 500
    assert stats.detector is not None and stats.detector.state == "ok"


def test_a_detector_that_raises_leaves_its_l0_uncombined_past_the_limit(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.show()
    detector = FakeDetector([detection(160, 120)])
    settings = UnstalledSettings(archive, detect_every=0, combine_l0=True, l0_limit=0.3)

    with running(L1Loop(settings, source, FakeScorer({"s1": 0.1}), detector=detector)) as loop:
        newest(loop, lambda r: r.frame is not None and r.l0 is not None)
        detector.error = RuntimeError("broken")
        stale = newest(loop, lambda r: (source.show(), r.l1["s1"] == L1Entry("clear"))[1])
        stats = loop.stats()

    assert stale.l0 is not None and stale.l0.detections == (detection(160, 120),)
    assert stats.l0 is not None and stats.l0.age_ms is not None and stats.l0.age_ms > 300
    assert stats.detector is not None and stats.detector.state == "ok"


def test_a_reload_drops_l0_until_the_detector_runs_again(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.show()
    detector = FakeDetector([detection(160, 120)])
    scorer = FakeScorer({"s1": 0.1})
    settings = UnstalledSettings(archive, detect_every=60, combine_l0=True)

    with running(L1Loop(settings, source, scorer, detector=detector)) as loop:
        assert (
            newest(loop, lambda r: r.frame is not None and r.l0 is not None).l1["s1"].state
            == "occupied"
        )
        loop.reload()
        frame = source.show()
        result = newest(loop, lambda r: r.frame == frame)

    assert result.l0 is None
    assert result.l1["s1"] == L1Entry("clear")
    assert detector.runs == 1


def test_a_run_in_progress_at_a_reload_keeps_no_l0(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.show()
    release = threading.Event()
    detector = FakeDetector([detection(160, 120)], gate=release)
    settings = UnstalledSettings(archive, detect_every=60, combine_l0=True)

    try:
        with running(L1Loop(settings, source, FakeScorer({"s1": 0.1}), detector=detector)) as loop:
            assert detector.started.acquire(timeout=5)
            loop.reload()
            release.set()
            wait_for(lambda: (stats := loop.stats().l0) is not None and stats.detect_ms)
            result = loop.latest()
    finally:
        release.set()

    assert result.l0 is None
    assert result.l1["s1"] == L1Entry("clear")


def test_a_camera_loss_drops_l0(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.show()
    detector = FakeDetector([detection(160, 120)])
    settings = UnstalledSettings(archive, detect_every=60)

    with running(L1Loop(settings, source, FakeScorer({"s1": 0.1}), detector=detector)) as loop:
        newest(loop, lambda r: r.l0 is not None)
        source.state = "lost"
        lost = loop.latest()
        source.state = "ok"
        back = loop.latest()

    assert (lost.l0, back.l0) == (None, None)


def test_no_l0_with_no_dpt(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)}, calibration={"points": []})
    source = FakeSource()
    frame = source.show()
    detector = FakeDetector([detection(160, 120)])

    with running(
        L1Loop(UnstalledSettings(archive), source, FakeScorer({}), detector=detector)
    ) as loop:
        result = newest(loop, lambda r: r.frame == frame)
        time.sleep(0.1)
        result = loop.latest()

    assert result.l0 is None
    assert detector.runs == 0
    assert result.l1["s1"] == L1Entry("unknown", reason="DPT unresolved")


def test_no_track_with_a_fresh_l0_is_what_the_detector_says(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"far": (60, 30), "car": (160, 30)})
    source = FakeSource()
    frame = source.show()
    detector = FakeDetector([detection(160, 30, confidence=0.9)])
    settings = UnstalledSettings(archive, combine_l0=True)

    with running(L1Loop(settings, source, FakeScorer({}), detector=detector)) as loop:
        result = newest(loop, lambda r: r.frame == frame and r.l0 is not None)

    assert result.l1 == {"far": L1Entry("clear"), "car": L1Entry("occupied", confidence=0.9)}


def test_no_detector_field_and_no_l0_with_no_model_path(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    frame = source.show()

    with running(L1Loop(UnstalledSettings(archive), source, FakeScorer({"s1": 0.1}))) as loop:
        result = newest(loop, lambda r: r.frame == frame)
        stats = loop.stats()

    assert result.l0 is None
    assert stats.detector is None
    assert stats.l0 is None


# One detection as rails49-detector's ``detect`` returns it: a dict, as its SPEC gives.
PACKAGE_DETECTION = {
    "centre": {"x": 160, "y": 120},
    "length": 50,
    "width": 31,
    "angle": 0.5,
    "class": "loco",
    "confidence": 0.75,
}


def fake_package(monkeypatch: pytest.MonkeyPatch, make: Any) -> None:
    """Install a ``detector`` module whose ``Detector`` is ``make``."""
    module = types.ModuleType("detector")
    monkeypatch.setattr(module, "Detector", make, raising=False)
    monkeypatch.setitem(sys.modules, "detector", module)


def test_a_model_that_does_not_load_fails_and_l1_comes_from_the_classifier_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(model: Path, engine: str, device: str | None, threads: int) -> None:
        raise ValueError(f"no model at {model}")

    fake_package(monkeypatch, refuse)
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    frame = source.show()
    settings = UnstalledSettings(archive, detector_model=tmp_path / "missing.onnx")

    with running(L1Loop(settings, source, FakeScorer({"s1": 0.1}))) as loop:
        result = newest(loop, lambda r: r.frame == frame)
        later = source.show()
        assert newest(loop, lambda r: r.frame == later).l1["s1"] == L1Entry("clear")
        stats = loop.stats()

    assert result.l0 is None
    assert stats.detector is not None and stats.detector.state == "failed"
    assert stats.detector.reason and "missing.onnx" in stats.detector.reason


def test_a_model_path_with_the_package_not_installed_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "detector", None)  # import detector raises ImportError.
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    frame = source.show()
    settings = UnstalledSettings(archive, detector_model=tmp_path / "model.onnx")

    with running(L1Loop(settings, source, FakeScorer({"s1": 0.9}))) as loop:
        result = newest(loop, lambda r: r.frame == frame)
        set_interval = loop.detect_every(1)
        stats = loop.stats()

    assert result.l1["s1"] == L1Entry("occupied", confidence=0.9)
    assert result.l0 is None
    assert not set_interval
    assert stats.detector == DetectorState("failed", "rails49-detector is not installed")


def test_the_package_is_used_through_its_detector_with_the_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made: list[tuple[Path, str, str | None, int]] = []

    class PackageDetector:
        dpt = 14.5

        def __init__(self, model: Path, engine: str, device: str | None, threads: int) -> None:
            made.append((model, engine, device, threads))

        def detect(self, frame: Any, dpt: float) -> list[dict[str, Any]]:
            assert frame.shape == (240, 320, 3)
            return [PACKAGE_DETECTION]

    fake_package(monkeypatch, PackageDetector)
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.show()
    model = tmp_path / "model.onnx"
    settings = UnstalledSettings(
        archive,
        detector_model=model,
        detector_engine="openvino",
        detector_device="GPU",
        detector_threads=3,
        combine_l0=True,
    )

    with running(L1Loop(settings, source, FakeScorer({"s1": 0.1}))) as loop:
        result = newest(loop, lambda r: r.frame is not None and r.l0 is not None)
        stats = loop.stats()

    assert made == [(model, "openvino", "GPU", 3)]
    assert stats.detector == DetectorState(
        "ok", engine="openvino", device="GPU", model="model.onnx", dpt=14.5, every_s=10
    )
    assert result.l0 is not None
    assert result.l0.detections == (Detection(160, 120, 50, 31, 0.5, "loco", 0.75),)
    assert result.l1["s1"] == L1Entry("occupied", confidence=0.75)


@pytest.mark.parametrize(
    ("openvino", "expected"), [(True, ("openvino", "CPU")), (False, ("onnxruntime", None))]
)
def test_the_default_settings_run_openvino_on_the_cpu_or_onnxruntime_with_no_device(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    openvino: bool,
    expected: tuple[str, str | None],
) -> None:
    if not openvino:
        monkeypatch.setitem(sys.modules, "openvino", None)  # import openvino raises ImportError.
    made: list[tuple[str, str | None]] = []

    class PackageDetector:  # As rails49-detector's: onnxruntime refuses a device.
        dpt = 16.0

        def __init__(self, model: Path, engine: str, device: str | None, threads: int) -> None:
            if engine == "onnxruntime" and device is not None:
                raise ValueError("onnxruntime takes no device")
            made.append((engine, device))

        def detect(self, frame: Any, dpt: float) -> list[dict[str, Any]]:
            return [PACKAGE_DETECTION]

    fake_package(monkeypatch, PackageDetector)
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.show()
    settings = UnstalledSettings(archive, detector_model=tmp_path / "model.onnx", combine_l0=True)

    with running(L1Loop(settings, source, FakeScorer({"s1": 0.1}))) as loop:
        result = newest(loop, lambda r: r.frame is not None and r.l0 is not None)
        stats = loop.stats()

    assert made == [expected]
    assert stats.detector == DetectorState(
        "ok", engine=expected[0], device="CPU", model="model.onnx", dpt=16.0, every_s=10
    )
    assert result.l1["s1"] == L1Entry("occupied", confidence=0.75)


@pytest.mark.parametrize("name", ["pyproject.toml", "uv.lock"])
def test_the_manifests_do_not_name_the_detector(name: str) -> None:
    assert "rails49-detector" not in (ROOT / name).read_text()


def test_the_service_imports_no_detector() -> None:
    code = (
        "import sys, occupancy_service.__main__, occupancy_service.l1;"
        "assert 'detector' not in sys.modules, 'detector imported'"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
