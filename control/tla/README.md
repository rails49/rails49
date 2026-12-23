# The TLA+ specification of the dispatch rules

- `KeptTrack.tla`: the specification. The world moves trains over cells. The
  dispatcher sees sensor readings and keeps or opens pieces of track by the
  rules of [RULES.md](../docs/dispatcher/RULES.md). The properties at the end
  are those of [GOALS.md](../docs/GOALS.md#required-properties).
- `check.sh`: runs TLC once for each case below, and exits non-zero when a
  case finds anything other than what it is expected to find.
- `trace.py`: prints the run in a TLC log one line a step.
- `SHA256`: the sha256 of `KeptTrack.tla` and `check.sh`. The gate fails when
  either file changes and `SHA256` does not.

## What it covers

Rules 1, 4, 5 and 7 to 20. Properties 1, 2, 3, 5, 8, 9 and 12, and of
property 7 that a train is told only onto track kept for it. Each rule it
covers has a constant that deletes it: `OnlyOpen` (rule 1), `BothClear` (4),
`LeaveKnown` (5 for a sensor that is `unknown`), `LeaveExplained` (5 for an
unexplained reading), `ReverseExplained` (5 asked before a reversal),
`CancelOpens` (7, first sentence), `TakeBackOnly` (7,
second sentence), `GivesBack` (8), `JoinKeeps` (8, its sentence on a join),
`InOrder` (9), `DeadEntry` (10),
`TailRule` (11), `OwnClear` (12), `Opens` (13), `RestOnly` (14),
`ReverseKnown` (14, its clause on an `unknown` sensor), `ReversalVoids` (15),
`ReversalMode = "strict"` (16), `JoinRule` (17), `SplitRule` (18),
`RestartKeeps` (19) and `Explains` (20). `FarShowsNothing = FALSE` adds a far
sensor's own clear, which rule 12 rules out.

A sensor can go `unknown` and report again (`MaxUnknown`), a sensor can read
`clear` under a train (`MaxHoles`), a request can be cancelled (`Cancels`),
and a train can be removed and placed (`Placements`), also with its nose
beyond the sensor it leaves by (`PlaceBeyond`). A train can join a train that
stands in the next block (`Joins`), and either train can be removed on the
join's last move (`JoinRemovals`), and leave cars in a block marked "Split"
(`Splits`): the cars are a train of `Spare`, off the railroad at the start.
The dispatcher can restart (`MaxRestarts`). Keeping track and telling a train
are separate steps.

Rule 20: while what was shown of a train's nose is void, every `occupied`
sensor on the track kept for it is explained.

Property 8 is checked in its two halves. A reading a train made is
never unexplained. A reading that stands on a stray, on a sensor on track kept
for no train, is unexplained. Property 8's first half is checked only in a
case that allows no stray. `del-10`, `del-14-unknown` and `del-15-void` leave
property 8 out of their check (`CheckEight = FALSE`). Property 1, property 8
and `Difference12` leave out a train placed with its nose beyond the sensor it
leaves by: it stands outside the person's word.

Property 5 is checked at a move told under a request: a placement is no
telling. Property 12 lets a join's last move keep track up to the block of
the join.

Property 5 is checked with both its clauses on a move that leaves a block: by
a sensor that is `unknown` and by one with an unexplained reading. Its clause
on an unexplained reading is also checked at a reversal, for the sensor the
train is next told out by, the new way.

Properties 3 and 9 leave out a train whose nose was past the sensor it left
by when the dispatcher restarted, until a person places it again. Property 3
also leaves out a train on a join's last move until the join ends.

Property 3 is checked twice. `Property3` checks it against what the readings
show. `OpensInTime` checks it against the world, as GOALS.md words it, and is
the invariant that fails when a rule that names property 3 is deleted.

## Run

Needs Java 11 or later and `tla2tools.jar`, release v1.7.4 of
`github.com/tlaplus/tlaplus`. Keep the jar and TLC's output outside the
repository.

    TLA2TOOLS=/path/to/tla2tools.jar OUT=/path/to/out ./check.sh
    python3 trace.py /path/to/out/del-16-run/tlc.log

A run of every case that finds what each expects writes `SHA256`. Commit it
with the change to `KeptTrack.tla` or `check.sh`. `check.sh del-16-run
two-false` runs the named cases only, and does not write `SHA256`.

## The track

A straight line. In the base case a block is 3 cells and a transit 1: block 1
is cells 1-3, the transit cell 4, block 2 cells 5-7. A sensor is the first and
the last cell of a block, named by its cell. Pieces count blocks and transits
together: piece 1 is block 1, piece 2 the first transit, piece 3 block 2.

Train lengths 1, 2, 3, 5 and 9 cells: shorter than the gap between two
sensors, longer than the gap and shorter than a block, as long as a block,
longer than one block, longer than two.

A train longer than its block runs back after a reversal. It is next told from
the first block of its kept track, the new way. `MaxPuts` is how many times a
stray is put on in one run.

## Cases

The base case is one train, 5 blocks of 3 cells, transits of 1 cell, lengths
1, 2, 3, 5 and 9, reversals, no stray. The result and date of each case's last
run are in [RULES.md](../docs/dispatcher/RULES.md#tla-cases).

| Case | What differs from the base | Expected |
| --- | --- | --- |
| `one-train` | | no error |
| `two-trains` | two trains of 1, 3 or 5 cells, 4 blocks | no error |
| `long-transit` | a transit of 3 cells, lengths 1 to 6 | no error |
| `block-4` | a block of 4 cells, lengths 1 to 11 | no error |
| `block-4-long` | a block of 4 cells, a transit of 3, lengths 1 to 12 | no error |
| `one-false` | one stray put on once, never on the sensor a nose is due at next | no error |
| `one-false-long` | the same, a transit of 3 cells | no error |
| `one-false-block-5` | the same, a block of 5 cells, a transit of 2 | no error |
| `one-false-far` | one stray put on once, also on the far sensor a nose is due at next | no error |
| `two-false` | a stray put on twice | `Property1` |
| `two-false-no-reversal` | a stray put on twice, the far sensor allowed, no reversal | `Property1` |
| `false-on-entry` | one stray put on once, on any sensor | `Property1` |
| `reversal-unchecked` | `ReversalMode = "all"`, one stray put on once | `Property1` |
| `del-1-only-open` | rule 1 deleted, two trains | `Property2` |
| `del-9-nose` | rule 9 deleted, one stray put on once | `Property1` |
| `del-11-tail` | rule 11 deleted | `OpensInTime` |
| `del-11-as-long-as-block` | rule 11 deleted, a train as long as its block, no reversal | `OpensInTime` |
| `del-12-own-clear` | rule 12 deleted | `OpensInTime` |
| `add-far-own-clear` | a far sensor's own clear added | `Property1` |
| `del-13-opens` | rule 13 deleted | `OpensInTime` |
| `del-14-rest` | rule 14 deleted | `OpensInTime` |
| `del-15-void` | rule 15 deleted, one stray put on once | `Property1` |
| `del-16-run` | rule 16 deleted, a transit of 3 cells | `OpensInTime` |
| `unknown` | a sensor goes `unknown` once | no error |
| `del-4` | rule 4 deleted, one stray put on once | `Property5` |
| `del-5` | rule 5 deleted, a sensor goes `unknown` once | `Property5` |
| `del-10` | rule 10 deleted, a sensor goes `unknown` once | `Property9` |
| `del-14-unknown` | rule 14's clause on an `unknown` sensor deleted, a sensor goes `unknown` once | `Property9` |
| `cancel` | requests can be cancelled | no error |
| `del-7-not-told` | rule 7's first sentence deleted, requests can be cancelled | `Property12` |
| `del-7-told` | rule 7's second sentence deleted, requests can be cancelled | `Property1` |
| `place` | trains can be removed and placed | no error |
| `del-8` | rule 8 deleted, trains can be removed and placed | `Property12` |
| `clear-under-long` | a sensor reads `clear` under a train once, a train of 5 cells | `Property1` |
| `dispute` | one stray put on once, trains can be removed and placed | no error |
| `del-20` | rule 20 deleted, one stray put on once | `Property8` |
| `del-5-unexplained` | rule 5 for an unexplained reading deleted, one stray put on once | `Property5` |
| `del-5-reversal` | rule 5 asked before a reversal deleted, one stray put on once | `Property5` |
| `place-beyond` | trains can be placed with the nose beyond the sensor they leave by | no error |
| `restart` | the dispatcher restarts once | no error |
| `del-19` | rule 19 deleted, the dispatcher restarts once | `Property1` |
| `join` | two trains of 1 or 2 cells, 3 blocks, a train can join another | no error |
| `del-17` | rule 17 deleted, as `join` | `Property1` |
| `join-remove` | as `join`, and either train can be removed on the last move | no error |
| `del-8-join` | rule 8's sentence on a join deleted, as `join-remove` | `Property7` |
| `split` | a train of 2 or 3 cells can leave cars, blocks of 4 cells, 3 blocks | no error |
| `del-18` | rule 18 deleted, as `split` | `Requirement` |

A failing case stops at the first error, so its state count is not the whole
space.

## Not in the specification

- Rules 2, 3 and 6, and the half of rule 1 on conflicting transits.
- Properties 4, 6, 10 and 11, and of property 7 that the telling is taken
  back before the piece opens.
- Points, conflicting transits and a loop.
- No case shows a train running into stock, since stock in the specification
  is a reading on a sensor and nothing a train can run into.
- A join's last move is told from rest with no request under way. It is
  cancelled only by a removal of either train. A split meets no cancel,
  removal or restart. A restart finds the railroad as it was: no piece is
  missing and no piece is another train's.
