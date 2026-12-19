----------------------------- MODULE KeptTrack -----------------------------
(* PROTOTYPE for rails49/rails49#2168, changed for #2170. Throwaway, never
   merged.

   What track is kept for a train and when it opens, on a straight line of
   blocks and transits. The words are those of #2163: a train COVERS a piece,
   a piece is KEPT FOR a train, a piece is OPEN, and only a sensor reading is
   OCCUPIED.

   The world moves trains over cells. The dispatcher sees only the sensor
   readings and what it told each train. The properties at the end compare
   the two. *)
EXTENDS Integers, FiniteSets, Sequences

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
  Rule,             \* "list": the rule of #2163.  "records": today's per-move records
  InOrder,          \* list rule 1, FALSE deletes it
  FarShowsNothing,  \* list rule 2, FALSE deletes it
  ReversalVoids,    \* list rule 3, FALSE deletes it
  ReversalMode,     \* "strict": nothing counts as passed. "run": occupied sensors between two kept pieces, in an unbroken run from the new tail. "all": every kept sensor
  TailRule,         \* FALSE deletes: a clear sensor with the nose shown further on
  OwnClear,         \* FALSE deletes: an entry sensor's own clear
  Opens,            \* FALSE deletes: track opens when the whole train is shown beyond a sensor
  RestOnly,         \* FALSE deletes: a reversal is told only with the last request ended
  OnlyOpen,         \* FALSE deletes: a piece is kept only while it is open
  SinceTurn,        \* TRUE: OpensInTime counts only a sensor the nose reached since its last reversal
  MaxPuts,          \* how many times a stray is put on in a run
  DropAtFar         \* records: a grant drops an older move that reached its far sensor

VARIABLES
  \* the world
  len, nose, dir,   \* each train's length, the cell of its nose, +1 or -1
  limit,            \* the cell a train may run its nose to
  dim,              \* a far sensor that reads clear under a stopped nose, or 0
  stray,            \* the sensors something that is no train stands on
  puts,             \* how many times a stray was put on
  turnedAt,         \* the cell of the nose just after its last reversal, or 0
  \* the dispatcher
  read,             \* each sensor's reading as last received
  kept,             \* the pieces kept for each train
  goal,             \* the last block each train was told it may enter
  reached,          \* the last sensor the readings showed each train's nose at
  turned,           \* told to reverse and not yet told a move since
  under,            \* the sensors taken as under the train at its last reversal
  moves             \* records rule only: the moves whose readings are expected

world      == <<len, nose, dir, limit, dim, stray, puts, turnedAt>>
dispatcher == <<read, kept, goal, reached, turned, under, moves>>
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
Body(t)      == IF nose[t] <= Rear(t) THEN nose[t]..Rear(t) ELSE Rear(t)..nose[t]
Covers(t, p) == CellsOf(p) \cap Body(t) # {}

\* A sensor reads occupied from the moment a nose reaches it until the tail
\* has left it, or while a stray stands on it.
Level(s) == IF s \in stray \/ \E t \in Trains : s \in Body(t) /\ s # dim[t]
            THEN "occupied" ELSE "clear"

\* The dispatcher has received every change.
Synced == \A s \in Sensors : read[s] = Level(s)

\* A train moves one cell, only the way it was told, and stops in the block
\* it was told it may enter.
Move(t) ==
  /\ Synced
  /\ nose[t] # limit[t]
  /\ dim[t] # nose[t]
  /\ nose' = [nose EXCEPT ![t] = @ + dir[t]]
  /\ dim' = [dim EXCEPT ![t] = 0]
  /\ UNCHANGED <<len, dir, limit, stray, puts, turnedAt, dispatcher>>

\* A train is stopped at a far sensor on purpose, so that sensor can read
\* clear again with the train still behind it.
Settle(t) ==
  /\ Synced
  /\ nose[t] = limit[t]
  /\ dim[t] = 0
  /\ IsBlock(PieceOf(nose[t]))
  /\ nose[t] = Far(PieceOf(nose[t]), dir[t])
  /\ dim' = [dim EXCEPT ![t] = nose[t]]
  /\ UNCHANGED <<len, nose, dir, limit, stray, puts, turnedAt, dispatcher>>

