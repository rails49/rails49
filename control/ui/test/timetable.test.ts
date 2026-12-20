// @vitest-environment happy-dom

/**
 * The Run view's list while a timetable is loaded
 * ([#1345](https://github.com/rails49/control/issues/1345),
 * [#1356](https://github.com/rails49/control/issues/1356)).
 *
 * Three parts, as `requests.test.ts` has. The row the scheduler publishes,
 * the list's rows and what a drag asks are `model/timetable.ts`'s. Then
 * `tc-requests`, which draws them. Then the run view, which reads the row off
 * `tc49/schedule/state/timetable`.
 */

import type { LookEditCell } from "@rails49/look";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "../src/ui/tc-app.js";
import "../src/ui/tc-requests.js";
import {
  reordering,
  requestRows,
  type Listed,
  type RequestRow,
} from "../src/model/requests.js";
import {
  asking,
  done,
  edited,
  entryTyped,
  followed,
  listRows,
  misnamed,
  misrouted,
  moving,
  newest,
  placeOf,
  same,
  starts,
  timetableOf,
  viaWords,
  type Entry,
  type ListRow,
  type Opened,
  type Scheduled,
  type Timetable,
  type TrainStart,
} from "../src/model/timetable.js";
import type { TcApp } from "../src/ui/tc-app.js";
import type { RequestReorder, TcRequests } from "../src/ui/tc-requests.js";
import { requestsStyles } from "../src/ui/tc-requests.styles.js";
import { read } from "./support/cells.js";
import { running, settled } from "./support/shell.js";
import { brokering, joined, said, unbrokered, written } from "./support/session.js";

const ALLOCATION = "tc49/dispatch/state/allocation";
const TIMETABLE = "tc49/schedule/state/timetable";

/** The row as BUS.md gives it: `goods` went to `b` and turned round, and
 *  goes on to `c` once the clock reads 06:12. */
const SAID = {
  timetable: "evening",
  phase: "running",
  record: false,
  start: "06:00",
  repeat: "1d00:00",
  trains: { goods: { at: "a", facing: "A-to-B", leading: "head" } },
  entries: [
    {
      at: "06:02",
      train: "goods",
      to: ["b.A", "b.B"],
      dwell: 2,
      description: "meets the express",
      state: "ended",
      round: 0,
      request: "g1",
      ended: 21_790,
    },
    { at: "06:10", train: "goods", turn: true, state: "ended", round: 0 },
    { at: "06:12", train: "goods", to: ["c.B"], state: "later", round: 0 },
  ],
  at: 12.5,
};

describe("the timetable row", () => {
  /** An entry's `ended` is shown nowhere, and is not read. */
  it("is read as what the page shows, each entry's document fields apart from what became of it", () => {
    expect(timetableOf(SAID)).toEqual({
      name: "evening",
      phase: "running",
      record: false,
      start: 6 * 3600,
      repeat: 86_400,
      trains: { goods: { at: "a", facing: "A-to-B", leading: "head" } },
      entries: [
        {
          entry: {
            at: "06:02",
            train: "goods",
            to: ["b.A", "b.B"],
            dwell: 2,
            description: "meets the express",
          },
          state: "ended",
          round: 0,
          request: "g1",
        },
        { entry: { at: "06:10", train: "goods", turn: true }, state: "ended", round: 0 },
        { entry: { at: "06:12", train: "goods", to: ["c.B"] }, state: "later", round: 0 },
      ],
    });
  });

  it("reads the round each entry's state is for", () => {
    const again = { ...SAID.entries[2], round: 2 };
    expect(timetableOf({ ...SAID, entries: [again] })).toMatchObject({
      entries: [{ state: "later", round: 2 }],
    });
  });

  it("reads an entry after midnight in the time form, and a repeat of a day", () => {
    const late = { at: "1d01:00", train: "goods", to: ["c.B"], state: "later", round: 0 };
    expect(timetableOf({ ...SAID, entries: [late] })).toMatchObject({
      start: 6 * 3600,
      repeat: 86_400,
      entries: [{ entry: { at: "1d01:00", train: "goods", to: ["c.B"] }, state: "later" }],
    });
  });

  it("reads an entry's vias in route order, and none where it has none", () => {
    const via = [["b_1", "b_2.A"], ["c"]];
    const looped = { ...SAID.entries[2], via };
    expect(timetableOf({ ...SAID, entries: [looped, SAID.entries[2]] })).toMatchObject({
      entries: [{ entry: { at: "06:12", train: "goods", to: ["c.B"], via } }, {}],
    });
    expect(timetableOf(SAID)!.entries[2]!.entry).not.toHaveProperty("via");
  });

  /** Stopped at 1d07:30, with `goods` standing in `b`. */
  it("reads a stopped timetable with where it was stopped", () => {
    const stopped = {
      ...SAID,
      phase: "stopped",
      stop: { at: "1d07:30", trains: { goods: { at: "b", facing: "B-to-A", leading: "head" } } },
    };
    expect(timetableOf(stopped)).toMatchObject({
      phase: "stopped",
      trains: { goods: { at: "a", facing: "A-to-B", leading: "head" } },
      stop: { at: "1d07:30", trains: { goods: { at: "b", facing: "B-to-A", leading: "head" } } },
    });
  });

  it("reads no stop where the row has none", () => {
    expect(timetableOf(SAID)).not.toHaveProperty("stop");
  });

  it("reads null where no timetable is loaded", () => {
    expect(timetableOf({ timetable: null, at: 3 })).toBeNull();
  });

  it.each([
    ["no name", { ...SAID, timetable: 7 }],
    ["a phase outside the three", { ...SAID, phase: "paused" }],
    ["the phase over, which is gone", { ...SAID, phase: "over" }],
    ["the phase loaded, which is gone", { ...SAID, phase: "loaded" }],
    ["no entries", { ...SAID, entries: undefined }],
    ["an entry in no known state", { ...SAID, entries: [{ ...SAID.entries[2], state: "lost" }] }],
    ["an entry with no round", { ...SAID, entries: [{ ...SAID.entries[2], round: undefined }] }],
    ["an entry in a round before 0", { ...SAID, entries: [{ ...SAID.entries[2], round: -1 }] }],
    ["an entry in a round that is no whole number", { ...SAID, entries: [{ ...SAID.entries[2], round: 1.5 }] }],
    ["an entry with neither to nor turn", { ...SAID, entries: [{ at: "06:02", train: "goods", state: "later", round: 0 }] }],
    ["an entry with no train", { ...SAID, entries: [{ at: "06:02", to: ["b.A"], state: "later", round: 0 }] }],
    ["an entry at a time with a one-digit hour", { ...SAID, entries: [{ ...SAID.entries[2], at: "6:12" }] }],
    ["an entry at no time", { ...SAID, entries: [{ ...SAID.entries[2], at: "soon" }] }],
    ["an entry with a via that is no list", { ...SAID, entries: [{ ...SAID.entries[2], via: ["b"] }] }],
    ["an entry with vias that are no list", { ...SAID, entries: [{ ...SAID.entries[2], via: "b" }] }],
    ["an entry at a time as a number", { ...SAID, entries: [{ ...SAID.entries[2], at: 22_320 }] }],
    ["no start", { ...SAID, start: undefined }],
    ["a start after day 0", { ...SAID, start: "1d06:00" }],
    ["no repeat", { ...SAID, repeat: undefined }],
    ["a repeat of 0", { ...SAID, repeat: "00:00" }],
    ["a repeat that is no length", { ...SAID, repeat: "a day" }],
    ["a stop that is no object", { ...SAID, phase: "stopped", stop: "1d07:30" }],
    ["a stop with no at", { ...SAID, phase: "stopped", stop: { trains: {} } }],
    ["a stop at no time", { ...SAID, phase: "stopped", stop: { at: "soon", trains: {} } }],
    ["a stop with no trains", { ...SAID, phase: "stopped", stop: { at: "07:30" } }],
    [
      "a train with no leading end",
      { ...SAID, trains: { goods: { at: "a", facing: "A-to-B" } } },
    ],
    [
      "a train led by neither end",
      { ...SAID, trains: { goods: { at: "a", facing: "A-to-B", leading: "front" } } },
    ],
    [
      "a stop with a train standing nowhere",
      { ...SAID, phase: "stopped", stop: { at: "07:30", trains: { goods: { facing: "A-to-B", leading: "head" } } } },
    ],
  ])("is not read with %s", (_, said) => {
    expect(timetableOf(said)).toBeUndefined();
  });
});

