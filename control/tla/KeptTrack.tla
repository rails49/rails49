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
  DeadEntry,        \* rule 10, FALSE deletes it
  CancelOpens,      \* rule 7, first sentence, FALSE deletes it
  TakeBackOnly,     \* rule 7, second sentence, FALSE deletes it
  Cancels,          \* TRUE: a request may be cancelled
  GivesBack,        \* rule 8, FALSE deletes it but for the keeping of the named block
  Placements,       \* TRUE: a train may be removed and placed
  MaxPuts,          \* how many times a stray is put on in a run
  MaxUnknown,       \* how many times a sensor goes unknown in a run
  MaxHoles          \* how many times a sensor reads clear under a train in a run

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
  unk               \* the sensors that read unknown at some time since each
                    \* train's nose was last shown

world      == <<len, nose, dir, limit, dim, stray, puts, turnedAt, on, dead, fails, hole, holes>>
dispatcher == <<read, kept, goal, reached, turned, under, req, dest, origin, unk>>
vars       == <<world, dispatcher>>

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
Body(t)      == IF ~on[t] THEN {}
                ELSE IF nose[t] <= Rear(t) THEN nose[t]..Rear(t) ELSE Rear(t)..nose[t]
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

\* A train moves one cell, only the way it was told, and stops in the block
\* it was told it may enter.
Move(t) ==
  /\ on[t]
  /\ Synced
  /\ nose[t] # limit[t]
  /\ dim[t] # nose[t]
  /\ nose' = [nose EXCEPT ![t] = @ + dir[t]]
  /\ dim' = [dim EXCEPT ![t] = 0]
  /\ UNCHANGED <<len, dir, limit, stray, puts, turnedAt, on, dead, fails, hole, holes, dispatcher>>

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
  /\ UNCHANGED <<len, nose, dir, limit, stray, puts, turnedAt, on, dead, fails, hole, holes, dispatcher>>

\* The sensor reads occupied again. A train that goes on passes over it. A
\* train reversed since it stopped does not go on over it.
Wake(t) ==
  /\ Synced
  /\ dim[t] # 0
  /\ dim[t] = Far(PieceOf(dim[t]), dir[t])
  /\ dim' = [dim EXCEPT ![t] = 0]
  /\ UNCHANGED <<len, nose, dir, limit, stray, puts, turnedAt, on, dead, fails, hole, holes, dispatcher>>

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
  \/ \A t \in Trains : DueNext(s, t) => Strays = "far" /\ ~IsEntry(s, dir[t])

PutOn(s) ==
  /\ Synced
  /\ s \notin stray
  /\ Cardinality(stray) < MaxStray
  /\ Allowed(s)
  /\ puts < MaxPuts
  /\ puts' = puts + 1
  /\ stray' = stray \cup {s}
  /\ UNCHANGED <<len, nose, dir, limit, dim, turnedAt, on, dead, fails, hole, holes, dispatcher>>

TakeOff(s) ==
  /\ Synced
  /\ s \in stray
  /\ stray' = stray \ {s}
  /\ UNCHANGED <<len, nose, dir, limit, dim, puts, turnedAt, on, dead, fails, hole, holes, dispatcher>>

\* A sensor stops reporting, and reports again.
Fail(s) ==
  /\ Synced
  /\ s \notin dead
  /\ fails < MaxUnknown
  /\ dead' = dead \cup {s}
  /\ fails' = fails + 1
  /\ UNCHANGED <<len, nose, dir, limit, dim, stray, puts, turnedAt, on, hole, holes, dispatcher>>

Report(s) ==
  /\ Synced
  /\ s \in dead
  /\ dead' = dead \ {s}
  /\ UNCHANGED <<len, nose, dir, limit, dim, stray, puts, turnedAt, on, fails, hole, holes, dispatcher>>

\* A sensor under a train reads clear, and occupied again.
Gap(s) ==
  /\ Synced
  /\ hole = 0
  /\ holes < MaxHoles
  /\ \E t \in Trains : s \in Body(t)
  /\ hole' = s
  /\ holes' = holes + 1
  /\ UNCHANGED <<len, nose, dir, limit, dim, stray, puts, turnedAt, on, dead, fails, dispatcher>>

