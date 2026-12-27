"""The L1 loop against a fake capture source, with the pinned model and with fake scorers."""

import functools
import json
import math
import sys
import threading
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import classifier
import numpy as np
import numpy.typing as npt
import pytest
import r49
from classifier.runtime import Engine
from fake_ffmpeg import HEIGHT as FAKE_HEIGHT
from fake_ffmpeg import WIDTH as FAKE_WIDTH
from fake_ffmpeg import install, noise_jpeg, stream
from fake_l1 import (
    HEIGHT,
    TRACK,
    WIDTH,
    Clock,
    FakeChecks,
    FakeDetector,
    FakeScorer,
    FakeSource,
    Ticking,
    UnstalledSettings,
    jpeg,
    loaded,
    picture,
    step,
    write_archive,
)

from occupancy_service import l1
from occupancy_service.capture import Capture, CaptureSettings, CaptureStatus, Frame, decode
from occupancy_service.delays import Load
from occupancy_service.engine_choice import Choice
from occupancy_service.l1 import L1Entry, L1Loop, L1Result, L1Settings, Scoring
from occupancy_service.l1_changes import L1Change


def served(loop: L1Loop, frame: Frame) -> L1Result:
    """The newest result after one step, which has to be of ``frame``."""
    step(loop)
    result = loop.latest()
    assert result.frame == frame
    return result


def reasons(result: L1Result) -> dict[str, str | None]:
    return {id: entry.reason for id, entry in result.l1.items()}


@pytest.mark.parametrize("engine", ["onnxruntime", "openvino"])
def test_the_pinned_model_turns_a_frame_into_l1(tmp_path: Path, engine: Engine) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    frame = source.show()

    loop = loaded(L1Loop(UnstalledSettings(archive, engine=engine), source))
    result = served(loop, frame)
    stats = loop.stats()

    assert stats.classifier == Choice(engine, "CPU")
    assert result.archive_id == "archive-1"
    assert result.threshold is not None and 0 < result.threshold < 1
    score = result.scores["s1"]
    assert 0 <= score <= 1
    assert result.patches["s1"].shape == (48, 96, 3)


def test_at_the_threshold_a_sensor_is_occupied_with_its_confidence(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    frame = source.show()

    loop = loaded(L1Loop(UnstalledSettings(archive), source, FakeScorer({"s1": 0.5})))
    result = served(loop, frame)

    assert result.l1["s1"] == L1Entry("occupied", confidence=0.5)
    assert result.scores == {"s1": 0.5}
    assert result.threshold == 0.5


def test_below_the_threshold_a_sensor_is_clear_with_a_score_and_no_confidence(
    tmp_path: Path,
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    frame = source.show()

    loop = loaded(L1Loop(UnstalledSettings(archive), source, FakeScorer({"s1": 0.49})))
    result = served(loop, frame)

    assert result.l1["s1"] == L1Entry("clear")
    assert result.l1["s1"].confidence is None
    assert result.scores == {"s1": 0.49}


def test_a_sensors_heading_is_the_nearest_tracks_and_its_position_its_own(tmp_path: Path) -> None:
    vertical = {
        "nodes": [
            {"x": 200, "y": 0, "heading": math.pi / 2},
            {"x": 200, "y": 240, "heading": math.pi / 2},
        ]
    }
    archive = write_archive(tmp_path / "a", {"s1": (162, 122)}, tracks=[TRACK, vertical])
    source = FakeSource()
    frame = source.show()
    scorer = FakeScorer({"s1": 0.9})

    loop = loaded(L1Loop(UnstalledSettings(archive), source, scorer))
    served(loop, frame)

    # (162, 122) is 2 pixels from the horizontal track and 38 from the vertical one.
    sensor = scorer.sensors[0][0]
    assert (sensor.x, sensor.y) == (162, 122)
    assert sensor.heading == pytest.approx(0)


def test_the_loop_reads_no_image(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)}, reference="not-there.jpg")
    source = FakeSource()
    frame = source.show()

    loop = loaded(L1Loop(UnstalledSettings(archive), source, FakeScorer({"s1": 0.9})))
    assert served(loop, frame).l1["s1"].state == "occupied"


def test_no_frames_when_the_camera_is_lost(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120), "s2": (170, 120)})
    source = FakeSource()
    frame = source.show()

    loop = loaded(L1Loop(UnstalledSettings(archive), source, FakeScorer({"s1": 0.9, "s2": 0.9})))
    served(loop, frame)
    source.state = "lost"  # latest() goes on returning the last frame, as Capture's does.
    result = loop.latest()

    assert result.frame is None
    assert reasons(result) == {"s1": "no frames", "s2": "no frames"}
    assert all(entry.state == "unknown" for entry in result.l1.values())
    assert result.scores == {}
    assert result.patches == {}