/**
 * Each train's start cell (#1676, #2118). The block is the one `stop.trains`
 * names where the row has `stop`, and the one `trains` names otherwise. A
 * train is in place there with its facing and leading end both as recorded
 * or both opposite.
 */
describe("the start cells", () => {
  /** Made with `goods` in `a` and `local` in `c`. Stopped with `goods` in
   *  `b` and `local` not yet named. */
  const MADE = { goods: { at: "a", facing: "A-to-B", leading: "head" }, local: { at: "c", facing: "A-to-B", leading: "head" } };
  const STOP = { at: "07:30", trains: { goods: { at: "b", facing: "B-to-A", leading: "head" } } };

  /** Each train's block, facing and leading end, as recorded. */
  const LIES = new Map<string, TrainStart>([
    ["goods", { at: "b", facing: "B-to-A", leading: "head" }],
    ["local", { at: "c", facing: "A-to-B", leading: "head" }],
  ]);

  function timetable(phase: string, stop?: typeof STOP): Timetable {
    return timetableOf({
      ...SAID,
      phase,
      trains: MADE,
      ...(stop === undefined ? {} : { stop }),
    })!;
  }

  for (const phase of ["stopped", "starting"]) {
    it(`name the block stop.trains names in ${phase} with a stop, and none for a train it does not name`, () => {
      const cells = starts(timetable(phase, STOP), [{ train: "goods", block: "b" }], LIES);
      expect([...cells]).toEqual([["goods", { block: "b", state: "met" }]]);
    });
  }

  it("name the block trains names in starting with no stop", () => {
    const lies = new Map<string, TrainStart>([["goods", { at: "a", facing: "A-to-B", leading: "head" }]]);
    const cells = starts(timetable("starting"), [{ train: "goods", block: "a" }], lies);
    expect([...cells]).toEqual([
      ["goods", { block: "a", state: "met" }],
      ["local", { block: "c", state: "missed" }],
    ]);
  });

  it("are none while the timetable runs", () => {
    expect(starts(timetable("running"), [{ train: "goods", block: "a" }], LIES).size).toBe(0);
  });

  it("are met in the start block, and missed in another, crossing a transit or off the layout", () => {
    const stopped = timetable("stopped", STOP);
    const at = (block: string): Map<string, TrainStart> =>
      new Map([["goods", { at: block, facing: "B-to-A", leading: "head" }]]);
    expect(starts(stopped, [{ train: "goods", block: "b" }], at("b")).get("goods")!.state).toBe("met");
    expect(starts(stopped, [{ train: "goods", block: "a" }], at("a")).get("goods")!.state).toBe("missed");
    expect(starts(stopped, [{ train: "goods", block: null }], at("b")).get("goods")!.state).toBe(
      "missed",
    );
    expect(starts(stopped, [], new Map()).get("goods")!.state).toBe("missed");
  });

  it.each<[string, string, TrainStart["leading"], string]>([
    ["as recorded", "B-to-A", "head", "met"],
    ["turned around, facing and leading end both opposite", "A-to-B", "rear", "met"],
    ["facing the other way led by the recorded end", "A-to-B", "head", "missed"],
    ["facing the recorded way led by the other end", "B-to-A", "rear", "missed"],
  ])("in the start block %s are %s", (_, facing, leading, state) => {
    const lies = new Map<string, TrainStart>([["goods", { at: "b", facing, leading }]]);
    const cells = starts(timetable("stopped", STOP), [{ train: "goods", block: "b" }], lies);
    expect(cells.get("goods")!.state).toBe(state);
  });
});

/** `express` underway, then `goods` waiting, then `local` waiting: the
 *  dispatcher's list, in the order it serves them. */
const LISTED: Listed[] = [
  { id: "e1", train: "express", depart: "c.A", dest: ["a.B"], route: ["c", "sw.side", "a"] },
  { id: "g1", train: "goods", depart: "a.B", dest: ["b.A"] },
  { id: "l1", train: "local", depart: "d.A", dest: ["b.B", "c.B"] },
];

const [EXPRESS, GOODS, LOCAL] = requestRows(LISTED);

/** A timetable named `evening` with these entries. */
function loaded(...entries: Scheduled[]): Timetable {
  return {
    name: "evening",
    phase: "running",
    record: false,
    start: 6 * 3600,
    repeat: 86_400,
    trains: {},
    entries,
  };
}

function to(at: string, train: string, ...ends: string[]): Entry {
  return { at, train, to: ends };
}