Close ==
  /\ Synced
  /\ hole # 0
  /\ hole' = 0
  /\ UNCHANGED <<len, nose, dir, limit, dim, stray, puts, turnedAt, on, dead, fails, holes, dispatcher>>

----------------------------------------------------------------------------
(* The dispatcher: what the readings show. *)

ListSensors(t) == {s \in Sensors : PieceOf(s) \in kept[t]}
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

----------------------------------------------------------------------------
(* The dispatcher: what it does. *)

\* A request ends by arrival when the readings show the nose at the far sensor
\* of its last block, or show the whole train beyond that block's entry sensor.
Arrives(t, rd, at) ==
  LET D == dest[t]  d == dir[t] IN
  /\ req[t] = "running"
  /\ \/ at = Far(D, d)
     \/ at = Entry(D, d) /\ rd[Entry(D, d)] = "clear"

\* A reading arrives. It may show a nose, and track opens at that reading.
Deliver(s) ==
  /\ read[s] # Level(s)
  /\ LET rd  == [read EXCEPT ![s] = Level(s)]
         occ == Level(s) = "occupied"
         at  == [t \in Trains |->
                   IF occ /\ Due(t, s, rd) THEN s ELSE reached[t]]
     IN /\ read' = rd
        /\ reached' = at
        /\ under' = [t \in Trains |-> IF at[t] # reached[t] THEN {} ELSE under[t]]
        /\ kept' = [t \in Trains |-> kept[t] \ Opened(t, rd, at[t], dir[t])]
        /\ req' = [t \in Trains |-> IF Arrives(t, rd, at[t]) THEN "arrived" ELSE req[t]]
        /\ unk' = [t \in Trains |->
                    IF at[t] # reached[t] THEN {c \in Sensors : rd[c] = "unknown"}
                    ELSE IF Level(s) = "unknown" THEN unk[t] \cup {s} ELSE unk[t]]
  /\ UNCHANGED <<world, goal, turned, dest, origin>>

\* A request is made: the train is to run on to a block ahead of the last
\* block it was told it may enter.
Ask(t) ==
  /\ on[t]
  /\ req[t] # "running"
  /\ \E D \in Pieces :
       /\ IsBlock(D)
       /\ dir[t] * D > dir[t] * goal[t]
       /\ dest' = [dest EXCEPT ![t] = D]
  /\ req' = [req EXCEPT ![t] = "running"]
  /\ origin' = [origin EXCEPT ![t] = goal[t]]
  /\ UNCHANGED <<world, read, kept, goal, reached, turned, under, unk>>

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
  /\ UNCHANGED <<world, read, goal, reached, turned, under, req, dest, origin, unk>>

\* A train is told it may run over the next transit into the next block Y,
\* both kept for it. Rule 4: only while both sensors of Y read clear. Rule 5:
\* not by a sensor that reads unknown.
Tell(t) ==
  LET d == dir[t]  Y == goal[t] + 2 * dir[t] IN
  /\ req[t] = "running" /\ goal[t] # Ahead(t)
  /\ BothClear => read[Entry(Y, d)] = "clear" /\ read[Far(Y, d)] = "clear"
  /\ LeaveKnown => read[Far(goal[t], d)] # "unknown"
  /\ goal' = [goal EXCEPT ![t] = Y]
  /\ turned' = [turned EXCEPT ![t] = FALSE]
  /\ limit' = [limit EXCEPT ![t] = Far(Y, d)]
  /\ UNCHANGED <<len, nose, dir, dim, stray, puts, turnedAt, on, dead, fails, hole, holes, read, kept, reached, under, req, dest, origin, unk>>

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
  /\ UNCHANGED <<len, nose, dir, dim, stray, puts, turnedAt, on, dead, fails, hole, holes, read, reached, turned, under, dest, origin, unk>>

