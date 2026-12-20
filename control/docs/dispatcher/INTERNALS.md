# Dispatcher internals

How the dispatcher is built, one level beneath its footprint in
[SYSTEM.md](../SYSTEM.md#dispatcher). The dispatch model is
[DISPATCH.md](DISPATCH.md) and the avoidance layer [SAFETY.md](SAFETY.md);
terminology follows [GLOSSARY.md](../../GLOSSARY.md). The seam decisions are
[ADR-0004](../adr/0004-dispatcher-returns-commands.md) and
[ADR-0005](../adr/0005-seam-at-locking-strategy.md).

## State

Routing, queueing, keeping track and the safety check all sit behind the bus
footprint of [SYSTEM.md](../SYSTEM.md#dispatcher), and the dispatcher holds no
collaborators: it reads its layout and stock snapshot at startup and
thereafter only consumes and publishes events. It is three modules: the bus
code, `dispatch.py`; the rules' module, `rules.py`; and the strategies'
module, `strategy.py`. Its state is the list of waiting and started requests,
and `State`: the roster, the rules' table, what it last read on `layout`'s
state topics that the table does not hold (power, `overdue`, `taken`,
`short_blocks`, ADR-0047), and two sets the launch and grant passes write for
the strategies. Every other read goes to
`State.table` and the rules' module.

`Request`, `Route`, `Move` and friends are internal dataclasses, the in-memory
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

Which blocks are disputed is worked out from the table (`disputed`) and stored
nowhere, so a reading is judged for as long as it stands.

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
| `launching` | a route the strategy chose, with the first move's transit and block |
| `keeping` | one more piece kept for a train |
| `granting` | the train's next move told, and what that keeps |
| `reaching` | the second block kept while a move runs |
| `withdrawing` | `layout` took back the move; the train is at rest and the track told past its block opens |
| `cancelling` | a person's cancel: the kept track not told opens, and a telling not ended is asked back |
| `asking_back` | a move asked back for a reading (#1499) |
| `turning` | a train turned in its block (rule 12) |
| `completing` | a request ended at its route's last block |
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
  7 keeps the track told until it is passed or taken back. `Request`
  carries no `cancelling`, `taken_back`, `last`, `cancel_reason`,
  `asked_back` or `cancelled`, and there is no `Waiting`;
- an `align` held back while its transit conflicts with one the train still
  keeps, and the `align` sent again after a withdrawal: rule 1 keeps no such
  transit until the other opens, and a move taken back opens what it told,
  so the next telling keeps the transit again and its `Kept` brings the
  `align`;
- a route carrying a join's last move (`route_with_last`, `_announce_last`):
  the join's last transit and held block are on `Active.join`;
- a restart's occupied lists (`Adopted`, `adopted_occupied`): the picture's
  `kept` holds the track and how far it was told;
- `State`'s properties that passed reads on to the table.

## The strategies

`strategy.py` holds the seam of
[ADR-0005](../adr/0005-seam-at-locking-strategy.md):

```python
class Strategy(Protocol):
    def launch(self, req: Request, origin: str, depart: str, state: ReadOnlyState) -> Launched | Refused | None: ...
    def grant(self, train: str, state: ReadOnlyState) -> Move | Refused: ...
    def reach_ahead(self, train: str, state: ReadOnlyState) -> list[str]: ...
```

`launch` is handed the origin and the departure end to route from rather than
reading either off the request: which end a train leaves by is the
dispatcher's answer, not the strategy's (DISPATCH.md, requests).
`Launched` carries the route, `k_tried`, and the pieces to keep first, in
the order the train crosses them; `Refused` carries the reason and one
`{resource, holder}` obstacle per blocked candidate, the payload of
`grant_refused`. `None` from `launch` means no candidate route exists (the
request is rejected `unreachable`). `reach_ahead` answers, for a train told
into a block, the transit and block to keep past it, or `[]`. A strategy asks rules 1 and 4 for each piece it asks for and
rule 5 for the sensor a train leaves by, and tells the deadlock check what
rule 6 says. It writes nothing: it is handed a `ReadOnlyState` and returns
what to ask the rules' module for, which the dispatcher hands to
`launching`, `keeping`, `granting` or `reaching`.

Two adapters, both real from day one:

- **`FullRoute`** — the baseline. `launch` keeps every block and transit of
  the route or refuses; `grant` walks the route kept, asking only that the
  block it moves into reads `clear` (rule 4); `reach_ahead` returns `[]`.
  Trivially deadlock-free, low throughput, and the yardstick for makespan.
- **`Incremental`** — `launch` tries up to `k` candidate routes and takes the
  first whose post-launch state is safe; `grant` gates the next
  transit-plus-block on the same check, and `reach_ahead` the one after it.

`Strategy`, `FullRoute` and `Incremental` are the dispatcher's public
names alongside `Dispatcher` itself, because the strategy is chosen by
whoever assembles the run.

`safe()` is a plain function in `safety.py`, not a protocol. The polynomial
fallback of [SAFETY.md](SAFETY.md) would be a second function and a parameter
if anyone ever wants it. See
[ADR-0005](../adr/0005-seam-at-locking-strategy.md) for why the seam is here
and not there.
