# Benchmarks

What the benchmark harness runs and what it reports. The four metrics are
defined in [DISPATCH.md](../dispatcher/DISPATCH.md#metrics), the trace they are computed from
in [SYSTEM.md](../SYSTEM.md#the-trace), and the file formats in
[LAYOUT.md](../store/LAYOUT.md).

The scenarios are written by hand and committed, with golden numbers in CI.

## Layouts

| Layout | Role |
| --- | --- |
| `reversing-loops` | headline benchmark — 15 blocks, two stations, three line sections between them |
| `reversing-loops-v0` | superseded, frozen; the netlist the ADRs measured, kept reproducible (#161) |
| `crossover-yard` | fast smoke benchmark — 6 blocks |
| `dog-bone` | the activity run — 12 blocks, two stations of 3 tracks, 3 line blocks each way between them; every block is one-way, all in the direction of travel |
| `single-line-loops` | the activity run — 18 blocks, a station of 4 tracks in a reversing loop at each end, three passing stations of 2 tracks between them, one line block between neighbours; no block is one-way |
| `facing-pair`, `single-track-meet` | property tests only |

`facing-pair` is deliberately **excluded** from the benchmark set: its two
blocks let no train past another, so a makespan there measures nothing. Its
job is deadlock hunting, not throughput.

`reversing-loops` replaces the invented large layout this suite was originally
going to need. It was drawn from a railroad that exists rather than composed to
be hard, which is what makes the numbers mean something, and its three line
sections are what give a launch a choice of routes. It is a frozen
snapshot and tracks that railroad no longer (#319): a fixture that followed a
changing layout would leave every number below a moving target.

## Workloads

**Batch arrivals** — every request in at the start. Makespan is then drain time,
density collapses to trains × workings with no arrival rate to tune, and
contention is maximal. Latency degenerates to completion time, but max latency still does
the starvation job [SAFETY.md](../dispatcher/SAFETY.md) assigns it. Named scenarios stay free
to stagger `at:` for storytelling.

**`|dest|`** is how many arrival ends a request names
([ADR-0007](../adr/0007-requests-name-a-set-of-arrival-ends.md)). On
`reversing-loops`'s three-track stations it takes three values:

| `\|dest\|` | What the request says | Written |
| --- | --- | --- |
| 1 | one track, one way round | `to: [C2.A]` |
| 2 | one track, either way round | `to: [C2.A, C2.B]` |
| 6 | any track at the other station, either way round | `to:` the six line-facing station-C ends |

`|dest| = 2` is the continuity point: it is exactly the request this model had
before arrival ends existed.

Working trains start on station tracks, of which `reversing-loops` has seven —
`sw16` stands in station-C track 3 and splits it, so station-C has four and
station-A three. **Six trains is the ceiling for that reason**: at seven, every
station track holds an idle train, every arrival block is therefore a permanent
obstacle at every `|dest|`, `safe()` refuses every launch, and the run quiesces
`stalled` at once. That measures the stall detector, not throughput. At six a
free station track always exists.

**The lines.** Every station-to-station route is two transits, station to line
to station. At station-C each track's east end is served by exactly one blue
line (blue 1 reaches tracks 2 and 3; blue 2 reaches track 1) and its west end by
the yellow, so the departure end and arrival end together fix the line.
Departing station-A, all three lines meet at the single `j1` connection,
reaching both ends of every station-A track, and every one of them reaches
every station-C track, so at `|dest| = 6` a train has all three to choose
between.

**The lexicographic bias, and its fix.** Every candidate ties at two transits,
so before congestion-aware costing (#33) the lexicographic tie-break alone
ordered them and every train tried `C1`, then `C2`, first.
`reversing-loops-v0/saturation` (#31) written at `|dest| = 6` **stalled
outright**, because both tracks every train tried first were occupied and the
rotation never started. Costing removes the bias: tied candidates are ordered
by how many of their blocks other trains hold or are committed to
([DISPATCH.md](../dispatcher/DISPATCH.md#route-selection)), so equidistant
arrival tracks spread rather than concentrate.

A batch run has nobody to order the waiting requests
([ADR-0080](../adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)),
so the workload widened to `|dest| = 6` completes 13 of its 18 workings on
`reversing-loops`: two trains park in the two halves of track 3, each in the
way of the other's next working (#2291).
The committed scenario stays at `|dest| = 2`.

## Termination

**Quiescence, exactly detected — not a timeout.** A batch run stops when
the simulator's event queue is empty: nothing is scheduled, so no train is
rolling and no sensor is coming ([SYSTEM.md](../SYSTEM.md#layout-interface)).
That is exact, not heuristic: every request went in at the start, the
dispatcher is deterministic and event-driven, and a sweep runs wherever a
lock frees — no events means no change, forever. The stop rule is
the simulator's pacing, not bus contract; a hardware adapter never terminates.

If requests remain pending when the trace ends, [SAFETY.md](../dispatcher/SAFETY.md) leaves
exactly one possible cause: a permanent obstacle — an idle train parked across
every candidate route. The run's `stalled` status and its diagnosis are
**derived from the trace**, not stored: a stalled request is one
`request_admitted` and then never answered at all — neither
`request_completed`, nor `request_rejected`, nor `request_cancelled`
([ADR-0049](../adr/0049-a-request-ends-by-cancellation-as-well-as-by-arrival.md))
— and the last `grant_refused` for its id names the obstacles — which train (`holder`),
which block (`resource`), how many obstacles it named (`obstacles`, the list's length)
([BUS.md](../../../bus/docs/BUS.md#event-inventory)). Stalled runs are excluded from
makespan aggregates.

This turns the conditional-liveness proviso of SAFETY.md from a paragraph into
a visible, tested output. Any *other* cause of quiescence is a policy bug:
property 1 of [ARCHITECTURE.md](../ARCHITECTURE.md#tests) checks that no train
comes to rest on its way. The simulator's event budget survives only as a
backstop against a live-lock bug, never as the normal stop condition.

## Named scenarios

| Scenario | What it shows |
| --- | --- |
| `reversing-loops/meet` | two trains, opposite directions, split across two lines |
| `reversing-loops/saturation` | 6 trains × 3 workings, batch — the headline makespan; six is the ceiling, as above. Its rotation runs through all seven station tracks, so one hop per lap is the track-3 shunt: station-C has four tracks and station-A three, and a cycle only alternates stations if the counts are equal |
| `reversing-loops/obstacle` | an idle train parked on the one line a pending request can use — stock left on `CE1` while a request departs `C3b.A`, track 3's only east end, which blue 1 alone serves. The departure end fixes the line by itself, so the request stalls however many arrival ends it names. Expected status `stalled`, with the obstacle named |
| `reversing-loops/flexibility` | the same working twice, once as `to: [C2.A]` and once as `to:` the six line-facing station-C ends — the `\|dest\|` contrast |
| `reversing-loops/loop` | coverage of a route that comes to a block twice. `t1` runs from C1 through `via: [A1]`, round the reversing loop at A1 and back through CW to C3a, so its route comes to CW twice and its second visit waits for its own tail. `t2` runs A2 to C2 across the same junction at the same time, so the deadlock check is asked with a remaining route that repeats. |
| `crossover-yard/meet` | small and fast; one `concurrent` pair, composed from a scissors crossover |

## The activity run

A scenario asks for a fixed list of trips. The activity run counts the trains
that move while every train keeps asking for work. It has no scenario file.
`src/tc49/bench/activity.py` places the trains and asks.

- It runs on `dog-bone` with 5 trains and on `single-line-loops` with 4. Every
  block is 1200 mm and every train 1000 mm, the maximum train length of both
  drawings.
- One random source, made from the seed, places each train on a track of its own
  at an end station and draws its facing. In a one-way block a train faces the
  block's direction.
- Each train asks for every track of the other end station, once at the start
  and again each time its request has completed. It asks as a person's drag
  does, on `tc49/schedule/request_wanted`.
- The run lasts 3 h of simulated time. A run that comes to rest before that
  counts as standing to the end.

It reports *moving*, *arrivals* and *longest stand*
([METRICS.md](METRICS.md#the-activity-run)). With seed 0:

| Layout | Recorded in | Moving | Arrivals | Longest stand |
| --- | --- | --- | --- | --- |
| `dog-bone` | [#2285](https://github.com/rails49/rails49/issues/2285) | 2.40 of 5 | 214 | 180 s |
| `dog-bone` | [#2290](https://github.com/rails49/rails49/issues/2290) | 2.40 of 5 | 214 | 180 s |
| `single-line-loops` | [#2285](https://github.com/rails49/rails49/issues/2285) | 1.66 of 4 | 74 | 480 s |
| `dog-bone` | [#2291](https://github.com/rails49/rails49/issues/2291) | 2.66 of 5 | 238 | 180 s |
| `single-line-loops` | [#2291](https://github.com/rails49/rails49/issues/2291) | 2.00 of 4 | 88 | 150 s |
| `dog-bone` | [#2293](https://github.com/rails49/rails49/issues/2293) | 2.66 of 5 | 238 | 180 s |
| `single-line-loops` | [#2293](https://github.com/rails49/rails49/issues/2293) | 2.00 of 4 | 88 | 150 s |

The numbers of #2285 are those of the dispatcher that
[#2281](https://github.com/rails49/rails49/issues/2281) replaces. With #2290
its trains keep to the direction of a one-way block. The numbers of `dog-bone`
stay the same: its trains start in that direction, and no route turned one.
The numbers of #2291 are those of the dispatcher that runs from one stopping
place to the next. With #2293 trains that want each other's tracks start
together and chance picks between equal legs; the numbers stay the same.

## Output

**`tc49 activity <layout> [--seed N]`** makes an activity run and prints its
three numbers. The seed is 0 where none is given. pytest asserts those of seed 0
against `benchmarks/expected/activity-<layout>.json`.

**`tc49 bench <scenario>`** runs one scenario and prints its metrics; pytest
asserts them against a committed `benchmarks/expected/<name>.json`. There is no
`|dest|` flag: a named scenario writes its arrival ends out request by request,
so `|dest|` is a property of the file rather than a knob on the run.

**How a number becomes golden.** The reversing-loops scenarios above and the two
property-test layouts of [ARCHITECTURE.md](../ARCHITECTURE.md#tests) are
implementation work, authored from these descriptions. Golden numbers are
recorded from the first run made *after* the four Hypothesis properties and
the boundary-condition tests pass — never before, or "golden" means
"whatever the first run printed, bugs included". The numbers are reviewed by
the owner before the goldens are committed, and any later intentional change
to a golden states its reason in the commit.

**Golden numbers are viable here**, which they usually are not, for a specific
reason: every metric is in **simulated seconds** — the simulator's fixed
delays, never the wall clock — and the determinism
property already guarantees byte-identical traces. A makespan is exactly
reproducible on any machine, so a throughput regression fails CI with a readable
diff instead of going unnoticed.

## What two ADRs link to

### The generator

[ADR-0011](../adr/0011-the-sweep-generator-redraws-unsatisfiable-draws.md) is
about a seeded generator of workloads and the sweep that ran them. Neither
exists any more.

### The `k` axis

[ADR-0007](../adr/0007-requests-name-a-set-of-arrival-ends.md) is argued on that
sweep, which varied `k`, the number of routes a launch may try. `k` is 2
([DISPATCH.md](../dispatcher/DISPATCH.md#route-selection)).
