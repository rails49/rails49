# Safety

How the dispatcher gives trains track so that every train that has set off
arrives. The dispatch model is [DISPATCH.md](DISPATCH.md), and terminology
follows [GLOSSARY.md](../../GLOSSARY.md). Known theory is in the
[deadlock-avoidance survey](../research/deadlock-avoidance-survey.md).

## Two independent guarantees

The check below is not a collision mechanism.

- **Collision safety** is the track kept for each train, by rules 1 and 2 of
  [RULES.md](RULES.md). This is what keeps two trains off the same track, and
  it holds whatever the check says.
- **Deadlock freedom** is the check. It tells a train nothing. It refuses legs
  that the rules would allow.

A real train stands across the boundary between two blocks, and a short one
can stand between the two blocks' sensors on the connection's points. Rules 11
to 13 of [RULES.md](RULES.md) handle both, and they use no train length.

## State

An **active** train has a request under way: it has been given its first leg
and has not arrived. Every other train is **idle**, whether or not a request
for it is pending.

What the check is told of a train is rule 6 of [RULES.md](RULES.md). A train is
at rest, in that rule, until its first leg and again once it has come to the end
of its route so far. A leg ends on its last block, and on the block before as
well where the train is longer than that one. A kept transit is told with the
transits it conflicts with.

The check brings to their destinations the active trains whose route does not
reach there yet, and the trains with no leg yet that it is asked to cover. For
each it knows the end it leaves its block by and the vias still to come. Every
other train stands for good where it counts: an idle train, cars left by a
split, an active train that has its last leg, and one that no order covers. So
does the train a listed join names, and it counts where it stands even while it
runs.