\* Rule 14. A train is told to reverse only at rest, with its last request
\* ended: its nose was shown at the far sensor of its last block, or its tail
\* was shown in. And only while no sensor on the track kept for it is unknown.
\* Rules 15 and 16. What the readings showed about its nose no longer counts. The old
\* tail is the new nose, and every piece kept for it stays kept, but one the
\* readings now show the whole train beyond.
Reverse(t) ==
  LET d == dir[t]  G == goal[t] IN
  /\ Reversals
  /\ on[t]
  /\ Synced
  /\ \/ /\ req[t] # "running"
        /\ \/ reached[t] = Far(G, d)
           \/ reached[t] = Entry(G, d) /\ read[Entry(G, d)] = "clear"
           \/ turned[t]
     \/ ~RestOnly
  /\ ReverseKnown => \A c \in ListSensors(t) : read[c] # "unknown"
  /\ turned' = [turned EXCEPT ![t] = TRUE]
  /\ req' = [req EXCEPT ![t] = "none"]
  /\ unk' = [unk EXCEPT ![t] = {c \in Sensors : read[c] = "unknown"}]
  \* The train is next told from the first block of its kept track, the new way.
  /\ goal' = [goal EXCEPT ![t] = CHOOSE p \in kept[t] :
       IsBlock(p) /\ \A q \in kept[t] : IsBlock(q) => d * p <= d * q]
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
  /\ UNCHANGED <<len, dim, stray, puts, on, dead, fails, hole, holes, read, dest, origin>>

\* Rule 8. A person removes a train: everything kept for it opens.
Remove(t) ==
  /\ Placements
  /\ Synced
  /\ on[t]
  /\ req[t] # "running"
  /\ on' = [on EXCEPT ![t] = FALSE]
  /\ dim' = [dim EXCEPT ![t] = 0]
  /\ kept' = [kept EXCEPT ![t] = IF GivesBack THEN {} ELSE @]
  /\ req' = [req EXCEPT ![t] = "none"]
  /\ UNCHANGED <<len, nose, dir, limit, stray, puts, turnedAt, dead, fails, hole, holes,
                 read, goal, reached, turned, under, dest, origin, unk>>

\* Rule 8. A person places a train wholly in block b, which is kept for no
\* other train, facing either way. The placement keeps b for it and opens the
\* rest. Rule 15: what was shown of the nose no longer counts, and the sensor
\* behind the train counts as passed. Rule 16: the sensor it leaves by counts
\* as under the train if it reads occupied. The person puts the train down
\* before the word, so the readings of b's sensors come first.
Place(t, b) ==
  /\ Placements
  /\ Synced
  /\ IsBlock(b)
  /\ req[t] # "running"
  /\ \A u \in Trains \ {t} : b \notin kept[u]
  /\ on' = [on EXCEPT ![t] = TRUE]
  /\ dim' = [dim EXCEPT ![t] = 0]
  /\ UNCHANGED <<len, stray, puts, dead, fails, hole, holes>>
  /\ \E d \in {-1, 1}, n \in CellsOf(b) :
       /\ n - d * (len[t] - 1) \in CellsOf(b)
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
  /\ UNCHANGED <<dest, origin>>

----------------------------------------------------------------------------

\* Each train stands with its nose in a block, the pieces it covers kept for
\* it, as after a run that ended there. Its nose is shown at the furthest
\* sensor that reads occupied.
Init ==
  /\ len \in [Trains -> Lengths]
  /\ on = [t \in Trains |-> TRUE]
  /\ dir = [t \in Trains |-> 1]
  /\ nose \in [Trains -> {c \in Cells : IsBlock(PieceOf(c))}]
  /\ \A t \in Trains : Rear(t) \in Cells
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

Next ==
  \/ \E t \in Trains :
       \/ Move(t) \/ Settle(t) \/ Wake(t) \/ Ask(t) \/ Keep(t) \/ Tell(t) \/ Cancel(t)
       \/ Reverse(t) \/ Remove(t) \/ \E b \in Pieces : Place(t, b)
  \/ \E s \in Sensors : Deliver(s) \/ PutOn(s) \/ TakeOff(s) \/ Fail(s) \/ Report(s) \/ Gap(s)
  \/ Close

Spec == Init /\ [][Next]_vars

----------------------------------------------------------------------------
(* The properties. *)

