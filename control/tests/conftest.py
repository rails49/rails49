"""What pytest has to be told by name.

The suite's shared scaffolding lives in `rails49_testing.broker`, a real
broker and the `broker` fixture, `tests/harness.py`, the in-process assembly,
`tests/brokers.py`, the bus over that broker for the apps that come up against
one, and `tests/startup.py`, the retained window they come up through —
imported like any other module, except a fixture, which pytest resolves by
name and no test imports. Registering the four as plugins is what puts their
fixtures in every suite's reach without a second declaration of one.
`tests/choice.py`, a plugin too, leaves out the tests that run by hand or once
a day, `tests/part.py` runs one part of the rest under `PYTEST_PART`, and
`tests/slow.py` lists the tests that became slow.

The two stateful tests take their example count from the Hypothesis profile:
`gate` unless pytest is given `--hypothesis-profile`, and `daily-layout` and
`daily-gestures` for `test_layout_stateful` and `test_gestures_and_readings`
in the `daily` workflow. `gate` runs the same examples on every run and keeps
no example database. The two daily profiles draw fresh examples on each run. A
run one of them fails on is added as a named test.
"""

from hypothesis import settings

settings.register_profile("gate", max_examples=200, derandomize=True, database=None)
settings.register_profile("daily-layout", max_examples=1500, derandomize=False)
settings.register_profile("daily-gestures", max_examples=1000, derandomize=False)
settings.load_profile("gate")

pytest_plugins = [
    "rails49_testing.broker",
    "tests.harness",
    "tests.brokers",
    "tests.startup",
    "tests.choice",
    "tests.part",
    "tests.slow",
]