The check is not told that a block is disputed or a sensor `unknown`. No leg is
given over such a block
([DISPATCH.md](DISPATCH.md#which-leg-a-train-is-given)), and rules 4 and 5 keep
trains out of it. A train a throttle holds counts as any other.

## The check

A finishing order is a list of legs that brings each of these trains to its
destination, one leg after the other while nothing else moves. A leg can come
next where no other train holds a piece of it past its first block. After it
its train holds the block it ends in, with the block before where the train is
longer, and nothing else. A train that has arrived stays there for good. The
legs are those a train is offered
([DISPATCH.md](DISPATCH.md#which-leg-a-train-is-given)).

The dispatcher keeps the last order it found. A leg passes the check in one of
three ways:

1. It is the train's next leg in the kept order, and the rest of that order
   still works with the train at the end of the leg. The rest is kept. This
   needs no search.
2. The kept order covers the train, and a search finds another order from
   there, with fewer legs than the kept one. That one is kept.
3. The kept order does not cover the train, and a search finds an order for
   this train and the ones covered. That one is kept.

The kept order says who can go after whom. It is not a schedule: a train that
can take a leg by way 2 does not wait for its turn.

The search tries the positions the trains can come to, and their number grows
fast with the number of trains. It ends when its time is up, and a later one
does not try again what it found out
([DISPATCH.md](DISPATCH.md#time-model)). Two things keep it short. Where two
trains can end only on the same track, or a train only where another stands for
good, there is no order and nothing is searched. A train that can go straight
to its destination, and ends where no other train under way may pass, goes
first and is not searched over.

## When it runs

- At the start of each sweep the kept order is tried with the trains where they
  count now. Where it does not work, another is looked for: for all the trains
  it covers, or else for as many of them as can arrive, taken by priority. A
  train left out waits as if it had not started: once it is at the end of its
  route so far, it is tried again with the waiting ones.
- For the trains that wait: an order for the trains covered and for these, alone
  or together ([DISPATCH.md](DISPATCH.md#which-trains-start)).
- At each leg, the first one included.

A move on a leg already given is not checked, and neither is track that opens.

## Why it is deadlock-free

Every train that has set off arrives, but for what the next section names.

1. **An order exists when a train starts.** A train is given its first leg only
   where an order is found that covers it and every train covered before it, and
   that order is kept. Trains that change places are covered by one order. For
   a train on a longer way it is an order of its longer legs. So the order is
   there before the first leg is given.
2. **Each leg leaves a shorter order.** The next leg of the kept order leaves
   the rest of it, one leg less. Any other leg of a covered train is given only
   where a search finds an order with fewer legs than the kept one. So no train
   circles. Only a train that is new to the order makes it longer.
3. **The first leg of the kept order can always be given.** No train at rest
   holds a piece of it, and no other train's leg ends on it. Only a train that
   runs over it can still be in the way. That train runs to the end of its own
   leg, its tail clears, and the leg is given. It needs no search, so it is
   given when the time is up as well.

A train runs its leg to the end because nothing stands on it. When the leg is
given no train at rest holds a piece of it, no other leg ends on it and no
train comes the other way. After that no other train is given a leg that ends
on it or comes the other way on it. So a train on its leg waits only for a
train ahead of it that runs the same way, and it does not stop across a
junction while it waits ([DISPATCH.md](DISPATCH.md#locking)).

While no train is new to it, the order loses a leg with each leg given, and
when it is empty every train has its last leg.

## What the argument does not cover

- **A train longer than the maximum train length.** The stopping places are
  worked out for that length. A longer train can stand on more than its
  stopping place and leave another train under way with no way to arrive. It
  causes no accident: the track under it is kept for it.
- **Requests that contradict each other.** One train is to end on X by way of
  Y, and another on Y by way of X. No order covers both. A train that cannot
  start waits until a person changes a request.
- **A person's act that leaves no order for all**, such as a placement, a
  cancel, a split or a join. The trains that cannot arrive wait as if they had
  not started, and the others go on. A train left out goes on once an order
  covers it again.
- **A train with no request in the way.** It moves only when it gets one. A
  request whose every route leads through its block does not start until then.
- **A train that comes to rest before its tail is shown to be in.** The far
  sensor of its block can read `occupied` before the entry sensor reads
  `clear`, where the train is nearly as long as the block. Until the entry
  sensor reads `clear`, the check is told the track behind the train as well.
  Where no order for all is left with that track taken, trains are left out as
  after a person's act. A leg given before they are covered again can leave one
  of them with no way to arrive.
- **A circle of track whose blocks are all shorter than the maximum train
  length.** None of them is a stopping place, so legs lead over them. Trains
  that run round the same way can fill the circle, and each waits on its leg
  for the one ahead.
- **A train longer than the block its leg ends in**, which `short_blocks`
  allows. While it runs there the check is not told of the transit its tail
  will stand on, so a train that needs a transit in conflict with it can be left
  with no way to arrive. Two such trains can stop with the tail of each on the
  junction the other needs.
- **A loop shorter than the train**, which `short_blocks` allows, where the way
  in conflicts with the way out. The train is given the leg through the loop
  and is not told into it, as its own tail would stand across the way out. It
  waits before the loop for good.
- **A transit that joins the two ends of one block.** No leg leads over it from
  that block back into the block. A train whose request needs one waits in the
  block for good.
- **How long a train waits.** Others can keep starting, and can keep taking the
  one track a train asks for. A train that needs a block that is disputed or
  out of use waits until that ends, and so does one that can only go after it.
  Max per-request latency measures the wait
  ([DISPATCH.md](DISPATCH.md#metrics)). A person shortens it by reordering the
  request list or by allowing more tracks.

## Boundary conditions

Each of these follows from the sections above, and each but the join has a
test.

- **An idle train stands for good.** Were its block counted as open because the
  train will move some day, another train could go to where the two then stand
  in each other's way. As it is, that train does not set off.
- **An arrival block held by an idle train** cannot be reached until that train
  leaves. A request that names another block at the same distance goes there.
- **Shared destinations.** Two trains that can end only on the same block are
  in no order together, so the second does not start while the first is under
  way. Two requests whose arrival ends overlap can be in one order, each ending
  on a block of its own.
- **A completion changes nothing.** The order counts a train that arrives as
  standing for good.
- **A route may come back to a block it has left.** A leg is compared with what
  other trains hold, not with its own train's track.
- **Starvation is not deadlock.** The argument says that every train that has
  set off arrives. It does not say when.
- **A train that cannot arrive stops only itself** and the trains that need the
  track it stands on. The order covers the others.
- **A join is a request that ends in the block before** the one the train it
  names stands in. Its last move needs only the last transit and leaves one
  train fewer, so it takes no block from another train. Until "joined" its
  train counts in the block before
  ([DISPATCH.md](DISPATCH.md#requests)).

## Rigor

Deadlock freedom is established by the written argument on this page. Each
boundary condition above but the join is backed by one scenario
(`tests/system/test_safety_conditions.py`), and a Hypothesis property over the
real assembly on the bus checks that every train that sets off arrives
(`tests/system/test_properties.py`). Formal or mechanized verification is out
of scope.
