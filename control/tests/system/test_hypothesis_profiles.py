"""The two stateful tests take their example count from the Hypothesis
profile pytest loads: `gate` in the gate, `daily-layout` and `daily-gestures`
in the `daily` workflow (`tests/conftest.py`, #1799).
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from hypothesis import settings

from tests.system.test_gestures_and_readings import GesturesAndReadings
from tests.system.test_layout_stateful import LayoutUnderTheAssembly

ROOT = Path(__file__).resolve().parents[2]
SHOW_PROFILES = """
import json
from hypothesis import settings
import tests.conftest
profiles = {n: settings.get_profile(n) for n in ("gate", "daily-layout", "daily-gestures")}
print(json.dumps({
    "derandomize": {name: profile.derandomize for name, profile in profiles.items()},
    "max_examples": {name: profile.max_examples for name, profile in profiles.items()},
    "the gate's database": repr(profiles["gate"].database),
}))
"""


@pytest.mark.parametrize("machine", [LayoutUnderTheAssembly, GesturesAndReadings])
def test_the_count_comes_from_the_profile(machine: Any) -> None:
    # A field `settings()` is not given comes from the loaded profile.
    profile: Any = settings()
    assert machine.TestCase.settings.max_examples == profile.max_examples


@pytest.mark.parametrize("environment", [{}, {"CI": "true"}])
def test_the_gate_runs_fixed_examples_and_the_daily_profiles_fresh_ones(
    environment: dict[str, str],
) -> None:
    # Hypothesis loads its own `ci` profile at import where `CI` is set, and a
    # profile takes each setting it does not name from the one loaded.
    loaded = subprocess.run(
        [sys.executable, "-c", SHOW_PROFILES],
        cwd=ROOT,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    assert json.loads(loaded.stdout) == {
        "derandomize": {"gate": True, "daily-layout": False, "daily-gestures": False},
        "max_examples": {"gate": 200, "daily-layout": 1500, "daily-gestures": 1000},
        "the gate's database": "None",
    }