describe("the list's rows", () => {
  it("are the request rows where no timetable is loaded", () => {
    expect(listRows(null, [EXPRESS!, GOODS!, LOCAL!])).toEqual([
      { request: EXPRESS },
      { request: GOODS },
      { request: LOCAL },
    ]);
  });

  it("are one per entry: the requests, then the entries to come, then the done ones", () => {
    const entries: Scheduled[] = [
      { entry: to("06:01", "express", "a.B"), state: "ended", round: 0, request: "e0" },
      { entry: to("06:02", "local", "b.B"), state: "rejected", round: 0, request: "l0" },
      { entry: to("06:03", "goods", "b.A"), state: "cancelled", round: 0, request: "g0" },
      { entry: to("06:04", "shunter", "c.A"), state: "skipped", round: 0 },
      { entry: to("06:05", "goods", "b.A"), state: "out", round: 0, request: "g1" },
      { entry: to("06:06", "express", "d.A"), state: "held", round: 0 },
      { entry: to("06:30", "local", "c.B"), state: "later", round: 0 },
    ];
    expect(listRows(loaded(...entries), [GOODS!])).toEqual([
      { entry: entries[4]!.entry, state: "out", request: GOODS },
      { entry: entries[5]!.entry, state: "held" },
      { entry: entries[6]!.entry, state: "later" },
      { entry: entries[0]!.entry, state: "ended" },
      { entry: entries[1]!.entry, state: "rejected" },
      { entry: entries[2]!.entry, state: "cancelled" },
      { entry: entries[3]!.entry, state: "skipped" },
    ]);
  });

  /** An entry out since the round before is still to come, and is not a
   *  request the dispatcher lists. */
  it("put held and later entries after the last request, by round and then place", () => {
    const local = to("06:01", "local", "d.A");
    const goods = to("06:05", "goods", "b.A");
    const express = to("06:20", "express", "a.B");
    const shunter = to("06:40", "shunter", "c.A");
    const rows = listRows(
      loaded(
        { entry: local, state: "later", round: 1 },
        { entry: goods, state: "held", round: 1 },
        { entry: express, state: "out", round: 0, request: "e0" },
        { entry: shunter, state: "later", round: 0 },
      ),
      [LOCAL!],
    );
    expect(rows).toEqual([
      { request: LOCAL },
      { entry: express, state: "out" },
      { entry: shunter, state: "later" },
      { entry: local, state: "later" },
      { entry: goods, state: "held" },
    ]);
  });

  it("put the done entries last, in the row's order", () => {
    const local = to("06:01", "local", "d.A");
    const goods = to("06:05", "goods", "b.A");
    const express = to("06:20", "express", "a.B");
    const rows = listRows(
      loaded(
        { entry: local, state: "skipped", round: 1 },
        { entry: goods, state: "later", round: 1 },
        { entry: express, state: "ended", round: 0, request: "e0" },
      ),
      [],
    );
    expect(rows).toEqual([
      { entry: goods, state: "later" },
      { entry: local, state: "skipped" },
      { entry: express, state: "ended" },
    ]);
  });

  /** Between a request leaving the dispatcher's list and the scheduler's next
   *  row, and before the dispatcher has listed a request just submitted. */
  it("give an out entry whose request is not listed no request row", () => {
    const entry = to("06:05", "goods", "b.A");
    expect(listRows(loaded({ entry, state: "out", round: 0, request: "g1" }), [])).toEqual([
      { entry, state: "out" },
    ]);
  });

  it("put a request no entry names before every entry's row, in the dispatcher's order", () => {
    const out = to("06:05", "goods", "b.A");
    const later = to("06:30", "goods", "c.B");
    const rows = listRows(
      loaded({ entry: out, state: "out", round: 0, request: "g1" }, { entry: later, state: "later", round: 0 }),
      [EXPRESS!, GOODS!, LOCAL!],
    );
    expect(rows).toEqual([
      { request: EXPRESS },
      { entry: out, state: "out", request: GOODS },
      { request: LOCAL },
      { entry: later, state: "later" },
    ]);
  });

  /** The scheduler's row says the entry ended before the page has the
   *  dispatcher's next picture: the request went out as that entry, and is
   *  listed once, as the request's row with the entry's fields. */
  it("give an entry whose request the dispatcher lists one row, out or ended", () => {
    const entry = to("06:05", "goods", "b.A");
    for (const state of ["out", "ended"] as const) {
      expect(listRows(loaded({ entry, state, round: 0, request: "g1" }), [GOODS!])).toEqual([
        { entry, state, request: GOODS },
      ]);
    }
  });

  it("keep a turn-round as the document has it", () => {
    const turn: Entry = { at: "06:10", train: "goods", turn: true };
    expect(listRows(loaded({ entry: turn, state: "held", round: 0 }), [])).toEqual([
      { entry: turn, state: "held" },
    ]);
  });

  /** The dispatcher serves `express` before `goods`, whatever their entries'
   *  times. */
  it("keep the requests in the dispatcher's order, ahead of the entries", () => {
    const goods = to("06:05", "goods", "b.A");
    const held = to("06:06", "local", "a.A");
    const express = to("06:07", "express", "a.B");
    const rows = listRows(
      loaded(
        { entry: goods, state: "out", round: 0, request: "g1" },
        { entry: held, state: "held", round: 0 },
        { entry: express, state: "out", round: 0, request: "e1" },
      ),
      [EXPRESS!, GOODS!],
    );
    expect(rows).toEqual([
      { entry: express, state: "out", request: EXPRESS },
      { entry: goods, state: "out", request: GOODS },
      { entry: held, state: "held" },
    ]);
  });

  it("are done once ended, rejected, cancelled or skipped", () => {
    const entry = to("06:05", "goods", "b.A");
    const states = ["later", "held", "out", "ended", "rejected", "cancelled", "skipped"] as const;
    expect(states.filter((state) => done({ entry, state }))).toEqual([
      "ended",
      "rejected",
      "cancelled",
      "skipped",
    ]);
    expect(done({ request: GOODS! })).toBe(false);
  });
});

describe("where the list scrolls", () => {
  const goods = to("06:05", "goods", "b.A");
  const local = to("06:30", "local", "c.B");
  const turn: Entry = { at: "06:10", train: "goods", turn: true };

  it("is an entry a drag recorded, out at once", () => {
    const was = loaded({ entry: local, state: "later", round: 0 });
    const now = loaded(
      { entry: goods, state: "out", round: 0, request: "g1" },
      { entry: local, state: "later", round: 0 },
    );
    expect(newest(was, now)).toBe(0);
  });

  it("is a turn-round recorded, ended at once", () => {
    const was = loaded({ entry: goods, state: "ended", round: 0, request: "g1" });
    const now = loaded(
      { entry: goods, state: "ended", round: 0, request: "g1" },
      { entry: turn, state: "ended", round: 0 },
    );
    expect(newest(was, now)).toBe(1);
  });

  it.each(["later", "held"] as const)("is an entry that was %s and went out", (state) => {
    const was = loaded({ entry: goods, state, round: 0 }, { entry: turn, state, round: 0 });
    expect(
      newest(was, loaded({ entry: goods, state: "out", round: 0, request: "g1" }, { entry: turn, state, round: 0 })),
    ).toBe(0);
    expect(
      newest(was, loaded({ entry: goods, state, round: 0 }, { entry: turn, state: "ended", round: 0 })),
    ).toBe(1);
  });

  it("is an entry that went out in a later round", () => {
    const ended = loaded({ entry: goods, state: "ended", round: 0, request: "g1" });
    const again = loaded({ entry: goods, state: "later", round: 1, request: "g1" });
    const out = loaded({ entry: goods, state: "out", round: 1, request: "g2" });
    expect(newest(ended, again)).toBeNull();
    expect(newest(again, out)).toBe(0);
    // The round began and the entry went out between two of the scheduler's rows.
    expect(newest(ended, out)).toBe(0);
  });

  it("is the later in the list of two entries that went out in one row", () => {
    const was = loaded({ entry: goods, state: "held", round: 0 }, { entry: local, state: "later", round: 0 });
    const now = loaded(
      { entry: goods, state: "out", round: 0, request: "g1" },
      { entry: local, state: "out", round: 0, request: "l1" },
    );
    expect(newest(was, now)).toBe(1);
  });

  it.each(["ended", "rejected", "cancelled"] as const)("is none for an entry that is %s", (state) => {
    const was = loaded({ entry: goods, state: "out", round: 0, request: "g1" });
    expect(newest(was, loaded({ entry: goods, state, round: 0, request: "g1" }))).toBeNull();
  });

  /** A drag with Record off is a request no entry went out as: the row the
   *  scheduler says next lists the same entries. */
  it("is none for a request no entry went out as", () => {
    const was = loaded({ entry: goods, state: "ended", round: 0, request: "g1" });
    expect(newest(was, loaded({ entry: goods, state: "ended", round: 0, request: "g1" }))).toBeNull();
  });

  it("is none for an entry changed or deleted", () => {
    const was = loaded(
      { entry: goods, state: "out", round: 0, request: "g1" },
      { entry: turn, state: "ended", round: 0 },
      { entry: local, state: "later", round: 0 },
    );
    const moved = { ...goods, at: "06:20", description: "meets the express" };
    expect(
      newest(
        was,
        loaded(
          { entry: turn, state: "ended", round: 0 },
          { entry: moved, state: "out", round: 0, request: "g1" },
          { entry: { ...local, dwell: 2 }, state: "later", round: 0 },
        ),
      ),
    ).toBeNull();
    expect(newest(was, loaded({ entry: turn, state: "ended", round: 0 }))).toBeNull();
  });

  /** An entry out since the round before is passed over for the entries of
   *  this round that went out before it in the list. */
  it("is the last entry gone out in the highest round when the list is first drawn", () => {
    const now = loaded(
      { entry: to("06:01", "local", "d.A"), state: "ended", round: 1, request: "l1" },
      { entry: goods, state: "out", round: 1, request: "g1" },
      { entry: to("06:20", "express", "a.B"), state: "out", round: 0, request: "e0" },
      { entry: local, state: "later", round: 1 },
    );
    expect(newest(null, now)).toBe(1);
  });

  it("is none when the list is first drawn with no entry gone out", () => {
    const now = loaded(
      { entry: goods, state: "skipped", round: 0 },
      { entry: turn, state: "held", round: 0 },
      { entry: local, state: "later", round: 0 },
    );
    expect(newest(null, now)).toBeNull();
    expect(newest(null, loaded())).toBeNull();
    expect(newest(loaded(), null)).toBeNull();
  });

  /** The two may list the same entries: what the other timetable's row says
   *  is not compared with this one's. */
  it("is as when first drawn for another timetable loaded", () => {
    const entries: Scheduled[] = [
      { entry: goods, state: "ended", round: 0, request: "g1" },
      { entry: local, state: "ended", round: 0, request: "l1" },
    ];
    expect(newest(loaded(...entries), { ...loaded(...entries), name: "morning" })).toBe(1);
  });
});

