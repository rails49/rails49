# Dispatcher internals

How the dispatcher is built, one level beneath its footprint in
[SYSTEM.md](../SYSTEM.md#dispatcher). The dispatch model is
[DISPATCH.md](DISPATCH.md) and the avoidance layer [SAFETY.md](SAFETY.md);
terminology follows [GLOSSARY.md](../../GLOSSARY.md). The seam decision is
[ADR-0004](../adr/0004-dispatcher-returns-commands.md).

## State

Routing, queueing, keeping track and the deadlock check all sit behind the bus
footprint of [SYSTEM.md](../SYSTEM.md#dispatcher), and the dispatcher holds no
collaborators: it reads its layout and stock snapshot at startup and
thereafter only consumes and publishes events. It is five modules: the bus
code, `dispatch.py`; the rules' module, `rules.py`; and three that say which
leg a train is given, `legs.py`, `finishing.py` and `going_on.py`. Its state
is

- the list of waiting and started requests. Each `Request` whose train has
  started holds a `Spot`: where the train is on it at the end of its route so
  far;
- the finishing order, in `GoingOn` (`going_on.py`);
- `State`: the roster, the rules' table, what it last read on `layout`'s
  state topics that the table does not hold (power, `overdue`, `taken`,
  `short_blocks`, ADR-0047), and the trains a listed join names. Every other
  read goes to `State.table` and the rules' module.

`Request`, `Route` and friends are internal dataclasses, the in-memory
forms of what travels the bus as JSON. The wire vocabulary is the event
inventory; these types are private to the implementation and the tests, which
is why field-level schemas could be deferred.

## The rules' module

`rules.py` holds the track kept for each train and every rule of
[RULES.md](RULES.md), one function each, `rule_<n>_...`
([#2197](https://github.com/rails49/rails49/issues/2197)). It does no bus
work, holds no request, and imports `tc49.lib` and nothing else of the
dispatcher. The dispatcher holds the current table in `State.table`, turns
each payload into a call to one of the module's transitions, keeps the table
it returns and publishes the results. It is the only caller of the
transitions, so the module is the only code that changes the table.

### The table

`Table` is a frozen value; equal tables compare and hash equal, and the layout
it reads is left out of both. It holds:

- `chains`: for each placed train its `Chain`, the track kept for it in the
  order it runs, with the sensor behind and ahead of each piece, how many
  pieces from the tail it was placed on or told onto (`told`), the sensor its
  nose was last shown at, the request it runs (`active`) and the end it
  leaves by after its last route;
- `readings`: each sensor's last settled level;
- `unknown_sensors`: the sensors `state/unknown_sensors` lists;
- `set_transits`: the transits `state/set` lists;
- `split`: each train marked split and the block it was marked in;
- `names`: the roster's train names, which a split's new train does not take.

Which blocks are disputed is worked out from the table (`disputed`, rule 20 of
[RULES.md](RULES.md)) and stored nowhere.

### Transitions

Each transition takes a table and returns a new table and its results, in the
order they go on the bus (`in_order`). One a rule refuses returns the table as
given and one `Refused`.

| Transition | Event |
| --- | --- |
| `reading` | a sensor's settled level |
| `not_reporting` | the sensors `state/unknown_sensors` lists |
| `set_listed` | the transits `state/set` lists |
| `placing`, `removing` | a train placed in a block, or taken off the layout |
| `launching` | a request under way on its first leg |
| `extending` | more route for a request under way, whose route so far does not end where the request ends |
| `keeping` | one more piece kept for a train |
| `granting` | the train's next move told, with the moves after it kept up to where the train stands across no transit that conflicts with another |
| `reaching` | the second block kept while a move runs |
| `withdrawing` | `layout` took back the move (rule 7) |
| `cancelling` | a person's cancel (rule 7) |
| `asking_back` | a move asked back at a cancel or a restart (rules 7 and 19) |
| `turning` | a train turned in its block (rule 12) |
| `completing` | a request ended at the last block of its whole route |
| `joining`, `joined` | a join's last move told, and the join's end |
| `marking` | a split mark set or cleared |
| `restarting` | the picture of before a restart taken up |

Rule 18's split runs inside the transitions that open a marked block.

### Results

Each result is a fact, and `Dispatcher._take` publishes them in the order
returned:

| Result | The dispatcher |
| --- | --- |
| `Disputed` | publishes `state/disputed` |
| `Kept` | publishes one `track_kept` |
| `Align` | publishes `align` for the transit |
| `Told` | publishes `move_granted` and, unless at `stop`, `move` |
| `WithdrawWanted` | publishes `withdraw_wanted` |
| `Opened` | publishes one `track_opened` |
| `MoveEnded` | decides what the train's request does: it completes, ends or goes on |
| `Placed` | publishes `train_placed`, and `state/unfit` again where it named the train |
| `Removed` | publishes `train_removed` |

Before the first `Opened` of a result, `_take` publishes the `state/aspects`
row of the table returned, unless it equals the last row, so a signal shows
`stop` before the track it leads onto opens (#2194).

### Questions

The questions read the table and write nothing: `disputed`, `levels`,
`reads_occupied`, `free` (a block free of every claim, for a placement),
`moving` (whether a power cut now would strand a train), `aspects` (what
every signalled end shows, from the table, the power and the trains whose
request was last refused), `lit`, `picture` (the parts of
`state/allocation` the table owns), `told_into`, `nose_in` and `broken`
(ADR-0076).

### What left the bus code

The rules decide what the bus code used to decide for itself, and its own
state went with it (#2212):

- a cancel that waits for its move: a request is cancelled at once, and rule
  7 says what stays kept. `Request` carries no `cancelling`, `taken_back`, `last`, `cancel_reason`,
  `asked_back` or `cancelled`, and there is no `Waiting`;
- an `align` held back while its transit conflicts with one the train still
  keeps, and the `align` sent again after a withdrawal: rules 1 and 7 leave
  nothing to hold back, and the `Kept` of each telling brings its `align`;
- a route carrying a join's last move (`route_with_last`, `_announce_last`):
  the join's last transit and held block are on `Active.join`;
- a restart's occupied lists (`Adopted`, `adopted_occupied`): the picture's
  `kept` holds the track and how far it was told;
- `State`'s properties that passed reads on to the table.

## Which leg a train is given

What a leg is and when one is given is in
[DISPATCH.md](DISPATCH.md#route-selection), and what the check does in
[SAFETY.md](SAFETY.md#the-check).

### `legs.py`

The legs of one layout, a function of the layout and of the request alone.

- `stopping_places` works out the stopping places, once for a layout.
- `Terms` is what the legs of a request depend on: its vias and arrival ends,
  the train's length, the blocks closed to its kind, `short_blocks`, the
  request's id for chance, and how much further from the destination than where
  it begins a leg may end. A `Spot` is where a train is on a request: its
  terms, the end it leaves by and how many of the vias it has passed.
- `Leg` is a route from the block left to the place it ends in, with the `Spot`
  the train has there. `Legs.at` gives the legs from a `Spot`, in the order they
  are offered. `Legs` keeps what it found, without the request's id, so it does
  not grow with the number of requests.

### `standing.py`

`moves_to_stand` says how many moves ahead track is locked before the next one
is told ([DISPATCH.md](DISPATCH.md#locking)).

### `finishing.py`

`Check`, the search for a finishing order. A `Board` is what the check is told:
the pieces each train holds, and the `Spot` of each train to be brought to its
destination. `finishing` gives the kept order where it still works, and
otherwise another, for as many trains as it can. `search` gives an order for
every train on the board or none, and `giving` the order left once a train is
given a leg. The check is handed a function that says whether the time is up,
and raises `OutOfTime` once it is. It keeps the boards it found to have no order
and the searches that were cut off
([DISPATCH.md](DISPATCH.md#time-model)). What a search answers does not depend
on what is remembered.

### `going_on.py`

`GoingOn` keeps the finishing order, and the check with what it remembers. The
sweep (`Dispatcher._granting`) calls it, handing it what it may read as `Now`:

| Call | Gives |
| --- | --- |
| `keep` | nothing: at the start of the sweep, the kept order tried again. It starts the time the searches have |
| `cover` | the waiting trains the order comes to cover, each with its `Spot` |
| `offer` | the leg a train may be given, with the order it leaves; a `Refused`; or `None` where no route leads on, and the request is rejected `unreachable` |
| `give` | nothing: the order of an `Offer`, kept once the rules' module took the leg |
| `expected` | the legs the kept order has for a train, for `expected` on `state/allocation` |

It asks rules 1, 5 and 6 and writes nothing to the table. The dispatcher hands
a leg to `launching` or `extending`, and then asks `granting` or `reaching` for
the track.