\* The sensor reads occupied again. A train that goes on passes over it.
Wake(t) ==
  /\ Synced
  /\ dim[t] # 0
  /\ dim' = [dim EXCEPT ![t] = 0]
  /\ UNCHANGED <<len, nose, dir, limit, stray, puts, turnedAt, dispatcher>>

\* The sensor a nose is due at next. #2163 names the entry sensor as the one
\* place where property 1 cannot hold.
DueNext(s, t) ==
  /\ Before(nose[t], s, dir[t])
  /\ \A c \in Sensors : Before(nose[t], c, dir[t]) => ~Before(c, s, dir[t])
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
  /\ UNCHANGED <<len, nose, dir, limit, dim, turnedAt, dispatcher>>

TakeOff(s) ==
  /\ Synced
  /\ s \in stray
  /\ stray' = stray \ {s}
  /\ UNCHANGED <<len, nose, dir, limit, dim, puts, turnedAt, dispatcher>>

----------------------------------------------------------------------------
(* The dispatcher: what the readings show. *)

ListSensors(t) == {s \in Sensors : PieceOf(s) \in kept[t]}
\* The piece on the other side of a sensor from its block.
Adj(s) == IF s = Lo(PieceOf(s)) THEN PieceOf(s) - 1 ELSE PieceOf(s) + 1

\* Rule 1. An occupied reading shows the nose at a sensor only if it is one
\* the train can make next: the first sensor ahead of where its nose was last
\* shown that did not already read occupied.
Due(t, s, rd) ==
  /\ s \in ListSensors(t)
  /\ Before(reached[t], s, dir[t])
  /\ InOrder => \A c \in ListSensors(t) :
       Before(reached[t], c, dir[t]) /\ Before(c, s, dir[t]) => (rd[c] = "occupied" \/ c \in under[t])

\* The whole train is shown beyond a sensor when that sensor reads clear and
\* the nose was shown at a sensor further on, or at this one where it is an
\* entry sensor.
\* Rule 2. A far sensor's own clear shows nothing: a train is stopped there
\* on purpose.
Shown(t, rd, at, d) ==
  {s \in ListSensors(t) :
     /\ rd[s] = "clear"
     /\ \/ TailRule /\ Before(s, at, d)
        \/ s = at /\ ((OwnClear /\ IsEntry(s, d)) \/ ~FarShowsNothing)}

\* The pieces kept for a train that lie behind a sensor the whole train is
\* shown beyond.
Opened(t, rd, at, d) ==
  {p \in kept[t] : Opens /\ \E s \in Shown(t, rd, at, d) : Behind(p, s, d)}

----------------------------------------------------------------------------
(* Today's rule, for the run of #2155: one record for each move told, and a
   reading opens track only through a record. No check of the order of
   readings, so it is run with no stray and no reversal. *)

NewMove(t) ==
  LET d == dir[t]  X == goal[t]  Y == goal[t] + 2 * dir[t] IN
  [from |-> X, transit |-> X + d, exit |-> Far(X, d),
   entry |-> Entry(Y, d), far |-> Far(Y, d),
   exitRead |-> read[Far(X, d)] = "occupied",
   exitClear |-> FALSE, headIn |-> FALSE, atFar |-> FALSE]

\* A record after a reading (tc49.lib.following.follow).
Taken(m, s, occ) ==
  IF occ THEN
    IF s = m.exit THEN [m EXCEPT !.exitRead = TRUE, !.exitClear = FALSE]
    ELSE IF s = m.entry THEN [m EXCEPT !.headIn = TRUE]
    ELSE IF s = m.far /\ m.headIn THEN [m EXCEPT !.atFar = TRUE]
    ELSE m
  ELSE IF s = m.exit THEN [m EXCEPT !.exitClear = m.exitRead] ELSE m