/** The dispatcher's list of `requests.test.ts`: `express` underway, `goods`
 *  waiting, `goods` chained after it, `local` waiting. */
const SERVED = requestRows([
  LISTED[0]!,
  LISTED[1]!,
  { id: "g2", train: "goods", depart: null, dest: ["c.B"], after: "g1" },
  LISTED[2]!,
]);

/** Those four in a timetable's list. `local`'s request went out as no entry,
 *  and three entries that are not out are listed after the requests:
 *
 *      0  06:02  express  e1, underway
 *      1  06:05  goods    g1, waiting
 *      2  06:06  goods    g2, waiting, after g1
 *      3         local    l1, waiting
 *      4  06:03  shunter  later
 *      5  06:30  local    later
 *      6  06:01  local    ended
 */
const EVENING = loaded(
  { entry: to("06:01", "local", "d.A"), state: "ended", round: 0, request: "l0" },
  { entry: to("06:02", "express", "a.B"), state: "out", round: 0, request: "e1" },
  { entry: to("06:03", "shunter", "c.A"), state: "later", round: 0 },
  { entry: to("06:05", "goods", "b.A"), state: "out", round: 0, request: "g1" },
  { entry: to("06:06", "goods", "c.B"), state: "out", round: 0, request: "g2" },
  { entry: to("06:30", "local", "c.B"), state: "later", round: 0 },
);

const MIXED = listRows(EVENING, SERVED);

describe("a drag in a timetable's list", () => {
  it("names the first waiting request from where the row is let go", () => {
    expect(moving(MIXED, SERVED, "l1", 1)).toEqual({ before: "g1" });
    // Over the underway row too: the first waiting request below is `g1`.
    expect(moving(MIXED, SERVED, "l1", 0)).toEqual({ before: "g1" });
    expect(moving(MIXED, SERVED, "l1", 2)).toEqual({ before: "g2" });
  });

  it("names null where the row is let go anywhere below the last request", () => {
    for (let at = 4; at <= MIXED.length; at += 1) {
      expect(moving(MIXED, SERVED, "g2", at)).toEqual({ before: null });
    }
  });

  it("asks nothing where the row is let go where it was, or among the entries below", () => {
    expect(moving(MIXED, SERVED, "g1", 1)).toBeNull();
    expect(moving(MIXED, SERVED, "g1", 2)).toBeNull();
    expect(moving(MIXED, SERVED, "l1", 3)).toBeNull();
    expect(moving(MIXED, SERVED, "l1", 5)).toBeNull();
  });

  it("keeps the rule of the request list: no underway row, no chained row above its own", () => {
    expect(moving(MIXED, SERVED, "e1", MIXED.length)).toBeNull();
    expect(moving(MIXED, SERVED, "g2", 0)).toBeNull();
    expect(moving(MIXED, SERVED, "g1", MIXED.length)).toBeNull();
  });

  /** An entry that is not out has no request, so there is nothing to name. */
  it("asks nothing for a row that is no request", () => {
    expect(moving(MIXED, SERVED, "l0", 6)).toBeNull();
  });

  it("asks what the request list asks where no timetable is loaded", () => {
    const rows = listRows(null, SERVED);
    for (const { id } of SERVED) {
      for (let at = 0; at <= SERVED.length; at += 1) {
        expect(moving(rows, SERVED, id, at)).toEqual(reordering(SERVED, id, at));
      }
    }
  });
});

/** The list, holding the timetable and the requests it was handed, live. */
async function list(
  timetable: Timetable | null,
  requests: readonly RequestRow[] = [],
): Promise<TcRequests> {
  const element = document.createElement("tc-requests");
  element.timetable = timetable;
  element.requests = requests;
  element.live = true;
  document.body.append(element);
  await element.updateComplete;
  return element;
}

/** The heading's words: the title, and the name beside it where one is. */
function heading(element: TcRequests): (string | null)[] {
  const header = element.renderRoot.querySelector("header")!;
  return ["h2", ".name"].map((part) => header.querySelector(part)?.textContent!.trim() ?? null);
}

