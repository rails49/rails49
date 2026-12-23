# Control Model Railroads

A model railroad comprises **assets** (what it is made of) and **operations**
(what is done with them). Terminology follows the glossary in
[GLOSSARY.md](../GLOSSARY.md).

## Assets

### Tracks

The rails the railroad runs on, divided into blocks and the connections between
them.

**Blocks** are sections of track without turnouts where a train can park. Each
block is oriented with ends `A` and `B`. Each end has a **sensor**, which
watches a point near that end and reports whether something is at it. A sensor
does not report on the block: with a train standing between them, a block's
two sensors both read `clear`. A block's length is the distance between its two
sensors. A train stopped at a far sensor rests about a centimetre past it, more
where the sensor reports late, so each sensor sits that far, plus a margin, in
from where its block ends and the train stays inside the block. Each end a
train can leave through carries a **signal**, which is how a driver is told
whether to go; an end nothing ever leaves carries none.

A block gives three fields, one set for both directions. Its **passing speed**
is the fastest a train runs in it while the far signal shows `caution` or
`clear`, and a block that gives none sets no limit. Its **stopping speed** is
the fastest a train runs in it where the far signal shows `stop` and the
train started from standstill in the block, ran at or below the stopping
speed as it entered or as the far signal went to `stop`, has no count of how
far it has run in it, or is on its way to a centered stop there; 30 km/h
where the block gives none. Any other train whose far signal shows `stop`
runs at most at its maximum speed. Its **stop position** is where a train
whose request ends in it comes to rest, `far` or `centered`, `far` where the
block gives none.

A block also says what it is for. Its **role** — `station`, `siding` or
`through` — is whether a train may be sent there and how long it may then
stand: called at and left again, held as long as it likes, or never a
destination. What it **admits** is a set of train kinds. Both are advice to
the generator that invents traffic, never feasibility: a person may send any
train anywhere the steel allows, and the dispatcher checks neither
([ADR-0046](adr/0046-a-blocks-role-and-filter-are-advice-to-the-generator.md)).
A block with no role is a station, and `through` on a terminal block is a
headshunt rather than a contradiction. A block with no admits takes every
kind, and `[passenger, mixed]` takes a mixed train and refuses a freight one.
Nothing enforces admits: a request that sends a train to a block shorter
than it is already refused on length as `no_fit`, and what is left is policy
the layout permits.

**Connections** join one end (`A` or `B`) of each of one or more blocks, and
are realized by zero or more turnouts. The ways a train can traverse a
connection are its **transits** — (end, end) pairs — and often only some of
the possible ones exist:

| Blocks joined | Typical realization | Transits |
| --- | --- | --- |
| 1 | Terminal station | — |
| 2 | Track segment, possibly of length zero | `a ↔ b` |
| 3 | Turnout | Only some, e.g. `a ↔ b` and `a ↔ c` but not `b ↔ c` |

Transits are undirected, so one entry covers both directions of travel. Each
connection also declares which of its transits are **`concurrent`** — usable by
two trains at once, e.g. the two straight paths of a crossing. Everything not
declared conflicts, which is why a plain turnout declares nothing at all
([ADR-0006](adr/0006-conflicts-declared-by-inversion.md)).

> **Note** the resemblance to a graph, with connections as vertices and blocks
> as edges.

### Stock

The rolling stock traveling or parked on the tracks, in three levels
([ADR-0045](adr/0045-the-railroad-owns-cars-and-a-train-is-an-ordered-list-of-them.md)):

- A **model** is what a product is, independent of any railroad: a length, a
  **kind** — locomotive, passenger, freight, special — and the meaning of each
  numbered function.
- A **car** is one item a railroad owns: a model with zero or more fields
  overridden, and its own decoder address where it has one. A locomotive is a
  car whose model's kind says so.
- A **train** is an ordered list of cars, each coupled one way round or the
  other. Its length is the sum of its parts, its kind is derived from the cars
  it hauls, and it carries a **priority**. A train at rest covers exactly one
  block; while crossing it covers the transit and, until its tail has left,
  the block behind as well. It must fit in every block of its
  route, and it fits a block when it is no longer than the block. A route
  through a shorter block is refused. A placement is not judged on length:
  it says where a train stands, and the length is what a request is planned
  with. A railroad's settings may let a route end in or pass through a
  shorter block. Exceptions for one block or one
  request are intended and not designed. A train let into a block shorter than itself would keep whatever
  its tail has not been shown to leave, turnouts included, and what lies behind
  it could not be reached while it stands there. It is outside the deadlock
  argument until the check is extended to it.

