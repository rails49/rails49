# PROTOTYPE: a TLA+ model of what track is kept for a train

Throwaway, for rails49/rails49#2168 and #2170. Never merged.

- `KeptTrack.tla`: the model. The world moves trains over cells. The
  dispatcher sees sensor readings and keeps or opens pieces of track. The
  properties at the end are 1, 2, 3 and part of 7 of #2166.
- `check.sh`: runs TLC once for each case below.
- `trace.py`: prints the run in a TLC log one line a step.

## Run

Needs Java 11 or later and `tla2tools.jar`, release v1.7.4 of
`github.com/tlaplus/tlaplus`.

    TLA2TOOLS=/path/to/tla2tools.jar OUT=/tmp/tlc ./check.sh
    python3 trace.py /tmp/tlc/today-long/tlc.log

`check.sh del-16-run two-false` runs the named cases only.

## The track

A straight line. In the base case a block is 3 cells and a transit 1: block 1
is cells 1-3, the transit cell 4, block 2 cells 5-7. A sensor is the first and
the last cell of a block, named by its cell. Pieces count blocks and transits
together: piece 1 is block 1, piece 2 the first transit, piece 3 block 2.

Train lengths 1, 2, 3, 5 and 9 cells: shorter than the gap between two
sensors, longer than the gap and shorter than a block, as long as a block,
longer than one block, longer than two.

## Changed for #2170

- A train longer than its block runs back after a reversal. It is next told
  from the first block of its kept track, the new way.
- `ReversalMode`: what counts as passed at a reversal. `"run"` is rule 16 of
  the #2170 answer, `"strict"` deletes it, `"all"` checks no order until the
  nose is next shown.
- `MaxPuts`: how many times a stray is put on in one run.
- `SinceTurn`: `OpensInTime` counts only a sensor the nose reached since the
  train was last told to reverse. `FALSE` is property 3 as #2169 worded it.
- One switch for each rule the model reaches: `OnlyOpen` (rule 1), `InOrder`
  (9), `TailRule` (11), `OwnClear` (12), `Opens` (13), `RestOnly` (14),
  `ReversalVoids` (15). `FarShowsNothing = FALSE` adds a far sensor's own
  clear.

## Cases

Run on 2026-12-19, TLC 2.19, Java 25, 12 cores, 6 workers. Seconds include
starting Java. The base case is one train, 5 blocks of 3 cells, transits of 1
cell, lengths 1, 2, 3, 5 and 9, reversals, no stray.

| Case | What differs from the base | TLC found | States | Seconds |
| --- | --- | --- | --- | --- |
| `one-train` | | no error | 5,966 | 2 |
| `two-trains` | two trains of 1, 3 or 5 cells, 4 blocks | no error | 523,760 | 58 |
| `long-transit` | a transit of 3 cells, lengths 1 to 6 | no error | 4,298 | 1 |
| `block-4` | a block of 4 cells, lengths 1 to 11 | no error | 3,931 | 2 |
| `block-4-long` | a block of 4 cells, a transit of 3, lengths 1 to 12 | no error | 5,130 | 1 |
| `one-false` | one stray put on once, never on the sensor a nose is due at next | no error | 125,524 | 14 |
| `one-false-long` | the same, a transit of 3 cells | no error | 77,860 | 6 |
| `one-false-block-5` | the same, a block of 5 cells, a transit of 2 | no error | 100,665 | 8 |
| `one-false-far` | one stray put on once, also on the far sensor a nose is due at next | no error | 138,888 | 15 |
| `two-false` | a stray put on twice | property 1 fails | 37,996 | 5 |
| `two-false-no-reversal` | a stray put on twice, the far sensor allowed, no reversal | property 1 fails | 16,511 | 3 |
| `false-on-entry` | one stray put on once, on any sensor | property 1 fails | 9,459 | 1 |
| `property-3-as-worded` | `SinceTurn = FALSE` | `OpensInTime` fails | 1,235 | 1 |
| `reversal-unchecked` | `ReversalMode = "all"`, one stray put on once | property 1 fails | 5,204 | 1 |
| `del-1-only-open` | rule 1 deleted, two trains | property 2 fails | 342 | 1 |
| `del-9-nose` | rule 9 deleted, one stray put on once | property 1 fails | 2,243 | 2 |
| `del-11-tail` | rule 11 deleted | `OpensInTime` fails | 543 | 1 |
| `del-12-own-clear` | rule 12 deleted | `OpensInTime` fails | 1,579 | 1 |
| `add-far-own-clear` | a far sensor's own clear added | property 1 fails | 208 | 1 |
| `del-13-opens` | rule 13 deleted | `OpensInTime` fails | 541 | 1 |
| `del-14-rest` | rule 14 deleted | `OpensInTime` fails | 2,108 | 2 |
| `del-15-void` | rule 15 deleted, one stray put on once | property 1 fails | 5,289 | 1 |
| `del-16-run` | rule 16 deleted, a transit of 3 cells | `OpensInTime` fails | 1,366 | 1 |
| `today` | today's records with the `at_far` drop, lengths 1 to 3, no reversal | property 3 fails | 590 | 2 |
| `today-long` | the same, a train as long as its block | property 3 fails | 220 | 1 |
| `today-no-drop` | today's records without the drop | no error | 605 | 1 |

Rule numbers are those of the #2170 answer. A failing case stops at the first
error, so its state count is not the whole space.

## Not in the model

- Properties 4, 6, 8, 9, 10 and 11. Property 5 is a condition of `Grant` and
  is not checked.
- Points, conflicting transits, a loop, a join, a split, a cancel, a move taken
  back, a placement, a removal, `unknown` readings, running without sensors.
- The records rule is today's `Following` records without the check of the
  order of readings. It is run with no stray and no reversal.