describe("tc-requests with a timetable", () => {
  afterEach(() => {
    document.body.replaceChildren();
  });

  it("is headed Timetable and the loaded timetable's name", async () => {
    expect(heading(await list(loaded()))).toEqual(["Timetable", "evening"]);
  });

  it("is headed Timetable alone where none is loaded", async () => {
    expect(heading(await list(null, SERVED))).toEqual(["Timetable", null]);
  });

  it("heads its columns as the request list does (#1393)", async () => {
    const element = await list(EVENING, SERVED);
    const headings = [...element.renderRoot.querySelectorAll(".columns > *")];
    expect(headings.map((cell) => cell.textContent!.trim())).toEqual([
      "Time",
      "Train",
      "To",
      "Via",
      "State",
      "",
    ]);
  });

  it("draws each entry's time, train, destination and state, an out one as its request", async () => {
    const element = await list(EVENING, SERVED);
    expect(drawn(element)).toEqual([
      ["06:02", "express", "c.A → a.B", "underway"],
      ["06:05", "goods", "a.B → b.A", "waiting"],
      ["06:06", "goods", "b.A → c.B", "waiting"],
      ["", "local", "d.A → b.B, c.B", "waiting"],
      ["06:03", "shunter", "→ c.A", "later"],
      ["06:30", "local", "→ c.B", "later"],
      ["06:01", "local", "→ d.A", "ended"],
    ]);
  });

  it("draws turn for a turn-round's destination", async () => {
    const turn: Entry = { at: "06:10", train: "goods", turn: true };
    const element = await list(loaded({ entry: turn, state: "held", round: 0 }));
    expect(drawn(element)).toEqual([["06:10", "goods", "turn", "held"]]);
  });

  it("says no entries for a timetable with none, and no requests", async () => {
    const element = await list(loaded());
    expect(element.renderRoot.querySelector(".table > .hint")!.textContent!.trim()).toBe(
      "no entries",
    );
    expect(element.renderRoot.querySelectorAll(".columns > *")).toHaveLength(6);
  });

  it.each(["ended", "rejected", "cancelled", "skipped"] as const)(
    "dims a row that is %s",
    async (state) => {
      const element = await list(
        loaded(
          { entry: to("06:01", "local", "d.A"), state, round: 0 },
          { entry: to("06:02", "local", "c.B"), state: "held", round: 0 },
        ),
      );
      const rows = [...element.renderRoot.querySelectorAll("li")];
      expect(rows.map((row) => row.classList.contains("done"))).toEqual([false, true]);
      expect(rows[1]!.querySelector(".state")!.textContent!.trim()).toBe(state);
    },
  );

  it("dims no row that is later, held or out, and no request", async () => {
    const element = await list(EVENING, SERVED);
    const rows = [...element.renderRoot.querySelectorAll("li")];
    expect(rows.map((row) => row.classList.contains("done"))).toEqual([
      false,
      false,
      false,
      false,
      false,
      false,
      true,
    ]);
    expect(rule(requestsStyles.cssText, "li.done")).toMatch(/opacity:\s*0\.\d+/);
  });

  /** What the row of a request has today (`requests.test.ts`). */
  describe("an out entry's row", () => {
    it("has the cancel, and raises it with the request's id", async () => {
      const element = await list(EVENING, SERVED);
      const seen: string[] = [];
      element.addEventListener("request-cancelled", (event) =>
        seen.push((event as CustomEvent<{ id: string }>).detail.id),
      );
      const rows = [...element.renderRoot.querySelectorAll("li")];
      expect(rows.map((row) => row.querySelector(".cancel") !== null)).toEqual([
        true,
        true,
        true,
        true,
        false,
        false,
        false,
      ]);
      rows[1]!.querySelector<HTMLButtonElement>(".cancel")!.click();
      expect(seen).toEqual(["g1"]);
    });

    it("has the line that says which train it waits for", async () => {
      const waits = { ...SERVED[1]!, note: ["waits for express to pass"] };
      const element = await list(EVENING, [SERVED[0]!, waits, SERVED[2]!, SERVED[3]!]);
      const rows = [...element.renderRoot.querySelectorAll("li")];
      expect(rows.map((row) => row.querySelector(".note")?.textContent!.trim() ?? null)).toEqual([
        null,
        "waits for express to pass",
        null,
        null,
        null,
        null,
        null,
      ]);
    });
  });

  describe("a drag", () => {
    /** A press on the row at `at`, and the rows then picked up. */
    async function pressed(element: TcRequests, at: number): Promise<number> {
      element.renderRoot
        .querySelectorAll("li")
        [at]!.dispatchEvent(new PointerEvent("pointerdown", { button: 0, bubbles: true }));
      await element.updateComplete;
      return element.renderRoot.querySelectorAll("li.held").length;
    }

    it("picks up a waiting request, with an entry or without", async () => {
      const element = await list(EVENING, SERVED);
      const rows = [...element.renderRoot.querySelectorAll("li")];
      expect(rows.map((row) => row.classList.contains("still"))).toEqual([
        true,
        false,
        false,
        false,
        true,
        true,
        true,
      ]);
      expect(await pressed(element, 1)).toBe(1);
    });

    it("does not pick up an entry that is not out", async () => {
      const element = await list(EVENING, SERVED);
      expect(await pressed(element, 4)).toBe(0);
      expect(await pressed(element, 6)).toBe(0);
    });

    /** `held` is an entry's state and also the mark of a row picked up. */
    it("does not draw an entry that is held as picked up", async () => {
      const element = await list(loaded({ entry: to("06:05", "goods", "b.A"), state: "held", round: 0 }));
      expect(element.renderRoot.querySelectorAll("li.held")).toHaveLength(0);
    });

    it("raises a move by the place in the list, and nothing for a refused one", async () => {
      const element = await list(EVENING, SERVED);
      const seen: RequestReorder[] = [];
      element.addEventListener("request-reordered", (event) =>
        seen.push((event as CustomEvent<RequestReorder>).detail),
      );
      element.move("l1", 1);
      element.move("g2", 0);
      element.move("e1", 7);
      expect(seen).toEqual([{ id: "l1", before: "g1" }]);
    });
  });

  /** happy-dom lays nothing out, so these watch which row is asked to scroll
   *  into view. */
  describe("where it scrolls", () => {
    let asked: Element[];
    /** The time drawn on each row asked to scroll, as it read then: the list
     *  keeps its `li`s while their rows move. */
    let seen: (string | null)[];

    beforeEach(() => {
      asked = [];
      seen = [];
      vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(function (
        this: Element,
      ) {
        asked.push(this);
        const time = this.querySelector(".time");
        seen.push(time === null ? null : read(time));
      });
    });

    afterEach(() => {
      vi.restoreAllMocks();
    });

    const gone = to("06:01", "local", "d.A");
    const next = to("06:05", "goods", "b.A");
    const last = to("06:30", "local", "c.B");

    /** The time drawn on each row asked to scroll into view. */
    function times(): (string | null)[] {
      return seen;
    }

    it("is scrolled to the entry that went out last when it is first drawn", async () => {
      await list(
        loaded(
          { entry: gone, state: "ended", round: 0, request: "l0" },
          { entry: next, state: "out", round: 0, request: "g1" },
          { entry: last, state: "later", round: 0 },
        ),
      );
      expect(times()).toEqual(["06:05"]);
    });

    it("is not scrolled when it is first drawn with no entry gone out", async () => {
      await list(loaded({ entry: next, state: "held", round: 0 }, { entry: last, state: "later", round: 0 }));
      expect(asked).toEqual([]);
    });

    it("is scrolled to each entry that goes out, and not for one that ends", async () => {
      const element = await list(
        loaded({ entry: gone, state: "ended", round: 0, request: "l0" }, { entry: next, state: "held", round: 0 }),
      );
      element.timetable = loaded(
        { entry: gone, state: "ended", round: 0, request: "l0" },
        { entry: next, state: "out", round: 0, request: "g1" },
      );
      await element.updateComplete;
      element.timetable = loaded(
        { entry: gone, state: "ended", round: 0, request: "l0" },
        { entry: next, state: "ended", round: 0, request: "g1" },
      );
      await element.updateComplete;
      element.requests = SERVED;
      await element.updateComplete;
      expect(times()).toEqual(["06:01", "06:05"]);
    });

    it("is scrolled to an entry a drag recorded", async () => {
      const element = await list(loaded({ entry: next, state: "later", round: 0 }));
      element.timetable = loaded(
        { entry: next, state: "later", round: 0 },
        { entry: last, state: "out", round: 0, request: "l1" },
      );
      await element.updateComplete;
      expect(times()).toEqual(["06:30"]);
    });

    it("is scrolled for a timetable that arrives after the list was drawn", async () => {
      const element = await list(null, SERVED);
      expect(asked).toEqual([]);
      element.timetable = loaded({ entry: gone, state: "ended", round: 0 }, { entry: last, state: "ended", round: 0 });
      await element.updateComplete;
      expect(times()).toEqual(["06:30"]);
    });

    it("is scrolled again for another timetable", async () => {
      const element = await list(loaded({ entry: gone, state: "ended", round: 0 }, { entry: next, state: "held", round: 0 }));
      expect(times()).toEqual(["06:01"]);
      seen.length = 0;
      element.timetable = { ...loaded({ entry: last, state: "ended", round: 0 }), name: "morning" };
      await element.updateComplete;
      expect(times()).toEqual(["06:30"]);
    });

    it("is not scrolled to an entry that goes out while a cell is open", async () => {
      const element = await list(loaded({ entry: next, state: "held", round: 0 }, { entry: last, state: "later", round: 0 }));
      const time = () => element.renderRoot.querySelectorAll("li")[1]!.querySelector<LookEditCell>(".time look-edit-cell")!;
      time().click();
      await new Promise((resolve) => setTimeout(resolve, 0));
      asked.length = 0;
      element.timetable = loaded(
        { entry: next, state: "out", round: 0, request: "g1" },
        { entry: last, state: "later", round: 0 },
      );
      await element.updateComplete;
      expect(asked).toEqual([]);
      // Nor once it closes: the entry went out while it was open.
      time().renderRoot.querySelector("sl-input")!.dispatchEvent(
        new KeyboardEvent("keydown", { key: "Escape", bubbles: true, composed: true }),
      );
      await element.updateComplete;
      element.timetable = loaded(
        { entry: next, state: "out", round: 0, request: "g1" },
        { entry: last, state: "later", round: 0 },
      );
      await element.updateComplete;
      expect(asked).toEqual([]);
    });

    /** The heading has Start, the Record switch and the menu, and a row
     *  scrolled to the top of what scrolls took it out of view. The rows are
     *  what scrolls: the list is a column, the heading keeps its height and
     *  the rows take what is left. */
    it("scrolls its rows under the heading, which stays in view", async () => {
      const element = await list(loaded({ entry: gone, state: "ended", round: 0 }, { entry: next, state: "held", round: 0 }));
      const scrolled = element.renderRoot.querySelector(".table")!;
      expect(scrolled.querySelector("header")).toBeNull();
      expect(asked.every((row) => scrolled.contains(row))).toBe(true);

      const sheet = requestsStyles.cssText;
      const host = /:host \{([^}]*)\}/.exec(sheet)![1]!;
      expect(host).toMatch(/display:\s*flex/);
      expect(host).toMatch(/flex-direction:\s*column/);
      const rows = rule(sheet, ".table");
      expect(rows).toMatch(/overflow-y:\s*auto/);
      expect(rows).toMatch(/min-height:\s*0/);
      expect(/^\s*header \{([^}]*)\}/m.exec(sheet)![1]!).toMatch(/flex:\s*none/);
    });
  });

  /** The document keeps both, and the list does not show them (#2147). */
  describe("an entry's dwell and description", () => {
    const meets: Entry = { ...to("06:05", "goods", "b.A"), dwell: 2, description: "meets the express" };

    it("are not drawn, out as a request or not", async () => {
      const element = await list(
        loaded(
          { entry: { ...meets, at: "06:01" }, state: "ended", round: 0 },
          { entry: meets, state: "out", round: 0, request: "g1" },
        ),
        SERVED,
      );
      expect(element.renderRoot.querySelectorAll(".dwell, .description")).toHaveLength(0);
      expect(element.renderRoot.textContent).not.toContain("meets the express");
    });

    it("have no rule or column in the stylesheet", () => {
      const sheet = requestsStyles.cssText;
      expect(sheet).not.toMatch(/dwell|description/);
    });
  });
});