A railroad **owns** its stock: its **roster** is the cars it has and the trains
made up from them, whether any of them is on the layout or not
([ADR-0039](adr/0039-a-train-may-be-off-the-layout.md)). That is what a run
begins from — a railroad, its roster, and a person who puts the trains on the
layout and drags them where they should go. Nothing else is needed to start
one, and a run whose trains are all still **off the layout** is the ordinary
way an evening starts rather than a failure.

A train comes onto the layout and leaves it only when a person places or
removes it and says so in the UI. No sensor reading puts a train on the layout
or takes one off.

A train may list no cars. Such a train holds a block, gets no request, and the
generator leaves it out. Cars a train leaves behind at a split are a train with
no cars, which holds their block.

## Operations

Railroad operations divide into three distinct functions, each of them an app
([ADR-0013](adr/0013-apps-are-deployment-units.md)). What follows is the whole
of them.

### Scheduling

Decides which train departs from where, to what destination, and when — as
soon as possible, or at a stated time. A stated time is read off the
railroad's **fast clock**, the scaled time a model railroad runs its
operations on and the only thing a timetable can be written against; posting
a request at its time is the scheduler's own responsibility, and nothing of
it reaches the dispatcher's contract
([ADR-0047](adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)).
The fast clock stands while track power is off and runs on from where it stood
when power is on again, so a break in operations does not make every time
that passed in it due at once. Its prototype counterpart is the timetable,
though a model railroad more often wants plausible random traffic than an
exact one. Requests arrive continually; a schedule may also be set up in
advance.

A request delivers a train out through one end of the block it stands in and
in through one of a set of arrival ends
([ADR-0007](adr/0007-requests-name-a-set-of-arrival-ends.md)). Three sources
produce them — a timetable released at its due times, a generator inventing
traffic, and a person clicking on the panel — and all three are the one
scheduler, so there is a single writer and a single minter of request ids.
The person's click reaches it as a **gesture**, which names a train and where
to put it and is not itself a request
([ADR-0036](adr/0036-the-scheduler-is-an-app-the-panel-is-a-view.md)).

