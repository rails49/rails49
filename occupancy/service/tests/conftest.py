import fcntl
import hashlib
import itertools
from pathlib import Path
from types import SimpleNamespace

import pytest
from pins import fetch, model_pins

from occupancy_service import live_check, models

pytest_plugins = ["rails49_testing.broker"]


@pytest.fixture(scope="session")
def pinned_models(request: pytest.FixtureRequest) -> Path:
    """The folder that holds each file the service's Dockerfile pins, fetched and checked as the
    image's build does, once per set of pins into pytest's cache. A lock file beside the folder
    lets one worker of ``pytest -n`` fetch while the others wait."""
    pins = model_pins()
    key = hashlib.sha256(" ".join(pin.text for pin in pins).encode()).hexdigest()[:16]
    folder = request.config.cache.mkdir(f"models-{key}")
    with open(folder.with_name(f"{folder.name}.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for pin in pins:
            if not (folder / pin.file).exists():
                done = fetch(pin.text, folder)
                assert done.returncode == 0, done.stderr
    return folder


@pytest.fixture
def classifier_model(pinned_models: Path) -> Path:
    """The classifier model the service's Dockerfile pins, with its JSON file beside it."""
    return pinned_models / "classifier.onnx"


@pytest.fixture(autouse=True)
def classifier_and_detector_paths(
    classifier_model: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sets the paths of ``occupancy_service.models``: the classifier's to the pinned model, and
    the detector's to a path in ``tmp_path`` that holds no model, where a test may put one."""
    monkeypatch.setattr(models, "CLASSIFIER", classifier_model)
    monkeypatch.setattr(models, "DETECTOR", tmp_path / "models" / "detector.onnx")


@pytest.fixture
def a_second_a_line(monkeypatch: pytest.MonkeyPatch) -> None:
    """``live_check``'s clock goes on a second at each line of ``events`` it reads, so
    ``events_for`` is how many lines it takes in before it stops."""
    monkeypatch.setattr(live_check, "time", SimpleNamespace(monotonic=itertools.count().__next__))
