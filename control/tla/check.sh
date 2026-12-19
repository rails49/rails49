#!/usr/bin/env bash
# PROTOTYPE for rails49/rails49#2168. Throwaway, never merged.
#
# Runs TLC on KeptTrack.tla, once for each case below, and prints what TLC
# found and how long it took.
#
#   TLA2TOOLS=/path/to/tla2tools.jar [WORKERS=4] ./check.sh [case ...]
#
# The jar is release v1.7.4 of github.com/tlaplus/tlaplus, sha256
# 936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88.
# It needs Java 11 or later.
set -u
here=$(cd "$(dirname "$0")" && pwd)
jar=${TLA2TOOLS:?set TLA2TOOLS to the path of tla2tools.jar}
out=${OUT:-$(mktemp -d)}

# name | what differs from the base case
cases=(
  "one-train|"
  "two-trains|Trains = {a, b};Lengths = {1, 3, 5};Blocks = 4"
  "long-transit|TransitCells = 3;Lengths = {1, 2, 3, 4, 6};Blocks = 4"
  "block-4|BlockCells = 4;Lengths = {1, 2, 4, 6, 11};Blocks = 4"
  "block-4-long|BlockCells = 4;TransitCells = 3;Lengths = {1, 2, 4, 5, 8, 12};Blocks = 4"
  "one-false|MaxStray = 1;MaxPuts = 1"
  "one-false-long|MaxStray = 1;MaxPuts = 1;TransitCells = 3;Lengths = {1, 2, 3, 4, 6};Blocks = 4"
  "one-false-block-5|BlockCells = 5;TransitCells = 2;Lengths = {1, 3, 5, 6, 8};Blocks = 4;MaxStray = 1;MaxPuts = 1"
  "one-false-far|MaxStray = 1;MaxPuts = 1;Strays = \"far\""
  "two-false|MaxStray = 1;MaxPuts = 2"
  "two-false-no-reversal|MaxStray = 1;MaxPuts = 2;Strays = \"far\";Reversals = FALSE"
  "false-on-entry|MaxStray = 1;MaxPuts = 1;Strays = \"any\""
  "property-3-as-worded|SinceTurn = FALSE"
  "reversal-unchecked|MaxStray = 1;MaxPuts = 1;ReversalMode = \"all\""
  "del-1-only-open|OnlyOpen = FALSE;Trains = {a, b};Lengths = {1, 3};Blocks = 4"
  "del-9-nose|MaxStray = 1;MaxPuts = 1;InOrder = FALSE"
  "del-11-tail|TailRule = FALSE"
  "del-12-own-clear|OwnClear = FALSE"
  "add-far-own-clear|FarShowsNothing = FALSE"
  "del-13-opens|Opens = FALSE"
  "del-14-rest|RestOnly = FALSE"
  "del-15-void|MaxStray = 1;MaxPuts = 1;ReversalVoids = FALSE"
  "del-16-run|TransitCells = 3;Lengths = {1, 2, 3, 4, 6};Blocks = 4;ReversalMode = \"strict\""
  "today|Rule = \"records\";Lengths = {1, 2, 3};Reversals = FALSE"
  "today-long|Rule = \"records\";Lengths = {3};Reversals = FALSE"
  "today-no-drop|Rule = \"records\";Lengths = {1, 2, 3};Reversals = FALSE;DropAtFar = FALSE"
)

base="Blocks = 5
BlockCells = 3
TransitCells = 1
Trains = {a}
Lengths = {1, 2, 3, 5, 9}
MaxStray = 0
Strays = \"behind\"
Reversals = TRUE
Rule = \"list\"
InOrder = TRUE
FarShowsNothing = TRUE
ReversalVoids = TRUE
DropAtFar = TRUE
ReversalMode = \"run\"
MaxPuts = 9
SinceTurn = TRUE
TailRule = TRUE
OwnClear = TRUE
Opens = TRUE
RestOnly = TRUE
OnlyOpen = TRUE"

for entry in "${cases[@]}"; do
  name=${entry%%|*}
  if [ $# -gt 0 ] && [[ " $* " != *" $name "* ]]; then continue; fi
  dir="$out/$name"
  mkdir -p "$dir"
  cp "$here/KeptTrack.tla" "$dir/"
  {
    echo "SPECIFICATION Spec"
    echo "INVARIANTS Property1 Property2 Property3 OpensInTime Property7 Requirement"
    echo "CONSTANTS"
    changed=${entry#*|}
    while IFS= read -r line; do
      key=${line%% =*}
      case ";$changed;" in
        *";$key = "*) ;;
        *) echo "  $line" ;;
      esac
    done <<<"$base"
    echo "$changed" | tr ';' '\n' | sed '/^$/d; s/^/  /'
  } >"$dir/KeptTrack.cfg"
  start=$(date +%s)
  (cd "$dir" && java -XX:+UseParallelGC -Djava.io.tmpdir="$dir" -cp "$jar" tlc2.TLC -deadlock \
    -workers "${WORKERS:-auto}" -config KeptTrack.cfg KeptTrack.tla >tlc.log 2>&1)
  secs=$(($(date +%s) - start))
  result=$(grep -E "Invariant .* is violated|No error has been found|Error:" "$dir/tlc.log" | head -1)
  states=$(grep -E "distinct states found" "$dir/tlc.log" | tail -1)
  echo "$name: ${result:-no result, see $dir/tlc.log} | $states | ${secs} s"
done
echo "logs: $out"