\* The tail has left the block the move started in.
TailOut(m, s, occ) ==
  IF occ THEN s = m.entry /\ ~m.headIn /\ m.exitClear
         ELSE s = m.exit /\ m.exitRead /\ m.headIn
\* The whole train is in the block the move entered.
WholeIn(m, s, occ) == ~occ /\ s = m.entry /\ m.headIn

Pick(seq, J) ==
  LET F[i \in 0..Len(seq)] ==
        IF i = 0 THEN <<>>
        ELSE IF i \in J THEN Append(F[i - 1], seq[i]) ELSE F[i - 1]
  IN F[Len(seq)]

RecordsOpened(t, s, occ) ==
  LET ms == moves[t]
      in == {i \in DOMAIN ms : WholeIn(ms[i], s, occ)}
  IN {ms[i].from : i \in {j \in DOMAIN ms : TailOut(ms[j], s, occ)}}
       \cup {p \in kept[t] : \E i \in in : dir[t] * p <= dir[t] * ms[i].transit}

RecordsLeft(t, s, occ) ==
  LET ms   == moves[t]
      in   == {i \in DOMAIN ms : WholeIn(ms[i], s, occ)}
      out  == {i \in DOMAIN ms : TailOut(ms[i], s, occ)}
      stay == {i \in DOMAIN ms :
                 /\ \A k \in in : i > k
                 /\ ~\E j \in out : j > i /\ ms[i].transit + dir[t] = ms[j].from}
  IN Pick([i \in DOMAIN ms |-> Taken(ms[i], s, occ)], stay)

----------------------------------------------------------------------------
(* The dispatcher: what it does. *)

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
        /\ IF Rule = "list"
           THEN /\ kept' = [t \in Trains |-> kept[t] \ Opened(t, rd, at[t], dir[t])]
                /\ moves' = moves
           ELSE /\ kept' = [t \in Trains |-> kept[t] \ RecordsOpened(t, s, occ)]
                /\ moves' = [t \in Trains |-> RecordsLeft(t, s, occ)]
  /\ UNCHANGED <<world, goal, turned>>

\* A train is told it may run over the next transit T into the next block Y.
\* Both are kept for it first, and Y only while both its sensors read clear.
Grant(t) ==
  LET d == dir[t]  T == goal[t] + dir[t]  Y == goal[t] + 2 * dir[t] IN
  /\ Y \in Pieces
  /\ OnlyOpen => \A u \in Trains \ {t} : T \notin kept[u] /\ Y \notin kept[u]
  /\ read[Entry(Y, d)] = "clear" /\ read[Far(Y, d)] = "clear"
  /\ kept' = [kept EXCEPT ![t] = @ \cup {T, Y}]
  /\ goal' = [goal EXCEPT ![t] = Y]
  /\ turned' = [turned EXCEPT ![t] = FALSE]
  /\ limit' = [limit EXCEPT ![t] = Far(Y, d)]
  /\ moves' = IF Rule = "list" THEN moves ELSE
       [moves EXCEPT ![t] =
          Append(SelectSeq(@, LAMBDA m : ~(DropAtFar /\ m.atFar)), NewMove(t))]
  /\ UNCHANGED <<len, nose, dir, dim, stray, puts, turnedAt, read, reached, under>>

\* A train is told to reverse only at rest, with its last request ended: its
\* nose was shown at the far sensor of its last block, or its tail was shown in.
\* Rule 3. What the readings showed about its nose no longer counts. The old
\* tail is the new nose, and every piece kept for it stays kept, but one the
\* readings now show the whole train beyond.
Reverse(t) ==
  LET d == dir[t]  G == goal[t] IN
  /\ Reversals
  /\ Synced
  /\ \/ reached[t] = Far(G, d)
     \/ reached[t] = Entry(G, d) /\ read[Entry(G, d)] = "clear"
     \/ turned[t]
     \/ ~RestOnly
  /\ turned' = [turned EXCEPT ![t] = TRUE]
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
       /\ kept' = [kept EXCEPT ![t] =
            IF Rule = "list" THEN @ \ Opened(t, read, at, -d) ELSE @]
  /\ UNCHANGED <<len, dim, stray, puts, read, moves>>

