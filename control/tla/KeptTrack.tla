----------------------------- MODULE KeptTrack -----------------------------
(* What track is kept for a train and when it opens, on a straight line of
   blocks and transits. The words are those of RULES.md: a train COVERS a
   piece, a piece is KEPT FOR a train, a piece is OPEN, and only a sensor
   reading is OCCUPIED.

   The world moves trains over cells. The dispatcher sees only the sensor
   readings and what it told each train. Rule numbers are those of
   control/docs/dispatcher/RULES.md, property numbers those of
   control/docs/GOALS.md. The properties at the end compare the two. *)
EXTENDS Integers, FiniteSets

CONSTANTS
  Blocks,           \* how many blocks the line has
  BlockCells,       \* cells in a block; its first and last cell hold its sensors
  TransitCells,     \* cells in a transit
  Trains,
  Lengths,          \* the train lengths tried, in cells
  MaxStray,         \* things that are no train, on sensors, at one time
  Strays,           \* where a stray may stand: "behind": not on the sensor a nose is
                    \* due at next.  "far": there too, if it is a far sensor.
                    \* "any": on any sensor
  Reversals,        \* TRUE: a train may be told to reverse
  InOrder,          \* rule 9, FALSE deletes it
  FarShowsNothing,  \* rule 12, second sentence, FALSE adds a far sensor's own clear
  ReversalVoids,    \* rule 15, FALSE deletes it
  ReversalMode,     \* "run": rule 16. "strict" deletes it: nothing counts as passed.
                    \* "all": every kept sensor counts as passed
  TailRule,         \* rule 11, FALSE deletes it
  OwnClear,         \* rule 12, FALSE deletes it
  Opens,            \* rule 13, FALSE deletes it
  RestOnly,         \* rule 14, FALSE deletes it
  ReverseKnown,     \* rule 14, its clause on an unknown sensor, FALSE deletes it
  OnlyOpen,         \* rule 1, FALSE deletes it
  BothClear,        \* rule 4, FALSE deletes it
  LeaveKnown,       \* rule 5 for a sensor that is unknown, FALSE deletes it
  LeaveExplained,   \* rule 5 for a sensor with an unexplained reading, FALSE deletes it
  ReverseExplained, \* rule 5 asked before a reversal, FALSE deletes it
  DeadEntry,        \* rule 10, FALSE deletes it
  CancelOpens,      \* rule 7, first sentence, FALSE deletes it
  TakeBackOnly,     \* rule 7, second sentence, FALSE deletes it
  Cancels,          \* TRUE: a request may be cancelled
  GivesBack,        \* rule 8, FALSE deletes it but for the keeping of the named block
  JoinKeeps,        \* rule 8, its sentence on a join's last move, FALSE deletes it
  Placements,       \* TRUE: a train may be removed and placed
  JoinRemovals,     \* TRUE: a train of a join may be removed on the join's last
                    \* move, and the joining train placed after the standing train
  MaxPuts,          \* how many times a stray is put on in a run
  MaxUnknown,       \* how many times a sensor goes unknown in a run
  MaxHoles,         \* how many times a sensor reads clear under a train in a run
  Explains,         \* rule 20, FALSE deletes it: no reading is unexplained
  PlaceBeyond,      \* TRUE: a train may be placed with its nose beyond the sensor
                    \* it leaves by
  MaxRestarts,      \* how many times the dispatcher restarts in a run
  RestartKeeps,     \* rule 19, FALSE deletes it: each train comes up in the block
                    \* its nose was last shown in, as a placement there
  Joins,            \* TRUE: a train may join a train that stands in the next block
  JoinRule,         \* rule 17, FALSE deletes it
  Splits,           \* TRUE: a train may leave cars in a block marked "Split"
  SplitRule,        \* rule 18, FALSE deletes it
  Spare,            \* the trains not on the railroad at the start: the cars of a split
  CheckEight        \* FALSE leaves property 8 out of the check of a case

VARIABLES
  \* the world
  len, nose, dir,   \* each train's length, the cell of its nose, +1 or -1
  limit,            \* the cell a train may run its nose to
  dim,              \* a far sensor that reads clear under a stopped nose, or 0
  stray,            \* the sensors something that is no train stands on
  puts,             \* how many times a stray was put on
  turnedAt,         \* the cell of the nose just after its last reversal or placement, or 0
  on,               \* each train is on the railroad: placed and not removed since
  dead,             \* the sensors that report nothing: they read unknown
  fails,            \* how many times a sensor went unknown
  hole,             \* a sensor that reads clear under a train, or 0
  holes,            \* how many times a sensor read clear under a train
  outside,          \* each train stands outside the person's word: placed with its
                    \* nose beyond the sensor it leaves by, and not placed again since
  left,             \* the cars of each spare train stand on the railroad, and the
                    \* dispatcher does not know them as a train
  restarts,         \* how many times the dispatcher restarted
  pastLeft,         \* each train's nose was past the sensor it left by when the
                    \* dispatcher restarted, and a person has not placed it again
  \* the dispatcher
  read,             \* each sensor's reading as last received
  kept,             \* the pieces kept for each train
  goal,             \* the last block each train was told it may enter
  reached,          \* the last sensor the readings showed each train's nose at
  turned,           \* told to reverse and not yet told a move since
  under,            \* the sensors taken as under the train at its last reversal
  req,              \* each train's request: "none", "running", "arrived", "cancelled"
  dest,             \* the last block of each train's request
  origin,           \* the block each train's request started from
  unk,              \* the sensors that read unknown at some time since each
                    \* train's nose was last shown
  void,             \* nothing was shown of each train's nose since its last
                    \* reversal or placement
  past,             \* the sensors on each train's kept track that the whole
                    \* train was shown beyond, and that read other than clear
                    \* since. One that reads clear is in Shown.
  strayRead,        \* the sensors whose occupied reading, as last received,
                    \* came with a stray on them. No rule reads it: property 8 does.
  joinWith,         \* the standing train each train joins on a join's last move,
                    \* as a set of none or one
  split,            \* the block marked "Split" for each train, a set of none or one
  heir              \* the train the cars left in that block become

world      == <<len, nose, dir, limit, dim, stray, puts, turnedAt, on, dead, fails, hole, holes>>
dispatcher == <<read, kept, goal, reached, turned, under, req, dest, origin, unk, void, past, strayRead>>
others     == <<outside, left, restarts, joinWith, split, heir, pastLeft>>
vars       == <<world, dispatcher, others>>

----------------------------------------------------------------------------
(* The track. Pieces are numbered along the line: odd is a block, even is a
   transit. A sensor is a cell at each end of a block. *)

