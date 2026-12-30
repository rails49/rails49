# Dispatch

The dispatcher accepts requests from the scheduler — as events on the bus
([SYSTEM.md](../SYSTEM.md#dispatcher)) — and tries to satisfy them in
the shortest time possible. It is **online** — it commits to decisions without
knowing future requests — and is the research core of this project: deadlock
avoidance at high throughput. Terminology follows [GLOSSARY.md](../../GLOSSARY.md).

## Semantics

- **Three endings** — a request ends by arrival, by rejection before
  admission, or by cancellation: a person ending it outright, or a person
  saying where the train actually is and the placement retiring it under them
  ([ADR-0049](../adr/0049-a-request-ends-by-cancellation-as-well-as-by-arrival.md)).
- **Admission** — a request is rejected if no arrival end survives: none is a
  block the train fits, none is an end any route can enter through, or none is
  reachable from the origin — settled where the request arrives, or, where the
  origin is not known yet, at the first launch attempt (*Requests*). A request
  stating a departure block its train is not standing in is rejected too, as is
  a payload the dispatcher cannot read as a request at all. While the railroad
  runs by its sensors, a request for a train listed in `crossing` with no
  request of its own is rejected `crossing`, until a placement or a removal
  ends the entry ([#1326](https://github.com/rails49/control/issues/1326)). All
  other requests are accepted and queued.
- **One leg at a time** — a route grows by one leg at a time, each to the next
  stopping place, via or destination (*Route selection*). It is fixed up to
  where it ends, and what is given is never changed. A request counts as
  started once its train has its first leg.
- **No reversal** — routes are strict pass-throughs; terminal blocks occur
  only as endpoints ([ADR-0001](../adr/0001-no-reversal-within-a-route.md)).
- **Vias** — a request may name vias, in route order, each a set of block
  ends. Its route runs from the train's block through one end of each via, in
  order, to an arrival end. The train enters a via's block by that end and
  leaves by the other.
- **Repeats** — a route may come to a block or a transit more than once. So one
  request, with a via or without, takes a train round a loop and back into its
  own block, or turns it in a reversing loop
  ([LAYOUT.md](../store/LAYOUT.md#reading-a-layout)).
- **Event-driven** — the dispatcher reacts to bus events and never reads a
  clock — it never learns what time it is
  ([BUS.md](../../../bus/docs/BUS.md#time)) — so a simulator and a physical layout drive
  it the same way. It is handed a stopwatch, which gives a length of time and
  never a time, to end the search for a finishing order (*Time model*).
- **Signalled** — how far the dispatcher has locked ahead of a train is what
  the signal it faces shows. The aspect is published on the grant and on a
  last-value topic carrying every signalled end, and `layout` reads the far
  signal's aspect there, with the block's speeds, for how fast a train runs
  ([#1659](https://github.com/rails49/control/issues/1659)). A signal is at `stop` unless a block
  beyond it is locked, which follows from the locks rather than being a rule
  of its own
  ([ADR-0025](../adr/0025-a-signal-is-what-the-dispatcher-tells-the-driver.md)).

### Aspects

A signal shows one of three aspects, read off how far beyond its block the
dispatcher has locked for the train that will reach it; the table is in
[GOALS.md](../GOALS.md#dispatching) (ADR-0025). Every exit along a train's
locked blocks is lit, from the block the train is recorded in to the last it
holds, and a passed signal goes to `stop` once the nose is in the block
beyond, since the tail leaves a block only after that
([#1492](https://github.com/rails49/control/issues/1492),
[ADR-0093](../adr/0093-every-signal-along-a-trains-locked-blocks-shows-its-aspect-and-a-passed-signal-shows-stop.md)). Each aspect answers to an SBB
one: `stop` to Halt, `caution` to Warnung (proceed, the next signal shows
stop), `clear` to Fahrt. The panel draws them as system N and the throttle as
system L
([ADR-0094](../adr/0094-caution-is-warnung-the-panel-draws-system-n-and-the-throttle-system-l.md)).
A signal over a move that rule 4 of [RULES.md](RULES.md) refuses shows
`stop`, and every signal over the kept track of a train rule 5 refuses
([#1152](https://github.com/rails49/control/issues/1152),
[#1164](https://github.com/rails49/control/issues/1164),
[#1496](https://github.com/rails49/control/issues/1496)).
A block the train still occupies from an earlier position of its route is not
locked ahead: depth counts only up to it, and the signal before it shows
`stop` until the train has released it and is granted it again (*Locking*).
Depth counts only through transits on `tc49/layout/state/set`, the transits
whose points are set, so the exit of a block whose transit ahead is locked
and not yet set shows `stop`. A transit taken off that row drops its end back
to `stop` ([#1425](https://github.com/rails49/control/issues/1425)).
Every end along the route of a train refused its next move shows `stop`, since
that train is not sent on, and its signals return in the sweep that grants it
([#1160](https://github.com/rails49/control/issues/1160)). A grant reads the same
depth, so a train with a disputed block two ahead is granted at `caution`.

A move is granted only over a transit on `state/set` (rule 3 of
[RULES.md](RULES.md)). A train whose next
transit is locked and not yet set waits for it with no `grant_refused`, and
the row that lists the transit sweeps (ADR-0047). Where the grant would lock
the transit newly, as when the train was not given it as its second block
while its previous move ran, it locks the transit and its block alone, which
sends their `align`. The move follows in the sweep of the row that lists the
transit, and the second block is asked for in that sweep. A launch
locks its first increment the same way, and its first move follows in the
same sweep only where the transit is already set. So the grant's aspect is
always the one `state/aspects` shows at the end the train leaves by.

### Out of use

A block is **out of use** while either of its sensors is on
`tc49/layout/state/unknown_sensors`: the dispatcher treats it as if it did not
exist, and the rest of the railroad runs ([#1152](https://github.com/rails49/control/issues/1152)). No row means none.
This section covers the sensor cause; [GLOSSARY.md](../../GLOSSARY.md)'s
**Out of use** lists every cause.

- **Refusals.** Rules 4 and 5 of [RULES.md](RULES.md) say when a train is told
  into such a block and out of it. The refusal is `held` with holder `""`: what
  stops the train is a sensor
  ([#1254](https://github.com/rails49/control/issues/1254)). There is no refusal
  reason of its own.
- **No leg over it.** No leg with such a block is given (*Route selection*).
- **A leg given stays.** A train whose route already leads through the block is
  not rerouted. It waits at its signal with its route and its locks, and a
  person can cancel its request.
- **Placing does not ask.** A placement on a block out of use is accepted.

The list changing runs a sweep, so a sensor returning routes at once with no
press.

### Requests

A request is `(train, departure end, vias, arrival ends)`. The
train is
named explicitly — its origin block follows from where it stands — and the
departure end fixes the first transit. The **arrival ends** are a set, and any
one of them satisfies the request; which one it is, is settled with the last
leg ([ADR-0007](../adr/0007-requests-name-a-set-of-arrival-ends.md)).
The **vias** are a list in route order, empty where the request names none,
and each is a set of block ends in the same way: the route passes one end of
each, in order, and the request does not end there (Semantics).

Both ends name the end the train **crosses**: `station_c_1.B` as a departure
means it leaves through `B`, and `station_a_2.A` as an arrival means it enters
through `A` and comes to rest with its nose toward `B`. The arrival end
is therefore the end of the route's final transit, and constraining it is how a
scheduler says which way round the train must finish.

Naming both ends of one block says "either way round". Naming ends on several
blocks says the thing a station actually offers: more than one track will take
this train.

**Admission is decided in two stages**, because they need different
information:

- At admission — on receipt of the request event — arrival ends are pruned if
  the block cannot fit the train, or if the end appears in no connection — a
  terminal block's dead end, which no route can ever enter through. Both are
  facts about the layout and the train, so both are decidable the moment the
  request arrives. The ends of each via are pruned by the same two rules. A
  via left with no end rejects the request as an emptied set of arrival ends
  does: `no_fit` where any of its ends was pruned `no_fit`, otherwise
  `no_entry`. A stated departure block is checked here too, against where
  the train actually stands: every feasibility check is the dispatcher's,
  whatever the scheduler happens to know
  ([ADR-0028](../adr/0028-the-scheduler-knows-where-trains-stand.md)).
  A disagreement rejects the request with reason `wrong_origin` rather than
  raising, since the submitter may be a stale browser
  ([ADR-0021](../adr/0021-a-bad-request-is-answered-not-raised.md)). A request
  naming no block, as a chained one does, can state no disagreement.
  The stated block is not a routing input: what the train leaves by is
  settled below. The check catches a panel that composed against an
  out-of-date position.
  This stage is also where the payload is **read**, rather than trusted:
  anything at all can be published on the inbound topic and nothing stands in
  front of the dispatcher, so a train the
  session does not have is answered `unknown_train`, a train that lists no
  cars `no_cars` (it holds a block and cannot move, so no route is locked for
  it), a departure or arrival
  block the layout does not have `unknown_block`, and a payload carrying a
  readable id that is otherwise not a request `malformed`. A via counts as an
  arrival end does: a `via` that is not a list of non-empty lists of block ends
  is `malformed`, and one naming a block the layout does not have
  `unknown_block`. One with no readable id is dropped — every rejection is
  addressed by id, and the frame is a line in the trace by virtue of having
  been published
  ([ADR-0034](../adr/0034-the-bridge-enforces-the-topic-the-dispatcher-the-payload.md)).
- Via ends and arrival ends not reachable from the origin are pruned
  wherever the origin is known: a via end is reachable where a route goes
  through it to an arrival end, and an arrival end where a route through the
  vias reaches it. A via in a terminal block, or one a route could only leave
  by the end it came in through, has no route through it. A via or a set of
  arrival ends this empties rejects the request `unreachable`.

  The origin is not known behind a request of the same train that is still
  pending, nor behind one under way that has not its last leg yet. Behind one
  that has it, the block the train arrives in and the end it leaves by next are
  both settled, and a drag on a moving train is answered as it is asked.

  Reachability asks which routes the layout has for this train and this
  request (*Route selection*), and nothing about where other trains are or what
  a sensor reads. `short_blocks` changes at run time, and a join changes a
  train's length and kind: either, between admission and the launch, can leave
  an admitted request with no route, and the launch attempt rejects it
  `unreachable`. Where the origin was not known at admission, the first launch
  attempt settles reachability. So `request_rejected` can also be published
  there, and rejection is not purely an admission-time answer. The departure
  block is re-checked there for the same reason, so `wrong_origin` is not an
  admission-only answer either: a request whose train ran no route at all, its
  work ahead having been refused, has only the block it stated, and one that
  has gone stale while it waited is refused rather than routed from.

Either stage rejects the request if it empties the set. The admission stage
records what it dropped, with reasons, on `request_admitted`, an end dropped
from a via with that via's index
([BUS.md](../../../bus/docs/BUS.md#event-inventory)) — that is where an authoring
slip shows up, so a mistyped end is visible when it is made instead of
silently narrowing the experiment. The launch stage records nothing unless it
rejects.

**A request queued behind another does not state its own departure end.** It
was composed against the block its train stood in at the time of asking, and
where the train will really depart from is a choice the dispatcher had not
yet made — so a stated block that turns out not to be the origin is not an
authoring slip to refuse but an end to replace. The dispatcher reads the
replacement off the route the train arrives on: routes are strict
pass-throughs ([ADR-0001](../adr/0001-no-reversal-within-a-route.md)), so a
train that entered through one end leaves by the other, or by a terminal
block's one connected end where that would be a wall — `lib`'s rule, the same
one the scheduler asks of facing. A bare end letter states no block, cannot
go stale, and keeps resolving against whatever origin the launch finds.

This is not the dispatcher holding facing, which
[ADR-0019](../adr/0019-facing-is-scheduler-state.md) declined. It is the
dispatcher applying its own no-reversal rule to a route it chose itself: for
a train that arrived on a dispatcher route the departure end is a fact about
**the route**, not about **the train**. A train that has never moved is idle
and states a real end, and a reversal at rest cannot slip in between the two
— the pending scan runs in the same grant phase that applies the completion.

A cancel can leave the train short of the block its route ends in. A request
of the train that waits then launches only once the train's last told move has
ended: a reading ends it, or `layout` takes it back. Until then the request
stays listed and nothing is published for it. After a reading it is judged
from the block the train was told into, and after `move_withdrawn` from the
block the train never left. Where it states an end in another block, the end
the cancelled route would have left by replaces it only if that end is in the
block the train departs from. Otherwise the request is rejected
`wrong_origin`.

The departure end, not facing, is what the dispatcher routes from, and the two
may disagree ([ADR-0019](../adr/0019-facing-is-scheduler-state.md)). A
disagreement means the train is propelled: it leaves through the end its tail
stands at, and enters every block of that route tail-first
([#295](https://github.com/rails49/control/issues/295)). A stated departure
end that is a terminal block's wall is not corrected: no route leaves by it,
so the request is rejected `unreachable`. A gesture composes no such request:
where a train's nose is at a terminal block's buffer, the scheduler states the
block's one connected end
([#1489](https://github.com/rails49/control/issues/1489)), turns the train
when the move out is granted, and the train leaves nose-first
([#1518](https://github.com/rails49/control/issues/1518)).

A request that names the train's own block sends it round, with a via or
without: the train leaves the block and comes back into it by an end the
request names. Where no way leads back, the end is pruned `unreachable` as any
other.

A request may be pending for a train that is already active on an earlier
one; chaining makes this routine. It needs no mechanism — an active train is
not idle, so its next simply cannot launch yet.

**A request with `after` starts where the train's earlier one ends**
([ADR-0080](../adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).
It states no departure end, so admission settles nothing about its route: it
is admitted and listed behind the request it follows, and waits. When that
one arrives the request departs by the end of the arrival block opposite the
end the train came in through, so the train carries on the way it was going.
In a terminal block that end is the buffer, and the request departs by the
block's connected end, the one the train came in through; the scheduler turns
the train when that move is granted
([#1523](https://github.com/rails49/control/issues/1523)). Where the request it
follows is cancelled
underway and the request was chained after it once the cancel was asked, the
request departs the same way from the block the train stops in, or, where the
train never left its origin, by the end the cancelled request departed by
([#836](https://github.com/rails49/control/issues/836)). Where it ends any
other way (rejected, cancelled while it waited or before the request was
chained, or ended by a placement or a removal), the request is cancelled
`revoked`, and so is whatever follows it in turn. A request with vias chains
the same way on either side of `after`: its route departs by the end a
chained request would.

**A request with `join` takes its train up to another train**
([#2132](https://github.com/rails49/rails49/issues/2132)). It names the train
to join, and its arrival ends are the ends of the one block that train stands
in, the held block.

- Right after `no_cars`, admission checks that the train named is another
  known train, placed in the block of every arrival end, with no move
  outstanding and not in `crossing`. Otherwise the request is rejected
  `no_join`. The held block's ends are pruned for entry as any arrival end
  and not for fit, and the held block is not asked to be free. `via` and
  `after` work as on any request. A request with no `join` that ends in a
  held block is treated as any other.
- The route ends in the held block, entering it by an arrival end. The last
  `route_chosen` carries the held block, and so does the request's `route` on
  `state/allocation` from then on. The legs, the locks, the check and the moves
  run on the route up to the block before, as for a request that arrives there
  by the end that leads to the held block. The held block stays locked to the
  train named, and no route passes through it. A train already standing in
  the block before, leaving it by `depart` into the held block, is admitted,
  and its route is that block alone up to the last transit.
- In the block before the train stands, with the request under way. The
  move into it is no last move (`last: false`), so the train takes the far
  stop. Its far signal shows `stop` until that move has ended.
- **The last move** ([#2134](https://github.com/rails49/rails49/issues/2134)).
  Then the last transit is locked to the train and aligned, and once it is
  on `state/set` the move into the held block is granted at `caution`, and
  `state/aspects` shows `caution` at that signal while `state/set` lists the
  transit ([#2140](https://github.com/rails49/rails49/issues/2140)). It is the one move granted
  into a block another train holds or that reads occupied (rule 17 of
  [RULES.md](RULES.md)); the held block's lock stays with the train named.
  Rules 1, 4, 5 and 17 say when the grant is refused, and power not `on` gets
  none. `tc49/layout/move` follows with `join: true` and `last: true`, and a
  person drives the train.
- From the grant until the request ends, rule 17 says what the move explains
  and what stays kept. `trains` keeps the train in the block before,
  `crossing` on the last transit, and `occupied` as at the grant. It does not
  count as moving, so a drain does not wait for it, and it asks for no second
  block. `cancel_wanted` for the request is dropped, and the request's row on
  `state/allocation` carries `join_granted: true`. "Joined" ends it (below). A
  placement of the joining train, its own block included, or its removal ends
  the request as it ends any request (rule 8). A restart cancels it `revoked`
  (rule 19), and the train comes up in the block before, crossing the last
  transit, for a person to place.
- From the join's admission to its end the train named is granted no move,
  none of its requests is launched, and nothing is published for them. The
  check counts it as standing for good ([SAFETY.md](SAFETY.md#state)).
- A placement of the train named in another block, or its removal, cancels
  the join `no_join` after `train_placed` or `train_removed`, as
  `cancel_wanted` cancels it. A placement in its own block leaves it.
  Before the last move is granted, `cancel_wanted`, a placement and a
  removal of the joining train end the join as they end any request.
- **"Joined"** ([#2135](https://github.com/rails49/rails49/issues/2135)) is
  `tc49/dispatch/arrival_wanted` naming the join, accepted at any power once
  its last move is granted. Anything else for a join is dropped, and so is
  `arrival_wanted` for a request that is not a join. The dispatcher first asks
  the store to join the train named into the joining train, once, with
  `POST /rosters/<name>/join`, naming the end of each that met the other.
  The joining train met it with its nose, or with its tail where it left
  its block through the end its facing points away from: the move was
  propelled. The train named was met at its end nearer the end of the held
  block the joining train came in through. Each train's leading end turns
  nose and tail into `head` and `rear`. Both trains' rows on
  `tc49/schedule/state/facing` say this; the dispatcher reads that topic
  for nothing else. Where either train has no row there, or the store does
  not answer or refuses, nothing changes and nothing is published: the
  request stays under way, and the person says it again.
- On the store's answer, in one step: everything the joining train holds
  is released in one `track_opened`, a block it is marked split in passing
  to a new train as at any split, and the request completes. The train
  named loses its split mark and a store add for it not yet sent. Its
  requests are cancelled `removed` and it is taken off the layout as at any
  removal, but its block is no residue: the joining train holds the held
  block, stands there and counts as placed. Published in this order:
  `track_opened`, `request_completed`, the `request_cancelled` of the train
  named, `train_removed` for it, `train_joined` with `train`, `joined` and
  `block`, and `train_placed` for the joining train and the held block.
  Another join naming the train named is cancelled `no_join` after that.
- On `train_joined` the dispatcher reads the roster again, once, and
  replaces its copy of the joining train: a request for it is admitted and
  routed with the joined length and kind. It forgets the train named. A store that
  does not answer leaves the copy it had. The joined train keeps its name,
  colour, priority and leading end, and a request chained after the join
  departs from the held block, as after any arrival.

### Route selection

A train runs from one stopping place to the next. It waits for its next leg
where other trains can get around it, or at a via its request names. It is not
given a leg that would leave a train under way with no way to arrive.

#### Stopping places

A stopping place is a block at least as long as the maximum train length
([LAYOUT.md](../store/LAYOUT.md#the-derived-layout)) that is one of these:

- a block without which the track plan still holds together, so that other
  trains can get around it;
- a terminal block;
- a one-way block, where trains queue up one behind the other.

They follow from the layout alone and are worked out once for it.

#### Legs

A leg runs from the block the train leaves to the first block on its way that
is a stopping place, a via it enters by an end the request names, or the
destination. The last leg ends at an arrival end, and at a join in the block
before the held one. Where the train is longer than the block its leg ends in,
which only a via or a destination can be, the leg takes the block before it on
the route as well.

These hold for every block a route enters:

- It fits the train, unless the railroad's settings say `short_blocks`, when a
  route may end in or pass through a shorter block
  ([#1287](https://github.com/rails49/control/issues/1287)). Rules 11 to 13 of
  [RULES.md](RULES.md) say when the track behind a train sent so opens.
- It admits the train's kind or is named by the request, in `dest` or in a
  via, a pruned end's block included. A light engine is routed over any block.
- A one-way block is entered only by the end its direction starts at, also
  where the request names the block and at a join's last move.
- No leg enters it twice by the same end.

The block a train starts from is asked none of these, so a train a person
placed there may leave
([#2290](https://github.com/rails49/rails49/issues/2290)). The train's length
and kind and `short_blocks` are read when the finishing order comes to cover
the train, and it goes on with them to the end of its request.

#### Which leg a train is given

A route's length is the number of blocks it enters. A train is offered the
legs of the shortest routes from where it is, through one end of each via still
to come, in order, to any arrival end. The request states no preference among
its arrival ends, or among the ends of one via: where it names several tracks,
the train goes to a nearest one. Chance puts legs of routes of the same length
in order. It is drawn from the request's id and from where the train is on its
request, so a run can be repeated.

The first of these legs is given for which all of this holds:

- No block of it, the one the train leaves included, is disputed or out of use,
  and rule 5 lets the train be told.
- No other train has a claim on the block it ends in, or on the block before
  where the leg takes that as well: it is kept for no other train and is on no
  other train's route ahead.
- No other train holds a piece of it past the first block, as the check counts
  them ([SAFETY.md](SAFETY.md#state)).
- No train under way comes the other way on it.
- It does not lead over one transit back into the block it leaves.
- For the first leg of a request, the first transit is open.
- The check allows it ([SAFETY.md](SAFETY.md#the-check)).

Otherwise the train waits, and `grant_refused` says why its first leg is not
given ([BUS.md](../../../bus/docs/BUS.md#event-inventory)). A request that waits
for a sensor is not rejected: it is rejected `unreachable` only where no route
exists whatever the sensors say
([#1152](https://github.com/rails49/control/issues/1152)).

A train asks for its next leg while it runs the last move of the one before,
and again at each sweep until it has it (*Time model*). One that gets it in
time runs through the stopping place without a stop. A leg refused while the
train still runs publishes nothing. One refused at rest does.

#### Which trains start

The waiting requests are tried in list order, and with them each train under
way that the finishing order left out and that is at the end of its route so
far ([SAFETY.md](SAFETY.md#when-it-runs)). A train is covered where an order
exists for it beside the trains covered already. It is tried alone, then
together with the waiting trains that stand on track it may go to, and then with
those that stand on track these may go to. So two trains that want each other's
tracks, or more of them in a circle, are covered together. Each then gets its
next leg when that can be given. A request starts with its first leg. Until
then it is shown and handled as one that waits.

#### A longer way

While a request is under way, the waiting trains keep to the shortest routes. A
train that the order left out and that is at rest counts as waiting here. Where
no other is under way and no train can be covered, every combination of the
waiting trains is tried, the smaller first, on the shortest routes and then on
longer ways. A leg of a longer way may end up to 4 blocks further from the
destination than where it begins. A train covered on a longer way has the same
margin at each later leg. It takes the legs the finishing order has for it, so
it does not circle. A train covered on a shortest route is not offered a longer
one.

### Queue discipline

The waiting requests are **a list, in the order the dispatcher serves them**
([ADR-0080](../adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).
`state/allocation` publishes it, started requests in their place, so what the
panel shows is what the dispatcher does next.

**A new request goes in after every request whose train has the same or a
higher priority**, lowest number highest and a train with none after every
train that has one
([ADR-0045](../adr/0045-the-railroad-owns-cars-and-a-train-is-an-ordered-list-of-them.md)).
Priority also orders the active trains for their next moves and their second
blocks (*Time model*), and a person's reorder overrides it in the list
([#2093](https://github.com/rails49/rails49/issues/2093)).

**At every grant phase** the dispatcher walks the list and offers each
waiting request the first claim in turn, launching each whose conditions
hold and passing over the rest that round. An earlier request gets the
first claim on whatever is free, and a later one still starts where an
earlier one cannot. Unconditionally: the first launch of a run follows an
admission, not a release, so a scan gated on released resources would never
start the batch workload. Skipping a scan when nothing was released *and*
nothing was admitted since the previous phase is a valid optimization, not a
semantic rule.

A train's own requests run in list order: once one of them is waiting or
active, the rest of that train's wait, since a later one overtaking it would
run from the wrong origin.

**A person orders the list.** `reorder_wanted` moves a request that has not
started in front of another that has not, or to the end; it is dropped where
it would put a train's chained request before the one it follows.
`cancel_wanted` ends one request by its id. Refusals no longer reorder the
list, so a request can wait for as long as later requests keep taking the
track it needs: the person ordering the list is the bound the refusal count
was ([ADR-0012](../adr/0012-the-pending-scan-ages-by-refusal-count.md),
superseded). The order only chooses which *safe* launch is tried first, and
could change again without touching the check.

Starvation is thereby bounded by a person, not prevented in principle: max
per-request latency remains the detector. Starvation is not deadlock; see
[SAFETY.md](SAFETY.md).

### Launch and completion

Occupancy is a **standing lock** — every train always holds the lock on the
block it stands in, moving or parked, requested or not. Launching is therefore
not "taking a lock on the train's own block"; it is giving the request its
first leg and asking for the first move on it: the first transit plus the
second block under incremental locking, with the increment beyond it asked for
in the sweep that grants the first move and in each sweep after while that move
runs (*Time model*).

**The queue does not filter on arrival occupancy.** A request whose arrival
blocks are occupied is scanned like any other; whether it launches is the
answer of *Route selection*, not the queue's. An idle occupant with no request
is a permanent obstacle, and the request waits until it leaves. One with a
request that waits can start together with the train that wants its track. The
block of one under way can be counted on in the finishing order, and a leg into
it is given once that train has left it.

A request completes when its train is wholly in the block of an arrival end, or
that block's far sensor reads occupied once its nose is in, or while the entry
sensor is `unknown` ([GOALS.md](../GOALS.md#dispatching)). The train parks
holding its standing lock and whatever it was still seen to be on. A request
does not end at a via, and nothing is published for it there but the leg that
goes on. So a request has one `route_chosen` for each leg and one
`request_completed`. Latency is completion time − arrival time.

A request **cancelled** ends the same way and short of the arrival, and the
train parks wherever along the route it had got to
([ADR-0049](../adr/0049-a-request-ends-by-cancellation-as-well-as-by-arrival.md)).
Rule 7 of [RULES.md](RULES.md) says what is released and what stays kept. It
contributes no latency: there is no arrival to measure to.

### The split mark

A person marks a train "Split" where it stands, or takes the mark off, with
`tc49/dispatch/split_wanted`
([#2127](https://github.com/rails49/rails49/issues/2127)). The mark is taken for
a placed train with no move granted out of its block: no move outstanding and
not in `crossing`. A train with a waiting request, or with a started request
and no move granted yet, can be marked. Anything else is dropped. The mark
belongs to the train in the block it stands in. A placement in that block, a
reversal and a change of leading end leave it. `state/allocation` lists the
marked trains in `split`, and a restart keeps a mark for a train that comes up
in the block the kept row stood it in.

### The split

Where a marked train gives up its marked block, rule 18 of
[RULES.md](RULES.md) keeps the block for a new train with no cars, and the mark
is cleared ([#2128](https://github.com/rails49/rails49/issues/2128)). The cars
left behind keep their block. At a removal the block passes at once and is no
residue.

The new train is `<train> cars`, or `<train> cars (2)`, `<train> cars (3)` and
so on: the first name no train the dispatcher knows has. The dispatcher adds
it to its own roster with no cars and length 0, records it in the block and
gives it the block's lock. It counts as placed, so it explains both sensors of
the block. `train_placed` names it and the block where the block's
`track_opened` would have come, and no `track_opened` names the block. At a
placement or a removal of the marked train, the marked train's own events come
first and the new train's `train_placed` after them. A request for the new
train is rejected `no_cars`, and it is removed like any train.

The dispatcher asks the store to add the new train to the railroad's roster,
on a thread of its own, and does not wait for the answer. A store that does
not answer is waited for there, and a request the store refuses is said on
the log. Until the add lands the train is placed and on no roster but the
dispatcher's.

## Time model

The dispatcher grants on **the events that arrive**
([ADR-0047](../adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)):
there is no grant beat, no sensor buffer and no clock — a simulator and a
physical railroad drive it the same way, each pacing its own sensor stream.

**The search ends after 1 s.** The dispatcher is handed a stopwatch, a
function that gives seconds, and reads differences of it alone. The searches of
one sweep, together, end 1 s after the sweep began, and so does the question
whether the tracks suffice for the trains, which each search asks. Then a leg
that is not the next one of the kept order is refused `unsafe` with no
obstacles, and the train is tried again at the next sweep that something causes;
no timer is set. The next leg of the kept order needs no search and is still
given, so the trains under way arrive while nothing breaks that order. Where a
person's act has broken it and the time runs out before another is found, the
trains it covered wait and stay covered, and the search is tried again at the
next sweep. The process hands the dispatcher a stopwatch that runs; the bench
and the tests hand it one that stands still or that they set, so that a run
gives the same result each time.

**What a search found out is remembered.** A search that finds no order leaves
every position it looked at remembered as having none, and one that the time cut
off goes on where it stopped when a later sweep asks for it again. So a sweep
does not spend its second on what an earlier one found out. Past 100,000
positions all of them are forgotten.

**A reading applies where it lands.** A sensor reports a level on
`state/settled/sensor`, so a repeated reading re-asserts what the dispatcher already
holds and is an at-least-once no-op. A changed reading is taken against each move
that expects that sensor, oldest first, and rules 9 to 13 of
[RULES.md](RULES.md) say what it shows and what opens
([#1171](https://github.com/rails49/control/issues/1171)). Each changed reading
sweeps. Every leg passes the check before it is given
([SAFETY.md](SAFETY.md#the-check)), in whatever order the readings come. A
sensor that reports late delays a grant.

**The sweep is the grant phase**, run where the kept track or the waiting
set changes: a request admitted, a reading releasing what a move held, the
power reading `on` again, a request cancelled or moved in the list, the list of
unknown sensors changing. A sweep covers the
active trains and the whole list, so a refused train is reconsidered exactly
when the resource it waited on frees — no backstop timer.

**It routes only while power reads `on`**
([ADR-0078](../adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)).
Power is one switch a person turns, `on`, `draining` or `off`, which `layout`
owns and states on `tc49/layout/state/power`. While it reads anything but `on`
a sensor still applies where it lands — an outstanding move completes and
releases its locks, since nothing on the bus retracts a `move` already sent —
and no route is chosen, no move granted and no lock taken. That includes the
next move of a train under way: a **drain** stops each moving train in the
block it is entering, keeping its route and its locks. Admission is
untouched, so the list grows and is served in its order once power reads `on`
again, which runs a sweep, so the press itself routes and every train carries
on with what it was granted. Every signalled end shows `stop` while power is
not `on`. With no value on the bus the dispatcher takes the railroad for
`off`, where it comes up, and a value that cannot be read is `off` too.

**`state/moving` is what ends a drain.** The dispatcher publishes
`tc49/dispatch/state/moving`, true while any train is crossing, so cutting
the supply now would strand it, and `layout` switches a drain off once it
reads false
([ADR-0062](../adr/0062-track-power-is-cut-only-when-nothing-is-moving-and-the-layout-checks.md)).
A crossing train counts with no request behind it: a restored hint is a train
the dispatcher believes is between two blocks. A move with both its entry and
far sensors unknown does not count where no throttle holds its train, since
`layout` has stopped it; one `tc49/layout/state/taken` names does, as `layout`
leaves it running, and the drain waits until the person lets it go or presses
the stop sign ([#1187](https://github.com/rails49/control/issues/1187)). A train `layout` lists on
`tc49/layout/state/overdue` does not count, by any move or hint: it was stopped
for not arriving within its allowance, and it stands until it arrives, a
throttle takes it, or it is placed or removed
([#1191](https://github.com/rails49/control/issues/1191)). Manual trains count by the
same rule and need no rule of their own: a train this app has granted moves on
a route it allocated whoever turns the throttle
([#207](https://github.com/rails49/control/issues/207)). A train taken in a
throttle with no request behind it is another matter — only a grant puts a
train in `crossing`, so it is never crossing and does not read as **moving**,
and the layout writes its wheels without asking for a grant. A cut under that train is not refused, and that is a user error
the app does not guard (GLOSSARY.md, **Moving**). A drain a wedged train would
hold open forever is escaped by taking the train off the layout, and the
request it was running goes with it
([ADR-0049](../adr/0049-a-request-ends-by-cancellation-as-well-as-by-arrival.md),
[#294](https://github.com/rails49/control/issues/294)).

**A placement is accepted at any power**, into a block that is **free**, by
property 10 of [GOALS.md](../GOALS.md#required-properties)
([#821](https://github.com/rails49/control/issues/821)). A free block is one no
grant can be about to send a train into, so placing there while the dispatcher
routes races with nothing it is deciding. A train's route goes only as far as
its last leg, so a block it is only expected to use later is free.

That value is the one state topic the dispatcher consumes, so it is the one
place a **stamp** is compared here: a supply that went off and came back on,
delivered backwards, would otherwise leave the dispatcher routing nothing
over live track — or worse, routing over dead track. The later `at` wins and
the earlier value is ignored, quietly and with the frame on the trace like
any other (bus's [BUS.md](../../../bus/docs/BUS.md#the-bus);
[#240](https://github.com/rails49/control/issues/240)). The sensor leaves
beside it take the same guard, one stamp per sensor, and a repeat re-asserts what
the dispatcher already holds
([ADR-0047](../adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)).
A request is keyed by a unique id and a duplicate is dropped, which is the
same independence bought a different way
([ADR-0033](../adr/0033-a-request-id-is-unique-not-meaningful.md)).

**A reading no grant explains stops only what it is about**
([#1154](https://github.com/rails49/control/issues/1154), in place of the drain of
[ADR-0048](../adr/0048-an-unexplained-reading-holds-the-run.md)). The
dispatcher recovers train identity from the track it keeps for each train, so a sensor reading occupied
that no train explains says the table has stopped describing the steel there — a hand
putting a locomotive down, a train driven out of its block, a detector
asserting on dirt. A block with a sensor reading occupied is an obstacle no train is sent into
(rule 4 of [RULES.md](RULES.md);
[ADR-0077](../adr/0077-a-train-is-not-sent-into-a-block-that-reads-occupied-and-a-move-ends-on-both-readings.md)).
A person is told and the others run ([#1164](https://github.com/rails49/control/issues/1164)). Nothing is
guessed: occupancy is anonymous, so there is no train to place. It does not
raise, a payload never being a reason to leave the bus (bus's
[BUS.md](../../../bus/docs/BUS.md), rule 4).

**Kept track that breaks the rules drains the railroad**
([ADR-0076](../adr/0076-a-broken-lock-table-holds-the-run.md)), being a bug in the
software rather than a failure on the railroad. No piece is kept for two
trains or twice for one, and no two kept transits conflict (rule 1 of
[RULES.md](RULES.md)); the dispatcher checks them after every event and before every grant pass. A rule newly broken publishes
`tc49/layout/power_wanted` `{power: draining}`, the press a person makes for an
ordinary shutdown, and is written to stderr. Power reads `on` until `layout`
answers, so the dispatcher holds its grants until `state/power` reads anything
else or a person presses `on`
([#1087](https://github.com/rails49/control/issues/1087)). A rule still broken
from the last check does not drain again, so a
person turning the power on is honoured
([#811](https://github.com/rails49/control/issues/811)), and one that clears
and breaks later drains again.

**The detectors are asked at every power value** ([#1154](https://github.com/rails49/control/issues/1154)). Rule 20 of [RULES.md](RULES.md) says which
readings no train explains. Each block with a sensor whose reading no train
explained goes out on `tc49/dispatch/state/disputed` for a person
to walk ([#1164](https://github.com/rails49/control/issues/1164)). Judging commits nothing. They place what they find. What
a dispute stops, a train's move out of its own block included, is in rule 5
([#1492](https://github.com/rails49/control/issues/1492)). Blocks nothing has reported on take no
part, so a layout binding that publishes no occupancy disputes nothing
([#153](https://github.com/rails49/control/issues/153)).

**Lock footprint.** A train moving from `X` through `T` into `Y` holds
`{X, T, Y}` for the move, and rules 11 to 13 of [RULES.md](RULES.md) open `X`
and `T`. `T` and `Y` are granted together. How far track is kept beyond `Y` is
in *Locking*.

**Grant order** — a sweep that grants runs three passes, in this order
([#2093](https://github.com/rails49/rails49/issues/2093)):

1. **Next moves.** Each active train whose nose is in the block it was last
   told into is offered its next move, without its second block. At the end of
   its route so far it is offered its next leg first.
2. **Launches.** The waiting requests in list order, the queue discipline
   above, and among them the trains at the end of their route so far that the
   finishing order left out, which pass 1 passes over. Then each join whose
   train stands in the block before is offered its last move.
3. **Second blocks.** Each active train with a move outstanding, and nothing
   locked beyond the block that move enters, asks for the transit and block
   after it (*Locking*). Where that move is the last of its route so far, it
   asks for its next leg first. A move granted in this sweep counts, in pass 1
   or at a launch. A leg or a second block not given publishes nothing.

In passes 1 and 3 the active trains go by priority, the highest first, then
by the order their requests were admitted, then by train id. A train with no
priority comes after every train that has one, and the priority is the one the
request took at admission. The list's order does not change. Pass 3 passes
over a train whose request is cancelled, a train on
`tc49/layout/state/overdue`, and a train whose move enters a block disputed or
out of use, and each asks again at the first sweep after that ends.
`state/overdue` changing runs no sweep. A train a throttle holds asks as any
other. A second block once locked is kept, whatever the priority of a train
that comes to need it, and no rule counts which train would reach a block
sooner.

Locks are taken in the order of the passes. `move_granted` and `move` for each
move granted wait until pass 3 is done, so a grant's aspect is the one its
signal then shows (ADR-0025).

Moves come before launches so that the trains under way go on: the next leg of
the kept order always passes the check, while a train that starts adds legs to
the order ([SAFETY.md](SAFETY.md#why-it-is-deadlock-free)). Second blocks come
last: a train without one still moves, at `caution`, while a train without its
next move, or a request that could start, stands. A train whose move runs
therefore sometimes brakes because a train started ahead of it.

**Handoff follows the reading that releases.** A lock a move held is released at the
reading that rules 11 to 13 of [RULES.md](RULES.md) name, and the sweep that
reading triggers is where the waiting train is granted, and where a train whose move
runs is given a second block it was refused — a convoy flows as each tail clears the block
behind it, the backward-propagating start wave real trains have. Minimum
latency is the travel time of the route's transits.

**Sensors are anonymous.** The dispatcher reads only what each sensor at a block
end has settled at, `occupied` or `clear`, on `state/settled/sensor`, with no train
identity — the least a block-end sensor can be asked to produce. It recovers identity
from the moves it granted, each of which names the sensors it expects
([#1171](https://github.com/rails49/control/issues/1171)). This is what lets a
simulator and a physical layout drive the dispatcher the same way.

## Locking

A route makes two claims on the resources along it. A resource is
**committed** once it is on the route, and **locked** once it is granted.
Committed is the weaker claim and covers the stretch ahead of the locks. A
resource that is both shows as locked. A route makes no claim beyond its last
leg. What the finishing order has after that is `expected` on
`state/allocation` ([BUS.md](../../../bus/docs/BUS.md#event-inventory)).

1. **Incremental locking** — lock what the train needs to
   advance, its current block plus the next transit and block, and then,
   while that move runs, ask for the transit and block after that, at each
   sweep until it is given (*Time model*). One block ahead is only enough to
   move slowly enough to stop at the next signal, and two is what buys full
   speed ([ADR-0026](../adr/0026-two-blocks-ahead-is-full-speed.md)). The second
   increment is **asked for, not required**: where it is not given, the move
   happens anyway and is granted at `caution` instead of `clear`
   ([ADR-0029](../adr/0029-a-lock-held-ahead-is-a-block-the-check-must-see.md)),
   and the signal leaves `caution` once it is given and its transit set.

   Where the train would next stand across a transit that conflicts with
   another, it is told the move only with the track locked further, up to where
   it stands across none. So it does not stop across a junction inside a leg.
   How far that is follows from the lengths of the blocks and of the train; a
   transit counts no length. Where a piece of it is taken, none of it is locked
   and the train waits where it is. It is never locked past the end of the
   route so far, so a train longer than the via or destination it stops in can
   stand with its tail on a junction.

   The check is asked for a leg and not for each move on it: a train runs the
   leg it was given to its end. On the way it can wait at a signal for a train
   ahead of it. Without the check incremental locking deadlocks, for example
   where two trains enter a section of two facing blocks with no other
   connections between them, and each waits for the other to depart.
2. **Transit concurrency** — a connection declares which pairs of its transits
   are `concurrent`; every other pair conflicts
   ([ADR-0006](../adr/0006-conflicts-declared-by-inversion.md)). A crossing that
   declares its two straight transits concurrent therefore accepts two trains
   at once on them, but only one on either crossing transit. Transits are also
   self-exclusive, so head-on use is excluded without declaring anything. A
   grant succeeds when the transit is unlocked and no currently-locked transit
   at that connection conflicts with it — an instantaneous admissibility test
   at the grant, not part of the deadlock check. A transit kept for the train
   that asks does not refuse it, with two exceptions: the one rule 1 of
   [RULES.md](RULES.md) names for the train's own track
   ([#1504](https://github.com/rails49/control/issues/1504)), and a transit its
   route crossed at an earlier position, below.

   ![Crossing connector](../image.png)

**A route that comes to a block or transit a second time.** A block or
transit is kept for one train and once (rule 1), so a train never
holds a block behind it and the same block ahead as two claims. A train's place
on its route is a position, and what is ahead of it is read by position, not by
the name of a block or transit. Where the route comes to a block or transit it
came to at an earlier position, and the train still occupies it from that
time, the train is granted it only once it has released it: until then the
grant is refused `held`, naming it, with holder `""`. The increment ahead is
asked the same way, so the move before it is granted at `caution`, and it is
given once released, while that move runs. A block or
transit the train occupies that its route has not come to before is granted
as ever: a request that leaves by the transit its train came in by, from an
earlier request, is one. A transit locked a second time is aligned again, and
its `align` waits for the conflicting transits at earlier positions that the
train still holds.

## Research

The [survey](../research/deadlock-avoidance-survey.md) assessed known theory
against this model: banker's-style safety checks, resource-allocation graphs
and cycle detection, deadlock avoidance in AGV systems, Petri-net approaches,
and railway zone control. The check the dispatcher runs and the argument for it
are in [SAFETY.md](SAFETY.md).

## Metrics

Benchmarks feed the dispatcher a fixed list of requests and report the four
metrics below; the suite that produces them is [BENCHMARKS.md](../bench/BENCHMARKS.md),
and each metric is computed as a pure function of the event trace
([bench/METRICS.md](../bench/METRICS.md)).

- **Makespan** (headline) — simulated seconds from the first arrival until
  the last request completes.
- **Per-request latency** — completion − arrival; mean and max (catches
  starvation).
- **Resource utilization** — fraction of the run each block/transit is
  occupied or locked, over the whole of it (the start through the trace's
  last stamp).
- **`move` commands per simulated minute** — throughput.
