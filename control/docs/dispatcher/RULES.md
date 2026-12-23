# Dispatch rules

The rules the dispatcher runs on, in English. The dispatcher keeps, for
each train, the track kept for it, in the order the train runs, and how far
along it the train was told. The rules say when a piece is kept, when a train
is told, what a reading shows and when a piece opens. Track opens by rules 7,
8 and 13 and by nothing else.

Each rule names the scenario and the property that fail without it. Property
numbers are those of [GOALS.md](../GOALS.md#required-properties). The TLA+
specification and the code are written from this doc.

## Words

- A **piece** is a block or a transit. The track is a chain of pieces cut at
  the sensors. A block is the track between its two sensors. A transit is the
  track between one block's sensor and the next block's sensor, through the
  points. Every sensor is a boundary between a block and a transit.
- A train **covers** a piece when some part of the train is on it. It is the
  fact on the rails, and nobody knows it directly.
- A piece is **kept for** a train when no other train is told it may run onto
  it.
- A piece is **open** when it is kept for no train.
- **Occupied** is said only of a sensor reading.
- A train is **told** it may run onto track. A move taken back is a telling
  taken back.

In the scenarios, a train runs out of block X, over a transit, into block Y.

A train stopped at a far sensor has its front just past the sensor. It does
not cover the transit beyond. Every sensor sits far enough back from the
points that a front just past it fouls nothing.

## What the rules assume

1. The rules do not use a train's length. The roster's length can be wrong,
   and a person adds cars at the track.
2. A train moves only the way it was told, and stops in the block it was told
   it may enter.
3. A sensor reads `occupied` from the moment the nose reaches it until the
   tail has left it.

## The rules

### The rules for a railroad that reports right

#### Keeping track, and telling a train

Rule 1. A piece is kept for a train only while it is open, and a transit only while
no transit it conflicts with is kept. This holds for the train's own track
as for another's.

Without it: two trains are told onto one piece, property 2. For the
train's own track: a transit is kept that conflicts with the one its tail
is on, and a point moves under its own tail, properties 2 and 6.

Rule 2. A train is told it may run only onto track kept for it: kept before the
telling, and the telling taken back before the piece opens.

Without it: a piece opens before the telling onto it is taken back, and
the train's signal shows better than `stop` into track kept for no train,
property 7.

Rule 3. A point moves only to set a transit kept for a train, and only before that
train is told onto it.

Without it: a point moves under a train, property 6.

Rule 6. The deadlock check is told every piece kept for each train.

Without it: a long train at rest with its tail in the block behind, or with
its tail on a transit, and another train's grant that leads to a wait
([#2174](https://github.com/rails49/rails49/issues/2174), scenarios 1 and
2), property 4.

#### Track given back without the train passing

Rule 7. On a cancel or a move taken back, a piece the train was not yet told onto
opens at once. A piece it was told onto opens only when `layout` says it
took the move back with the train still in its block.

Without the first sentence: a cancelled train keeps track it was never
told onto, property 12. Without the second: track opens under a running
train, property 1.

Rule 8. A placement keeps the named block for the train. A removal opens everything
kept for it, and so does a placement in another block. A block a join's
last move is told into stays kept at the removal of the standing train,
for the joining train.

Without it: a removed train's block stays kept for good, property 12.
Without its last sentence: the joining train is told into a block kept
for no train, property 7.

#### What the readings show

Rule 9. An `occupied` reading shows the nose at a sensor when it is the next sensor
ahead of where the nose was last shown, on the track kept for the train.

Without it: a loco short of its far sensor, something on the next block's
entry sensor is taken for its nose, and its block opens under it,
property 1.

The order is there for a failure: a reading no train made.

Rule 11. The whole train is shown beyond a sensor that reads `clear` once a reading
has shown the nose at a sensor further on. What the sensor read before
does not matter.

Without it: a train longer than the gap between two sensors keeps X until
its tail is in Y, property 3.

Rule 12. The whole train is shown beyond an entry sensor that reads `clear` after a
reading showed the nose at it. No such rule holds for a far sensor.

Without it: a train wholly in Y keeps the transit behind it, property 3.
With the same rule for a far sensor: a train is stopped there on purpose,
and a stopped loco's block opens under it, property 1.

Rule 13. When the whole train is shown beyond a sensor, every piece kept for it
behind that sensor opens, at that reading.

Without it: nothing opens, property 3.

#### A reversal and a placement

Rule 14. A train is told to reverse only at rest, with its last request ended,
and while no sensor on the track kept for it is `unknown`.

Without it: a train told on and then turned keeps the track ahead of its
old nose, and nothing opens it, property 3. Without the clause on an
`unknown` sensor: a sensor goes `unknown` under a train, so the piece
behind it does not open. The train reverses twice and is told on, a
sensor it has left reads `clear`, and the nose is not shown again,
property 9.

The clause on an `unknown` sensor is there for a failure: a sensor that does
not report.

Rule 15. A reversal, and the first telling after a placement, void what was shown
of the nose. The sensor behind the new tail counts as passed.

Without it: a loco wholly in its block reverses, something on the next
entry sensor is taken for its nose, and its block opens under it,
property 1.

Rule 16. The sensors on the kept track that read `occupied` in an unbroken run from
the new tail are taken as under the train. The nose is due next at the
first sensor beyond them.

Without it: a reversal with the train's end past the sensor it leaves by,
and a transit longer than the train's overhang. The nose is never shown
in the next block and the block stays kept, property 3.

Under rule 15, track kept behind the sensor behind the new tail opens when
that sensor reads `clear`.

A placed train follows rules 15 and 16. The block's sensor behind the train
counts as passed, and the sensor it leaves by counts as under the train if it
reads `occupied`. A train placed with its nose beyond the sensor it leaves by
is outside the person's word: its first reading is out of order, the next
block is disputed, and its block stays kept until a person places it again.

#### Joins, splits and a restart

Rule 17. For a join, the train is told into the block kept for the standing train,
and a person drives it. The block stays kept for the standing train, or
for the joining train once the standing train is removed (rule 8), and
the readings the train makes on that block's sensors are explained.

Without it: the train is told into a block where another train stands,
against the requirement and property 7, and a person drives it onto
track not kept for it, property 1. This is the exception to rules 2 and
4 that properties 1, 5 and 7 name.

Rule 18. Where a block marked "Split" would open, it is kept for a new train
instead.

Without it: the cars left behind stand between two `clear` sensors in an
open block, and rule 4 tells a train into them, against the requirement
in [GOALS.md](../GOALS.md#required-properties).

Rule 19. A restart cancels every request by rule 7 and voids what was shown of
every nose, as rule 15 does at a placement.

Without it: a train told into a block before the restart runs into it
while it is open, property 1.

Under rule 19, track a train was told onto stays kept and the rest of what was
kept ahead opens. The dispatcher asks `layout` to take back each told move. A
train whose kept track from before the restart has a piece the railroad lacks,
or a piece another train already has, comes up with its block alone, as a
placement by rule 8. A train whose nose was past the sensor it left by at the
restart is for a person to place: its next reading is out of order, and what
is kept for it stays kept until then.

### The rules for failures

Rule 4. A train is told into a block only while both its sensors read `clear`.

Without it: a train runs into stock no train accounts for, property 5.

It prevents an accident: a train is told into stock a sensor shows.

Rule 5. A train is told no move that leaves by a sensor that is `unknown` or has an
unexplained reading.

Without it, for a sensor that is `unknown`: the train is told a move that
leaves by that sensor, property 5. For an unexplained reading: the train
is told a move that leaves by that sensor, property 5, and it backs into
the stock, against the requirement in
[GOALS.md](../GOALS.md#required-properties).

It prevents an accident: a train is told into stock a sensor shows, or told
to back into it.

Rule 10. A sensor on the track the train was placed on or told onto that is
`unknown`, or was `unknown` at some time since the nose was last shown,
is left out of the order of rule 9. The next sensor beyond it that reads
`occupied` shows the nose.

Without it: a short train coasts past a dead sensor, the entry sensor of
its move or the sensor it leaves by, and its request never ends,
property 9.

It prevents no accident. It keeps a request from not ending.

Rule 20. An `occupied` reading is explained when it shows a nose (rules 9 and 10),
or when its sensor is one the train may be at: on track kept for that
train, not ahead of where its nose was last shown, and not a sensor the
whole train has been shown beyond. While what was shown of a train's nose
is void, every `occupied` sensor on the track kept for it is explained.
Any other reading is unexplained, and
its block is disputed until the sensor reads `clear` or a train is placed
in the block. A reading is judged for as long as it stands.

Without it: rule 5 and the taking back have nothing to read, property 8.

It prevents an accident, through rule 5: a train is told into stock a sensor
shows, or told to back into it.

Because a reading is judged while it stands, cars left on a sensor after a
removal dispute their block at the removal. A reversal voids what was shown of
the nose, so until a reading shows the nose again rule 20 explains every
`occupied` sensor on the train's kept track. Nothing records what explained a
reading.

### Notes

- "Joined" is a removal of the standing train and a placement of the train
  that came in, in that block, in one step, by rule 8. What is then kept for
  the train that came in follows from rule 8 alone.
- A join whose standing train is joined away, so that it no longer stands in
  the block the join's route ends in, is cancelled `no_join` by rule 7.
- Nothing opens during a join's last move. The block is not kept for the train
  that comes in, so by rules 9 to 13 no reading shows its nose there.
- A removal of the standing train on a join's last move cancels the join
  `no_join`. The block stays kept for the joining train, by rule 8, and by
  rules 9 to 13 its readings there show its nose and open the track behind
  it. It gets no request until a person places it or removes it. A standing
  train marked "Split" in that block leaves it to its cars, by rule 18. A
  block two joins' last moves are told into opens at that removal.
- A removal of the joining train on a join's last move opens everything kept
  for it, by rule 8. The standing train keeps its block.
- After a reversal a train is next told from the first block of its kept
  track, the new way. A piece already kept for it stays kept.
- No rule names a train length.
- The next sensor ahead, in rule 9, is the first one ahead that does not
  already read `occupied`.
- A sensor that has settled no level counts as `clear`. A sensor that does not
  report is on the list of `unknown` sensors.
- Rule 14 is checked when a request starts: a reversing move is not told while
  a told move has not ended, or while a sensor on the track kept for the train
  is `unknown`. For a reversing move rule 5 is asked before the train is told
  to reverse, on the sensor the move leaves by. After a move taken back the
  train counts as at rest while it may still run to its far sensor; `layout`
  holds a reversing move until the train's arrival.

## What the rules change

Each difference from the rules before, and the rule that gives it. Numbers are
those of the spec, [#2197](https://github.com/rails49/rails49/issues/2197).
Number 14, running without sensors, was removed before these rules.

| Difference | Rule |
| --- | --- |
| 1. Block X opens when its exit sensor reads `clear` with the nose in the next block, whatever the sensor read before. | 11, with 13 |
| 2. A reversing train's block opens at the `clear` of the sensor it leaves by, with the nose in the next block. | 11, with 13 and 15 |
| 3. A transit whose entry sensor was `unknown` as the train passed opens when that sensor returns `clear`. | 11, with 10 and 13 |
| 4. A removal opens everything kept for the train, the transit it was crossing included. A block with a sensor that still reads `occupied` is disputed. | 8 and 20 |
| 5. A train in a disputed block is told a move that leaves by the end away from the unexplained reading. | 5 |
| 6. A train in a block whose sensor behind it is `unknown` is told a move out. | 5 |
| 7. A train whose move reads a sensor that goes `unknown` is stopped at once and stands until the sensor reports. | none: `layout` does it |
| 8. The route search leaves out a disputed block with no train in it. Where every route crosses one, the request waits `held` and names the block. | 4, as the route search applies it |
| 9. While a train is on a move, the block behind it is told to the deadlock check until it opens. A grant to another train that needs the block can be put off until then. | 6 |
| 10. A kept transit orders the trains that need a conflicting one. This can refuse a train its second block or put off a grant. | 1 and 6 |
| 11. A piece is never kept ahead of a train while it is still kept behind it. On an oval of two blocks the signal counts one block until the tail has left. | 1 |
| 12. A placed train follows the reversal's rule. One placed with its nose beyond the sensor it leaves by disputes the next block, and its block stays kept until a person places it again. | 15, 16 and 20 |
| 13. After a reversal the nose is shown only in order from the sensors under the train. | 9, with 15 and 16 |
| 15. After a restart, track a train was told onto stays kept, and the dispatcher asks `layout` to take back each told move. | 19 |
| 16. A throttle no longer explains a reading on a sensor the whole train has been shown beyond. The block is disputed and the person places the train again. | 20 |
| 17. A reading is judged for as long as it stands, not once when it comes. | 20 |
| 18. A move taken back opens the pieces the train was told onto, at `move_withdrawn`. A later telling keeps them again and sends `align` as any telling does. The train can lose the track ahead to another train while it waits. | 7, second sentence |
| 19. At a cancel, track kept ahead and not told opens at once, and the request ends at once. The told pieces stay kept until the train passes them or `layout` takes the move back. | 7, first sentence |

## Checks

Four kinds of check: TLC on the TLA+ specification, the search over the code
(`tests/dispatcher/test_search.py`), named scenario tests on the code, and the
deadlock check's tests. A switch is a kind of step the search can turn on. A
scenario test is a named run on the code. File and line below are as of
c4446c91c, paths under `control/`.

### TLA+ cases

All 48 cases run by hand, never in the gate. The base case is one train on 5 blocks of
3 cells with transits of 1 cell, lengths 1, 2, 3, 5 and 9, with reversals.
Case names are those of [`tla/README.md`](../../tla/README.md). A case run
has its last result and date in its row.

| Cases | Reason | TLC finds | Last result | Date |
| --- | --- | --- | --- | --- |
| `one-train` | each train length on the map | no error | no error | 2026-12-20 |
| `two-trains` | property 2 | no error | no error | 2026-12-20 |
| `long-transit`, `block-4`, `block-4-long` | a transit shorter than the train and one longer; a block length that changes which sensors a train spans | no error | no error | 2026-12-20 |
| `one-false`, `one-false-long`, `one-false-block-5` | one reading no train made | no error | no error | 2026-12-20 |
| `one-false-far` | a past fault: the stray on a far sensor of [#2168](https://github.com/rails49/rails49/issues/2168) | no error | no error | 2026-12-20 |
| `del-1`, `del-9`, `del-11`, `del-12`, `del-13`, `del-14`, `del-15`, `del-16` | one for each rule's deletion | the property the rule names | `del-1` property 2; `del-9`, `del-15` property 1; `del-11`, `del-12`, `del-13`, `del-14`, `del-16` property 3 | 2026-12-20 |
| `del-4`, `del-5`, `del-7` first sentence, `del-7` second sentence, `del-8`, `del-10`, `del-14` its clause on an `unknown` sensor | one for each rule's deletion | the property the rule names | `del-4`, `del-5` property 5; `del-7` first sentence, `del-8` property 12; `del-7` second sentence property 1; `del-10`, `del-14` on an `unknown` sensor property 9 | 2026-12-20 |
| `del-11` on a train as long as its block | a past fault: the run of [#2155](https://github.com/rails49/rails49/issues/2155) | property 3 | property 3 | 2026-12-20 |
| `del-16` on a transit of 3 cells | a past fault: the long transit | property 3 | property 3 | 2026-12-20 |
| `add-far-own-clear`, `reversal-unchecked` | a variant decided against | property 1 | property 1 | 2026-12-20 |
| `two-false`, `two-false-no-reversal`, `false-on-entry` | the known hole of property 1, shown | property 1 | property 1 | 2026-12-20 |
| `clear-under-long`: one `clear` under a train longer than its block | the run of [#1956](https://github.com/rails49/rails49/issues/1956), shown as the cost of the third assumption | property 1 | property 1 | 2026-12-20 |
| `cancel`, `place`, `unknown`: a cancel and a move taken back, a removal and a placement, an `unknown` sensor | each feature of rules 7, 8 and 10 | no error | no error | 2026-12-20 |
| `join`, `split`, `restart`, `dispute` | each feature of rules 17 to 20 | no error | no error | 2026-12-20 |
| `join-remove`: a removal of either train on a join's last move | rule 8's last sentence | no error | no error | 2026-12-23 |
| `del-8-join` | rule 8's last sentence, deleted | property 7: the train is told into a block kept for no train | property 7 | 2026-12-23 |
| `del-17`, `del-18`, `del-19`, `del-20`, `del-5` on an unexplained reading | one for each rule's deletion | the property the rule names | `del-17`, `del-19` property 1; `del-18` the requirement in [GOALS.md](../GOALS.md#required-properties); `del-20` property 8; `del-5` on an unexplained reading property 5 | 2026-12-20 |
| `del-5` before a reversal | rule 5 asked before a reversal, deleted | property 5 | property 5 | 2026-12-20 |
| `place-beyond`: a train placed with its nose beyond the sensor it leaves by | difference 12 | no error; the next block is disputed | no error | 2026-12-20 |

`del-10`, `del-14` on an `unknown` sensor and `del-15` leave property 8 out
of their check. Property 8's first half is checked only in a case that allows
no stray.

### Search cases

"Gate" is an estimate for every row. A search case in the gate visits at most
about 160,000 states, and the search stays at about 30 s on 6 workers. Where
the sum is over, cases go to "by hand": first those marked "if it fits", the
largest first, then the other whole-space cases, the largest first. A
deletion test stops at its first fault and is always in the gate. A case run
by hand has its last result and date in its row.

| Case | Railroad | Reason | Gate | Last result | Date |
| --- | --- | --- | --- | --- | --- |
| A short and a long train; two short trains; two long trains | loop | today's cases: properties 1, 2, 6 and 7 with points and conflicts | yes | | |
| A train placed beyond the sensor it leaves by | loop | difference 12: the next block is disputed and the train's block stays kept | yes | | |
| One train longer than one block; one train longer than two | line | each train length on the map, property 3 | yes | | |
| A short train, and a train longer than the long transit | line | a transit shorter than the train and one longer | yes | | |
| A train longer than the loop meets its own tail on the turnout | loop, with a long `stub` | property 2 for one train; a past fault: today's property 6 fault at `src/tc49/dispatcher/table.py:369`. Rule 4 refuses that move first: the train's own tail is on `stub.B`, so rule 1 deleted for the train's own piece finds nothing here | yes | | |
| A train longer than one block and a short train | line | property 2 at a long train's tail | by hand | no fault, 732,005 states, 76 s | 2026-12-20 |
| One switch on, a train that fits between two sensors: the false reading, an `unknown` sensor, a cancel and a move taken back, a removal and a placement, a restart | loop | each step against every position and move of one train | yes | | |
| A cancel and a move taken back, a removal and a placement, a restart, a train longer than its block | line | the same, with track kept behind the train | yes | | |
| An unknown sensor, a train longer than its block | line | the same, with track kept behind the train | by hand | no fault, 141,142 states, 12 s | 2026-12-20 |
| A join: two short trains, either train removed on the last move; a split: a long train and the cars it leaves | loop | rules 17 and 18, and rule 8 on a join | yes | | |
| The closing check on the two false-reading cases | as the case | a false reading changes nothing for good | yes | | |
| Deletion tests, two short trains: rule 1 for another train's piece | loop | one for each rule's deletion | yes | | |
| Deletion tests, one short train: rules 3, 12 and 13 | loop | the same | yes | | |
| Deletion tests, one short train with the false reading: rules 4, 9, 15 and 20 | loop | the same | yes | | |
| Deletion tests, one short train with an unknown sensor: rule 5 | loop | the same | yes | | |
| Deletion tests, one short train with a cancel: rule 1 for the train's own piece and a conflict, rule 7 for each sentence, rule 14 | loop | the same | yes | | |
| Deletion tests, one train longer than one block: rule 11; rule 16, which crosses the long transit | line | the same, and past faults put back: #2155, the long transit | yes | | |
| Deletion tests, one train longer than one block with a removal: rule 8 | line | one for each rule's deletion | yes | | |
| Deletion tests, one train longer than one block with a restart: rule 19 | line | the same | yes | | |
| Deletion tests, one train longer than two blocks with an unknown sensor: rule 10 | line | the same | yes | | |
| Deletion tests, a long train with a split: rule 18 | loop | the same | yes | | |
| Deletion tests, a join, two short trains: rule 17, property 7 and the requirement left out; rule 8's last sentence | loop | the same | yes | | |
| Rule 2 and rule 14's clause on an `unknown` sensor | | no deletion test ([#2210](https://github.com/rails49/rails49/issues/2210)). Rule 2's first half cannot fail as the module is built; its second half is the order the dispatcher publishes in: `tests/dispatcher/test_rule_list_on_a_bus.py::test_with_the_aspects_row_after_the_track_opened_the_invariants_fail` turns the order round and the invariants fail, and the bus tests of `tests/dispatcher/test_stop_before_release.py` check the order. Rule 14's clause: TLC's `del-14-unknown` | | | |
| Two trains with one switch on | loop | a step against a second train's kept track. Two short trains with the false reading are 2.7 million states, 250 s and 7 GB today | by hand | not run | |

The loop is today's railroad of the search, seven cells to a block. The line
is one long block of 17 cells, three short blocks of 6 and one transit of 3
cells between two short blocks. The long block holds the longest train. The
loop with a long `stub` gives `stub` 20 cells.

### Named scenario tests

All in the gate. Each asserts which piece opens at which reading.

1. A 450 mm train over one move.
2. The run of [#2155](https://github.com/rails49/rails49/issues/2155).
3. A reversal out of a block through its entry end.
4. A 150 mm loco between two `clear` sensors.
5. A removal with stock over two sensors. It also shows differences 4 and 17.
6. The placement of [#2153](https://github.com/rails49/rails49/issues/2153).
7. What the deadlock check is told for two trains on a single line.
8. A 1300 mm train, blocks of 1000 mm, transits of 200 mm, two blocks out and
   one back after a reversal.
9. Difference 3: a transit whose entry sensor was `unknown` as the train
   passed opens when the sensor returns `clear`.
10. Difference 5: a train in a disputed block is told a move that leaves by
    the end away from the unexplained reading.
11. Difference 6: a train in a block whose sensor behind it is `unknown` is
    told a move out.
12. Difference 11: on an oval of two blocks, the block the train leaves is
    kept ahead of it only once its tail has left it.
13. Difference 16: a throttle backs a train onto a sensor the whole train was
    shown beyond, and the block is disputed.

### The deadlock check's tests

All in the gate.

- Scenarios 1 and 2 of [#2174](https://github.com/rails49/rails49/issues/2174),
  a long train at rest with its tail in the block behind and one with its tail
  on a transit, each with rule 6 deleted: the check then passes a grant that
  leads to a wait.
- Differences 8, 9 and 10.

### Where each difference is checked

| Difference | Check |
| --- | --- |
| 1, 2, 13 | property 3 in both checks; the deletions of rules 11, 15 and 16 |
| 3, 5, 6, 11, 16 | a scenario test of its own |
| 4, 17 | scenario 5 |
| 7 | `layout`'s tests |
| 8, 9, 10 | the deadlock check's tests |
| 12 | a search case and a TLA+ case |
| 15 | the deletion of rule 19 |
| 18, 19 | the deletions of rule 7, one for each sentence |

### Property against check

| Property | TLA+ specification | The search | Elsewhere |
| --- | --- | --- | --- |
| 1 | yes | yes | scenario tests |
| 2 | no piece is kept for two trains | both halves | |
| 3 | yes | yes | scenario tests |
| 4 | no | no | the deadlock check's tests |
| 5 | yes | yes | |
| 6 | no | yes | |
| 7 | a train is told only onto kept track, and the telling is taken back before the piece opens | yes | |
| 8 | yes, bar `del-10`, `del-14` on an `unknown` sensor and `del-15` | yes | |
| 9 | yes | yes, as today | |
| 10 | no | the block is kept for no other train | the route clause: the tests of `dispatch.py` |
| 11 | no | no | its own tests, as today |
| 12 | yes | yes | |

No property is without a check.

### What the list leaves out

- Something on the sensor a nose is due at next, and two readings no train
  made one after the other. TLC shows both.
- Stock and an `unknown` sensor together. Stock on the sensor that is next
  once a dead one is left out is taken for the nose, and a telling can rest
  on a `clear` whose `occupied` is still on its way. No TLC case has both.
- A `clear` reading under a train. TLC shows it.
- A route that ends in a block shorter than the train: scenario 3 of
  [#2174](https://github.com/rails49/rails49/issues/2174).
- A placed train longer than its block.
- Stock on a transit kept for no train.
- Stock on a sensor ahead of a train, on track it was told onto. Its
  reading disputes the block until a reading shows the nose beyond it. Rule 9
  passes over a sensor that already reads `occupied`, so the train's next
  reading beyond shows the nose, and from then on the stock's reading is
  explained. The piece behind that sensor stays kept while the stock stands.
- Cars put on the sensor behind a train's new tail after a reversal, before
  its nose is next shown. The reading is explained until then, so the block
  is not disputed until then, and a second reversal in that time is told out
  by that sensor. TLC's `two-false` shows the second reversal.
- A train moved other than as it was told.
- A reading that reaches the dispatcher later than the track gave it.
- Two switches of the search at once, bar the one exception: a move taken
  back runs with the false reading, since the false reading causes it.
- Train lengths between the two ends, with a switch on.
- More than two trains, and any railroad but the two. No claim is made that
  these are enough.
- In the TLA+ specification: points, conflicting transits and a loop.
- What `layout` does, difference 7 among it.
