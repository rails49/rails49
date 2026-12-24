#!/usr/bin/env bash
# Runs TLC on KeptTrack.tla, once for each case below, and prints what TLC
# found, the states and how long it took. Exits non-zero when a case finds
# anything other than what it is expected to find.
#
#   TLA2TOOLS=/path/to/tla2tools.jar [WORKERS=4] [OUT=dir] ./check.sh [case ...]
#
# A run of every case that finds what each expects writes SHA256, which the
# gate compares. A run of named cases does not.
#
# The jar is release v1.7.4 of github.com/tlaplus/tlaplus, sha256
# 936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88.
# It needs Java 11 or later.
set -u
here=$(cd "$(dirname "$0")" && pwd)
jar=${TLA2TOOLS:?set TLA2TOOLS to the path of tla2tools.jar}
out=${OUT:-$(mktemp -d)}

all="Property1 Property2 Property3 OpensInTime Property7 Requirement Property8 Property9 Property12 Difference12"
# All but properties 3, 8 and 9, which GOALS.md lets a failure break.
accident="Property1 Property2 Property7 Requirement Property12 Difference12"

# name | expected: "no error" or the invariant that fails | what differs from the
# base case | the invariants checked, where not all
cases=(
  "one-train|no error|"
  "two-trains|no error|Trains = {a, b};Lengths = {1, 3, 5};Blocks = 4"
  "long-transit|no error|TransitCells = 3;Lengths = {1, 2, 3, 4, 6};Blocks = 4"
  "block-4|no error|BlockCells = 4;Lengths = {1, 2, 4, 6, 11};Blocks = 4"
  "block-4-long|no error|BlockCells = 4;TransitCells = 3;Lengths = {1, 2, 4, 5, 8, 12};Blocks = 4"
  "one-false|no error|MaxStray = 1;MaxPuts = 1"
  "one-false-long|no error|MaxStray = 1;MaxPuts = 1;TransitCells = 3;Lengths = {1, 2, 3, 4, 6};Blocks = 4"
  "one-false-block-5|no error|BlockCells = 5;TransitCells = 2;Lengths = {1, 3, 5, 6, 8};Blocks = 4;MaxStray = 1;MaxPuts = 1"
  "one-false-far|no error|MaxStray = 1;MaxPuts = 1;Strays = \"far\""
  "two-false|Property1|MaxStray = 1;MaxPuts = 2"
  "two-false-no-reversal|Property1|MaxStray = 1;MaxPuts = 2;Strays = \"far\";Reversals = FALSE"
  "false-on-entry|Property1|MaxStray = 1;MaxPuts = 1;Strays = \"any\""
  "reversal-unchecked|Property1|MaxStray = 1;MaxPuts = 1;ReversalMode = \"all\""
  "del-1-only-open|Property2|OnlyOpen = FALSE;Trains = {a, b};Lengths = {1, 3};Blocks = 4"
  "del-9-nose|Property1|MaxStray = 1;MaxPuts = 1;InOrder = FALSE"
  "del-11-tail|OpensInTime|TailRule = FALSE"
  "del-11-as-long-as-block|OpensInTime|TailRule = FALSE;Lengths = {3};Reversals = FALSE"
  "del-12-own-clear|OpensInTime|OwnClear = FALSE"
  "add-far-own-clear|Property1|FarShowsNothing = FALSE"
  "del-13-opens|OpensInTime|Opens = FALSE"
  "del-14-rest|OpensInTime|RestOnly = FALSE"
  "del-15-void|Property1|MaxStray = 1;MaxPuts = 1;ReversalVoids = FALSE;CheckEight = FALSE"
  "del-16-run|OpensInTime|TransitCells = 3;Lengths = {1, 2, 3, 4, 6};Blocks = 4;ReversalMode = \"strict\""
  "unknown|no error|MaxUnknown = 1|$accident"
  "del-4|Property5|BothClear = FALSE;MaxStray = 1;MaxPuts = 1"
  "del-5|Property5|LeaveKnown = FALSE;MaxUnknown = 1"
  "cancel|no error|Cancels = TRUE"
  "del-7-not-told|Property12|Cancels = TRUE;CancelOpens = FALSE"
  "del-7-told|Property1|Cancels = TRUE;TakeBackOnly = FALSE"
  "place|no error|Placements = TRUE"
  "del-8|Property12|Placements = TRUE;GivesBack = FALSE"
  "clear-under-long|Property1|MaxHoles = 1;Lengths = {5}"
  "dispute|no error|MaxStray = 1;MaxPuts = 1;Placements = TRUE"
  "del-20|Property8|MaxStray = 1;MaxPuts = 1;Explains = FALSE"
  "del-5-unexplained|Property5|LeaveExplained = FALSE;MaxStray = 1;MaxPuts = 1"
  "del-5-reversal|Property5|ReverseExplained = FALSE;MaxStray = 1;MaxPuts = 1"
  "place-beyond|no error|Placements = TRUE;PlaceBeyond = TRUE"
  "restart|no error|MaxRestarts = 1"
  "del-19|Property1|MaxRestarts = 1;RestartKeeps = FALSE"
  "join|no error|Joins = TRUE;Trains = {a, b};Lengths = {1, 2};Blocks = 3"
  "del-17|Property1|Joins = TRUE;JoinRule = FALSE;Trains = {a, b};Lengths = {1, 2};Blocks = 3"
  "join-remove|no error|Joins = TRUE;JoinRemovals = TRUE;Trains = {a, b};Lengths = {1, 2};Blocks = 3"
  "del-8-join|Property7|Joins = TRUE;JoinRemovals = TRUE;JoinKeeps = FALSE;Trains = {a, b};Lengths = {1, 2};Blocks = 3"
  "split|no error|Splits = TRUE;Trains = {a, c};Spare = {c};BlockCells = 4;Lengths = {2, 3};Blocks = 3"
  "del-18|Requirement|Splits = TRUE;SplitRule = FALSE;Trains = {a, c};Spare = {c};BlockCells = 4;Lengths = {2, 3};Blocks = 3"
)