Period    == BlockCells + TransitCells
Cells     == 1..(Blocks * Period - TransitCells)
Pieces    == 1..(2 * Blocks - 1)
IsBlock(p) == p % 2 = 1
Lo(p)     == IF IsBlock(p) THEN ((p - 1) \div 2) * Period + 1
                           ELSE (p \div 2 - 1) * Period + BlockCells + 1
Hi(p)     == Lo(p) + (IF IsBlock(p) THEN BlockCells ELSE TransitCells) - 1
CellsOf(p) == Lo(p)..Hi(p)
PieceOf(c) == CHOOSE p \in Pieces : c \in CellsOf(p)
Sensors   == {Lo(p) : p \in {q \in Pieces : IsBlock(q)}}
               \cup {Hi(p) : p \in {q \in Pieces : IsBlock(q)}}

\* For a train going the way d: the sensor of block b it reaches first, and last.
Entry(b, d) == IF d = 1 THEN Lo(b) ELSE Hi(b)
Far(b, d)   == IF d = 1 THEN Hi(b) ELSE Lo(b)
IsEntry(s, d) == s = Entry(PieceOf(s), d)
\* A train going the way d reaches cell x before cell y.
Before(x, y, d) == d * x < d * y
\* Piece p lies wholly at or behind sensor s.
Behind(p, s, d) == \A c \in CellsOf(p) : d * c <= d * s

----------------------------------------------------------------------------
(* The world. *)

Rear(t)      == nose[t] - dir[t] * (len[t] - 1)
Lowest(t)    == IF nose[t] <= Rear(t) THEN nose[t] ELSE Rear(t)
Highest(t)   == IF nose[t] <= Rear(t) THEN Rear(t) ELSE nose[t]
Span(t)      == Lowest(t)..Highest(t)
Body(t)      == IF on[t] THEN Span(t) ELSE {}
\* What stands on the rails: a train, or the cars of a split the dispatcher
\* does not know yet.
Stock(t)     == IF on[t] \/ left[t] THEN Span(t) ELSE {}
Covers(t, p) == CellsOf(p) \cap Body(t) # {}

\* A sensor reads occupied from the moment a nose reaches it until the tail
\* has left it, or while a stray stands on it. A sensor that reports nothing
\* reads unknown. The third assumption fails where a sensor reads clear under
\* a train.
Level(s) == IF s \in dead THEN "unknown"
            ELSE IF s \in stray \/ \E t \in Trains : s \in Body(t) /\ s # dim[t] /\ s # hole
            THEN "occupied" ELSE "clear"

\* The dispatcher has received every change.
Synced == \A s \in Sensors : read[s] = Level(s)

\* On a join's last move a person drives the train up to the standing train.
JoinEnd(t) == LET u == CHOOSE u \in joinWith[t] : TRUE IN
  (IF dir[t] = 1 THEN Lowest(u) ELSE Highest(u)) - dir[t]
Bound(t) == IF joinWith[t] # {} THEN JoinEnd(t) ELSE limit[t]

\* A train moves one cell, only the way it was told, and stops in the block
\* it was told it may enter.
Move(t) ==
  /\ on[t]
  /\ Synced
  /\ nose[t] # Bound(t)
  /\ dim[t] # nose[t]
  /\ nose' = [nose EXCEPT ![t] = @ + dir[t]]
  /\ dim' = [dim EXCEPT ![t] = 0]
  /\ UNCHANGED <<len, dir, limit, stray, puts, turnedAt, on, dead, fails, hole, holes, dispatcher, others>>

\* A train is stopped at a far sensor on purpose, so that sensor can read
\* clear again with the train still behind it.
Settle(t) ==
  /\ on[t]
  /\ Synced
  /\ nose[t] = limit[t]
  /\ dim[t] = 0
  /\ IsBlock(PieceOf(nose[t]))
  /\ nose[t] = Far(PieceOf(nose[t]), dir[t])
  /\ dim' = [dim EXCEPT ![t] = nose[t]]
  /\ UNCHANGED <<len, nose, dir, limit, stray, puts, turnedAt, on, dead, fails, hole, holes, dispatcher, others>>

\* The sensor reads occupied again. A train that goes on passes over it. A
\* train reversed since it stopped does not go on over it.
Wake(t) ==
  /\ Synced
  /\ dim[t] # 0
  /\ dim[t] = Far(PieceOf(dim[t]), dir[t])
  /\ dim' = [dim EXCEPT ![t] = 0]
  /\ UNCHANGED <<len, nose, dir, limit, stray, puts, turnedAt, on, dead, fails, hole, holes, dispatcher, others>>

\* Rule 10. A sensor on the track the train was placed on or told onto that
\* reads unknown, or read unknown at some time since the nose was last shown,
\* is left out of the order of rule 9. The next sensor beyond it that reads
\* occupied shows the nose.
OnTold(t, c) == PieceOf(c) \in kept[t] /\ ~Before(Far(goal[t], dir[t]), c, dir[t])
Out(t, c, rd) == DeadEntry /\ OnTold(t, c) /\ (rd[c] = "unknown" \/ c \in unk[t])

\* The sensor a nose is due at next, in the order of rule 9 with rule 10.
\* Something on it is the known hole of property 1.
DueNext(s, t) ==
  /\ Before(nose[t], s, dir[t])
  /\ \A c \in Sensors : Before(nose[t], c, dir[t]) /\ Before(c, s, dir[t]) => Out(t, c, read)
Allowed(s) ==
  \/ Strays = "any"
  \/ \A t \in Trains : on[t] /\ DueNext(s, t) => Strays = "far" /\ ~IsEntry(s, dir[t])

PutOn(s) ==
  /\ Synced
  /\ s \notin stray
  /\ Cardinality(stray) < MaxStray
  /\ Allowed(s)
  /\ puts < MaxPuts
  /\ puts' = puts + 1
  /\ stray' = stray \cup {s}
  /\ UNCHANGED <<len, nose, dir, limit, dim, turnedAt, on, dead, fails, hole, holes, dispatcher, others>>

TakeOff(s) ==
  /\ Synced
  /\ s \in stray
  /\ stray' = stray \ {s}
  /\ UNCHANGED <<len, nose, dir, limit, dim, puts, turnedAt, on, dead, fails, hole, holes, dispatcher, others>>

\* A sensor stops reporting, and reports again.
Fail(s) ==
  /\ Synced
  /\ s \notin dead
  /\ fails < MaxUnknown
  /\ dead' = dead \cup {s}
  /\ fails' = fails + 1
  /\ UNCHANGED <<len, nose, dir, limit, dim, stray, puts, turnedAt, on, hole, holes, dispatcher, others>>