describe("the run view's list", () => {
  beforeEach(brokering);

  afterEach(unbrokered);

  /** `goods` waits for `express`, as the dispatcher last refused it. */
  const REFUSED: Listed[] = [
    LISTED[0]!,
    {
      ...LISTED[1]!,
      refused: { reason: "unsafe", obstacles: [{ resource: "c", holder: "express" }] },
    },
    LISTED[2]!,
  ];

  /** `local` has been and gone, `express` and `goods` are out, and `local`
   *  goes again at 06:30. Its request `l1` went out as no entry. */
  const RUNNING = {
    timetable: "evening",
    phase: "running",
    record: false,
    start: "06:00",
    repeat: "1d00:00",
    trains: { goods: { at: "a", facing: "A-to-B", leading: "head" } },
    entries: [
      { at: "06:01", train: "local", to: ["d.A"], state: "ended", round: 0, request: "l0", ended: 21_655 },
      { at: "06:02", train: "express", to: ["a.B"], state: "out", round: 0, request: "e1" },
      { at: "06:05", train: "goods", to: ["b.A"], dwell: 2, state: "out", round: 0, request: "g1" },
      { at: "06:30", train: "local", to: ["c.B"], state: "later", round: 0 },
    ],
  };

  /** A joined session whose picture holds `REFUSED`. */
  async function serving(): Promise<{ shell: TcApp; element: TcRequests }> {
    const shell = await joined();
    await said(shell, ALLOCATION, {
      trains: { goods: "a", express: "c", local: "d" },
      kept: { goods: { pieces: ["a"], told: 1 }, express: { pieces: ["c"], told: 1 }, local: { pieces: ["d"], told: 1 } },
      requests: REFUSED,
    });
    await settled(shell);
    const element = running(shell).renderRoot.querySelector("tc-requests")!;
    return { shell, element };
  }

  const REQUESTS = [
    ["", "express", "c.A → a.B", "underway"],
    ["", "goods", "a.B → b.A", "waiting"],
    ["", "local", "d.A → b.B, c.B", "waiting"],
  ];

  it("is headed Timetable alone and lists the requests before the scheduler has said", async () => {
    const { element } = await serving();
    expect(heading(element)).toEqual(["Timetable", null]);
    expect(drawn(element)).toEqual(REQUESTS);
  });

  it("lists the timetable the scheduler says is loaded, under its name", async () => {
    const { shell, element } = await serving();
    await said(shell, TIMETABLE, RUNNING);
    expect(heading(element)).toEqual(["Timetable", "evening"]);
    expect(drawn(element)).toEqual([
      ["06:02", "express", "c.A → a.B", "underway"],
      ["06:05", "goods", "a.B → b.A", "waiting"],
      ["", "local", "d.A → b.B, c.B", "waiting"],
      ["06:30", "local", "→ c.B", "later"],
      ["06:01", "local", "→ d.A", "ended"],
    ]);
  });

  it("lists an entry after midnight at its time in the time form", async () => {
    const { shell, element } = await serving();
    const late = { at: "1d01:00", train: "local", to: ["c.B"], state: "later", round: 0 };
    await said(shell, TIMETABLE, { ...RUNNING, entries: [...RUNNING.entries, late] });
    expect(drawn(element).slice(3, 5)).toEqual([
      ["06:30", "local", "→ c.B", "later"],
      ["1d01:00", "local", "→ c.B", "later"],
    ]);
  });

  /** The retained rows arrive in no fixed order. */
  it("lists it where the scheduler's row came before the dispatcher's picture", async () => {
    const shell = await joined();
    await said(shell, TIMETABLE, RUNNING);
    const element = running(shell).renderRoot.querySelector("tc-requests")!;
    expect(drawn(element).map(([time, , , state]) => [time, state])).toEqual([
      ["06:02", "out"],
      ["06:05", "out"],
      ["06:30", "later"],
      ["06:01", "ended"],
    ]);
  });

  it("keeps the waits-for line and the cancel on an out entry's row", async () => {
    const { shell, element } = await serving();
    await said(shell, TIMETABLE, RUNNING);
    const goods = element.renderRoot.querySelectorAll("li")[1]!;
    expect(goods.querySelector(".note")!.textContent!.trim()).toBe("waits for express to pass");
    goods.querySelector<HTMLButtonElement>(".cancel")!.click();
    expect(written()).toEqual([
      { topic: "tc49/dispatch/cancel_wanted", payload: { id: "g1" } },
    ]);
  });

  it("writes one reorder_wanted for a waiting row let go above an out entry", async () => {
    const { shell, element } = await serving();
    await said(shell, TIMETABLE, RUNNING);
    element.move("l1", 1);
    expect(written()).toEqual([
      { topic: "tc49/dispatch/reorder_wanted", payload: { id: "l1", before: "g1" } },
    ]);
  });

  it("lists the requests again once the row says no timetable is loaded", async () => {
    const { shell, element } = await serving();
    await said(shell, TIMETABLE, RUNNING);
    await said(shell, TIMETABLE, { timetable: null });
    expect(heading(element)).toEqual(["Timetable", null]);
    expect(drawn(element)).toEqual(REQUESTS);
  });
});

/** What the list draws, a row at a time: its time, where it has one, its
 *  train, where it goes and its state. */
function drawn(element: TcRequests): (string | null)[][] {
  return [...element.renderRoot.querySelectorAll("li")].map((row) =>
    [".time", ".train", ".way", ".state"].map(
      (part) => {
        const cell = row.querySelector(part);
        return cell === null ? null : read(cell);
      },
    ),
  );
}

/** The declarations of the rule for `selector`, at the start of a line. */
function rule(sheet: string, selector: string): string {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(`^\\s*${escaped} \\{([^}]*)\\}`, "m").exec(sheet)![1]!;
}

/** What a person types in an entry's cells, and which row is open
 *  ([#1358](https://github.com/rails49/control/issues/1358),
 *  [#2148](https://github.com/rails49/rails49/issues/2148)). */
