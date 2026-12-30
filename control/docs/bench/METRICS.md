# Metrics

How each number in [BENCHMARKS.md](BENCHMARKS.md) is derived. Terminology
follows [GLOSSARY.md](../../GLOSSARY.md).

`metrics(trace) -> Metrics` is a pure function of the trace. Nothing is
accumulated live, and no component computes a metric at runtime. Everything
derives from the tapped events of [SYSTEM.md](../SYSTEM.md#the-trace):

- **Makespan** — first `request_admitted` stamp to last `request_completed`
  stamp.
- **Per-request latency** — `request_completed` stamp minus the
  `request_submitted` stamp, correlated by id; mean and max.
- **Utilization** — `track_kept`/`track_opened` spans per resource, as a
  fraction of the whole run: the start through the trace's last stamp.
  Standing locks are in the trace from the dispatcher's startup emission
  ([SYSTEM.md](../SYSTEM.md#dispatcher)), so idle trains count.
- **Throughput** — `move` commands per simulated minute.
- **Stall report** — for each request admitted and never answered when the
  trace ends — no `request_completed`, `request_rejected` or
  `request_cancelled` — the last `grant_refused` for its id names the
  obstacles: which train (`holder`), which block (`resource`), and how many
  obstacles it named (`obstacles`, the list's length).
- **Status** — `stalled`, then `rejected`, then `cancelled`, then `ok`: the
  worst thing that happened to the run. A cancelled request is work somebody
  ended on purpose
  ([ADR-0049](../adr/0049-a-request-ends-by-cancellation-as-well-as-by-arrival.md)),
  so it is neither a fault of the run nor a run that drained, and it
  contributes no latency — there is no arrival to measure to.

This is deliberate. It keeps the trace **load-bearing**: an event that stops
being emitted breaks a metric and fails a test, rather than leaving the trace
to rot quietly until a future UI discovers it is missing what it needs. It
also makes every metric testable against a hand-written trace, with no run
required.

Metrics reads traces but is not itself an app: it runs offline over a
recorded file. The trace tap that produces the file is `lib/trace.py`, since
a future UI reads the same format ([ARCHITECTURE.md](../ARCHITECTURE.md)).

## The activity run

`activity(trace, seconds) -> Activity` is a pure function too, of the trace and
of how long the run lasted ([BENCHMARKS.md](BENCHMARKS.md#the-activity-run)).
What the trace says later than that is not counted. A trace that ends earlier
counts as unchanged to the end of the run.

- **Moving** — the number of trains on `crossing` in
  `tc49/dispatch/state/allocation`, averaged over the run.
- **Arrivals** — the number of `request_completed`.
- **Longest stand** — the longest time in which one train had a request and was
  not on `crossing`, in seconds. The requests are those of `requests` in the
  same row. A request completes when the tail is clear, so the time from the
  head's arrival to that counts too. The stand goes on where the next request
  comes at the moment the last one completes.