Report(s) ==
  /\ Synced
  /\ s \in dead
  /\ dead' = dead \ {s}
  /\ UNCHANGED <<len, nose, dir, limit, dim, stray, puts, turnedAt, on, fails, hole, holes, dispatcher, others>>

\* A sensor under a train reads clear, and occupied again.
Gap(s) ==
  /\ Synced
  /\ hole = 0
  /\ holes < MaxHoles
  /\ \E t \in Trains : s \in Body(t)
  /\ hole' = s
  /\ holes' = holes + 1
  /\ UNCHANGED <<len, nose, dir, limit, dim, stray, puts, turnedAt, on, dead, fails, dispatcher, others>>

Close ==
  /\ Synced
  /\ hole # 0
  /\ hole' = 0
  /\ UNCHANGED <<len, nose, dir, limit, dim, stray, puts, turnedAt, on, dead, fails, holes, dispatcher, others>>

----------------------------------------------------------------------------
(* The dispatcher: what the readings show. *)

SensorsOf(P) == {s \in Sensors : PieceOf(s) \in P}
ListSensors(t) == SensorsOf(kept[t])
\* The piece on the other side of a sensor from its block.
Adj(s) == IF s = Lo(PieceOf(s)) THEN PieceOf(s) - 1 ELSE PieceOf(s) + 1

\* Rule 9. An occupied reading shows the nose at a sensor only if it is one
\* the train can make next: the first sensor ahead of where its nose was last
\* shown that did not already read occupied. Rule 10 leaves sensors out of
\* that order. Rule 16: the nose is due next beyond the sensors taken as under
\* the train.
Due(t, s, rd) ==
  /\ s \in ListSensors(t)
  /\ Before(reached[t], s, dir[t])
  /\ s \notin under[t]
  /\ InOrder => \A c \in ListSensors(t) :
       Before(reached[t], c, dir[t]) /\ Before(c, s, dir[t]) =>
         (rd[c] = "occupied" \/ c \in under[t] \/ Out(t, c, rd))

\* The whole train is shown beyond a sensor when that sensor reads clear and
\* the nose was shown at a sensor further on, or at this one where it is an
\* entry sensor: rules 11 and 12. A far sensor's own clear shows nothing: a
\* train is stopped there on purpose.
Shown(t, rd, at, d) ==
  {s \in ListSensors(t) :
     /\ rd[s] = "clear"
     /\ \/ TailRule /\ Before(s, at, d)
        \/ s = at /\ ((OwnClear /\ IsEntry(s, d)) \/ ~FarShowsNothing)}

\* The pieces kept for a train that lie behind a sensor the whole train is
\* shown beyond: rule 13.
Opened(t, rd, at, d) ==
  {p \in kept[t] : Opens /\ \E s \in Shown(t, rd, at, d) : Behind(p, s, d)}

\* Rule 20. An occupied reading is explained when it shows a nose, or when its
\* sensor is one the train may be at: on track kept for it, not ahead of where
\* its nose was last shown, and not a sensor the whole train has been shown
\* beyond. While what was shown of a train's nose is void, every occupied
\* sensor on the track kept for it is explained. A reading that shows a nose
\* is at the sensor the nose was last shown at. After a reversal or a
\* placement nothing was shown of the nose, so no sensor on the kept track is
\* ahead of it. Any other reading is unexplained, and its block is disputed. A
\* reading is judged for as long as it stands: nothing records what explained
\* it.
MayBeAt(t, s) ==
  /\ on[t]
  /\ s \in ListSensors(t)
  /\ void[t] \/ ~Before(reached[t], s, dir[t])
  /\ void[t] \/ s \notin past[t]
\* Rule 17. On a join's last move, the readings the train makes on the
\* sensors of the block it joins in are explained.
JoinBlock(t) == goal[t] + 2 * dir[t]
JoinAt(t, s) == JoinRule /\ joinWith[t] # {} /\ PieceOf(s) = JoinBlock(t)
Unexplained(s) ==
  Explains /\ read[s] = "occupied" /\ ~\E t \in Trains : MayBeAt(t, s) \/ JoinAt(t, s)
Disputed(b) == \E s \in {Lo(b), Hi(b)} : Unexplained(s)

----------------------------------------------------------------------------
(* The dispatcher: what it does. *)

\* A train on a join's last move, or the train it joins.
InJoin(t) == joinWith[t] # {} \/ \E u \in Trains : t \in joinWith[u]

\* A request ends by arrival when the readings show the nose at the far sensor
\* of its last block, or show the whole train beyond that block's entry sensor.
Arrives(t, rd, at) ==
  LET D == dest[t]  d == dir[t] IN
  /\ req[t] = "running"
  /\ \/ at = Far(D, d)
     \/ at = Entry(D, d) /\ rd[Entry(D, d)] = "clear"

\* A reading arrives. It may show a nose, and track opens at that reading.
\* Rule 18: where the block marked "Split" would open, it is kept for the new
\* train instead, as a placement there. With rule 18 deleted, it opens and the
\* cars stand in it unknown.
Deliver(s) ==
  /\ read[s] # Level(s)
  /\ LET rd  == [read EXCEPT ![s] = Level(s)]
         occ == Level(s) = "occupied"
         at  == [t \in Trains |->
                   IF occ /\ Due(t, s, rd) THEN s ELSE reached[t]]
         passes == {t \in Trains : \E b \in split[t] : b \in Opened(t, rd, at[t], dir[t])}
         new == IF SplitRule THEN UNION {heir[t] : t \in passes} ELSE {}
         Mark(c) == CHOOSE b \in UNION {split[t] : t \in {u \in passes : c \in heir[u]}} : TRUE
     IN /\ read' = rd
        /\ reached' = [t \in Trains |-> IF t \in new THEN Entry(Mark(t), dir[t]) ELSE at[t]]
        /\ under' = [t \in Trains |->
                      IF t \in new THEN {c \in {Far(Mark(t), dir[t])} : rd[c] = "occupied"}
                      ELSE IF at[t] # reached[t] THEN {} ELSE under[t]]
        /\ kept' = [t \in Trains |->
                     IF t \in new THEN {Mark(t)} ELSE kept[t] \ Opened(t, rd, at[t], dir[t])]
        /\ goal' = [t \in Trains |-> IF t \in new THEN Mark(t) ELSE goal[t]]
        /\ on' = [t \in Trains |-> on[t] \/ t \in new]
        /\ left' = [t \in Trains |-> left[t] /\ t \notin new]
        /\ turnedAt' = [t \in Trains |-> IF t \in new THEN nose[t] ELSE turnedAt[t]]
        /\ split' = [t \in Trains |-> IF t \in passes THEN {} ELSE split[t]]
        /\ heir' = [t \in Trains |-> IF t \in passes THEN {} ELSE heir[t]]
        /\ req' = [t \in Trains |-> IF Arrives(t, rd, at[t]) THEN "arrived" ELSE req[t]]
        /\ unk' = [t \in Trains |->
                    IF at[t] # reached[t] \/ t \in new THEN {c \in Sensors : rd[c] = "unknown"}
                    ELSE IF Level(s) = "unknown" THEN unk[t] \cup {s} ELSE unk[t]]
        /\ void' = [t \in Trains |->
                     IF t \in new THEN TRUE ELSE IF at[t] # reached[t] THEN FALSE ELSE void[t]]
        /\ past' = [t \in Trains |->
                     (IF Level(s) = "clear" THEN past[t] \ {s}
                      ELSE IF s \in Shown(t, read, reached[t], dir[t]) THEN past[t] \cup {s}
                      ELSE past[t])
                       \cap SensorsOf(kept[t] \ Opened(t, rd, at[t], dir[t]))]
        /\ strayRead' = IF occ /\ s \in stray THEN strayRead \cup {s} ELSE strayRead \ {s}
  /\ UNCHANGED <<len, nose, dir, limit, dim, stray, puts, dead, fails, hole, holes,
                 outside, restarts, turned, dest, origin, joinWith, pastLeft>>