base="Blocks = 5
BlockCells = 3
TransitCells = 1
Trains = {a}
Lengths = {1, 2, 3, 5, 9}
MaxStray = 0
Strays = \"behind\"
Reversals = TRUE
InOrder = TRUE
FarShowsNothing = TRUE
ReversalVoids = TRUE
ReversalMode = \"run\"
MaxPuts = 9
TailRule = TRUE
OwnClear = TRUE
Opens = TRUE
RestOnly = TRUE
ReverseKnown = TRUE
OnlyOpen = TRUE
BothClear = TRUE
LeaveKnown = TRUE
CancelOpens = TRUE
TakeBackOnly = TRUE
Cancels = FALSE
GivesBack = TRUE
JoinKeeps = TRUE
Placements = FALSE
JoinRemovals = FALSE
MaxUnknown = 0
MaxHoles = 0
Explains = TRUE
LeaveExplained = TRUE
ReverseExplained = TRUE
PlaceBeyond = FALSE
MaxRestarts = 0
RestartKeeps = TRUE
Joins = FALSE
JoinRule = TRUE
Splits = FALSE
SplitRule = TRUE
Spare = {}
CheckEight = TRUE"

wrong=""
for entry in "${cases[@]}"; do
  name=${entry%%|*}
  rest=${entry#*|}
  expected=${rest%%|*}
  changed=${rest#*|}
  invariants=$all
  if [[ $changed == *"|"* ]]; then
    invariants=${changed#*|}
    changed=${changed%%|*}
  fi
  if [ $# -gt 0 ] && [[ " $* " != *" $name "* ]]; then continue; fi
  dir="$out/$name"
  mkdir -p "$dir"
  cp "$here/KeptTrack.tla" "$dir/"
  {
    echo "SPECIFICATION Spec"
    echo "INVARIANTS $invariants"
    echo "PROPERTIES Property5"
    echo "CONSTANTS"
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
  if grep -q "No error has been found" "$dir/tlc.log"; then
    found="no error"
  else
    found=$(sed -n -E 's/^Error: (Invariant|Action property) ([A-Za-z0-9]+) is violated.*/\2/p' "$dir/tlc.log" | head -1)
  fi
  states=$(grep -E "distinct states found" "$dir/tlc.log" | tail -1)
  verdict="as expected"
  if [ "$found" != "$expected" ]; then
    verdict="EXPECTED $expected"
    wrong="$wrong $name"
  fi
  echo "$name: ${found:-no result, see $dir/tlc.log} | $verdict | $states | ${secs} s"
done
echo "logs: $out"

if [ -n "$wrong" ]; then
  echo "not as expected:$wrong"
  exit 1
fi
if [ $# -eq 0 ]; then
  (cd "$here" && shasum -a 256 KeptTrack.tla check.sh >SHA256)
  echo "wrote SHA256"
fi