----------------------------------------------------------------------------

\* Each train stands with its nose in a block, the pieces it covers kept for
\* it, as after a run that ended there. Its nose is shown at the furthest
\* sensor that reads occupied. Under the records rule a train stands
\* wholly in one block, since no record would cover the track behind it.
Init ==
  /\ len \in [Trains -> Lengths]
  /\ dir = [t \in Trains |-> 1]
  /\ nose \in [Trains -> {c \in Cells : IsBlock(PieceOf(c))}]
  /\ \A t \in Trains : Rear(t) \in Cells
  /\ Rule = "records" => \A t \in Trains : PieceOf(Rear(t)) = PieceOf(nose[t])
  /\ \A t, u \in Trains : t # u => \A p \in Pieces : ~(Covers(t, p) /\ Covers(u, p))
  /\ limit = nose
  /\ dim = [t \in Trains |-> 0]
  /\ stray = {}
  /\ puts = 0
  /\ turnedAt = [t \in Trains |-> 0]
  /\ read = [s \in Sensors |-> Level(s)]
  /\ kept = [t \in Trains |-> {p \in Pieces : Covers(t, p)}]
  /\ goal = [t \in Trains |-> PieceOf(nose[t])]
  /\ reached = [t \in Trains |->
       LET on == {s \in ListSensors(t) : read[s] = "occupied"} IN
       IF on = {} THEN Entry(PieceOf(nose[t]), 1)
       ELSE CHOOSE s \in on : \A c \in on : c <= s]
  /\ under = [t \in Trains |-> {}]
  /\ turned = [t \in Trains |-> FALSE]
  /\ moves = [t \in Trains |-> <<>>]

Next ==
  \/ \E t \in Trains : Move(t) \/ Settle(t) \/ Wake(t) \/ Grant(t) \/ Reverse(t)
  \/ \E s \in Sensors : Deliver(s) \/ PutOn(s) \/ TakeOff(s)

Spec == Init /\ [][Next]_vars

----------------------------------------------------------------------------
(* The properties of #2166. *)

\* 1. Every piece a train covers is kept for that train.
Property1 == \A t \in Trains, p \in Pieces : Covers(t, p) => p \in kept[t]

\* 2. No piece is kept for two trains.
Property2 == \A t, u \in Trains : t # u => kept[t] \cap kept[u] = {}

\* 3. When the readings show the whole train is beyond a sensor, every piece
\*    behind that sensor that is kept for the train opens at that reading.
Property3 == \A t \in Trains : Opened(t, read, reached[t], dir[t]) = {}

\* 3, against the world and not against what the readings show. With no stray
\* and every reading received: once the whole train is beyond a sensor, and
\* that is an entry sensor or the nose has reached a sensor further on, no
\* piece behind it is still kept.
OpensInTime ==
  (MaxStray = 0 /\ Synced) => \A t \in Trains, s \in Sensors :
    ( /\ Before(s, Rear(t), dir[t])
      /\ \E c \in Sensors :
           /\ ~Before(nose[t], c, dir[t])
           /\ (c = s /\ IsEntry(s, dir[t])) \/ Before(s, c, dir[t])
           /\ SinceTurn => (turnedAt[t] = 0 \/ Before(turnedAt[t], c, dir[t])) )
    => \A p \in kept[t] : ~Behind(p, s, dir[t])

\* 7, in part. A train is told it may run only onto track kept for it.
Property7 == \A t \in Trains, p \in Pieces :
  (\E c \in CellsOf(p) : ~Before(c, nose[t], dir[t]) /\ ~Before(limit[t], c, dir[t]))
    => p \in kept[t]

\* The requirement: no two trains cover the same piece.
Requirement == \A t, u \in Trains, p \in Pieces :
  t # u => ~(Covers(t, p) /\ Covers(u, p))
=============================================================================