\* A request is made: the train is to run on to a block ahead of the last
\* block it was told it may enter.
Ask(t) ==
  /\ on[t]
  /\ ~InJoin(t)
  /\ req[t] # "running"
  /\ \E D \in Pieces :
       /\ IsBlock(D)
       /\ dir[t] * D > dir[t] * goal[t]
       /\ dest' = [dest EXCEPT ![t] = D]
  /\ req' = [req EXCEPT ![t] = "running"]
  /\ origin' = [origin EXCEPT ![t] = goal[t]]
  /\ UNCHANGED <<world, read, kept, goal, reached, turned, under, unk, void, past, strayRead, others>>

\* The last block kept for a train, the way it runs.
Ahead(t) == CHOOSE p \in kept[t] :
  IsBlock(p) /\ \A q \in kept[t] : IsBlock(q) => dir[t] * q <= dir[t] * p

\* The next transit T and the next block Y beyond the last block kept for a
\* train are kept for it, up to the last block of its request. Rule 1: only
\* while both are kept for no other train.
Keep(t) ==
  LET A == Ahead(t)  T == A + dir[t]  Y == A + 2 * dir[t] IN
  /\ req[t] = "running" /\ A # dest[t]
  /\ OnlyOpen => \A u \in Trains \ {t} : T \notin kept[u] /\ Y \notin kept[u]
  /\ kept' = [kept EXCEPT ![t] = @ \cup {T, Y}]
  /\ UNCHANGED <<world, read, goal, reached, turned, under, req, dest, origin, unk, void, past, strayRead, others>>

\* A train is told it may run over the next transit into the next block Y,
\* both kept for it. Rule 4: only while both sensors of Y read clear. Rule 5:
\* not by a sensor that reads unknown or has an unexplained reading.
Tell(t) ==
  LET d == dir[t]  Y == goal[t] + 2 * dir[t] IN
  /\ req[t] = "running" /\ goal[t] # Ahead(t)
  /\ BothClear => read[Entry(Y, d)] = "clear" /\ read[Far(Y, d)] = "clear"
  /\ LeaveKnown => read[Far(goal[t], d)] # "unknown"
  /\ LeaveExplained => ~Unexplained(Far(goal[t], d))
  /\ goal' = [goal EXCEPT ![t] = Y]
  /\ turned' = [turned EXCEPT ![t] = FALSE]
  /\ limit' = [limit EXCEPT ![t] = Far(Y, d)]
  /\ UNCHANGED <<len, nose, dir, dim, stray, puts, turnedAt, on, dead, fails, hole, holes, read, kept, reached, under, req, dest, origin, unk, void, past, strayRead, others>>

\* Rule 7. A request is cancelled. A piece the train was not yet told onto
\* opens at once. The dispatcher asks the move back. layout takes it back only
\* with the train still in its block B: it stops the train there and says so,
\* and then a piece the train was told onto beyond B opens. Otherwise the move
\* goes on.
\* With the second sentence deleted, the pieces the request told it onto,
\* beyond the block it started from, open at the cancel, whatever layout does.
Cancel(t) ==
  LET d == dir[t]  B == PieceOf(nose[t])  back == IsBlock(B)
      Beyond(x) == {p \in kept[t] : \A c \in CellsOf(p) : Before(x, c, d)}
      untold == Beyond(Far(goal[t], d))
      told == IF TakeBackOnly
              THEN IF back THEN Beyond(Far(B, d)) ELSE {}
              ELSE Beyond(Far(origin[t], d)) \ untold
  IN
  /\ Cancels
  /\ Synced
  /\ req[t] = "running"
  /\ req' = [req EXCEPT ![t] = "cancelled"]
  /\ kept' = [kept EXCEPT ![t] = @ \ ((IF CancelOpens THEN untold ELSE {}) \cup told)]
  /\ IF back
     THEN /\ limit' = [limit EXCEPT ![t] = nose[t]]
          /\ goal' = [goal EXCEPT ![t] = B]
     ELSE UNCHANGED <<limit, goal>>
  /\ UNCHANGED <<len, nose, dir, dim, stray, puts, turnedAt, on, dead, fails, hole, holes, read, reached, turned, under, dest, origin, unk, void, past, strayRead, others>>

