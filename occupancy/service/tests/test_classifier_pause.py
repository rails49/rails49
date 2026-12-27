"""Pausing the classifier: it scores no frame, and the detector and the drift check go on."""

from pathlib import Path

from fake_l1 import (
    FakeChecks,
    FakeDetector,
    FakeScorer,
    FakeSource,
    UnstalledSettings,
    loaded,
    picture,
    step,
    step_each,
    write_archive,
)

from occupancy_service.l1 import L1Entry, L1Loop, L1Result, L1Stats

SENSORS = {"s1": (160.0, 120.0)}
OCCUPIED = {"s1": L1Entry("occupied", confidence=0.9)}
PAUSED = {"s1": L1Entry("unknown", reason="classifier paused")}
POWER_OFF = {"s1": L1Entry("unknown", reason="track power off")}


def _loop(
    tmp_path: Path,
    source: FakeSource,
    scorer: FakeScorer,
    checks: FakeChecks | None = None,
    detector: FakeDetector | None = None,
) -> L1Loop:
    """A loop with no thread, whose detector and drift check take a frame at each step."""
    folder = write_archive(tmp_path / "archive", SENSORS)
    (folder / "first.png").write_bytes(picture())
    return loaded(
        L1Loop(
            UnstalledSettings(folder, drift_every=0, detect_every=0),
            source,
            scorer,
            make_drift_check=checks or FakeChecks(),
            detector=detector or FakeDetector(),
        )
    )


def test_a_paused_classifier_scores_nothing_and_the_detector_and_drift_check_go_on(
    tmp_path: Path,
) -> None:
    source = FakeSource()
    source.show(picture())
    scorer, checks, detector = FakeScorer({"s1": 0.9}), FakeChecks(), FakeDetector()
    loop = _loop(tmp_path, source, scorer, checks, detector)
    assert step_each(loop).l1 == OCCUPIED

    loop.set_classifier_paused(True)
    result = loop.latest()
    assert result.l1 == PAUSED
    assert not result.scores
    source.show(picture())
    assert {name: step(loop, name) for name in loop.steps()} == {"l1": None, "l0": 0, "drift": 0}
    assert (scorer.calls, checks.reads, detector.runs) == (1, 2, 2)
    assert loop.latest().l1 == PAUSED
    assert loop.stats().classifier_paused


def test_after_a_pause_the_reason_stands_until_the_first_result(tmp_path: Path) -> None:
    source = FakeSource()
    source.show(picture())
    scorer = FakeScorer({"s1": 0.9})
    loop = _loop(tmp_path, source, scorer)
    step(loop)
    loop.set_classifier_paused(True)
    loop.set_classifier_paused(False)

    frame = source.show(picture())
    during: list[tuple[L1Result, L1Stats]] = []
    scorer.meanwhile = lambda: during.append(loop.read())
    step(loop)
    result = loop.latest()

    ((read, stats),) = during
    assert read.l1 == PAUSED
    assert not stats.classifier_paused
    assert (result.frame, result.l1) == (frame, OCCUPIED)


def test_a_result_scored_as_the_classifier_paused_is_dropped(tmp_path: Path) -> None:
    source = FakeSource()
    source.show(picture())
    scorer = FakeScorer({"s1": 0.9})
    loop = _loop(tmp_path, source, scorer)
    scorer.meanwhile = lambda: loop.set_classifier_paused(True)
    step(loop)

    result = loop.latest()
    assert scorer.calls == 1
    assert result.l1 == PAUSED
    assert not result.scores


def test_track_power_and_a_paused_classifier_are_separate_flags(tmp_path: Path) -> None:
    source = FakeSource()
    loop = _loop(tmp_path, source, FakeScorer({"s1": 0.9}))
    loop.set_classifier_paused(True)
    loop.pause(True)
    assert loop.latest().l1 == POWER_OFF

    loop.pause(False)
    source.show(picture())
    assert step(loop) is None
    assert loop.latest().l1 == PAUSED

    loop.pause(True)
    loop.set_classifier_paused(False)
    source.show(picture())
    assert step(loop) is None
    assert loop.latest().l1 == POWER_OFF

    loop.pause(False)
    assert step(loop) == 0
    assert loop.latest().l1 == OCCUPIED


def test_each_switch_starts_a_new_delays_period_and_the_state_in_use_changes_nothing(
    tmp_path: Path,
) -> None:
    source = FakeSource()
    source.show(picture())
    loop = _loop(tmp_path, source, FakeScorer({"s1": 0.9}))
    step(loop)
    first = loop.stats().delays
    assert first is not None and first.count == 1

    loop.set_classifier_paused(False)
    assert loop.stats().delays == first
    loop.set_classifier_paused(True)
    assert loop.stats().delays is None
    loop.set_classifier_paused(False)
    source.show(picture())
    step(loop)
    second = loop.stats().delays
    assert second is not None and second.count == 1
    assert second.since > first.since