describe("an entry typed in", () => {
  /** The dispatcher's list: `express` underway, `goods` waiting, and `local`
   *  waiting on a request no entry went out as. */
  const SERVED = requestRows(LISTED);

  /** `goods` to `b.A` at 06:02, standing two minutes there. */
  const GOODS: Entry = {
    at: "06:02",
    train: "goods",
    to: ["b.A"],
    dwell: 2,
    description: "meets the express",
  };

  /** An entry with no dwell and no description. */
  const BARE: Entry = { at: "06:30", train: "local", to: ["c.B"] };

  /** A turn-round. */
  const TURN: Entry = { at: "06:10", train: "goods", turn: true };

  describe("an entry with a field typed", () => {
    it("has a time typed as HH:MM, day 0 said without its day", () => {
      expect(edited(GOODS, "at", "06:10")).toEqual({ ...GOODS, at: "06:10" });
      expect(edited(GOODS, "at", "0d06:10")).toEqual({ ...GOODS, at: "06:10" });
      expect(edited(GOODS, "at", " 23:59 ")).toEqual({ ...GOODS, at: "23:59" });
    });

    it("keeps the day of a time typed with one", () => {
      expect(edited(GOODS, "at", "1d06:10")).toEqual({ ...GOODS, at: "1d06:10" });
    });

    it.each(["", "soon", "0610", "6:10", "24:00", "06:60"])("is not changed by %j, which is no time", (words) => {
      expect(edited(GOODS, "at", words)).toBeNull();
    });

    it("is not changed by the time it has", () => {
      expect(edited(GOODS, "at", "06:02")).toBeNull();
    });

    it("has a dwell typed as whole minutes", () => {
      expect(edited(GOODS, "dwell", "5")).toEqual({ ...GOODS, dwell: 5 });
      expect(edited(BARE, "dwell", " 3 ")).toEqual({ ...BARE, dwell: 3 });
    });

    /** A dwell of 0 is the key left out (BUS.md). */
    it.each(["0", ""])("has no dwell with %j typed", (words) => {
      expect(edited(GOODS, "dwell", words)).toEqual({
        at: "06:02",
        train: "goods",
        to: ["b.A"],
        description: "meets the express",
      });
    });

    it.each(["-1", "1.5", "two", "1e2"])("is not changed by a dwell of %j", (words) => {
      expect(edited(GOODS, "dwell", words)).toBeNull();
    });

    it("is not changed by the dwell it has, 0 where it has none", () => {
      expect(edited(GOODS, "dwell", "2")).toBeNull();
      expect(edited(BARE, "dwell", "0")).toBeNull();
      expect(edited({ ...BARE, dwell: 0 }, "dwell", "")).toBeNull();
    });

    /** A turn-round has no dwell, and the scheduler drops one that has. */
    it("is given no dwell where it is a turn-round", () => {
      expect(edited(TURN, "dwell", "2")).toBeNull();
    });

    it("has a description typed, the space round it dropped", () => {
      expect(edited(BARE, "description", " via the loop ")).toEqual({
        ...BARE,
        description: "via the loop",
      });
      expect(edited(TURN, "description", "runs round")).toEqual({
        ...TURN,
        description: "runs round",
      });
    });

    it("has no description once it is emptied", () => {
      expect(edited(GOODS, "description", " ")).toEqual({
        at: "06:02",
        train: "goods",
        to: ["b.A"],
        dwell: 2,
      });
    });

    it("is not changed by the description it has, or by none where it has none", () => {
      expect(edited(GOODS, "description", "meets the express")).toBeNull();
      expect(edited(BARE, "description", "")).toBeNull();
    });

    it("has its arrival ends typed: a block, or a block with an end", () => {
      expect(edited(GOODS, "to", "c")).toEqual({ ...GOODS, to: ["c"] });
      expect(edited(GOODS, "to", "c.B")).toEqual({ ...GOODS, to: ["c.B"] });
    });

    it("has several arrival ends in the order typed, the space round each dropped", () => {
      expect(edited(GOODS, "to", " dn_e ,up_e.B,  c.A ")).toEqual({
        ...GOODS,
        to: ["dn_e", "up_e.B", "c.A"],
      });
    });

    it("is not changed by the arrival ends it has", () => {
      expect(edited(GOODS, "to", "b.A")).toBeNull();
      expect(edited({ ...GOODS, to: ["b", "c.A"] }, "to", "b, c.A")).toBeNull();
    });

    /** `misnamed` says why such ends are refused. */
    it.each([
      ["", []],
      [" , ", []],
      ["b.C", ["b.C"]],
      ["b, b.A", ["b", "b.A"]],
    ])("has the arrival ends typed as %j, good or not", (words, to) => {
      expect(edited(GOODS, "to", words)).toEqual({ ...GOODS, to });
    });

    /** A turn-round has no arrival ends to change. */
    it("is given no arrival ends where it is a turn-round", () => {
      expect(edited(TURN, "to", "b")).toBeNull();
    });

    it("has its vias typed in route order: ends split at commas, vias at >", () => {
      expect(edited(GOODS, "via", "b > c.A, d")).toEqual({ ...GOODS, via: [["b"], ["c.A", "d"]] });
      expect(edited(GOODS, "via", " station_b_1 ,station_b_2>station_c_1 ")).toEqual({
        ...GOODS,
        via: [["station_b_1", "station_b_2"], ["station_c_1"]],
      });
    });

    it("has no via once the field is emptied", () => {
      expect(edited({ ...GOODS, via: [["c"]] }, "via", " ")).toEqual(GOODS);
    });

    it("is not changed by the vias it has, or by none where it has none", () => {
      expect(edited({ ...GOODS, via: [["b", "c"], ["d"]] }, "via", "b,c > d")).toBeNull();
      expect(edited(GOODS, "via", "")).toBeNull();
    });

    /** `misrouted` says why such vias are refused. */
    it.each([
      [" > b", [[], ["b"]]],
      ["b >", [["b"], []]],
      ["b > b", [["b"], ["b"]]],
    ])("has the vias typed as %j, good or not", (words, via) => {
      expect(edited(GOODS, "via", words)).toEqual({ ...GOODS, via });
    });

    it("is given no vias where it is a turn-round", () => {
      expect(edited(TURN, "via", "b")).toBeNull();
    });
  });

  describe("arrival ends typed", () => {
    const BLOCKS = ["a", "b", "dn_e", "up_e"];

    it.each(["a", "b.A", "dn_e, up_e.B", " a.B ,b ", "a, b,"])("are good as %j", (words) => {
      expect(misnamed(BLOCKS, words)).toBeNull();
    });

    it.each(["", "  ", " , "])("are refused as none for %j", (words) => {
      expect(misnamed(BLOCKS, words)).toBe("no arrival end");
    });

    it.each([
      ["b.C", "b.C: the end is A or B"],
      ["a, b.", "b.: the end is A or B"],
      ["a.a", "a.a: the end is A or B"],
    ])("are refused for an end other than A or B in %j", (words, why) => {
      expect(misnamed(BLOCKS, words)).toBe(why);
    });

    it("are refused for a block the railroad does not have, named", () => {
      expect(misnamed(BLOCKS, "a, dn_w.A")).toBe("the railroad has no block dn_w");
      expect(misnamed([], "a")).toBe("the railroad has no block a");
    });

    it.each([
      ["dn_e, dn_e", "dn_e"],
      ["dn_e, dn_e.A", "dn_e"],
      ["up_e.A, a, up_e.B", "up_e"],
      ["b.B, b", "b"],
    ])("are refused for a block named twice in %j, named", (words, block) => {
      expect(misnamed(BLOCKS, words)).toBe(`${block} is named twice`);
    });
  });

  describe("vias typed", () => {
    const BLOCKS = ["a", "b", "dn_e", "up_e"];

    it.each(["", "  ", "a", "b.A > dn_e, up_e.B", "b > b", "b.A > b.B", "a > b,"])(
      "are good as %j",
      (words) => {
        expect(misrouted(BLOCKS, words)).toBeNull();
      },
    );

    it.each([">", "a >", "> a", "a > > b", "a > , > b", "a >  "])(
      "are refused for a via that names no end in %j",
      (words) => {
        expect(misrouted(BLOCKS, words)).toBe("a via names no end");
      },
    );

    it.each([
      ["b.C", "b.C: the end is A or B"],
      ["a > b.", "b.: the end is A or B"],
    ])("are refused for an end other than A or B in %j", (words, why) => {
      expect(misrouted(BLOCKS, words)).toBe(why);
    });

    it("are refused for a block the railroad does not have, named", () => {
      expect(misrouted(BLOCKS, "a > z.A")).toBe("the railroad has no block z");
    });

    it.each([
      ["dn_e, dn_e", "dn_e"],
      ["a > dn_e.A, dn_e", "dn_e"],
      ["up_e.A, up_e.B", "up_e"],
    ])("are refused for a block named twice within one via in %j, named", (words, block) => {
      expect(misrouted(BLOCKS, words)).toBe(`${block} is named twice`);
    });
  });

  describe("a cell's words", () => {
    const BLOCKS = ["a", "b"];
    /** From 06:00 for one day. */
    const DAY = { start: 6 * 3600, repeat: 86400 };
    const typed = (entry: Entry, field: "at" | "to" | "via", words: string) =>
      entryTyped(entry, field, words, DAY, BLOCKS);

    it.each([
      ["at", "06:10", { ...GOODS, at: "06:10" }],
      ["to", "a, b.B", { ...GOODS, to: ["a", "b.B"] }],
      ["via", "a > b.B", { ...GOODS, via: [["a"], ["b.B"]] }],
    ] as const)("make the entry as it should read for %s typed as %j", (field, words, now) => {
      expect(typed(GOODS, field, words)).toEqual(now);
    });

    it.each([
      ["at", "05:00", "before the start 06:00"],
      ["to", "a, z", "the railroad has no block z"],
      ["via", "a >", "a via names no end"],
    ] as const)("are refused for %s typed as %j, with the check's reason", (field, words, why) => {
      expect(typed(GOODS, field, words)).toBe(why);
    });

    it("are refused with no reason as a time that is no time", () => {
      expect(typed(GOODS, "at", "soon")).toBe("");
    });

    it.each([
      ["at", " 06:02 "],
      ["to", "b.A"],
      ["via", ""],
    ] as const)("make nothing for %s typed as %j, which changes nothing", (field, words) => {
      expect(typed(GOODS, field, words)).toBeNull();
    });

    it("make nothing for ends that name a block the railroad no longer has, as the entry does", () => {
      expect(typed({ ...BARE, to: ["z"] }, "to", "z")).toBeNull();
    });

    it("make nothing for a turn-round's To or Via", () => {
      expect(typed(TURN, "to", "a")).toBeNull();
      expect(typed(TURN, "via", "a")).toBeNull();
    });
  });

  describe("vias written", () => {
    it("joins the ends of one via with commas and vias with >", () => {
      expect(viaWords([["b_1", "b_2"], ["c_1.A"]])).toBe("b_1, b_2 > c_1.A");
    });

    it("writes nothing for no via", () => {
      expect(viaWords([])).toBe("");
    });

    it("writes what the Via field reads back as the same vias", () => {
      const via = [["b.A", "dn_e"], ["up_e.B"]];
      expect(edited(GOODS, "via", viaWords(via))).toEqual({ ...GOODS, via });
    });
  });

  describe("two entries", () => {
    it("are the same with every field of the document equal", () => {
      expect(same(GOODS, { ...GOODS, to: ["b.A"] })).toBe(true);
      expect(same(TURN, { ...TURN })).toBe(true);
    });

    it("are the same where one leaves out a dwell of 0 or an empty description", () => {
      expect(same(BARE, { ...BARE, dwell: 0, description: "" })).toBe(true);
    });

    it.each([
      ["time", { at: "06:03" }],
      ["train", { train: "local" }],
      ["arrival ends", { to: ["b.A", "c.B"] }],
      ["dwell", { dwell: 3 }],
      ["description", { description: "" }],
    ])("are not the same with another %s", (_, other) => {
      expect(same(GOODS, { ...GOODS, ...other })).toBe(false);
    });

    it("are not the same where one has a via, or another via", () => {
      expect(same(BARE, { ...BARE, via: [["a"]] })).toBe(false);
      expect(same({ ...BARE, via: [["a"], ["b"]] }, { ...BARE, via: [["a", "b"]] })).toBe(false);
      expect(same({ ...BARE, via: [["a"], ["b"]] }, { ...BARE, via: [["a"], ["b"]] })).toBe(true);
    });

    it("are not the same where one is a turn-round", () => {
      expect(same(TURN, { at: "06:10", train: "goods", to: ["b.A"] })).toBe(false);
    });
  });

  describe("the open row", () => {
    const later: Entry = { at: "06:30", train: "local", to: ["c.B"] };

    /** `GOODS`, a turn-round and `later`, in that order. */
    const rows: ListRow[] = [
      { entry: GOODS, state: "ended" },
      { entry: TURN, state: "held" },
      { entry: later, state: "later" },
    ];

    const open = (entry: Entry, sent: Entry | null = null): Opened => ({ entry, sent });

    it("is none once a row asked for its entry to be deleted", () => {
      expect(asking(open(later), { ...later }, null)).toBeNull();
    });

    it("keeps what a row asked its entry to read", () => {
      const moved = { ...later, at: "06:00" };
      expect(asking(open(later), later, moved)).toEqual(open(later, moved));
      expect(asking(null, later, moved)).toBeNull();
    });

    /** The trash icon of another row, or a cell of another row left. */
    it("stays as it is where a row asked something of another entry", () => {
      expect(asking(open(later), GOODS, null)).toEqual(open(later));
      expect(asking(open(later), GOODS, { ...GOODS, at: "06:03" })).toEqual(open(later));
    });

    it("stays where new rows list its entry as it read", () => {
      expect(followed(open(later), rows)).toEqual(open(later));
      // The scheduler has not taken the change yet.
      const asked = open(later, { ...later, at: "06:00" });
      expect(followed(asked, rows)).toEqual(asked);
    });

    /** A changed time moves the entry in the scheduler's row, and entries
     *  carry no id. */
    it("is the row that reads as the change asked, once new rows list one", () => {
      const moved = { ...later, at: "06:00" };
      const said: ListRow[] = [
        { entry: moved, state: "held" },
        { entry: GOODS, state: "ended" },
        { entry: TURN, state: "held" },
      ];
      expect(followed(open(later, moved), said)).toEqual(open(moved));
    });

    it("is none once no row lists its entry", () => {
      expect(followed(open(BARE, null), rows.slice(0, 2))).toBeNull();
      expect(followed(null, rows)).toBeNull();
    });

    /** The scheduler changes the first in the timetable of two entries that
     *  read the same. The second is the request `g1`, so its row is above the
     *  first's. */
    it("is at the row of the first in the timetable of two entries that read the same", () => {
      const timetable = loaded(
        { entry: TURN, state: "held", round: 0 },
        { entry: { ...TURN }, state: "out", round: 0, request: "g1" },
      );
      const twice = listRows(timetable, SERVED);
      expect(twice[1]!.request?.id).toBe("g1");
      expect(placeOf(twice, timetable, TURN)).toBe(3);
      expect(placeOf(twice, timetable, { ...TURN, at: "07:00" })).toBe(-1);
      expect(placeOf(twice, null, TURN)).toBe(-1);
    });

    it("is at its own row of two entries that differ only in their vias, and follows a change to it", () => {
      const round = { ...later, via: [["a"], ["b"]] };
      const straight = { ...later, via: [["a", "b"]] };
      const timetable = loaded(
        { entry: round, state: "later", round: 0 },
        { entry: straight, state: "later", round: 0 },
      );
      const both = listRows(timetable, []);
      expect(both).toHaveLength(2);
      expect(placeOf(both, timetable, straight)).toBe(1);
      expect(placeOf(both, timetable, round)).toBe(0);
      const described = { ...straight, description: "the long way" };
      const said: ListRow[] = [both[0]!, { entry: described, state: "later" }];
      expect(followed(asking(open(straight), straight, described), said)).toEqual({
        entry: described,
        sent: null,
      });
    });
  });
});