\* Rule 14. A train is told to reverse only at rest, with its last request
\* ended: its nose was shown at the far sensor of its last block, or its tail
\* was shown in. And only while no sensor on the track kept for it is unknown.
\* Rule 5, asked before the reversal: not while the sensor it is next told out
\* by, the new way, has an unexplained reading.
\* Rules 15 and 16. What the readings showed about its nose no longer counts. The old
\* tail is the new nose, and every piece kept for it stays kept, but one the
\* readings now show the whole train beyond.
Reverse(t) ==
  LET d == dir[t]  G == goal[t]
      \* The train is next told from the first block of its kept track, the new way.
      first == CHOOSE p \in kept[t] :
        IsBlock(p) /\ \A q \in kept[t] : IsBlock(q) => d * p <= d * q
  IN
  /\ Reversals
  /\ on[t]
  /\ ~InJoin(t)
  /\ Synced
  /\ \/ /\ req[t] # "running"
        /\ \/ reached[t] = Far(G, d)
           \/ reached[t] = Entry(G, d) /\ read[Entry(G, d)] = "clear"
           \/ turned[t]
     \/ ~RestOnly
  /\ ReverseKnown => \A c \in ListSensors(t) : read[c] # "unknown"
  /\ ReverseExplained => ~Unexplained(Far(first, -d))
  /\ turned' = [turned EXCEPT ![t] = TRUE]
  /\ req' = [req EXCEPT ![t] = "none"]
  /\ unk' = [unk EXCEPT ![t] = {c \in Sensors : read[c] = "unknown"}]
  /\ goal' = [goal EXCEPT ![t] = first]
  /\ dir' = [dir EXCEPT ![t] = -d]
  /\ nose' = [nose EXCEPT ![t] = Rear(t)]
  /\ limit' = [limit EXCEPT ![t] = Rear(t)]
  /\ turnedAt' = [turnedAt EXCEPT ![t] = Rear(t)]
  /\ LET at == IF ReversalVoids THEN Far(G, d) ELSE reached[t] IN
       /\ reached' = [reached EXCEPT ![t] = at]
       /\ under' = [under EXCEPT ![t] =
            CASE ReversalMode = "strict" -> {}
              [] ReversalMode = "all" -> ListSensors(t)
              [] OTHER ->
                {s \in ListSensors(t) : Before(at, s, -d) /\ \A c \in ListSensors(t) :
                   (Before(at, c, -d) /\ ~Before(s, c, -d)) =>
                     read[c] = "occupied"}]
       /\ kept' = [kept EXCEPT ![t] = @ \ Opened(t, read, at, -d)]
       /\ past' = [past EXCEPT ![t] = {}]
  /\ void' = [void EXCEPT ![t] = IF ReversalVoids THEN TRUE ELSE @]
  /\ UNCHANGED <<len, dim, stray, puts, on, dead, fails, hole, holes, read, dest, origin, strayRead, others>>

\* Rule 8. A person removes a train: everything kept for it opens. The
\* standing train of a join's last move may be removed: the block the
\* joining train was told into stays kept, for the joining train. Its join
\* is cancelled: no "joined" follows, its readings on that block stay
\* explained, and a person places it or removes it. The joining train may
\* be removed too, and its join ends with it.
\* With the sentence on a join's last move deleted, that block opens.
Gone(t) == \E u \in joinWith[t] : ~on[u]
Remove(t) ==
  LET joining == {w \in Trains : t \in joinWith[w]} IN
  /\ Placements \/ (JoinRemovals /\ InJoin(t))
  /\ Synced
  /\ on[t]
  /\ outside' = [outside EXCEPT ![t] = FALSE]
  /\ pastLeft' = [pastLeft EXCEPT ![t] = FALSE]
  /\ req[t] # "running"
  /\ on' = [on EXCEPT ![t] = FALSE]
  /\ dim' = [dim EXCEPT ![t] = 0]
  /\ kept' = [w \in Trains |->
                IF w = t THEN (IF GivesBack THEN {} ELSE kept[t])
                ELSE IF w \in joining /\ JoinKeeps THEN kept[w] \cup {JoinBlock(w)}
                ELSE kept[w]]
  /\ req' = [req EXCEPT ![t] = "none"]
  /\ joinWith' = [joinWith EXCEPT ![t] = {}]
  /\ UNCHANGED <<len, nose, dir, limit, stray, puts, turnedAt, dead, fails, hole, holes,
                 read, goal, reached, turned, under, dest, origin, unk, void, past, strayRead,
                 left, restarts, split, heir>>

\* Rule 8. A person places a train wholly in block b, which is kept for no
\* other train, facing either way. The placement keeps b for it and opens the
\* rest. Rule 15: what was shown of the nose no longer counts, and the sensor
\* behind the train counts as passed. Rule 16: the sensor it leaves by counts
\* as under the train if it reads occupied. The person puts the train down
\* before the word, so the readings of b's sensors come first.
\* With PlaceBeyond, the train's nose may stand beyond the sensor it leaves by,
\* as far as the next block's entry sensor. The train then stands outside the
\* person's word. A train whose join was cancelled by the removal of the
\* standing train is placed, and its join ends.
Place(t, b) ==
  /\ Placements \/ (JoinRemovals /\ Gone(t))
  /\ Synced
  /\ ~InJoin(t) \/ Gone(t)
  /\ IsBlock(b)
  /\ req[t] # "running"
  /\ \A u \in Trains \ {t} : b \notin kept[u]
  /\ on' = [on EXCEPT ![t] = TRUE]
  /\ dim' = [dim EXCEPT ![t] = 0]
  /\ UNCHANGED <<len, stray, puts, dead, fails, hole, holes>>
  /\ \E d \in {-1, 1}, n \in Cells :
       /\ n - d * (len[t] - 1) \in CellsOf(b)
       /\ \/ n \in CellsOf(b)
          \/ PlaceBeyond /\ Before(Far(b, d), n, d) /\ ~Before(Entry(b + 2 * d, d), n, d)
       /\ outside' = [outside EXCEPT ![t] = n \notin CellsOf(b)]
       /\ nose' = [nose EXCEPT ![t] = n]
       /\ dir' = [dir EXCEPT ![t] = d]
       /\ limit' = [limit EXCEPT ![t] = n]
       /\ turnedAt' = [turnedAt EXCEPT ![t] = n]
       /\ read' = [s \in Sensors |-> IF PieceOf(s) = b THEN Level(s)' ELSE read[s]]
       /\ reached' = [reached EXCEPT ![t] = Entry(b, d)]
       /\ under' = [under EXCEPT ![t] = {s \in {Far(b, d)} : read'[s] = "occupied"}]
  /\ kept' = [kept EXCEPT ![t] = IF GivesBack THEN {b} ELSE @ \cup {b}]
  /\ goal' = [goal EXCEPT ![t] = b]
  /\ turned' = [turned EXCEPT ![t] = FALSE]
  /\ req' = [req EXCEPT ![t] = "none"]
  /\ unk' = [unk EXCEPT ![t] = {c \in Sensors : read[c] = "unknown"}]
  /\ void' = [void EXCEPT ![t] = TRUE]
  /\ past' = [past EXCEPT ![t] = {}]
  /\ pastLeft' = [pastLeft EXCEPT ![t] = FALSE]
  /\ joinWith' = [joinWith EXCEPT ![t] = {}]
  /\ UNCHANGED <<dest, origin, strayRead, left, restarts, split, heir>>


