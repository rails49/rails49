#!/usr/bin/env bash
#
# The gate: every check a change passes before it lands.
#
#   ruff, black    style, over src and tests
#   pyright        strict, over src and tests
#   pytest         the Python suite, one worker per CPU, but for the tests
#                  tests/choice.py leaves out
#   tsc, vitest    the ui, which carries its own toolchain; vitest runs
#                  `*.browser.test.ts` in headless chromium
#   vite           the ui's production build
#   look-check     the ui styles none of look's chrome
#
# The installs run first, then the checks side by side
# (../../scripts/side_by_side.py).
#
#   scripts/check.sh --fast    every check but pytest and vitest
#   scripts/check.sh --pytest  pytest alone
#   scripts/check.sh --vitest  vitest alone
#
# pytest runs the `daily` tests of the files in PYTEST_DAILY, or every one for
# `all` (tests/choice.py). The root scripts/gate.py sets it to those the change
# needs. With PYTEST_PART=k/n set, pytest runs part k of n of the tests left
# (tests/part.py). With VITEST_PART=k/n set, vitest runs part k of n of its
# test files.

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

PYTEST="uv run --locked pytest -q -n auto --dist worksteal"

# Every run installs, so tsc and look-check see look as it is (the root
# docs/PINS.md, A sibling folder).
ui="ui install: cd ui && pnpm install --frozen-lockfile"
chromium="chromium: ui/node_modules/.bin/playwright install --only-shell chromium"
venv="venv: uv sync --locked"

# pnpm verifies node_modules against the lockfile before running a script and,
# without a TTY, aborts rather than replace it. That happens whenever this tree
# is mounted into a container while node_modules holds the host's binaries.
# So the ui's checks call its binaries and leave node_modules to the install.
vitest="vitest: ui/node_modules/.bin/vitest run --root ui${VITEST_PART:+ --shard=$VITEST_PART}"
fast=(
  "ruff: uv run --locked ruff check ."
  "black: uv run --locked black --check ."
  "pyright: uv run --locked pyright"
  "tsc: ui/node_modules/.bin/tsc -p ui/tsconfig.json --noEmit"
  "vite: ui/node_modules/.bin/vite build ui --logLevel warn"
  "look-check: ui/node_modules/.bin/look-check ui/src ui/index.html"
)

case "${1:-}" in
  --fast) installs=("$ui" "$venv") checks=("${fast[@]}") ;;
  --vitest) installs=("$ui" "$chromium") checks=("$vitest") ;;
  --pytest) exec $PYTEST ;;
  *)
    installs=("$ui" "$chromium" "$venv")
    checks=("${fast[@]}" "$vitest" "pytest: $PYTEST")
    ;;
esac

exec ../scripts/side_by_side.py --first "${installs[@]}" --then "${checks[@]}"