def test_a_result_from_before_the_loss_is_not_served_when_the_camera_returns(
    tmp_path: Path,
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    frame = source.show()

    loop = loaded(L1Loop(UnstalledSettings(archive), source, FakeScorer({"s1": 0.9})))
    served(loop, frame)
    source.state = "lost"
    loop.latest()
    source.state = "ok"
    result = loop.latest()

    assert result.frame is None
    assert reasons(result) == {"s1": "no frames"}
    served(loop, source.show())


def test_no_frames_before_the_first_frame(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.state = "lost"

    loop = loaded(L1Loop(UnstalledSettings(archive), source, FakeScorer({"s1": 0.9})))
    result = loop.latest()

    assert result.frame is None
    assert reasons(result) == {"s1": "no frames"}


def test_scoring_stalled_with_a_scorer_that_hangs_while_frames_keep_arriving(
    tmp_path: Path,
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Clock()
    source = FakeSource(clock)
    scorer = FakeScorer({"s1": 0.9})
    loop = loaded(L1Loop(L1Settings(archive), source, scorer, clock=clock))
    frame = source.show()
    served(loop, frame)
    read: list[L1Result] = []

    def hang() -> None:
        for seconds in (1, 0.001):
            clock.now += seconds
            source.show()
            read.append(loop.latest())

    scorer.meanwhile = hang
    source.show()
    step(loop)
    after_1_s, just_after = read

    assert after_1_s.l1["s1"].state == "occupied"
    assert reasons(just_after) == {"s1": "scoring stalled"}
    assert just_after.frame == frame  # It still comes from the newest result.


def test_the_time_until_scoring_stalled_is_a_setting(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Clock()
    source = FakeSource(clock)
    frame = source.show()
    settings = L1Settings(archive, stalled_after=5)

    loop = loaded(L1Loop(settings, source, FakeScorer({"s1": 0.9}), clock=clock))
    served(loop, frame)
    clock.now += 5
    after_5_s = loop.latest()
    clock.now += 0.001
    just_after = loop.latest()

    assert after_5_s.l1["s1"].state == "occupied"
    assert reasons(just_after) == {"s1": "scoring stalled"}


def test_scoring_stalled_with_a_scorer_that_raises(tmp_path: Path) -> None:
    class Raises(FakeScorer):
        def score(
            self, frame: npt.NDArray[np.uint8], sensors: Sequence[classifier.Sensor], dpt: float
        ) -> Scoring:
            raise RuntimeError("the model broke")

    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Clock()
    source = FakeSource(clock)
    source.show()

    loop = loaded(L1Loop(L1Settings(archive), source, Raises({}), clock=clock))
    step(loop)
    clock.now += 1
    after_1_s = loop.latest()
    clock.now += 0.001

    assert reasons(after_1_s) == {"s1": "no frames"}  # No result has come.
    assert reasons(loop.latest()) == {"s1": "scoring stalled"}


def test_wrong_frame_size(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    frame = source.show(jpeg(WIDTH // 2, HEIGHT))
    scorer = FakeScorer({"s1": 0.9})

    loop = loaded(L1Loop(UnstalledSettings(archive), source, scorer))
    result = served(loop, frame)

    assert reasons(result) == {"s1": "wrong frame size"}
    assert scorer.calls == 0


def test_dpt_unresolved(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)}, calibration={"points": []})
    source = FakeSource()
    frame = source.show()
    scorer = FakeScorer({"s1": 0.9})

    loop = loaded(L1Loop(UnstalledSettings(archive), source, scorer))
    result = served(loop, frame)

    assert reasons(result) == {"s1": "DPT unresolved"}
    assert scorer.calls == 0


def test_no_track_past_the_limit_only(tmp_path: Path) -> None:
    # The DPT is 16.494, so 0.3 G is 4.95 pixels from the track along y = 120.
    sensors = {"near": (100, 124.9), "far": (100, 125), "on": (100, 120)}
    archive = write_archive(tmp_path / "a", sensors)
    source = FakeSource()
    frame = source.show()
    scorer = FakeScorer({"near": 0.9, "on": 0.9})

    loop = loaded(L1Loop(UnstalledSettings(archive), source, scorer))
    result = served(loop, frame)

    assert reasons(result) == {"near": None, "far": "no track", "on": None}
    assert [s.id for s in scorer.sensors[0]] == ["near", "on"]


def test_the_no_track_limit_is_a_setting(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (100, 125)})
    source = FakeSource()
    frame = source.show()
    settings = UnstalledSettings(archive, no_track_limit_g=0.4)

    loop = loaded(L1Loop(settings, source, FakeScorer({"s1": 0.9})))
    assert served(loop, frame).l1["s1"] == L1Entry("occupied", confidence=0.9)


def test_no_track_on_an_archive_with_no_tracks(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (100, 120)}, tracks=[])
    source = FakeSource()
    frame = source.show()

    loop = loaded(L1Loop(UnstalledSettings(archive), source, FakeScorer({"s1": 0.9})))
    assert reasons(served(loop, frame)) == {"s1": "no track"}


def test_outside_the_frame_when_the_classifier_returns_none(tmp_path: Path) -> None:
    # On the line of the track, past the end of the frame: the pinned model returns None.
    track = {"nodes": [{"x": 0, "y": 120, "heading": 0}, {"x": 900, "y": 120, "heading": 0}]}
    archive = write_archive(tmp_path / "a", {"in": (160, 120), "out": (500, 120)}, tracks=[track])
    source = FakeSource()
    frame = source.show()

    loop = loaded(L1Loop(UnstalledSettings(archive), source))
    result = served(loop, frame)

    assert result.l1["out"] == L1Entry("unknown", reason="outside the frame")
    assert "out" not in result.scores
    assert "out" not in result.patches


def test_a_sensor_whose_patch_crosses_the_frame_edge_is_outside_the_frame(
    tmp_path: Path,
) -> None:
    # A patch reaches 3 G, 49.5 pixels at this DPT, each way along the track. The frame is 320 wide.
    sensors = {"inside": (270.0, 120.0), "crossing": (272.0, 120.0)}
    archive = write_archive(tmp_path / "a", sensors)
    source = FakeSource()
    frame = source.show()
    scorer = FakeScorer({"inside": 0.9, "crossing": 0.9})

    loop = loaded(L1Loop(UnstalledSettings(archive), source, scorer))
    result = served(loop, frame)

    assert result.l1 == {
        "inside": L1Entry("occupied", confidence=0.9),
        "crossing": L1Entry("unknown", reason="outside the frame"),
    }
    assert "crossing" not in result.scores
    assert "crossing" not in result.patches


def test_no_model_when_the_model_does_not_load(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    frame = source.show()
    settings = UnstalledSettings(archive, model=tmp_path / "missing.onnx")

    loop = loaded(L1Loop(settings, source))
    result = served(loop, frame)

    assert reasons(result) == {"s1": "no model"}
    assert result.threshold is None
    assert result.frame == frame
    assert loop.stats().classifier is None


def test_with_no_openvino_the_default_settings_run_onnxruntime_on_the_cpu(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "openvino", None)  # import openvino raises ImportError.
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    frame = source.show()

    loop = loaded(L1Loop(UnstalledSettings(archive), source))
    served(loop, frame)
    stats = loop.stats()

    assert stats.classifier == Choice("onnxruntime", "CPU")


def test_with_a_scorer_given_no_classifier_is_named(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    loop = loaded(L1Loop(UnstalledSettings(archive), FakeSource(), FakeScorer({"s1": 0.1})))
    assert loop.stats().classifier is None


def test_a_frame_that_does_not_decode_is_dropped(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    good = source.show()
    scorer = FakeScorer({"s1": 0.9})

    loop = loaded(L1Loop(UnstalledSettings(archive), source, scorer))
    served(loop, good)
    for bad in (b"not a jpeg", jpeg()[:100]):
        source.show(bad)
        served(loop, good)
    assert scorer.calls == 1
    served(loop, source.show())


def test_the_same_frame_is_not_scored_twice(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.show()
    scorer = FakeScorer({"s1": 0.9})

    loop = loaded(L1Loop(UnstalledSettings(archive), source, scorer))
    # After a frame it looks again at once, and with no newer one sleeps until something wakes it.
    assert [step(loop), step(loop), step(loop)] == [0, None, None]
    assert scorer.calls == 1


def test_a_slow_scorer_takes_the_newest_frame_as_soon_as_it_is_done(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    first = source.show()
    scorer = FakeScorer({"s1": 0.9})
    scorer.meanwhile = lambda: [source.show() for _ in range(3)]

    loop = loaded(L1Loop(UnstalledSettings(archive), source, scorer))
    assert step(loop) == 0
    assert loop.latest().frame == first
    assert source.frame is not None
    served(loop, source.frame)

    assert scorer.calls == 2


def test_a_waiting_read_is_woken_once_a_newer_frame_can_be_read_and_not_as_it_arrives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    loop = loaded(L1Loop(UnstalledSettings(archive), source, FakeScorer({"s1": 0.9})))
    woken: list[Frame | None] = []
    monkeypatch.setattr(loop.result_wakes, "wake", lambda: woken.append(loop.latest().frame))

    first = source.show()
    assert woken == []
    step(loop)
    assert woken == [first]
    second = source.show()
    loop.pause(True)  # The camera's newest frame is read from here on, with no result.
    assert woken == [first, second]
    third = source.show()
    step(loop)
    assert woken == [first, second, third]


def test_a_skipped_frame_lengthens_service_delay_and_capture_by_its_wait(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Clock()
    source = FakeSource(clock)
    scorer = FakeScorer({"s1": 0.9})
    loop = loaded(L1Loop(L1Settings(archive), source, scorer, clock=clock))

    def score_for_500_ms() -> None:
        clock.now += 0.25
        source.show()  # Skipped.
        clock.now += 0.25
        source.show()

    scorer.meanwhile = score_for_500_ms
    source.show()
    step(loop)
    step(loop)
    stats = loop.stats()

    assert stats.service_ms == (500, 250)
    assert stats.capture_ms == 125  # The mean over 0 and 250 ms.


def test_a_frame_taken_with_none_skipped_waits_from_its_own_arrival(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Clock()
    source = FakeSource(clock)
    loop = loaded(L1Loop(L1Settings(archive), source, FakeScorer({"s1": 0.9}), clock=clock))

    # The first result after start waits from its own frame too.
    serve_each(loop, source, [400, 0])

    assert loop.stats().service_ms == (400, 0)


def test_a_frame_the_scorer_did_not_run_on_counts_in_the_next_results_wait(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Clock()
    source = FakeSource(clock)
    loop = loaded(L1Loop(L1Settings(archive), source, FakeScorer({"s1": 0.9}), clock=clock))

    served(loop, source.show(age_ms=400))
    served(loop, source.show(jpeg(WIDTH // 2, HEIGHT), age_ms=300))  # Wrong size.
    served(loop, source.show())

    # The wait runs from the arrival of the first frame after the one scored before it.
    assert loop.stats().service_ms == (400, 300)


def test_the_first_result_after_the_camera_comes_back_waits_from_its_own_frame(
    tmp_path: Path,
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Clock()
    source = FakeSource(clock)
    scorer = FakeScorer({"s1": 0.9})
    loop = loaded(L1Loop(L1Settings(archive), source, scorer, clock=clock))

    def lose_the_camera() -> None:
        source.show(age_ms=400)  # Skipped, before the camera is lost.
        source.state = "lost"
        loop.latest()
        source.state = "ok"
        loop.latest()

    scorer.meanwhile = lose_the_camera
    source.show()
    step(loop)
    served(loop, source.show(age_ms=100))

    assert loop.stats().service_ms[-1] == 100


def test_the_first_result_after_a_pause_waits_from_its_own_frame(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Clock()
    source = FakeSource(clock)
    loop = loaded(L1Loop(L1Settings(archive), source, FakeScorer({"s1": 0.9}), clock=clock))

    served(loop, source.show())
    loop.pause(True)
    source.show(age_ms=400)  # Never taken: it arrives during the pause.
    newest = source.show(age_ms=100)
    loop.pause(False)
    served(loop, newest)

    assert loop.stats().service_ms[-1] == 100


def serve_each(loop: L1Loop, source: FakeSource, ages_ms: Sequence[float]) -> None:
    """Show a frame per age, each served before the next, so none is skipped and each result's
    service delay is its frame's age."""
    for age_ms in ages_ms:
        served(loop, source.show(age_ms=age_ms))


def test_the_period_gives_the_max_median_and_mean_service_delay(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Clock()
    source = FakeSource(clock)
    before = datetime.now(UTC)
    loop = loaded(L1Loop(L1Settings(archive), source, FakeScorer({"s1": 0.9}), clock=clock))
    after = datetime.now(UTC)

    assert loop.stats().delays is None
    serve_each(loop, source, [400, 100, 1000, 300, 200])
    delays = loop.stats().delays

    assert delays is not None
    assert before <= delays.since <= after
    assert [s.service_delay_ms for s in delays.slowest] == [1000, 400, 300, 200, 100]
    assert (delays.count, delays.max_ms, delays.median_ms, delays.mean_ms) == (5, 1000, 300, 400)


def test_the_period_keeps_the_10_slowest_results_slowest_first(tmp_path: Path) -> None:
    # s3 lies outside the 320 × 240 frame, so two sensors are scored.
    sensors = {"s1": (160.0, 120.0), "s2": (170.0, 120.0), "s3": (400.0, 120.0)}
    archive = write_archive(tmp_path / "a", sensors)
    clock = Clock()
    source = FakeSource(clock)
    loop = loaded(L1Loop(L1Settings(archive), source, FakeScorer({"s1": 0.9}), clock=clock))

    before = datetime.now(UTC)
    serve_each(loop, source, [n * 100 for n in (6, 1, 12, 3, 9, 0, 11, 2, 10, 5, 8, 4)])
    after = datetime.now(UTC)
    delays = loop.stats().delays

    assert delays is not None and delays.count == 12
    # The clock stands still while a frame is scored, so all of a delay is its frame's wait.
    assert [(s.service_delay_ms, s.capture_ms) for s in delays.slowest] == [
        (n * 100, n * 100) for n in (12, 11, 10, 9, 8, 6, 5, 4, 3, 2)
    ]
    for s in delays.slowest:
        assert (s.cut_ms, s.classify_ms, s.sensors) == (1.0, 2.0, 2)
        assert before <= s.at <= after


def test_a_result_the_scorer_did_not_run_on_is_not_in_the_period(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Clock()
    source = FakeSource(clock)
    loop = loaded(L1Loop(L1Settings(archive), source, FakeScorer({"s1": 0.9}), clock=clock))

    served(loop, source.show(jpeg(WIDTH // 2, HEIGHT), age_ms=400))
    only_unscored = loop.stats().delays
    serve_each(loop, source, [100])
    delays = loop.stats().delays

    assert only_unscored is None
    assert delays is not None
    assert (delays.count, delays.max_ms) == (1, 100)


def test_a_reset_starts_a_new_period(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Clock()
    source = FakeSource(clock)
    loop = loaded(L1Loop(L1Settings(archive), source, FakeScorer({"s1": 0.9}), clock=clock))

    serve_each(loop, source, [1000])
    first = loop.stats().delays
    loop.reset_delays()
    right_after = loop.stats().delays
    serve_each(loop, source, [100, 200])
    second = loop.stats().delays

    assert first is not None and second is not None
    assert right_after is None
    assert second.since > first.since
    assert (second.count, second.max_ms, second.median_ms, second.mean_ms) == (2, 200, 150, 150)


def test_an_interval_change_starts_a_new_period(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Clock()
    source = FakeSource(clock)
    scorer = FakeScorer({"s1": 0.9})
    loop = loaded(L1Loop(L1Settings(archive), source, scorer, detector=FakeDetector(), clock=clock))

    serve_each(loop, source, [400])
    first = loop.stats().delays
    assert loop.detect_every(5)
    right_after = loop.stats().delays
    serve_each(loop, source, [100])
    second = loop.stats().delays

    assert first is not None and second is not None
    assert right_after is None
    assert second.since > first.since
    assert (second.count, second.max_ms) == (1, 100)


@pytest.mark.parametrize("switches", [[True], [True, False]])
def test_pausing_and_resuming_the_detector_each_start_a_new_period(
    tmp_path: Path, switches: list[bool]
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    settings = UnstalledSettings(archive)
    loop = loaded(L1Loop(settings, source, FakeScorer({"s1": 0.9}), detector=FakeDetector()))

    for paused in switches:
        serve_each(loop, source, [0])
        assert loop.stats().delays is not None
        assert loop.set_detector_paused(paused)
        assert loop.stats().delays is None


def test_the_detectors_state_in_use_sent_again_keeps_the_period(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    settings = UnstalledSettings(archive)
    loop = loaded(L1Loop(settings, source, FakeScorer({"s1": 0.9}), detector=FakeDetector()))

    serve_each(loop, source, [0])
    assert loop.set_detector_paused(False)
    delays = loop.stats().delays

    assert delays is not None and delays.count == 1


def test_the_first_result_after_a_reset_waits_from_its_own_frame(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Clock()
    source = FakeSource(clock)
    scorer = FakeScorer({"s1": 0.9})
    loop = loaded(L1Loop(L1Settings(archive), source, scorer, clock=clock))

    def skip_and_reset() -> None:
        source.show(age_ms=400)  # Skipped.
        loop.reset_delays()

    scorer.meanwhile = skip_and_reset
    source.show()
    step(loop)
    served(loop, source.show(age_ms=100))

    assert loop.stats().service_ms == (0, 100)


def runs_seen(loop: L1Loop) -> list[tuple[float, bool, bool]]:
    """Each result of the period, slowest first: its service delay, and whether a detector run and
    a drift fit overlapped it."""
    delays = loop.stats().delays
    assert delays is not None
    return [(s.service_delay_ms, s.detector, s.drift) for s in delays.slowest]


def test_the_detector_flag_is_set_only_on_a_result_a_detector_run_overlapped(
    tmp_path: Path,
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Clock()
    source = FakeSource(clock)
    detector = FakeDetector()
    scorer = FakeScorer({"s1": 0.9})
    loop = loaded(L1Loop(L1Settings(archive), source, scorer, detector=detector, clock=clock))

    detector.meanwhile = lambda: serve_each(loop, source, [1000])
    source.show()
    step(loop, "l0")
    clock.now += 0.5
    # The run ended 500 ms ago, as the first of these arrived.
    serve_each(loop, source, [500, 250])

    assert runs_seen(loop) == [(1000, True, False), (500, True, False), (250, False, False)]


def with_first_image(folder: Path) -> Path:
    """An archive whose reference image is ``first.png``, so the drift check runs."""
    write_archive(folder, {"s1": (160, 120)})
    (folder / "first.png").write_bytes(picture())
    return folder


def test_the_drift_flag_is_set_only_on_a_result_a_drift_fit_overlapped(tmp_path: Path) -> None:
    archive = with_first_image(tmp_path / "a")
    clock = Clock()
    source = FakeSource(clock)
    checks = FakeChecks()
    loop = loaded(L1Loop(L1Settings(archive), source, FakeScorer({"s1": 0.9}), checks, clock=clock))

    checks.meanwhile = lambda: serve_each(loop, source, [1000])
    source.show()
    step(loop, "drift")
    clock.now += 0.5
    # The reading ended 500 ms ago, as the first of these arrived.
    serve_each(loop, source, [500, 250])

    assert runs_seen(loop) == [(1000, False, True), (500, False, True), (250, False, False)]


def test_by_load_counts_a_result_in_the_row_of_each_run_that_overlapped_it(
    tmp_path: Path,
) -> None:
    archive = with_first_image(tmp_path / "a")
    clock = Clock()
    source = FakeSource(clock)
    checks, detector = FakeChecks(), FakeDetector()
    scorer = FakeScorer({"s1": 0.9})
    loop = loaded(
        L1Loop(L1Settings(archive), source, scorer, checks, detector=detector, clock=clock)
    )

    def check_and_go_on() -> None:
        checks.meanwhile = lambda: serve_each(loop, source, [400])  # While both run.
        step(loop, "drift")
        clock.now += 1
        serve_each(loop, source, [200])  # While the detector runs.

    detector.meanwhile = check_and_go_on
    source.show()
    step(loop, "l0")
    clock.now += 1
    serve_each(loop, source, [250, 500, 125])  # While neither runs.
    delays = loop.stats().delays
    loop.reset_delays()
    serve_each(loop, source, [0])
    after_reset = loop.stats().delays

    assert delays is not None and after_reset is not None
    assert delays.by_load == {
        "neither": Load(3, 500, 250),
        "detector": Load(2, 400, 300),
        "drift": Load(1, 400, 400),
    }
    assert after_reset.by_load == {"neither": Load(1, 0, 0)}


def test_a_results_frame_id_and_l1_come_from_one_frame(tmp_path: Path) -> None:
    class ByBrightness(FakeScorer):
        """Scores a sensor by the frame it was handed: white is occupied, black is clear."""

        def score(
            self, frame: npt.NDArray[np.uint8], sensors: Sequence[classifier.Sensor], dpt: float
        ) -> Scoring:
            self.begin()
            p = 1.0 if frame.mean() > 127 else 0.0
            return Scoring({s.id: classifier.Result(p, None) for s in sensors}, 0.0, 0.0)

    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source, scorer = FakeSource(), ByBrightness({})
    white, black = jpeg(color="white"), jpeg(color="black")
    loop = loaded(L1Loop(UnstalledSettings(archive), source, scorer))

    for data, next_data, expected in [(white, black, "occupied"), (black, white, "clear")]:
        frame = source.show(data)
        # The next frame, of the other colour, arrives while this one is scored.
        scorer.meanwhile = functools.partial(source.show, next_data)
        assert served(loop, frame).l1["s1"].state == expected


def test_a_reload_during_scoring_keeps_the_old_sensors_for_the_frame_in_progress(
    tmp_path: Path,
) -> None:
    archive = write_archive(tmp_path / "a", {"kept": (160, 120), "old": (170, 120)})
    source = FakeSource()
    scorer = FakeScorer({"kept": 0.9, "old": 0.9, "new": 0.9})
    loop = loaded(L1Loop(UnstalledSettings(archive), source, scorer))
    served(loop, source.show())

    def reload() -> None:
        write_archive(tmp_path / "a", {"kept": (160, 120), "new": (180, 120)}, id="archive-2")
        loop.reload()
        assert set(loop.latest().l1) == {"kept", "old"}  # Nothing has come of the new one yet.

    scorer.meanwhile = reload
    finished = served(loop, source.show())
    next_result = served(loop, source.show())

    assert set(finished.l1) == {"kept", "old"}
    assert finished.archive_id == "archive-1"
    assert [s.id for s in scorer.sensors[1]] == ["kept", "old"]
    assert set(next_result.l1) == {"kept", "new"}
    assert next_result.archive_id == "archive-2"
    assert [s.id for s in scorer.sensors[2]] == ["kept", "new"]


def test_a_reload_works_out_the_headings_again(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    frame = source.show()
    scorer = FakeScorer({"s1": 0.9})
    turned = {
        "nodes": [
            {"x": 160, "y": 0, "heading": math.pi / 2},
            {"x": 160, "y": 240, "heading": math.pi / 2},
        ]
    }

    loop = loaded(L1Loop(UnstalledSettings(archive), source, scorer))
    served(loop, frame)
    write_archive(tmp_path / "a", {"s1": (160, 120)}, tracks=[turned])
    loop.reload()
    served(loop, source.show())

    assert scorer.sensors[0][0].heading == pytest.approx(0)
    assert scorer.sensors[1][0].heading == pytest.approx(math.pi / 2)


def test_a_reload_that_fails_raises_and_keeps_the_manifest_in_use(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    frame = source.show()

    loop = loaded(L1Loop(UnstalledSettings(archive), source, FakeScorer({"s1": 0.9})))
    served(loop, frame)
    (archive / "manifest.json").write_text("not json")
    with pytest.raises(r49.R49Error):
        loop.reload()
    assert served(loop, source.show()).l1["s1"].state == "occupied"


def test_a_reload_takes_effect_at_once_with_no_result_to_keep(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.state = "lost"

    loop = loaded(L1Loop(UnstalledSettings(archive), source))
    write_archive(tmp_path / "a", {"s2": (160, 120)})
    loop.reload()
    assert set(loop.latest().l1) == {"s2"}


def next_change(subscription: Any) -> L1Change:
    change = subscription.get(timeout=0)
    assert change is not None
    return change


def test_a_subscriber_gets_the_state_at_subscribing_and_then_each_change(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    scorer = FakeScorer({"s1": 0.9})

    loop = loaded(L1Loop(UnstalledSettings(archive), source, scorer))
    served(loop, source.show())
    subscription = loop.subscribe()
    assert subscription.state == {"s1": L1Entry("occupied", confidence=0.9)}

    scorer.scores = {"s1": 0.1}
    served(loop, source.show())
    assert next_change(subscription) == L1Change("s1", L1Entry("clear"))

    source.state = "lost"
    loop.latest()
    change = next_change(subscription)
    assert change == L1Change("s1", L1Entry("unknown", reason="no frames"))


def test_a_subscription_is_outdated_only_from_the_first_result_under_the_new_manifest(
    tmp_path: Path,
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    frame = source.show()
    scorer = FakeScorer({"s1": 0.9, "s2": 0.9})

    loop = loaded(L1Loop(UnstalledSettings(archive), source, scorer))
    served(loop, frame)
    subscription = loop.subscribe()
    write_archive(tmp_path / "a", {"s1": (160, 120), "s2": (170, 120)})
    loop.reload()
    assert not subscription.outdated

    served(loop, source.show())

    assert subscription.outdated
    assert not loop.subscribe().outdated


def test_stats_hold_the_stage_times_the_camera_and_the_rate(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Clock()
    source = FakeSource(clock)
    loop = loaded(L1Loop(L1Settings(archive), source, FakeScorer({"s1": 0.9}), clock=clock))

    assert loop.stats().rate_fps == 0
    for _ in range(5):
        served(loop, source.show(age_ms=125))
        clock.now += 0.25
    stats = loop.stats()

    assert (stats.capture_ms, stats.cut_ms, stats.classify_ms) == (125, 1, 2)
    assert stats.rate_fps == 3.2  # Four results in the 1.25 s after the first.
    assert stats.camera == source.status()
    assert stats.changes == {"s1": 1}


def test_the_pinned_model_is_timed_stage_by_stage(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Ticking()
    source = FakeSource(clock)
    source.show()

    loop = loaded(L1Loop(UnstalledSettings(archive), source, clock=clock))
    step(loop)
    stats = loop.stats()

    # The clock is read at the start and the end of each of decode, the cut and classify, with the
    # model's two readings inside the scorer's: the cut is what comes before them and after.
    assert (stats.decode_ms, stats.cut_ms, stats.classify_ms) == (250, 500, 250)


def test_the_stages_of_a_result_add_up_to_its_service_delay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Clock()
    source = FakeSource(clock)
    scorer = FakeScorer({"s1": 0.9})
    scorer.cut_ms, scorer.classify_ms = 125, 500
    loop = loaded(L1Loop(L1Settings(archive), source, scorer, clock=clock))

    def slow_decode(jpeg: bytes) -> npt.NDArray[np.uint8] | None:
        clock.now += 0.25
        return decode(jpeg)

    def score() -> None:
        clock.now += 0.625

    monkeypatch.setattr(l1, "decode", slow_decode)
    scorer.meanwhile = score
    source.show()
    clock.now += 0.0625  # Until the loop takes it.
    step(loop)
    stats = loop.stats()

    assert (stats.capture_ms, stats.decode_ms, stats.cut_ms, stats.classify_ms) == (
        62.5,
        250,
        125,
        500,
    )
    assert stats.service_ms == (937.5,)


def test_a_service_delay_runs_until_the_result_can_be_read(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    clock = Clock()

    class Source(FakeSource):
        """Takes 125 ms to give its state, once ``slow`` is set, and once."""

        slow = False

        def status(self) -> CaptureStatus:
            if self.slow:
                self.slow = False
                clock.now += 0.125
            return super().status()

    source = Source(clock)
    scorer = FakeScorer({"s1": 0.9})
    loop = loaded(L1Loop(L1Settings(archive), source, scorer, clock=clock))

    def make_it_slow() -> None:
        source.slow = True

    scorer.meanwhile = make_it_slow  # The loop asks for the state as it puts the result in place.
    served(loop, source.show(age_ms=250))

    assert loop.stats().service_ms == (375,)


def test_stats_before_any_frame(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    source.state = "lost"

    loop = L1Loop(UnstalledSettings(archive), source, FakeScorer({}))
    stats = loop.stats()

    assert (stats.capture_ms, stats.decode_ms, stats.cut_ms, stats.classify_ms) == (None,) * 4
    assert stats.changes == {"s1": 0}


def test_frames_from_a_real_capture_become_l1(tmp_path: Path) -> None:
    """``Capture`` is a capture source, through its fake ``ffmpeg``."""
    fake = install(tmp_path, [stream(noise_jpeg())])
    track = {"nodes": [{"x": 0, "y": 24, "heading": 0}, {"x": 64, "y": 24, "heading": 0}]}
    # 50 pixels to 100 mm, so that a patch fits in the small frame.
    calibration = {
        "points": [
            {"px": {"x": 10, "y": 10}, "world": {"x": 0, "y": 0, "z": 0}},
            {"px": {"x": 60, "y": 10}, "world": {"x": 100, "y": 0, "z": 0}},
        ]
    }
    manifest = write_archive(
        tmp_path / "a", {"s1": (32, 24)}, tracks=[track], calibration=calibration
    )
    text = json.loads((manifest / "manifest.json").read_text())
    text["camera"]["resolution"] = {"width": FAKE_WIDTH, "height": FAKE_HEIGHT}
    (manifest / "manifest.json").write_text(json.dumps(text))
    resolution = r49.load(manifest).manifest.camera.resolution
    settings = CaptureSettings(resolution=resolution, ffmpeg=fake.path, lost_after=60)
    capture = Capture(settings)
    capture.start()
    try:
        capture.wakes.wait(0, 5)  # 0 is the count before any frame.
        loop = loaded(L1Loop(UnstalledSettings(manifest), capture))
        step(loop)
        result = loop.latest()
    finally:
        capture.stop()

    assert result.l1["s1"].state in ("occupied", "clear")
    assert 0 <= result.scores["s1"] <= 1


def test_a_result_read_with_its_stats_has_that_frames_times(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()
    frame = source.show()

    loop = loaded(L1Loop(UnstalledSettings(archive), source, FakeScorer({"s1": 0.9})))
    served(loop, frame)
    result, stats = loop.read()

    assert result.frame == frame
    assert (stats.cut_ms, stats.classify_ms) == (1.0, 2.0)
    assert stats.changes == {"s1": 1}


def test_a_result_says_when_its_frame_is_not_at_the_cameras_resolution(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()

    loop = loaded(L1Loop(UnstalledSettings(archive), source, FakeScorer({"s1": 0.9})))
    assert served(loop, source.show()).wrong_frame_size is False
    assert served(loop, source.show(jpeg(WIDTH // 2, HEIGHT))).wrong_frame_size is True


def test_with_no_archive_a_frame_of_any_size_is_served_with_no_sensors(tmp_path: Path) -> None:
    source = FakeSource()
    scorer = FakeScorer({})

    loop = loaded(L1Loop(UnstalledSettings(tmp_path / "nothing-here"), source, scorer))
    assert loop.archive is None
    result = served(loop, source.show(jpeg(WIDTH * 2, HEIGHT * 2)))

    assert result.l1 == {}
    assert result.wrong_frame_size is False
    assert result.archive_id == ""
    assert result.l0 is None
    assert scorer.sensors == []


def test_opening_an_archive_brings_its_sensors_and_closing_it_takes_them_away(
    tmp_path: Path,
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    source = FakeSource()

    loop = loaded(L1Loop(UnstalledSettings(None), source, FakeScorer({"s1": 0.9})))
    assert served(loop, source.show()).l1 == {}
    subscription = loop.subscribe()
    loop.open(archive)
    assert loop.archive == archive
    opened = served(loop, source.show())
    assert subscription.outdated
    loop.open(tmp_path / "nothing-here")
    assert loop.archive is None
    closed = served(loop, source.show())

    assert opened.l1 == {"s1": L1Entry("occupied", confidence=0.9)}
    assert opened.archive_id == "archive-1"
    assert closed.l1 == {}


def test_opening_an_archive_that_cannot_be_read_raises_and_keeps_the_one_in_use(
    tmp_path: Path,
) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    broken = tmp_path / "b"
    broken.mkdir()
    (broken / "manifest.json").write_text("not json")
    source = FakeSource()

    loop = loaded(L1Loop(UnstalledSettings(archive), source, FakeScorer({"s1": 0.9})))
    with pytest.raises(r49.R49Error):
        loop.open(broken)
    assert loop.archive == archive
    assert served(loop, source.show()).l1["s1"].state == "occupied"


def test_the_camera_is_given_the_size_of_each_archive_opened(tmp_path: Path) -> None:
    archive = write_archive(tmp_path / "a", {"s1": (160, 120)})
    sizes: list[r49.Resolution | None] = []

    loop = L1Loop(UnstalledSettings(None), FakeSource(), FakeScorer({}), camera=sizes.append)
    loop.open(archive)
    loop.reload()
    loop.open(None)

    size = r49.Resolution(width=WIDTH, height=HEIGHT)
    assert sizes == [None, size, size, None]


def test_a_reload_does_not_undo_an_open_that_comes_while_it_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = write_archive(tmp_path / "a", {"s1": (160, 120)})
    second = write_archive(tmp_path / "b", {"s2": (160, 120)})
    loop = L1Loop(UnstalledSettings(first), FakeSource(), FakeScorer({}))
    # Released once the open waits for the reload, and once it is done, if nothing holds it back.
    open_is_past = threading.Semaphore(0)

    class Opening:
        """The loop's lock around a reload and an open."""

        lock = threading.Lock()

        def __enter__(self) -> None:
            if not self.lock.acquire(blocking=False):
                open_is_past.release()
                self.lock.acquire()

        def __exit__(self, *_: object) -> None:
            self.lock.release()

    def open_second() -> None:
        loop.open(second)
        open_is_past.release()

    opening = threading.Thread(target=open_second)
    load = r49.load

    def slow_load(path: Any) -> r49.R49Archive:
        if Path(path) == first:
            opening.start()
            assert open_is_past.acquire(timeout=5)
        return load(path)

    monkeypatch.setattr(loop, "_opening", Opening())
    monkeypatch.setattr(r49, "load", slow_load)
    loop.reload()
    opening.join(5)

    assert loop.archive == second