\* Rule 17. A train t at rest in block X joins a train u that stands in the
\* next block Y, kept for u. The transit T between them is kept for t, by
\* rule 1 only while it is kept for no other train. t is told into Y, and a
\* person drives it up to u. Y stays kept for u. Rule 5 holds.
\* The join's last move is no part of t's last request.
\* With rule 17 deleted, t is not told, and the person drives it in over T
\* kept for no train.
JoinTell(t, u) ==
  LET d == dir[t]  X == goal[t]  T == X + d  Y == X + 2 * d
      near == IF d = 1 THEN Lowest(u) ELSE Highest(u)
  IN
  /\ Joins
  /\ Synced
  /\ t # u /\ on[t] /\ on[u]
  /\ ~InJoin(t) /\ ~InJoin(u) /\ split[t] = {} /\ split[u] = {}
  /\ req[t] # "running" /\ req[u] # "running"
  /\ nose[t] = limit[t] /\ nose[u] = limit[u]
  /\ PieceOf(nose[t]) = X
  /\ Y \in Pieces /\ Y \in kept[u] /\ Span(u) \subseteq CellsOf(Y)
  /\ \A w \in Trains \ {t} : T \notin kept[w]
  /\ LeaveKnown => read[Far(X, d)] # "unknown"
  /\ LeaveExplained => ~Unexplained(Far(X, d))
  /\ joinWith' = [joinWith EXCEPT ![t] = {u}]
  /\ kept' = [kept EXCEPT ![t] = IF JoinRule THEN @ \cup {T} ELSE @]
  /\ limit' = [limit EXCEPT ![t] = IF JoinRule THEN near - d ELSE @]
  /\ turned' = [turned EXCEPT ![t] = FALSE]
  /\ req' = [req EXCEPT ![t] = "none"]
  /\ UNCHANGED <<len, nose, dir, dim, stray, puts, turnedAt, on, dead, fails, hole, holes,
                 outside, left, restarts, read, goal, reached, under, dest, origin, unk,
                 void, past, strayRead, split, heir, pastLeft>>

\* "Joined": a removal of the standing train u and a placement of t in Y, in
\* one step, by rule 8. The person says it once t is coupled to u and the
\* train they make stands wholly in Y.
Joined(t) ==
  \E u \in joinWith[t] :
    LET d == dir[t]  Y == JoinBlock(t)  n == IF d = 1 THEN Highest(u) ELSE Lowest(u) IN
    /\ Synced
    /\ on[u]
    /\ nose[t] = Bound(t)
    /\ Span(t) \subseteq CellsOf(Y)
    /\ on' = [on EXCEPT ![u] = FALSE]
    /\ len' = [len EXCEPT ![t] = d * (n - Rear(t)) + 1]
    /\ nose' = [nose EXCEPT ![t] = n]
    /\ limit' = [limit EXCEPT ![t] = n]
    /\ turnedAt' = [turnedAt EXCEPT ![t] = n]
    /\ dim' = [dim EXCEPT ![t] = 0, ![u] = 0]
    /\ kept' = [kept EXCEPT ![u] = IF GivesBack THEN {} ELSE @,
                            ![t] = IF GivesBack THEN {Y} ELSE @ \cup {Y}]
    /\ joinWith' = [joinWith EXCEPT ![t] = {}]
    /\ goal' = [goal EXCEPT ![t] = Y]
    /\ reached' = [reached EXCEPT ![t] = Entry(Y, d)]
    /\ under' = [under EXCEPT ![t] = {s \in {Far(Y, d)} : read[s] = "occupied"}]
    /\ void' = [void EXCEPT ![t] = TRUE]
    /\ past' = [past EXCEPT ![t] = {}]
    /\ turned' = [turned EXCEPT ![t] = FALSE]
    /\ req' = [req EXCEPT ![t] = "none", ![u] = "none"]
    /\ unk' = [unk EXCEPT ![t] = {c \in Sensors : read[c] = "unknown"}]
    /\ UNCHANGED <<dir, stray, puts, dead, fails, hole, holes, outside, left, restarts,
                   read, dest, origin, strayRead, split, heir, pastLeft>>

\* A person marks block b "Split" and leaves the rear cars of train t there,
\* between b's two sensors. The cars are a spare train c the dispatcher does
\* not know yet.
Split(t, c) ==
  LET d == dir[t]  b == PieceOf(nose[t]) IN
  /\ Splits
  /\ Synced
  /\ on[t] /\ ~InJoin(t) /\ split[t] = {}
  /\ c \in Spare /\ ~on[c] /\ ~left[c] /\ \A w \in Trains : c \notin heir[w]
  /\ req[t] # "running" /\ nose[t] = limit[t]
  /\ IsBlock(b) /\ b \in kept[t] /\ Span(t) \subseteq CellsOf(b)
  /\ \E k \in 1..(len[t] - 1) :
       LET carsNose == Rear(t) + d * (len[t] - k - 1) IN
       /\ \A x \in CellsOf(b) : (~Before(x, Rear(t), d) /\ ~Before(carsNose, x, d)) => x \notin Sensors
       /\ len' = [len EXCEPT ![t] = k, ![c] = len[t] - k]
       /\ nose' = [nose EXCEPT ![c] = carsNose]
       /\ limit' = [limit EXCEPT ![c] = carsNose]
  /\ dir' = [dir EXCEPT ![c] = d]
  /\ left' = [left EXCEPT ![c] = TRUE]
  /\ split' = [split EXCEPT ![t] = {b}]
  /\ heir' = [heir EXCEPT ![t] = {c}]
  /\ UNCHANGED <<dim, stray, puts, turnedAt, on, dead, fails, hole, holes, outside, restarts,
                 dispatcher, joinWith, pastLeft>>

\* Rule 19. The dispatcher restarts. Every request is cancelled by rule 7: a
\* piece the train was not told onto opens, and layout takes a move back with
\* the train still in its block, and then a piece it was told onto beyond that
\* block opens. What was shown of every nose is void, as rule 15 does at a
\* placement: the sensor behind the train's tail counts as passed, and by rule
\* 16 the sensors that read occupied in an unbroken run from it are under the
\* train.
\* With rule 19 deleted, each train comes up in the block its nose was last
\* shown in, as a placement there, and no move is taken back.
BeyondOf(t, x) == {p \in kept[t] : \A c \in CellsOf(p) : Before(x, c, dir[t])}
RearSensor(p, d) == IF IsBlock(p) THEN Entry(p, d) ELSE Far(p - d, d)
Run(P, at, d) ==
  {s \in SensorsOf(P) : Before(at, s, d) /\ \A c \in SensorsOf(P) :
     (Before(at, c, d) /\ ~Before(s, c, d)) => read[c] = "occupied"}
