#!/bin/bash
#
# The gate: the installs, then the checks side by side
# (../../scripts/side_by_side.py).
#
#   bin/test.sh --page     the checks of the UI and of the scripts in `bin/`
#   bin/test.sh --service  the service's

set -e

cd "$(dirname "$0")/.."

# With a stale lock file `pnpm <script>` would install and write a new one, in
# each check that runs one.
export pnpm_config_verify_deps_before_run=false

ui_install="ui install: pnpm install --frozen-lockfile"
service_install="service install: cd service && uv sync --locked --quiet"

# look-check fails on app code that styles the chrome, which is
# @rails49/look's (rails49/look#8). The gate builds the UI as well as tests it,
# so a look change that breaks the build fails here.
ui=(
  "ui typecheck: pnpm -r typecheck"
  "ui lint: pnpm lint"
  "ui vitest: pnpm test"
  "ui look-check: ui/node_modules/.bin/look-check ui/src ui/index.html"
  "ui build: pnpm --filter @occupancy/ui build"
  "stand-in service: node --test bin/live-stub.test.mjs"
)

# Every tool version is pinned: these come from PyPI at run time, so an
# unpinned one would let a release of ruff or pyright turn the gate red on code
# nobody touched. `uv` is all the environment has to provide (in CI,
# astral-sh/setup-uv); `uv tool run` is `uvx` without relying on that shim being
# on PATH. pyright is given the imports so it can resolve them, and `uv run`
# is told `--no-project` so nothing above the checkout can be picked up.
deps="--with anthropic==2.18.0 --with numpy==2.5.5 --with pillow==13.0.0"
deps="$deps --with pytest==9.2.0 --with rails49-r49==0.9.0"
scripts=(
  "bin ruff: uv tool run ruff@0.17.3 check bin/*.py"
  "bin format: uv tool run ruff@0.17.3 format --check bin/*.py"
  "bin pyright: uv tool run $deps pyright@1.1.414 bin/*.py"
  "bin pytest: uv run --no-project $deps pytest bin/"
)

service=(
  "service ruff: cd service && uv run --locked ruff check ."
  "service black: cd service && uv run --locked black --check ."
  "service pyright: cd service && uv run --locked pyright"
  "service pytest: cd service && uv run --locked pytest -q -n auto --dist worksteal"
)

case "${1:-}" in
  --page)
    installs=("$ui_install")
    checks=("${ui[@]}" "${scripts[@]}")
    ;;
  --service)
    installs=("$service_install")
    checks=("${service[@]}")
    ;;
  *)
    installs=("$ui_install" "$service_install")
    checks=("${ui[@]}" "${scripts[@]}" "${service[@]}")
    ;;
esac

exec ../scripts/side_by_side.py --first "${installs[@]}" --then "${checks[@]}"