A **timetable** is a railroad's named document of where its trains start and
a list of **entries** in time order. An entry is a time, a train, and either
a set of arrival ends with a **dwell** or a turn-round. It names no block the
train leaves from. A timetable repeats every `repeat`, one day unless a
person sets another, and never ends: each round runs its entries again, and a
train late at the end of one round runs late into the next
([#1345](https://github.com/rails49/control/issues/1345),
[#1363](https://github.com/rails49/control/issues/1363)).

A timetable is a recording of a person's drags. With power on and no
timetable loaded, the scheduler starts one named `untitled`: it notes the
clock's time and where each train stands, and from then on adds every drag
and every turn-round as an entry, with the fast-clock time it was made. A
person starts one under another name with power off, and switches recording
off and on. Every change is written to the store at once. Cancelling a
request leaves its entry in the timetable. Placing a train, removing one and
reordering the request list are not recorded.

A person loads a timetable with power off. The app moves a train only by a
request, so when the person asks, each train that is not in place is driven
to its start block, to arrive pointing as recorded. When the person starts
the timetable, the clock is set to its start time, and each entry goes to
the dispatcher as an
ordinary request when the clock reaches its time. A train's entries go in
order, so a train that arrives late leaves late, and a dwell is the least
time it stands before the next. A train off the layout is left out, and an
entry the dispatcher rejects does not stop the ones after it. A person's
own drag still goes to the dispatcher at once. Loading leaves recording
off ([#1353](https://github.com/rails49/control/issues/1353)).

A person stops a running timetable and starts it again. Stopped, it
releases no entry and keeps its place and its time. Asked in the break,
each train is driven to the block it stood in when the timetable was
stopped. It goes on when the person starts it, from the entry and the time
it was stopped at
([#1674](https://github.com/rails49/control/issues/1674),
[#2118](https://github.com/rails49/rails49/issues/2118)).

To invent traffic that can succeed, the scheduler has to know which trains are
idle and where they stand, so it reads the layout and follows the dispatcher's
events. It judges nothing: whether a request is possible is the dispatcher's
answer and only ever the dispatcher's
([ADR-0028](adr/0028-the-scheduler-knows-where-trains-stand.md)).

### Dispatching

Accepts requests by finding and allocating routes, deadlock-free and with high
throughput — the research core, in [DISPATCH.md](dispatcher/DISPATCH.md) and
[SAFETY.md](dispatcher/SAFETY.md). A route is chosen when the train starts
moving and never changed
([ADR-0002](adr/0002-fixed-route-per-request.md)); only the track kept for it
grows as it runs.

**Incrementally** is the point. An express running Milano to Zürich without
intermediate stops crosses many blocks, and keeping all of them for it at
departure would hold most of the railroad for one train for the whole
journey. Instead the dispatcher keeps track a little way ahead, sets the
turnouts of what it has kept, and clears the signal. As the train advances it
keeps track further ahead and opens what the train has left. A signal shows
`stop` unless a block beyond it is kept for a train, which is a consequence of
what is kept rather than a rule about signals.

A **piece** is a block or a transit. A train **covers** a piece when some part
of it is on it, a fact nobody knows directly. A piece is **kept for** a train
when no other train is told it may run onto it, and **open** when it is kept
for no train. The dispatcher keeps, for each train, the track kept for it, in
the order the train runs, and how far along it the train was told. That is the
one record of where trains are, and the dispatcher publishes it. Twenty rules
say when a piece is kept, when a train is told, what a reading shows and when
a piece opens. Track opens by rules 7, 8 and 13 and by nothing else.
[RULES.md](dispatcher/RULES.md) gives the scenario and the property that fail
without each.

Keeping track, and telling a train:

1. A piece is kept for a train only while it is open, and a transit only while
   no transit it conflicts with is kept. This holds for the train's own track
   as for another's.
2. A train is told it may run only onto track kept for it: kept before the
   telling, and the telling taken back before the piece opens.
3. A point moves only to set a transit kept for a train, and only before that
   train is told onto it.
4. A train is told into a block only while both its sensors read `clear`.
5. A train is told no move that leaves by a sensor that is `unknown` or has an
   unexplained reading.
6. The deadlock check is told every piece kept for each train.

Track given back without the train passing:

7. On a cancel or a move taken back, a piece the train was not yet told onto
   opens at once. A piece it was told onto opens only when `layout` says it
   took the move back with the train still in its block.
8. A placement keeps the named block for the train. A removal opens everything
   kept for it, and so does a placement in another block.

What the readings show:

9. An `occupied` reading shows the nose at a sensor when it is the next sensor
   ahead of where the nose was last shown, on the track kept for the train.
10. A sensor on the track the train was placed on or told onto that is
    `unknown`, or was `unknown` at some time since the nose was last shown,
    is left out of the order of rule 9. The next sensor beyond it that reads
    `occupied` shows the nose.
11. The whole train is shown beyond a sensor that reads `clear` once a reading
    has shown the nose at a sensor further on. What the sensor read before
    does not matter.
12. The whole train is shown beyond an entry sensor that reads `clear` after a
    reading showed the nose at it. No such rule holds for a far sensor.
13. When the whole train is shown beyond a sensor, every piece kept for it
    behind that sensor opens, at that reading.

A reversal and a placement:

14. A train is told to reverse only at rest, with its last request ended,
    and while no sensor on the track kept for it is `unknown`.
15. A reversal, and the first telling after a placement, void what was shown
    of the nose. The sensor behind the new tail counts as passed.
16. The sensors on the kept track that read `occupied` in an unbroken run from
    the new tail are taken as under the train. The nose is due next at the
    first sensor beyond them.

Joins, splits, a restart and disputes:

17. For a join, the train is told into the block kept for the standing train,
    and a person drives it. The block stays kept for the standing train, and
    the readings the train makes on that block's sensors are explained.
18. Where a block marked "Split" would open, it is kept for a new train
    instead.
19. A restart cancels every request by rule 7 and voids what was shown of
    every nose, as rule 15 does at a placement.
20. An `occupied` reading is explained when it shows a nose (rules 9 and 10),
    or when its sensor is one the train may be at: on track kept for that
    train, not ahead of where its nose was last shown, and not a sensor the
    whole train has been shown beyond. While what was shown of a train's nose
    is void, every `occupied` sensor on the track kept for it is explained.
    Any other reading is unexplained, and
    its block is disputed until the sensor reads `clear` or a train is placed
    in the block. A reading is judged for as long as it stands.

#### Required properties

The railroad requires that no two trains cover the same piece, and that no two
trains cover transits that conflict. The two trains of a join, in the join's
block, are the one exception. Properties 1 and 2 give it. The rules are
checked against these twelve properties
([RULES.md](dispatcher/RULES.md#property-against-check)):

1. Every piece a train covers is kept for that train. It holds from a train's
   placement to its removal, and under the three assumptions in
   [RULES.md](dispatcher/RULES.md#what-the-rules-assume). It takes the
   person's word that a placed train stands wholly in the block named: a
   placed train longer than its block is outside it. The train on a join's
   last move covers a block kept for the standing train, by design. Its known
   hole: something on the sensor a nose is due at next, and two readings no
   train made one after the other. A `clear` reading under a train opens
   the block behind by rule 11
   ([#1956](https://github.com/rails49/rails49/issues/1956)).
2. No piece is kept for two trains. No two transits that conflict are kept at
   once, for one train or for two. The one-train case is a nose meeting its
   own tail on shared points.
3. With every reading received and nothing but trains on a sensor: once the
   whole train is beyond a sensor, and that sensor is an entry sensor the nose
   has reached, or the nose has reached a sensor further on, in both cases
   since the train was placed, last told to reverse, or the dispatcher
   restarted, no piece behind that sensor is kept for the train. A split passes
   the marked block to the new train instead. A train on a join's last move is
   outside it until the join ends. A train whose nose was past the sensor it
   left by when the dispatcher restarted is outside it until a person places it
   again.
4. The guarantee [SAFETY.md](dispatcher/SAFETY.md) states.
5. No train is told it may run into a block while one of its sensors reads
   `occupied` or `unknown`, or while the block is disputed. No train is told
   a move that leaves its block by a sensor that is `unknown` or has an
   unexplained reading. For a reversing move this holds before the train is
   told to reverse, on the sensor the move leaves by. A join's last move is the exception by design. It is
   the one guard against stock the dispatcher does not know about.
6. A point on a transit kept for a train moves only to set that transit, and
   only before the train is told it may run onto it. With 1 and 2, no point
   moves under a train the dispatcher has on the railroad, its own tail
   included.
7. A signal shows better than `stop` only into a block kept for its train,
   over a transit kept for that train and set. How far ahead the aspect says
   counts only such blocks. The signal shows `stop` no later than the track it
   leads onto opens. A join's last move shows `caution` into a block kept for
   the standing train, by design.
8. With nothing but trains on a sensor, an `occupied` reading that a train on
   the railroad makes, moving as it was told, never disputes a block. An
   `occupied` reading that no train on the railroad could make disputes its
   block, until the sensor reads `clear` or a train is placed in the block. A
   reading a train could make but did not is unguarded.
9. A request ends by arrival at the first of two readings: the last block's
   entry sensor reads `clear` after the nose came in, or its far sensor reads
   `occupied`. Not before. The other ways a request ends are not arrival.
   The request of a train whose nose was past the sensor it left by at a
   restart does not end by arrival until a person places the train again.
10. A train is placed only in a block that is kept for no other train and is
    on no other train's remaining route. Sensor readings do not enter, and a
    placement in a disputed block ends the dispute. The route clause is there
    for the deadlock check.
11. [GLOSSARY.md](../GLOSSARY.md)'s **Moving**, as it stands.
12. A piece is kept for a train only while the train may be on it or has been
    told, or is about to be told, it may run onto it. On a join's last move,
    track may be kept up to the block of the join.

An **accident** is one of three things: a train is told onto a piece another
train covers or is told onto, or two trains are told onto transits that
conflict; a point moves under a train; a train is told into stock a sensor
shows, or told to back into it. Properties 1, 2, 5, 6 and 7 guard against
accidents. What a failure costs short of an accident is a **delay**: a train
that stands until a person places it again, a request that does not end, a
piece that stays kept, trains that wait on each other. Properties 3, 4, 8, 9
and 12 hold on a railroad that reports right, and a failure may break them.

Property 1 ranks above property 3: where the readings do not show the train
beyond a sensor, the track stays kept, however long. No property names a train
length. A train longer than its last block ends its request at the far sensor,
with the track behind it still kept.

How far ahead track is kept for it is what the train's signal says:

| Kept ahead | Aspect | The train |
| --- | --- | --- |
| nothing | `stop` | stands |
| one block | `caution` | enters that block and slows from its entry sensor to stop in it |
| two or more | `clear` | passes the next block at that block's passing speed |

So one block ahead is enough to move — a train can at least reach the next
block, and may have to wait there — and **two is what lets it pass**. Two is
also the most that is ever asked for: a third block ahead shows the same aspect
as the second, so it buys nothing and holds track another train may be waiting
for ([ADR-0026](adr/0026-two-blocks-ahead-is-full-speed.md)). A disputed
block does not count as kept ahead, since no train is told into it. A train
that is refused its next move shows `stop`.

Each sweep that grants serves the active trains' next moves first, then the
waiting requests in list order, then the second blocks of trains whose move
runs. A train refused its second block asks again at each sweep while its move
runs, so it is given the block at the reading that opens it. Active trains
are served by **priority**, then in the order their requests were admitted. A
second block once kept stays kept
([#2093](https://github.com/rails49/rails49/issues/2093)).

A request may name **vias**, in route order. A via is a set of block ends the
request's route goes through without the request ending there. It is not a
stop: nothing ends there, nothing is published there, and a dwell does not
apply there. A route may hold a block or a transit more than once, but not
between two consecutive points of its request: the start, each via and the
arrival.

The waiting requests are a **list** a person can see, and the dispatcher
serves them in its order: an earlier request gets the first claim, and a later
one still starts when an earlier one cannot. A new request goes in after every
request of the same or a higher **priority**, lowest number highest, and a
person may cancel or reorder any request that has not started. A train's later
request starts where its earlier one ends, so two drags send a train to a
block by way of another
([ADR-0080](adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).

The dispatcher routes only while the railroad's **power** is `on`. Power is
one switch a person sets, `on`, `draining` or `off`, and the railroad comes up
`off`. A drain stops every moving train in the next block, keeping its route,
and then cuts the supply; an emergency stop cuts it at once. Turning power on
again resumes what was granted
([ADR-0078](adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)).

A person can **split** a train and **join** two. A person marks a standing
train "Split", and where the marked block would open, it is kept for a new
train with no cars instead (rule 18). A person drops a train's marker on a
block where another train stands. The dispatcher routes the train as far as
the block before. For the last move the train is told into the block kept for
the standing train, and a person drives it with a throttle at the shunting
speed (rule 17). The block stays kept for the standing train, the readings the
train makes on that block's sensors are explained, and nothing opens during
the last move. The last move does not count as moving. The person says
"joined": a removal of the standing train and a placement of the train that
came in, in that block, in one step (rule 8). The train that came in takes the
block and the other train's cars. The block is kept for one train at all
times.

A restart cancels every request by rule 7 and voids what was shown of every
nose, as at a placement (rule 19). Track a train was told onto stays kept, the
rest of what was kept ahead opens, and the dispatcher asks `layout` to take
back each told move. A train whose kept track from before the restart does not
fit the railroad comes up with its block alone, as a placement. A train whose
nose was past the sensor it left by is for a person to place again.

### Driving

Takes the role of a locomotive engineer, one per train, performed by a person
or automatically. A driver decides one thing — whether to go or to stop — by
reading the signal it faces. It does not decide where the train goes: the
turnouts are already set when the signal clears, so the train follows the rails
it is given.

Who drives is the railroad's **driving mode**, and the railroad comes up
`manual`: people drive every train from throttles. In `automatic` the app
drives every train no throttle holds. At most one throttle holds a train, and
it drives the train at any time, granted move or not. A granted move still
ends with the train stopped in the block it enters. A train driven out of its
block shows up as a sensor reading `occupied` where no train is expected, and
that block is named for a person while the others run
([#1154](https://github.com/rails49/control/issues/1154),
[ADR-0079](adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md),
[ADR-0101](adr/0101-a-throttle-drives-at-any-time-and-a-released-train-is-layouts-to-drive.md)).

A train with no further grant runs on through the block it enters and is
stopped when the block's far sensor reads `occupied`, so it stands at its signal
with the whole block for a next grant to arrive in. The arrival is when that
reading has stood for the confirm time. A train `layout` drives is stopped at
once at the arrival, and a reading that does not stand changes nothing about
its move. A train a throttle holds is stopped at once on the far sensor's
first `occupied` report. It gets nothing back: one that was running stands
until its throttle sends `0`, and the person then drives on
([rails49/.github#88](https://github.com/rails49/.github/issues/88),
[rails49/.github#90](https://github.com/rails49/.github/issues/90)). A move
reads three sensors: the one the train leaves its block by, and the entry and
far sensors of the block it enters. When one of them goes `unknown`, a train
`layout` is driving on that move stops at once, and stands until the sensor
reports, across points if it stopped on them. No sensor that still reports ends
its move in its place. In `automatic` it is then given its speed back with no
gesture from a person. A train a throttle holds is the person's and is not
stopped for this.

A train the app drives runs at the **speed limit** where its front is. From the
entry sensor's first `occupied` report since the move was acted on, that is the
block's passing speed while the block's far signal shows `caution` or `clear`.
While it shows `stop` it is the block's stopping speed where that applies
(above), and the train's maximum speed where it does not. From the far sensor
until the next block's entry sensor reports, in the transit between the two
blocks, it is the higher of the two blocks' passing speeds, a block that gives
none counting as the train's maximum speed. No far signal changes it there, and
neither block's stopping speed enters it. So a low passing speed on both
blocks slows a train over the turnouts between them, and one on the next block
alone does not. Each is no faster than the train's maximum speed and its top
speed. An action that lowers a speed does not wait for the confirm
time. A far stop begun at the entry sensor's report goes on whatever that
sensor reads next: a short train whose tail clears it before the confirm time
still slows. Where the far signal leaves `stop` while the train is in the
block, the train goes to the passing speed from the speed it has.

The train speeds up at its locomotives' acceleration and full-power speed and
slows at their deceleration. It brakes harder only to reach creep speed in time
or to stop at the block's centre. Stopping at a far sensor, it slows at one rate
from the entry sensor's report to **creep speed** at the creep point, 30 mm and
5 % of the block's length before the sensor: the lowest rate that reaches creep
speed there, or its deceleration where the block is too short for that. It is
stopped at the arrival. In a
`centered` block a
train whose request ends there, shorter than the block, rests with its middle at
the middle of the block, from timing and the entry sensor's `clear`. A train as
long as the block or longer stops at the far sensor. So does a train whose route
goes on, in every block, whatever the block's stop position: it waits for its
way out at the far signal.
The dispatcher says with each move whether the request ends in the block it
enters.
Where a train is inside a block is counted from the speeds written since the
entry sensor's report. In a `centered` block the count where the entry
sensor's `clear` says the tail has passed it is the train's length, and the
train stops by the count from there. No sensor is added, and the far sensor
stops the train in every case.

A train a throttle holds is shown its speed limit and is not held to it. With no
further move, the far sensor stops it at once.

A train whose next move goes back out through the end it came in by must not flip
with its tail on the turnout. `layout` holds that move until the train has been
written its `0.0`, then acts on it with no wait: nothing reports that a train has stopped.
A train a throttle holds is not held, the person reversing it with the lever.

A person driving looks out of the window. An automated driver needs the aspect
of the signal its train faces, and `layout` reads it off what the dispatcher
publishes for every signalled end
([ADR-0025](adr/0025-a-signal-is-what-the-dispatcher-tells-the-driver.md)). No
app turns a grant into a speed.

Each locomotive has a **speed curve**, measured as it runs, so a speed in km/h
is the same on every one of them
([rails49/.github#90](https://github.com/rails49/.github/issues/90)).

A decoder runs straight-through: its own momentum, speed table and switched
modes are off, so it passes each fraction `layout` writes to the motor on a
straight line from stop to its top speed. control sets that top speed to a
little above the locomotive's maximum speed, from the passes ordinary running
gives, when a person asks for it in the stock view (GLOSSARY.md, **Decoder
setup**). Momentum and the speed curve stay control's
([ADR-0099](adr/0099-the-speed-table-lives-in-control.md),
[rails49/.github#116](https://github.com/rails49/.github/issues/116)).

## Approach

The app does not talk to hardware. It talks to the **layout interface**: sensor
readings come in, turnout, signal and throttle commands go out. Which hardware
sits behind it is irrelevant to this app — the interface assumes only that
individual turnouts can be aligned, individual signals lit, and individual
trains throttled.

The interface has two bindings, and they are **ranked**. A physical railroad is
the normative one: the interface is shaped by what real track, real detectors
and real locomotives can do, and where the two bindings could differ the
physical railroad decides even at cost to the simulator. The **simulator** is
the second binding. It is useful for testing and for evaluating a layout before
it is built, may grow as elaborate as those uses need, and stays confined to
its own app rather than shaping the contract
([ADR-0030](adr/0030-the-physical-railroad-is-the-normative-binding.md)).

The layout interface also owns time
([ADR-0009](adr/0009-layout-interface-owns-time.md)) and is the only part that
knows how a locomotive actually behaves: told to take a train into a block, it
is what throttles up, watches the detector and stops. Under the
simulator travel time is a pair of fixed delays of the simulator's own; on a
physical railroad transits take as long as they take
([ADR-0047](adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)).

The layout interface passes on what each sensor reads once the reading has
stood, `occupied` for the confirm time and `clear` for the clear hold, drives
trains and stops them. It keeps no record of what track is
kept for a train: that is the dispatcher's. The simulator reports sensor readings at
block ends, as the physical railroad does, and nothing else.

A railroad whose sensors are not installed or not working runs no request:
a block whose sensor does not report is out of use. A person drives each train
by throttle and throws points by hand, and nothing is kept for a train.

### What the app is assumed to be told

Everything above assumes the layout interface tells the truth: that a detector
reporting `occupied` is right, and that points told to throw have thrown.
Collision safety rests on that, since the kept track keeps two trains apart
only if the track the dispatcher thinks it set is the track that is there. A
physical railroad guarantees neither. Points fail to throw and report nothing,
so a route that failed to set looks correct
([ADR-0017](adr/0017-turnout-position-is-inferred-by-the-panel.md)). A decoder misses its
packet, a locomotive stalls, or someone lifts a train off the track by hand.
Collision safety is the property that matters when these happen, and it is the
one the current argument does not cover.

Failures come in four kinds, and what each takes out of use and what resumes
it is the org's
[OPERATING.md](../../docs/OPERATING.md):

1. **On the railroad, observed:** a failure that is seen takes only what it
   names out of use and the rest runs, except that the station's link down, or a
   trip of the last powered district, takes everything out of use.
2. **In control's own picture:** a broken rule of the dispatcher's table or a
   software bug drains the railroad, and a person turning power on
   acknowledges it.
3. **The controller silent:** when `layout`, the broker or the box stops,
   something off the box cuts track power.
4. **Not observed:** a wrong reading, a point that did not throw or a hand that
   moved a train is not guarded, and the consequences are accepted.

The fourth kind is the set assumed perfect, and that is a decision rather than
an oversight.

**The operator is assumed to leave the railroad to the app**, and that is a
decision of the same kind. The app is correct about the railroad it is told
about, and a person can change the steel without saying so. Some of that it
sees. A reading is judged for as long as it stands (rule 20). An `occupied`
reading is explained when it shows a nose (rules 9 and 10), or when its sensor
is one the train may be at: on track kept for that train, not ahead of where
its nose was last shown, and not a sensor the whole train has been shown
beyond. While what was shown of a train's nose is void, every `occupied`
sensor on the track kept for it is explained. The readings a train on a join's
last move makes on the sensors of the block it enters are explained too
(rule 17). Because a reading is judged while it stands, cars left on a sensor
after a removal dispute their block at the removal, and a reading that is
already `occupied` when the dispatcher starts, or when a sensor returns from
`unknown`, is judged as any other.

Any other reading is unexplained, and its block is **disputed** until that
sensor reads `clear` or a train is placed in the block. A disputed block is
named for a person to walk, and no train is told into it, whoever it is kept
for (rule 4). It can be a block kept for a train, and that train is told no
move that leaves by the sensor with the unexplained reading (rule 5); it may
leave by the other end. The others run
([#1154](https://github.com/rails49/control/issues/1154)). Where a train is
told into a block that becomes disputed, the move is asked back
([BUS.md](../../bus/docs/BUS.md#layout), `withdraw_wanted`). Where `layout`
takes it back with the train still in its block, the pieces the train was told
onto open, and a later telling keeps them again (rule 7). The train can lose
the track ahead to another train while it waits. So a hand over the layout
stops no train at once, bar a train whose nose comes into a block while the
hand is over that block's far sensor: `layout` stops it there, and gives it
its speed back when the sensor reads `clear`. A hand's disputes end when it
leaves. A `clear` reading never contradicts a train, since both sensors of a
block read `clear` with a train between them.

A dispute under a train that stands on the sensor whose reading is
unexplained does not end by itself: the train keeps that sensor from reading
`clear`. A person ends it by placing the train again.

Most of it it cannot see, and none of this is guarded:

- A train lifted off, or pushed off its sensor, without the UI being told. It
  stays kept for it and it is told its moves. The first sign is a train that
  does not arrive, or an `occupied` reading somewhere else.
- A train reversed on a throttle after its nose has passed a sensor and before
  its tail has. The readings are those of a short train that came in whole, so
  the dispatcher shows it in the block and opens the transit it stands on.
- Cars left between sensors.
- A train whose entry sensor goes `unknown` as the train passes it, whose far
  sensor then goes `unknown`, and whose entry sensor returns `clear` having never
  read it. It is given its speed back, and nothing but the overdue stop stops
  it: `layout` takes the far sensor's reading as out of order, the nose not
  having been seen in. The dispatcher takes it as the nose (rule 10).
- A sensor that reads `clear` between two cars of a passing train for the
  clear hold, which ends the move early. From the moment a train's nose
  reaches the point a sensor watches until its tail has left it, no `clear`
  lasts as long as the clear hold.
- A train driven from a throttle the app does not know about.
- Something on the sensor a train's nose is due at next. It reads as
  that train's nose, and can open track the train covers (rule 9). While the
  nose is due at the sensor the train leaves by, a reading on the next entry
  sensor is out of order and disputes its block.
- Something on the far sensor of the block a train's nose is in. It reads as
  the train reaching that sensor. A train with no move out of that block is
  stopped where it is by `layout`. Where the whole train is not yet in, the
  dispatcher's move ends there, and the request where that block is the last.
  Nothing opens: what the train's tail has not been shown to leave stays
  kept for it ([#1492](https://github.com/rails49/control/issues/1492)).
- An entry sensor report shorter than `layout`'s confirm time. `layout` takes
  it as the nose coming in and stops the train at the block's far sensor. The
  dispatcher, which reads only a level that has stood, takes that far sensor's
  reading as out of order: the move never ends and the block stays disputed
  until the train is placed again
  ([#1497](https://github.com/rails49/control/issues/1497)).
- An exit sensor report shorter than `layout`'s confirm time. `layout` counts
  it. The dispatcher, which reads only a level that has stood, does not: the train's
  reading at the next block's entry sensor is out of order and disputes that
  block, and the move is asked back. `layout`, which counted the train out of
  its block, does not take it back
  ([#1492](https://github.com/rails49/control/issues/1492)).
- A sensor that gives no report as a train passes it. Only the overdue stop
  stops the train
  ([#1492](https://github.com/rails49/control/issues/1492)). A missed entry
  sensor makes the far sensor's reading out of order: it stops no train and
  is no arrival, and the train runs on into a block it was not granted. A
  missed far sensor of the block a train leaves, at `layout`, makes the next
  block's entry reading out of order for `layout` too, so the train is not
  stopped at that block's far sensor.

Asking for power off with a train in hand is a user error it does not guard
(`GLOSSARY.md`, **Moving**).

What that costs is correctness, not liveness. A consumer never raises on what
it reads (bus's [BUS.md](../../bus/docs/BUS.md), rule 4) and an unexplained
reading is handled rather than
thrown, so nothing here makes the app fall over. The kept track stops
describing the steel, and collision safety is the property that rests on it.

Placing and lifting stock by hand is not the deviation. It is how stock joins
an evening and how every session starts
([ADR-0039](adr/0039-a-train-may-be-off-the-layout.md)), and it ends with a
person confirming a placement. A removal opens everything kept for the
train, and a block with a sensor that still reads `occupied` is disputed
(rules 8 and 20).
The deviation is moving a train the app believes is somewhere else, or driving
one it does not know is moving.

A person couples and uncouples at the track and tells the app. The app does
neither. A join adds the joined train's cars to the list of the train that
came in, and a split changes no list. Neither checks that a list matches the
cars on the track: a person corrects it in the stock view.

### What the system does not do

- **Prove deadlock freedom mechanically.** A written argument is the bar
  ([SAFETY.md](dispatcher/SAFETY.md#rigor)).
- **Plan for a collision.** A driver can go through a stop signal as a car can run
  a red light, and a collision can follow. The system does not model rogue
  operation and has no mechanism to prevent it. An asleep driver who does not
  stop a train causes an accident on a real railroad too.
- **Share a model catalogue between railroaders.** The catalogue is one local
  database for the installation, shared between one owner's railroads and no
  further ([#199](https://github.com/rails49/control/issues/199)).