\* The train's nose is past the sensor it left by: the far sensor of the
\* first block of its kept track.
PastLeft(t) ==
  LET B == {p \in kept[t] : IsBlock(p)} IN
  /\ B # {}
  /\ \E b \in B : /\ \A q \in B : dir[t] * b <= dir[t] * q
                 /\ Before(Far(b, dir[t]), nose[t], dir[t])
Restart ==
  /\ restarts < MaxRestarts
  /\ Synced
  /\ \A t \in Trains : ~InJoin(t) /\ split[t] = {}
  /\ restarts' = restarts + 1
  /\ LET d(t) == dir[t]
         back(t) == IsBlock(PieceOf(nose[t]))
         P(t) == IF RestartKeeps
                 THEN kept[t] \ (BeyondOf(t, Far(goal[t], d(t)))
                                 \cup IF back(t) THEN BeyondOf(t, Far(PieceOf(nose[t]), d(t))) ELSE {})
                 ELSE {PieceOf(reached[t])}
         tail(t) == CHOOSE p \in P(t) : \A q \in P(t) : d(t) * p <= d(t) * q
         at(t) == IF ~RestartKeeps THEN Entry(PieceOf(reached[t]), d(t))
                  ELSE IF P(t) = {} THEN reached[t] ELSE RearSensor(tail(t), d(t))
     IN
     /\ kept' = [t \in Trains |-> IF on[t] THEN P(t) ELSE kept[t]]
     /\ reached' = [t \in Trains |-> IF on[t] THEN at(t) ELSE reached[t]]
     /\ under' = [t \in Trains |-> IF on[t] THEN Run(P(t), at(t), d(t)) ELSE under[t]]
     /\ limit' = [t \in Trains |-> IF on[t] /\ RestartKeeps /\ back(t) THEN nose[t] ELSE limit[t]]
     /\ goal' = [t \in Trains |->
                  IF ~on[t] THEN goal[t]
                  ELSE IF ~RestartKeeps THEN PieceOf(reached[t])
                  ELSE IF back(t) THEN PieceOf(nose[t]) ELSE goal[t]]
  /\ req' = [t \in Trains |-> IF req[t] = "running" THEN "cancelled" ELSE req[t]]
  /\ void' = [t \in Trains |-> on[t] \/ void[t]]
  /\ past' = [t \in Trains |-> IF on[t] THEN {} ELSE past[t]]
  /\ turned' = [t \in Trains |-> IF on[t] THEN FALSE ELSE turned[t]]
  /\ unk' = [t \in Trains |-> IF on[t] THEN {c \in Sensors : read[c] = "unknown"} ELSE unk[t]]
  /\ turnedAt' = [t \in Trains |-> IF on[t] THEN nose[t] ELSE turnedAt[t]]
  /\ pastLeft' = [t \in Trains |-> pastLeft[t] \/ (on[t] /\ PastLeft(t))]
  /\ UNCHANGED <<len, nose, dir, dim, stray, puts, on, dead, fails, hole, holes, outside, left,
                 read, dest, origin, strayRead, joinWith, split, heir>>

----------------------------------------------------------------------------

\* Each train stands with its nose in a block, the pieces it covers kept for
\* it, as after a run that ended there. Its nose is shown at the furthest
\* sensor that reads occupied.
Init ==
  /\ len \in [Trains -> Lengths \cup {1}]
  /\ on = [t \in Trains |-> t \notin Spare]
  /\ dir = [t \in Trains |-> 1]
  /\ nose \in [Trains -> {c \in Cells : IsBlock(PieceOf(c))}]
  /\ \A t \in Trains : IF t \in Spare THEN len[t] = 1 /\ nose[t] = 1
                       ELSE len[t] \in Lengths /\ Rear(t) \in Cells
  /\ \A t, u \in Trains : t # u => \A p \in Pieces : ~(Covers(t, p) /\ Covers(u, p))
  /\ limit = nose
  /\ dim = [t \in Trains |-> 0]
  /\ stray = {}
  /\ puts = 0
  /\ turnedAt = [t \in Trains |-> 0]
  /\ dead = {}
  /\ fails = 0
  /\ hole = 0
  /\ holes = 0
  /\ read = [s \in Sensors |-> Level(s)]
  /\ kept = [t \in Trains |-> {p \in Pieces : Covers(t, p)}]
  /\ goal = [t \in Trains |-> PieceOf(nose[t])]
  /\ reached = [t \in Trains |->
       LET occ == {s \in ListSensors(t) : read[s] = "occupied"} IN
       IF occ = {} THEN Entry(PieceOf(nose[t]), 1)
       ELSE CHOOSE s \in occ : \A c \in occ : c <= s]
  /\ under = [t \in Trains |-> {}]
  /\ turned = [t \in Trains |-> FALSE]
  /\ req = [t \in Trains |-> "none"]
  /\ dest = goal
  /\ origin = goal
  /\ unk = [t \in Trains |-> {}]
  /\ void = [t \in Trains |-> FALSE]
  /\ past = [t \in Trains |-> {}]
  /\ strayRead = {}
  /\ outside = [t \in Trains |-> FALSE]
  /\ left = [t \in Trains |-> FALSE]
  /\ restarts = 0
  /\ joinWith = [t \in Trains |-> {}]
  /\ split = [t \in Trains |-> {}]
  /\ heir = [t \in Trains |-> {}]
  /\ pastLeft = [t \in Trains |-> FALSE]

Next ==
  \/ \E t \in Trains :
       \/ Move(t) \/ Settle(t) \/ Wake(t) \/ Ask(t) \/ Keep(t) \/ Tell(t) \/ Cancel(t)
       \/ Reverse(t) \/ Remove(t) \/ \E b \in Pieces : Place(t, b)
       \/ Joined(t) \/ \E u \in Trains : JoinTell(t, u) \/ Split(t, u)
  \/ \E s \in Sensors : Deliver(s) \/ PutOn(s) \/ TakeOff(s) \/ Fail(s) \/ Report(s) \/ Gap(s)
  \/ Close
  \/ Restart

Spec == Init /\ [][Next]_vars

----------------------------------------------------------------------------
(* The properties. *)

\* 1. Every piece a train covers is kept for that train. It takes the person's
\*    word that a placed train stands wholly in the block named. The train on
\*    a join's last move covers the block kept for the standing train.
JoinCovers(t, p) == p = JoinBlock(t) /\ \E u \in joinWith[t] : p \in kept[u]
Property1 == \A t \in Trains, p \in Pieces :
  (Covers(t, p) /\ ~outside[t]) => p \in kept[t] \/ JoinCovers(t, p)

\* 2. No piece is kept for two trains.
Property2 == \A t, u \in Trains : t # u => kept[t] \cap kept[u] = {}

