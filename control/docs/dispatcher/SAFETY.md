# Safety

How incremental locking stays deadlock-free. The algorithm choice is recorded
in [ADR-0003](../adr/0003-route-aware-bankers-safety-check.md) and justified
against the literature in the
[deadlock-avoidance survey](../research/deadlock-avoidance-survey.md);
terminology follows [GLOSSARY.md](../../GLOSSARY.md) and the dispatch model
[DISPATCH.md](DISPATCH.md).

## Two independent guarantees

Keeping these apart matters — the safety check is routinely misread as a
collision mechanism, and it is not one.

- **Collision safety** is the lock table. Blocks and transits are held
  exclusively; a train enters a resource only while holding it. This is what
  keeps two trains off the same track, and it holds regardless of what the
  safety check believes.
- **Deadlock freedom** is the safety check below. It never grants access to
  anything — it only vetoes grants that the lock table would otherwise make.

A consequence worth stating: a train mid-transit from `X` to `Y` holds
`{X, T, Y}`, and the sensors release `X` and then `T` behind it as the reading
table in [GOALS.md](../GOALS.md#dispatching) says
([#1171](https://github.com/rails49/control/issues/1171)). Real trains straddle the
boundary, and a short one can stand between the two blocks' sensors on the
connection's points; the rule handles both without the dispatcher knowing how long
the train is. The simulator publishes the same readings on its own fixed delays
([ADR-0047](../adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)),
so the two behave identically.

## State

The check is told what rule 6 of [RULES.md](RULES.md) says: every piece kept
for each train, blocks and transits, ahead of the train or behind it
([#2174](https://github.com/rails49/rails49/issues/2174)). The strategies'
module, `strategy.py`, works it out from the rules' module. No train length is
used.

- **Active** trains have a request under way: launched, not yet completed.
- **Idle** trains are all the rest — parked, whether or not a request for them
  is pending. Nothing in the dispatcher will move one, so *every piece kept for
  it is permanently unavailable*.
- For an active train `t`: `cur(t)` is the block it was last told into; on a
  move, the block it is crossing *into*. `rem(t)` is the rest of its route
  after `cur(t)`, its transits between its blocks, ending at `dest(t)`.
  `held(t)` is every other piece kept for it, blocks and transits, ahead or
  behind.
- A kept transit is told with the transits it conflicts with. A train whose
  route needs one of them is ordered after the train that keeps the transit
  (difference 10 of [RULES.md](RULES.md#what-the-rules-change)).
- The train asking is told with the pieces kept for it and the pieces it asks
  for, at a launch, a grant and a reach ahead.
- An active train is told as going nowhere in three cases: its next move
  leaves by a sensor that is `unknown` or has an unexplained reading; its move
  was stopped because a sensor the move reads went `unknown`; a listed join
  names it. It leaves the check as a train that cannot finish does, and its
  block and every piece kept for it are idle obstacles. A train in a disputed
  block that leaves by the other end, and one with an `unknown` sensor behind
  it, are told as any other train.
- A block with a sensor `unknown`, and a disputed block kept for no train, are
  `still`: no train is told into them (rule 4), and the check counts them as it
  counts the idle trains' pieces.

`cur(t)` for a train on a move is the block the move enters, because "frozen"
means *stops as soon as it physically can*, and that is in that block. The
block it left stays in `held(t)` until a reading opens it (rule 13), so a
grant to another train that needs that block can be put off until then
(difference 9). A long train at rest keeps the pieces its tail covers, the
block behind or a transit, and they are in `held(t)` as well.

`held(t)` is read off the kept track rather than off the strategy's depth, so
the check describes the state it is handed whatever asked for it, and a
strategy reaching further ahead cannot make it optimistic by accident.

## The check

```
safe(state):
  # memoized over S ⊆ active — the set of trains assumed already finished
  frozen(t, S)   = ⋃ {{cur(u)} ∪ held(u) : u ∈ active, u ∉ S ∪ {t}}

  feasible(t, S) = every piece b in rem(t) satisfies
       b ∉ frozen(t, S)                         # frozen active trains:
                                                #   where they stand, and
                                                #   what is kept for them
     ∧ b ∉ {dest(u) : u ∈ S}                    # finishers, parked
     ∧ b ∉ idle ∪ still                         # permanent obstacles:
                                                #   idle trains' pieces, and
                                                #   blocks no train is told
                                                #   into

  safe_from(S) = (S == active)
              or ∃ t ∈ active \ S: feasible(t, S) ∧ safe_from(S ∪ {t})

  return safe_from(∅)
```

Transits appear as any piece. A transit on `rem(t)` is feasible only where no
frozen train keeps it or a transit it conflicts with. Rule 1 still refuses, at
the grant, a transit that conflicts with a kept one. The check orders the
trains so that no grant leads to a wait on one: a transit kept ahead
([ADR-0029](../adr/0029-a-lock-held-ahead-is-a-block-the-check-must-see.md)),
and one a waiting train's tail is on, are told the same way.

The check is asked of a `safety_view`. Where `safe()` over all active trains
holds, that is all of them. Where it does not, `finishable` finds the largest
set of active trains that can all finish, with the rest frozen where they stand
and holding what they hold; ties go to the first set in sorted order, so runs
stay reproducible. A train outside the set, other than the one asking, leaves
the view, and the blocks it stands in and holds join the idle blocks. The train
asking stays in the view, judged against the set.

Complexity is `O(2ⁿ · n · L)` for `n` active trains with remaining routes of
length `≤ L`. At model-railroad train counts this is a few thousand route
walks per event. If `n` ever grows past comfort, the polynomial — and more
conservative — orderings of Reveliotis et al. are the fallback; see the
survey's §2. The search for `finishable` runs only after `safe()` is false, so
a run with no failure costs one call of `safe()` for it.

## When it runs

Tentatively apply the grant, evaluate `safe()` on the resulting state, and
commit the grant only if it holds. A refused train stays parked holding its
standing block lock, and is reconsidered at every subsequent grant phase.

- **Every incremental grant** (next transit + next block).
- **Every launch**, which is itself an allocation — see route selection below.
- **Never on release.** Freeing resources cannot invalidate a witness
  (Lemma 2), so a release needs no check.
- **Never under the full-route baseline**, which locks a whole route up front
  and is trivially deadlock-free: a train granted its entire route can always
  run it to completion.

## Route selection

Launching a request is safety-checked against candidate routes rather than a
single one, so a request can route *around* a blockage — or, since a request
names a set of arrival ends, *finish somewhere else* — instead of waiting for
it:

```
launch(req, k):
  for route in candidates(req, k):     # deterministic order
      if safe(state with req active on route):
          commit route; launch; return
  stay pending
```

`candidates(req, k)` yields at most `k` routes in the order fixed by the
dispatch policy — routes to **every** surviving arrival end merged into one
list, fewest transits, then fewest congested blocks, then a lexicographic
tie-break, and only routes whose every block fits the train
([DISPATCH.md](DISPATCH.md#route-selection)). `k` is one budget over that
merged list, not a budget per arrival end. The congestion count is a function
of the dispatcher's state and only reorders candidates; nothing in the safety
argument depends on the order routes are tried.

Where a request names vias, a candidate runs through one end of each, in
order, and may come to a block or transit more than once: it repeats nothing
only between two consecutive points of the request. The check is unchanged:
it is handed the remaining route, and a block that comes twice on it is asked
about twice, with the same answer.

The route is fixed once chosen, so
[ADR-0002](../adr/0002-fixed-route-per-request.md) is untouched — and so is
everything above. Committing the route commits one arrival end with it, which
is why `dest(t)` in `feasible` is single-valued for every *active* train
however many ends its request named. The set exists only in the pending queue;
the safety check never sees it.

`k` is configurable and is a benchmark axis, not merely a cap: `k = 1` is a
pure single-route gate, larger `k` is route-around and finish-somewhere-else,
and the interesting question — what permissiveness actually buys in makespan —
is measured, not assumed.

How far the sweep usefully runs is a property of the railroad *and of the
request*, never of the algorithm. Two bounds hold on any layout: `k = 1` with a
single arrival end is a pure gate, since one arrival end reachable one way is
one candidate; and `k` past the number of candidates a request actually has
buys nothing. Where that ceiling falls is what varies — a layout with several
paths between two points raises it, one with a single path leaves `k` inert
however many arrival ends a request names.
[BENCHMARKS.md](../bench/BENCHMARKS.md#the-k-axis) works the ceiling out for the encoded
railroads and sweeps `k` only where it can bite.

## Why it is deadlock-free

**Lemma 1 (a waiting train is told what it keeps).** A train can wait with
pieces kept behind it: a tail on a transit or in the block behind, as a train
longer than its block does, or a block not yet opened behind a train on a move.
Every piece kept for a train is told to the check, and each transit with the
transits it conflicts with, so a circular wait through any of them is one the
check sees. No piece drops out of the analysis.

**Lemma 2 (release monotonicity).** If a state is safe with witness ordering
`W`, any state reached by releasing resources is safe with the *same* `W`.
Feasibility only ever requires certain blocks to be unoccupied, and releases
only unoccupy blocks.

**Invariant — every reachable state is safe, until a failure.** The empty
dispatch is trivially safe. Every transition is a checked grant (safe by
construction), a checked launch (likewise), or a physical advance and release
(safe by Lemma 2). By induction no unsafe state is reachable by these. A
deadlocked state is unsafe: in a circular wait no train can be first in any
ordering, since each needs a block held by a train frozen behind it. Hence no
deadlock.

A failure is the one thing outside that induction: a block that comes to read
occupied on a train's route, or a train placed where another must pass. The
dispatcher dispatches on the state it knows, so a failure can leave trains
unable to finish, and that is accepted.

**After a failure** the argument covers the trains that can still finish. The
trains of `finishable` are safe with the rest frozen, which are permanent
obstacles to them, and the invariant and Progress below hold over that set. A
grant is checked against the whole set with the train asking added, so no grant
makes the set smaller, and a train outside it joins by being granted. The other
trains wait, and nothing here says that they finish: they may stand in a circular
wait of their own. What frees them is the block reading clear or a person
moving a train.

**Progress.** In any reachable state with an unfinished train, take a witness
ordering `t₁…tₖ`. Every piece on `rem(t₁)` is open or kept for `t₁` itself,
which is what `feasible(t₁, ∅)` establishes now that `frozen` covers what is
kept for the other trains and not only where they stand. So
`t₁`'s next transit and block are grantable, and granting them preserves
safety — `t₁` remains the head of the same witness. The dispatcher re-examines
waiting trains at every grant phase, so the grant is eventually issued. Each advance
strictly decreases total remaining route length, a natural number, so every
active train reaches its destination.

**Outside the guarantee: a route that ends in a block shorter than the
train.** `safe()` parks a finished train on its last block alone, and no input
says that it also covers the block behind. A train on a route through that
block can be granted into a wait for it, until a person gives the first train
a new request (scenario 3 of
[#2174](https://github.com/rails49/rails49/issues/2174)). Once the train has
arrived, what it covers is told as any train's at rest, so no later grant is
made on the wrong belief.

**A join** is in this argument a request that ends in the block before the
one the train it names stands in (*Boundary conditions*). The one move that
follows needs only the last transit and ends with one train fewer, so it
takes no block from another train and adds no wait.

**Liveness is conditional.** The above covers trains that are *active*. A
pending request whose every candidate route crosses an idle train's block will
never launch, because that block is permanently unavailable. So the guarantee
is:

> Every accepted request completes, **provided** every train blocking a
> pending request eventually receives a request of its own.

Discharging that proviso is the scheduler's job, not the dispatcher's.

## Boundary conditions

Each of these falls out of the definitions rather than being special-cased,
and each is worth a test.

- **Optimism about idle trains is unsound.** If `safe()` treated an idle
  train's block as free on the grounds that it will move eventually, it could
  advance a train into a position where the two later wedge each other — the
  cycle is manufactured by the optimism. Pessimism means the blocked train
  never launches, so it never gets into that position.
- **An arrival block held by an idle train is unroutable-to** until that train
  leaves. Two trains cannot park in one block, so this is correct rather than
  merely conservative. What arrival-end sets change is only how often it
  matters: the request is held back when *every* one of its arrival blocks is
  obstructed, not when one is.
- **Shared destinations.** Two active trains committed to the same block can
  never both appear in a witness ordering — the second finds the block parked
  on — so `safe()` refuses to launch the second while the first is active. Two
  *requests* whose arrival sets overlap are not shared destinations: each
  commits to one end at launch, and the second is free to commit to a different
  block. This is the throughput the sets were added for, and it is bought
  entirely in route selection — the check above is unchanged.
- **Completion is a non-event for the proof.** A train leaving the active set
  changes nothing, because `dest(u)` already modeled its block as permanently
  held; it simply becomes an idle obstacle under a different name.
- **Self-intersecting routes.** A route may revisit a block it released
  earlier. `feasible` handles this already: blocks are checked against *other*
  trains only.
- **Starvation is not deadlock.** The argument guarantees that some train
  always advances and that all active trains finish; it does not bound how
  long a particular train waits. That is measured by max per-request latency
  ([DISPATCH.md](DISPATCH.md)). The remedy is a person reordering the
  request list
  ([ADR-0080](../adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)),
  which is orthogonal to safety: the order only chooses which *safe* grant is
  tried first and can never make an unsafe grant reachable.
- **A join is a request that ends in the block before.** A join's train is
  checked, locked and granted as far as the block before the one the train
  it names stands in, and that train's block is an idle obstacle as any.
  The one move that follows needs only the last transit, and it ends with one
  train fewer: the two trains become one in the held block. It is granted
  only once the train stands in the block before, the held block's lock
  stays with the train named, and until the request ends the train stays in
  the check as one that has arrived in the block before, releasing nothing
  ([#2134](https://github.com/rails49/rails49/issues/2134)). While a join is
  listed the train it names is granted no move, so an active one is frozen
  where it stands with what it holds
  ([#2132](https://github.com/rails49/rails49/issues/2132)).
- **A train that cannot finish stops only itself.** Where a train's route
  crosses a permanent obstacle or another stuck train's block, `safe()` over
  all active trains is false for every grant to every train. So the trains
  outside `finishable` leave the check: only they, and any train needing what
  they stand in or hold, wait. The train asking is refused `unsafe` if its own
  route is blocked, naming what blocks it. Where nothing has failed the set is
  every active train and the check is unchanged.

## Rigor

Deadlock freedom is established by the written argument on this page. Each
boundary condition above is backed by a test, one scenario per condition
(`tests/system/test_safety_conditions.py`), and the safety invariant is checked
by a Hypothesis property over the real assembly on the bus
(`tests/system/test_properties.py`). Formal or mechanized verification is out
of scope.