\* 1. Every piece a train covers is kept for that train.
Property1 == \A t \in Trains, p \in Pieces : Covers(t, p) => p \in kept[t]

\* 2. No piece is kept for two trains.
Property2 == \A t, u \in Trains : t # u => kept[t] \cap kept[u] = {}

\* 3. When the readings show the whole train is beyond a sensor, every piece
\*    behind that sensor that is kept for the train opens at that reading.
Property3 == \A t \in Trains : Opened(t, read, reached[t], dir[t]) = {}

\* 3, against the world and not against what the readings show. With no stray,
\* no sensor that went unknown, and every reading received: once the whole train is beyond a sensor, and
\* that is an entry sensor the nose has reached or the nose has reached a
\* sensor further on, in both cases since the train was last told to reverse,
\* no piece behind it is still kept.
OpensInTime ==
  (MaxStray = 0 /\ MaxUnknown = 0 /\ Synced) => \A t \in Trains, s \in Sensors :
    ( /\ Before(s, Rear(t), dir[t])
      /\ \E c \in Sensors :
           /\ ~Before(nose[t], c, dir[t])
           /\ (c = s /\ IsEntry(s, dir[t])) \/ Before(s, c, dir[t])
           /\ turnedAt[t] = 0 \/ Before(turnedAt[t], c, dir[t]) )
    => \A p \in kept[t] : ~Behind(p, s, dir[t])

\* 5. No train is told into a block while one of its sensors reads occupied
\*    or unknown, nor told a move that leaves by a sensor that reads unknown.
Property5 == [][\A t \in Trains :
  (goal'[t] = goal[t] + 2 * dir[t] /\ dir'[t] = dir[t] /\ nose'[t] = nose[t]) =>
    LET d == dir[t]  Y == goal'[t] IN
    /\ read[Entry(Y, d)] = "clear" /\ read[Far(Y, d)] = "clear"
    /\ read[Far(goal[t], d)] # "unknown"]_vars

\* 7, in part. A train is told it may run only onto track kept for it.
Property7 == \A t \in Trains, p \in Pieces :
  (on[t] /\ \E c \in CellsOf(p) : ~Before(c, nose[t], dir[t]) /\ ~Before(limit[t], c, dir[t]))
    => p \in kept[t]

\* 9. A request ends by arrival, not before the nose came into its last block.
\*    With nothing but trains on a sensor and every reading received, it has
\*    ended once the far sensor of that block reads occupied under the nose,
\*    and, with no sensor that went unknown, once its entry sensor reads clear
\*    with the nose in the block.
Property9 == \A t \in Trains :
  LET D == dest[t]  d == dir[t] IN
  /\ req[t] = "arrived" => nose[t] \in CellsOf(D)
  /\ (MaxStray = 0 /\ Synced /\ req[t] = "running") =>
       /\ ~(nose[t] = Far(D, d) /\ Level(Far(D, d)) = "occupied")
       /\ MaxUnknown = 0 => ~(nose[t] \in CellsOf(D) /\ Level(Entry(D, d)) = "clear")

\* 12. A piece is kept for a train only while the train may be on it or has
\*     been told, or is about to be told, it may run onto it. Nothing is kept
\*     for a train that was removed. A piece beyond
\*     the last block the train was told it may enter is kept only up to the
\*     last block of a request under way, or is the transit next to that block
\*     with no block kept beyond it: after a reversal the train may be on it.
Property12 == \A t \in Trains :
 /\ ~on[t] => kept[t] = {}
 /\ \A p \in kept[t] :
  (\A c \in CellsOf(p) : Before(Far(goal[t], dir[t]), c, dir[t])) =>
    \/ /\ req[t] = "running"
       /\ \A c \in CellsOf(p) : ~Before(Far(dest[t], dir[t]), c, dir[t])
    \/ ~IsBlock(p) /\ goal[t] + 2 * dir[t] \notin kept[t]

\* The requirement: no two trains cover the same piece.
Requirement == \A t, u \in Trains, p \in Pieces :
  t # u => ~(Covers(t, p) /\ Covers(u, p))
=============================================================================