\* 3. When the readings show the whole train is beyond a sensor, every piece
\*    behind that sensor that is kept for the train opens at that reading.
Property3 == \A t \in Trains : Opened(t, read, reached[t], dir[t]) = {}

\* 3, against the world and not against what the readings show. With no stray,
\* no sensor that went unknown, and every reading received: once the whole
\* train is beyond a sensor, and that is an entry sensor the nose has reached
\* or the nose has reached a sensor further on, in both cases since the train
\* was placed or last told to reverse, no piece behind it is still kept. A
\* train on a join's last move is outside it until the join ends. A train
\* whose nose was past the sensor it left by when the dispatcher restarted is
\* outside it until a person places it again.
OpensInTime ==
  (MaxStray = 0 /\ MaxUnknown = 0 /\ Synced) => \A t \in Trains, s \in Sensors :
    ( /\ ~pastLeft[t] /\ joinWith[t] = {}
      /\ Before(s, Rear(t), dir[t])
      /\ \E c \in Sensors :
           /\ ~Before(nose[t], c, dir[t])
           /\ (c = s /\ IsEntry(s, dir[t])) \/ Before(s, c, dir[t])
           /\ turnedAt[t] = 0 \/ Before(turnedAt[t], c, dir[t]) )
    => \A p \in kept[t] : ~Behind(p, s, dir[t])

\* 5. No train is told into a block while one of its sensors reads occupied
\*    or unknown, nor told a move that leaves its block by a sensor that is
\*    unknown or has an unexplained reading. A train is told to reverse only
\*    while the sensor it is next told out by, the new way, has no
\*    unexplained reading.
Property5 == [][\A t \in Trains :
  /\ (on[t] /\ req[t] = "running" /\ goal'[t] = goal[t] + 2 * dir[t] /\ dir'[t] = dir[t] /\ nose'[t] = nose[t]) =>
       LET d == dir[t]  Y == goal'[t] IN
       /\ read[Entry(Y, d)] = "clear" /\ read[Far(Y, d)] = "clear"
       /\ read[Far(goal[t], d)] # "unknown"
       /\ ~Unexplained(Far(goal[t], d))
  /\ (on[t] /\ turned'[t] /\ dir'[t] = -dir[t]) => ~Unexplained(Far(goal'[t], dir'[t]))]_vars

\* 7, in part. A train is told it may run only onto track kept for it. A
\*    join's last move is told into the block kept for the standing train. A
\*    train placed outside the person's word is not told where it stands.
Property7 == \A t \in Trains, p \in Pieces :
  (on[t] /\ ~outside[t] /\ \E c \in CellsOf(p) : ~Before(c, nose[t], dir[t]) /\ ~Before(limit[t], c, dir[t]))
    => p \in kept[t] \/ JoinCovers(t, p)

\* 8. With nothing but trains on a sensor, an occupied reading that a train on
\*    the railroad makes, moving as it was told, never disputes a block. An
\*    occupied reading that no train on the railroad could make disputes its
\*    block: here, one that stands on a stray on a sensor on track kept for no
\*    train. A reading a train could make but did not is unguarded. A train
\*    placed outside the person's word does not stand as it was told.
Property8 == CheckEight =>
  /\ \A t \in Trains, s \in Sensors :
       (MaxStray = 0 /\ on[t] /\ ~outside[t] /\ s \in Body(t) /\ read[s] = "occupied" /\ s \notin strayRead)
         => ~Unexplained(s)
  /\ \A s \in Sensors :
       (/\ read[s] = "occupied" /\ s \in stray
        /\ \A t \in Trains : on[t] => s \notin ListSensors(t))
         => Unexplained(s)

\* 9. A request ends by arrival, not before the nose came into its last block.
\*    With nothing but trains on a sensor and every reading received, it has
\*    ended once the far sensor of that block reads occupied under the nose,
\*    and, with no sensor that went unknown, once its entry sensor reads clear
\*    with the nose in the block. The request of a train whose nose was past
\*    the sensor it left by at a restart does not end by arrival until a
\*    person places the train again.
Property9 == \A t \in Trains :
  LET D == dest[t]  d == dir[t] IN
  /\ req[t] = "arrived" => nose[t] \in CellsOf(D)
  /\ (MaxStray = 0 /\ Synced /\ req[t] = "running" /\ ~pastLeft[t]) =>
       /\ ~(nose[t] = Far(D, d) /\ Level(Far(D, d)) = "occupied")
       /\ MaxUnknown = 0 => ~(nose[t] \in CellsOf(D) /\ Level(Entry(D, d)) = "clear")

\* 12. A piece is kept for a train only while the train may be on it or has
\*     been told, or is about to be told, it may run onto it. Nothing is kept
\*     for a train that was removed. A piece beyond
\*     the last block the train was told it may enter is kept only up to the
\*     last block of a request under way, or is the transit next to that block
\*     with no block kept beyond it: after a reversal the train may be on it.
\*     On a join's last move it is kept up to the block of the join.
Property12 == \A t \in Trains :
 /\ ~on[t] => kept[t] = {}
 /\ \A p \in kept[t] :
  (\A c \in CellsOf(p) : Before(Far(goal[t], dir[t]), c, dir[t])) =>
    \/ /\ req[t] = "running"
       /\ \A c \in CellsOf(p) : ~Before(Far(dest[t], dir[t]), c, dir[t])
    \/ ~IsBlock(p) /\ goal[t] + 2 * dir[t] \notin kept[t]
    \/ /\ joinWith[t] # {}
       /\ \A c \in CellsOf(p) : ~Before(Far(JoinBlock(t), dir[t]), c, dir[t])

\* The requirement: no two trains cover the same piece, the cars of a split
\* counted as a train. The two trains of a join, in the join's block, are the
\* one exception. So are a train and the cars it left, in the block marked
\* "Split".
Paired(t, u, p) ==
  \/ u \in joinWith[t] /\ p = JoinBlock(t)
  \/ u \in heir[t] /\ p \in split[t]
Requirement == \A t, u \in Trains, p \in Pieces :
  (t # u /\ CellsOf(p) \cap Stock(t) # {} /\ CellsOf(p) \cap Stock(u) # {})
    => Paired(t, u, p) \/ Paired(u, t, p)

\* Difference 12. A train placed with its nose on the next block's entry
\* sensor disputes that block, and its own block stays kept.
Difference12 == \A t \in Trains :
  LET d == dir[t]  Y == goal[t] + 2 * d IN
  (on[t] /\ outside[t] /\ Synced /\ Y \in Pieces /\ Entry(Y, d) \in Body(t) /\ Y \notin kept[t])
    => Disputed(Y) /\ goal[t] \in kept[t]
=============================================================================
