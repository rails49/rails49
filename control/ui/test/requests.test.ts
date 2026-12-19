// @vitest-environment happy-dom

/**
 * The request list: one row per request the dispatcher holds, in the order it
 * serves them, a cancel on each and a drag to reorder the waiting ones
 * ([ADR-0080](../../docs/adr/0080-the-waiting-requests-are-a-list-a-person-orders.md),
 * [#829](https://github.com/rails49/control/issues/829)).
 *
 * Three parts. The rows and what a drag asks are `model/requests.ts`'s, a
 * seam of their own. Then `tc-requests`, which draws the rows it is handed and
 * raises an event only where the model says a drag is a move. Then the run
 * view, which reads the rows off `state/allocation` and writes the one frame
 * each gesture means.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "../src/ui/tc-app.js";
import "../src/ui/tc-requests.js";
import { reordering, requestRows, type Listed, type RequestRow } from "../src/model/requests.js";
import type { LookEditCell } from "@rails49/look";
import type SlInput from "@shoelace-style/shoelace/dist/components/input/input.js";
import { timetableOf, type Entry, type Scheduled, type Timetable } from "../src/model/timetable.js";
import type { TcApp } from "../src/ui/tc-app.js";
import type { RequestReorder, TcRequests } from "../src/ui/tc-requests.js";
import { columnHeading } from "../src/ui/shared.styles.js";
import { requestsStyles } from "../src/ui/tc-requests.styles.js";
import { read } from "./support/cells.js";
import { nameOf } from "./support/named.js";
import { running, settled } from "./support/shell.js";
import { brokering, joined, said, unbrokered, written } from "./support/session.js";

const ALLOCATION = "tc49/dispatch/state/allocation";

/** `express` underway, then `goods` waiting, then `goods` chained after its
 *  first request, then `local` waiting. */
const LISTED: Listed[] = [
  { id: "e1", train: "express", depart: "c.A", dest: ["a.B"], route: ["c", "sw.side", "a"] },
  { id: "g1", train: "goods", depart: "a.B", dest: ["b.A"] },
  { id: "g2", train: "goods", depart: null, dest: ["c.B"], after: "g1" },
  { id: "l1", train: "local", depart: "d.A", dest: ["b.B", "c.B"] },
];

const ROWS = requestRows(LISTED);

describe("the rows", () => {
  it("are one per request in list order: train, from, to, waiting or underway", () => {
    expect(ROWS).toEqual([
      { id: "e1", train: "express", from: ["c.A"], to: ["a.B"], state: "underway" },
      { id: "g1", train: "goods", from: ["a.B"], to: ["b.A"], state: "waiting" },
      { id: "g2", train: "goods", from: ["b.A"], to: ["c.B"], state: "waiting", after: "g1" },
      { id: "l1", train: "local", from: ["d.A"], to: ["b.B", "c.B"], state: "waiting" },
    ]);
  });

  it("carry a request's vias, and none on a request with none", () => {
    const [plain, through] = requestRows([
      { id: "g1", train: "goods", depart: "a.B", dest: ["b.A"], via: [] },
      { id: "l1", train: "local", depart: "d.A", dest: ["a.B"], via: [["b.A", "b.B"], ["c.A"]] },
    ]);
    expect(plain).not.toHaveProperty("via");
    expect(through!.via).toEqual([["b.A", "b.B"], ["c.A"]]);
  });

  it("carry the train a request joins, and none on a request that joins none", () => {
    const [plain, joining] = requestRows([
      { id: "g1", train: "goods", depart: "a.B", dest: ["b.A"] },
      { id: "g2", train: "goods", depart: "a.B", dest: ["siding.A", "siding.B"], join: "ore" },
    ]);
    expect(plain).not.toHaveProperty("join");
    expect(joining!.join).toBe("ore");
  });

  it("mark a join whose last move is granted, and no other", () => {
    const [waiting, granted] = requestRows([
      { id: "g1", train: "goods", depart: "a.B", dest: ["b.A", "b.B"], join: "ore" },
      { id: "g2", train: "local", depart: "c.A", dest: ["d.A", "d.B"], join: "ore", join_granted: true },
    ]);
    expect(waiting).not.toHaveProperty("joinGranted");
    expect(granted!.joinGranted).toBe(true);
  });

  /** A chained request starts where the one it follows ends, and that one
   *  is in the list for as long as it has not. */
  it("gives a chained request whose earlier one is gone no start", () => {
    const [row] = requestRows([
      { id: "g2", train: "goods", depart: null, dest: ["c.B"], after: "g1" },
    ]);
    expect(row!.from).toEqual([]);
  });
});

describe("a reorder", () => {
  it("names the row it lands in front of", () => {
    expect(reordering(ROWS, "l1", 1)).toEqual({ before: "g1" });
  });

  it("names null for the end of the list", () => {
    expect(reordering(ROWS, "g2", ROWS.length)).toEqual({ before: null });
  });

  /** The dispatcher drops a move in front of a request that has started, and
   *  among the waiting ones in front of the first is the same place. */
  it("lands in front of the first waiting row past an underway one", () => {
    expect(reordering(ROWS, "l1", 0)).toEqual({ before: "g1" });
  });

  it("asks nothing where the row is let go where it was", () => {
    expect(reordering(ROWS, "g1", 1)).toBeNull();
    expect(reordering(ROWS, "g1", 2)).toBeNull();
  });

  it("is refused for an underway row", () => {
    expect(reordering(ROWS, "e1", ROWS.length)).toBeNull();
  });

  it("is refused for a chained row above the one it follows", () => {
    expect(reordering(ROWS, "g2", 0)).toBeNull();
    expect(reordering(ROWS, "g2", 1)).toBeNull();
    // Nor can the one it follows go below it, which is the same order.
    expect(reordering(ROWS, "g1", ROWS.length)).toBeNull();
  });
});

/** The list, holding the rows it was handed, live. */
async function list(requests: RequestRow[]): Promise<TcRequests> {
  const element = document.createElement("tc-requests");
  element.requests = requests;
  element.live = true;
  document.body.append(element);
  await element.updateComplete;
  return element;
}

/** What the list draws, one row at a time. */
function drawn(element: TcRequests): string[][] {
  return [...element.renderRoot.querySelectorAll("li")].map((row) =>
    [".train", ".way", ".state"].map((part) => row.querySelector(part)!.textContent!.trim()),
  );
}

/** The declarations of the rule for `selector`, at the start of a line. */
function rule(sheet: string, selector: string): string {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(`^\\s*${escaped} \\{([^}]*)\\}`, "m").exec(sheet)![1]!;
}

/** The moves the list raised while `act` ran. */
function reorders(element: TcRequests, act: () => void): RequestReorder[] {
  const seen: RequestReorder[] = [];
  const hear = (event: Event) => seen.push((event as CustomEvent<RequestReorder>).detail);
  element.addEventListener("request-reordered", hear);
  act();
  element.removeEventListener("request-reordered", hear);
  return seen;
}

describe("tc-requests", () => {
  afterEach(() => {
    document.body.replaceChildren();
  });

  it("draws a row per request: train, from and to, and its state", async () => {
    const element = await list(ROWS);
    expect(drawn(element)).toEqual([
      ["express", "c.A → a.B", "underway"],
      ["goods", "a.B → b.A", "waiting"],
      ["goods", "b.A → c.B", "waiting"],
      ["local", "d.A → b.B, c.B", "waiting"],
    ]);
  });

  /** Where a row says what it waits for, before that (#1442). */
  it("says driven by a throttle under each request of a held train", async () => {
    const element = await list([
      { id: "g1", train: "goods", from: ["a.B"], to: ["b.A"], state: "waiting", taken: true,
        note: ["waits for express to pass"] },
      { id: "l1", train: "local", from: ["d.A"], to: ["b.B"], state: "waiting" },
    ]);
    const notes = [...element.renderRoot.querySelectorAll("li")].map((row) =>
      [...row.querySelectorAll(".note")].map((line) => line.textContent!.trim()),
    );
    expect(notes).toEqual([["driven by a throttle", "waits for express to pass"], []]);
  });

  /** The list is a table (#1393): the same columns with a timetable or
   *  without, the action's unlabelled. */
  it("heads its columns Time, Train, To, Via and State", async () => {
    const element = await list(ROWS);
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

  /** With no rows the headings are drawn all the same, and the hint is under
   *  them, in what scrolls. */
  it("heads its columns with no requests, the hint under the headings", async () => {
    const element = await list([]);
    const headings = [...element.renderRoot.querySelectorAll(".columns > *")];
    expect(headings.map((cell) => cell.textContent!.trim())).toEqual([
      "Time",
      "Train",
      "To",
      "Via",
      "State",
      "",
    ]);
    const hint = element.renderRoot.querySelector(".table > .hint")!;
    expect(hint.textContent!.trim()).toBe("no requests");
    expect(hint.previousElementSibling!.classList.contains("columns")).toBe(true);
  });

  it("leaves Time empty on a request's row", async () => {
    const element = await list(ROWS);
    const row = element.renderRoot.querySelector("li")!;
    expect(row.querySelector(".time")!.textContent!.trim()).toBe("");
  });

  /** The document keeps both, and the list does not show them (#2147). */
  it("draws no Dwell or Description cell, with a timetable or without", async () => {
    const element = await list(ROWS);
    expect(element.renderRoot.querySelectorAll(".dwell, .description")).toHaveLength(0);
    element.timetable = {
      name: "evening", phase: "running", record: false, start: 21_600, repeat: 86_400, trains: {},
      entries: [{ entry: { at: "06:30", train: "local", to: ["c.B"], dwell: 2, description: "meets" },
        state: "later", round: 0 }],
    };
    await element.updateComplete;
    expect(element.renderRoot.querySelectorAll(".dwell, .description")).toHaveLength(0);
  });

  /** The headings stay in view at the top of what scrolls, over the rows
   *  scrolled under them. A row the list scrolls to lands under the
   *  headings, not behind them: the scroll stops their height short. */
  it("keeps its column headings at the top of what scrolls", async () => {
    const element = await list(ROWS);
    const scrolled = element.renderRoot.querySelector(".table")!;
    expect(scrolled.firstElementChild!.classList.contains("columns")).toBe(true);
    expect(scrolled.querySelectorAll("li")).toHaveLength(ROWS.length);
    const sheet = requestsStyles.cssText;
    expect(rule(sheet, ".table")).toMatch(/overflow-y:\s*auto/);
    expect(rule(sheet, ".columns")).toContain(columnHeading.cssText);
    // The heading row is a line of 1rem and 0.2rem above and below it.
    expect(rule(sheet, ".table")).toMatch(/scroll-padding-top:\s*1\.4rem/);
  });

  /** Every other row takes the stripe shade, and no line divides two rows.
   *  The note line is inside its row's `li`, so it shares its stripe. A row picked up is marked over its stripe, and a done
   *  row is dimmed with it. */
  it("stripes every other row and rules no line between rows", () => {
    const sheet = requestsStyles.cssText;
    expect(rule(sheet, "li:nth-child(even)")).toMatch(/background:\s*var\(--stripe\)/);
    expect(sheet).not.toContain("li + li");
    expect(sheet).not.toMatch(/border-top/);
    expect(rule(sheet, "li.held")).toMatch(/background:\s*var\(--rule\)/);
    expect(sheet.indexOf("li.held {")).toBeGreaterThan(sheet.indexOf("li:nth-child(even) {"));
  });

  /** Each row lines its cells up with the headings' columns: the rows take
   *  the table's columns. */
  it("lines every row's cells up with the headings", () => {
    const sheet = requestsStyles.cssText;
    for (const part of ["ul", "li", ".columns"]) {
      expect(rule(sheet, part)).toMatch(/grid-template-columns:\s*subgrid/);
    }
    expect(rule(sheet, ".note")).toMatch(/grid-column:\s*train\s*\/\s*-1/);
  });

  /** A row that is done is dimmed, and a dimmed input reads as one that
   *  cannot be typed in. */
  it("does not dim a done row while its cell is an input, and lets its words be selected", () => {
    const sheet = requestsStyles.cssText;
    expect(rule(sheet, "li.done")).toMatch(/opacity:\s*0\.\d+/);
    expect(rule(sheet, "li.done.editing")).toMatch(/opacity:\s*1;/);
    expect(sheet.indexOf("li.done.editing {")).toBeGreaterThan(sheet.indexOf("li.done {"));
    expect(rule(sheet, "li.editing")).toMatch(/-webkit-user-select:\s*text/);
  });

  /** The name's rule wraps it at any character and sets no ellipsis (#1305). */
  it("draws a long train name whole, wrapped and not cut short", async () => {
    const long = "Trans Europ Express Rheingold, second section";
    const element = await list(
      requestRows([{ id: "t1", train: long, depart: "a.B", dest: ["b.A"] }]),
    );
    expect(drawn(element)[0]![0]).toBe(long);

    const train = /^\s*\.train \{([^}]*)\}/m.exec(requestsStyles.cssText)![1]!;
    expect(train).toContain("overflow-wrap: anywhere");
    expect(train).not.toContain("nowrap");
    expect(requestsStyles.cssText).not.toContain("text-overflow");
  });

  /** Safari stops selecting only for the prefixed rule, and a finger resting
   *  on a row would select its text instead of dragging it (#1312). happy-dom
   *  selects nothing either way, so this reads the rule. */
  it("leaves Safari no text to select on a row", () => {
    const row = /^\s*li \{([^}]*)\}/m.exec(requestsStyles.cssText)![1]!;
    expect(row).toMatch(/-webkit-user-select:\s*none/);
    expect(row).toMatch(/-webkit-touch-callout:\s*none/);
  });

  it("raises the cancel with the row's id", async () => {
    const element = await list(ROWS);
    const seen: string[] = [];
    element.addEventListener("request-cancelled", (event) =>
      seen.push((event as CustomEvent<{ id: string }>).detail.id),
    );
    element.renderRoot.querySelectorAll<HTMLButtonElement>(".cancel")[1]!.click();
    expect(seen).toEqual(["g1"]);
  });

  it("raises a move with its before", async () => {
    const element = await list(ROWS);
    expect(reorders(element, () => element.move("l1", 1))).toEqual([
      { id: "l1", before: "g1" },
    ]);
  });

  it("raises nothing for the two refused drags", async () => {
    const element = await list(ROWS);
    expect(reorders(element, () => element.move("e1", ROWS.length))).toEqual([]);
    expect(reorders(element, () => element.move("g2", 0))).toEqual([]);
  });

  it("lets a waiting row be picked up and an underway one not", async () => {
    const element = await list(ROWS);
    const rows = [...element.renderRoot.querySelectorAll("li")];
    expect(rows.map((row) => row.classList.contains("still"))).toEqual([
      true,
      false,
      false,
      false,
    ]);
  });
});

/** The list with a timetable loaded
 *  ([#1669](https://github.com/rails49/control/issues/1669)): the requests in
 *  the dispatcher's order, then the entries to come, then the done ones. */
describe("tc-requests with a timetable", () => {
  /** In the timetable's order. `goods` and `express` are out, at times in the
   *  other order than the dispatcher serves them. */
  const ENDED: Scheduled = { entry: way("06:01", "local", "d.A"), state: "ended", round: 0, request: "l0" };
  const GOODS: Scheduled = { entry: way("06:02", "goods", "b.A"), state: "out", round: 0, request: "g1" };
  const EXPRESS: Scheduled = { entry: way("06:03", "express", "a.B"), state: "out", round: 0, request: "e1" };
  const SHUNTER: Scheduled = { entry: way("06:04", "shunter", "c.A"), state: "held", round: 0 };
  const LATER: Scheduled = { entry: way("06:30", "local", "c.B"), state: "later", round: 0 };

  function way(at: string, train: string, end: string): Entry {
    return { at, train, to: [end] };
  }

  function loaded(...entries: Scheduled[]): Timetable {
    return { name: "evening", phase: "running", record: false, start: 21_600, repeat: 86_400, trains: {}, entries };
  }

  async function shown(timetable: Timetable): Promise<TcRequests> {
    const element = await list(ROWS);
    element.timetable = timetable;
    await element.updateComplete;
    return element;
  }

  /** Each row's time and state. */
  function timed(element: TcRequests): string[][] {
    return [...element.renderRoot.querySelectorAll("li")].map((row) =>
      [".time", ".train", ".state"].map((part) => read(row.querySelector(part)!)),
    );
  }

  afterEach(() => {
    vi.restoreAllMocks();
    document.body.replaceChildren();
  });

  it("draws the requests, then the entries to come, then the done ones", async () => {
    const element = await shown(loaded(ENDED, GOODS, EXPRESS, SHUNTER, LATER));
    expect(timed(element)).toEqual([
      ["06:03", "express", "underway"],
      ["06:02", "goods", "waiting"],
      ["", "goods", "waiting"],
      ["", "local", "waiting"],
      ["06:04", "shunter", "held"],
      ["06:30", "local", "later"],
      ["06:01", "local", "ended"],
    ]);
  });

  /** `shunter`'s request is not yet in the dispatcher's picture: its row
   *  heads the entries to come. */
  it("scrolls to the row of an entry that goes out", async () => {
    const seen: string[] = [];
    vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(function (this: Element) {
      seen.push(read(this.querySelector(".time")!));
    });
    const element = await shown(loaded(GOODS, EXPRESS, SHUNTER, LATER));
    element.timetable = loaded(GOODS, EXPRESS, { ...SHUNTER, state: "out", request: "s1" }, LATER);
    await element.updateComplete;
    expect(seen.at(-1)).toBe("06:04");
  });

  it("asks before null for a waiting row let go anywhere below the last request", async () => {
    const element = await shown(loaded(ENDED, GOODS, EXPRESS, SHUNTER, LATER));
    for (const at of [4, 5, 6, 7]) {
      expect(reorders(element, () => element.move("g2", at))).toEqual([{ id: "g2", before: null }]);
    }
  });

  it("keeps an open cell, and its row, when its entry ends", async () => {
    const element = await shown(loaded(ENDED, GOODS, EXPRESS, SHUNTER, LATER));
    const time = () => element.renderRoot.querySelectorAll("li")[0]!.querySelector<LookEditCell>(".time look-edit-cell")!;
    time().click();
    await new Promise((resolve) => setTimeout(resolve, 0));
    const opened = time();
    expect(opened.renderRoot.querySelector("sl-input")).not.toBeNull();

    element.requests = ROWS.slice(1);
    element.timetable = loaded(ENDED, GOODS, { ...EXPRESS, state: "ended" }, SHUNTER, LATER);
    await element.updateComplete;
    const rows = [...element.renderRoot.querySelectorAll("li")];
    expect(rows.findIndex((row) => row.contains(opened))).toBe(6);
    expect(opened.renderRoot.querySelector("sl-input")).not.toBeNull();
    expect(rows[6]!.querySelector(".state")!.textContent!.trim()).toBe("ended");
  });
});

describe("the run view's request list", () => {
  beforeEach(brokering);

  afterEach(unbrokered);

  /** A joined session whose picture holds `LISTED`. */
  async function serving(): Promise<{ shell: TcApp; element: TcRequests }> {
    const shell = await joined();
    await said(shell, ALLOCATION, {
      trains: { goods: "a", express: "c", local: "d" },
      occupied: { goods: ["a"], express: ["c"], local: ["d"] },
      locks: { a: "goods" },
      requests: LISTED,
    });
    await settled(shell);
    const element = running(shell).renderRoot.querySelector("tc-requests")!;
    return { shell, element };
  }

  it("lists the allocation's requests in order", async () => {
    const { element } = await serving();
    expect(element.requests).toEqual(ROWS);
  });

  /** The roster names `goods` in orange and has no `express` or `local`
   *  (#1410). */
  it("dots each row's train in its colour from the trains read", async () => {
    const { element } = await serving();
    const dots = [...element.renderRoot.querySelectorAll("li .train .dot")];
    expect(dots.map((dot) => dot.getAttribute("style"))).toEqual([
      "--train: var(--hint)",
      "--train: var(--train-orange)",
      "--train: var(--train-orange)",
      "--train: var(--hint)",
    ]);
  });

  it("writes one cancel_wanted naming the row's request", async () => {
    const { element } = await serving();
    element.renderRoot.querySelectorAll<HTMLButtonElement>(".cancel")[2]!.click();
    expect(written()).toEqual([
      { topic: "tc49/dispatch/cancel_wanted", payload: { id: "g2" } },
    ]);
  });

  /** A row of the layout's settings that names `without_sensors`, which the
   *  UI ignores (#2182). */
  async function sensorless(shell: TcApp): Promise<void> {
    await said(shell, "tc49/layout/state/settings", { at: 1, without_sensors: true });
    await settled(shell);
  }

  it("offers no arrived on an underway row, whatever state/settings says", async () => {
    const { shell, element } = await serving();
    await sensorless(shell);
    expect(element.renderRoot.querySelector(".arrived")).toBeNull();
  });

  /** `goods` underway from `a` to join `ore` in `b`, with
   *  `join_granted` where `granted`. */
  async function joining(shell: TcApp, granted: boolean): Promise<void> {
    await said(shell, ALLOCATION, {
      trains: { goods: "a", ore: "b" },
      occupied: { goods: ["a"], ore: ["b"] },
      locks: { a: "goods", b: "ore" },
      requests: [
        {
          id: "g1",
          train: "goods",
          depart: "a.B",
          dest: ["b.A", "b.B"],
          route: ["a", "sw.side", "b"],
          join: "ore",
          ...(granted ? { join_granted: true } : {}),
        },
      ],
    });
    await settled(shell);
  }

  /** The buttons of the list's rows by class. */
  function classes(element: TcRequests): string[] {
    return [...element.renderRoot.querySelectorAll(".action sl-button, .action sl-icon-button")].map(
      (button) => button.className,
    );
  }

  describe("a join's row", () => {
    it("shows joined and no cancel once its last move is granted, and a press writes arrival_wanted", async () => {
      const { shell, element } = await serving();
      await joining(shell, true);
      expect(classes(element)).toEqual(["joined"]);
      const button = element.renderRoot.querySelector<HTMLElement>(".joined")!;
      expect(button.querySelector('[aria-hidden="true"]')!.textContent).toBe("joined");
      expect(nameOf(button)).toBe("Train has joined");
      button.click();
      expect(written()).toEqual([
        { topic: "tc49/dispatch/arrival_wanted", payload: { id: "g1" } },
      ]);
    });

    it("shows cancel and no joined before its last move is granted, run by its sensors", async () => {
      const { shell, element } = await serving();
      await joining(shell, false);
      expect(classes(element)).toEqual(["cancel"]);
    });

    it("shows cancel and no joined before its last move is granted, whatever state/settings says", async () => {
      const { shell, element } = await serving();
      await sensorless(shell);
      await joining(shell, false);
      expect(classes(element)).toEqual(["cancel"]);
    });
  });

  it("writes one reorder_wanted for a move, and nothing for a refused one", async () => {
    const { element } = await serving();
    element.move("g2", 0);
    element.move("l1", 1);
    expect(written()).toEqual([
      { topic: "tc49/dispatch/reorder_wanted", payload: { id: "l1", before: "g1" } },
    ]);
  });
});

/** A note under a row that waits or stands: which train it waits for, as the
 *  latest `grant_refused` the picture carries on the request named it
 *  ([#1114](https://github.com/rails49/control/issues/1114)). */
describe("a refused request's note", () => {
  beforeEach(brokering);

  afterEach(unbrokered);

  /** `express` underway through `c`, `goods` waiting at `a`, `parked`
   *  standing in `b` with no request, and `crosser` in the transit `sw.side`
   *  having left `d`. */
  const TRAINS = { express: "c", goods: "a", parked: "b", crosser: "d" };

  /** A joined session whose picture lists `requests`. */
  async function serving(requests: Listed[]): Promise<{ shell: TcApp; element: TcRequests }> {
    const shell = await joined();
    await picture(shell, requests);
    const element = running(shell).renderRoot.querySelector("tc-requests")!;
    return { shell, element };
  }

  async function picture(shell: TcApp, requests: Listed[]): Promise<void> {
    await said(shell, ALLOCATION, {
      trains: TRAINS,
      crossing: { crosser: "sw.side" },
      occupied: { express: ["c"], goods: ["a"], parked: ["b"], crosser: ["d", "sw.side"] },
      locks: { a: "goods", b: "parked", c: "express", "sw.side": "crosser" },
      requests,
    });
    await settled(shell);
  }

  /** The note drawn under each row, a line per sentence, `null` where a row
   *  has none. */
  function notes(element: TcRequests): (string | null)[] {
    return [...element.renderRoot.querySelectorAll("li")].map((row) => {
      const lines = [...row.querySelectorAll(".note")].map((line) => line.textContent!.trim());
      return lines.length === 0 ? null : lines.join(" / ");
    });
  }

  const EXPRESS: Listed = {
    id: "e1",
    train: "express",
    depart: "c.A",
    dest: ["a.B"],
    route: ["c", "sw.side", "a"],
  };

  function goods(obstacles: { resource: string; holder: string }[]): Listed {
    return {
      id: "g1",
      train: "goods",
      depart: "a.B",
      dest: ["b.A"],
      refused: { reason: "unsafe", obstacles },
    };
  }

  it("says a holder with a request of its own is to pass", async () => {
    const { element } = await serving([EXPRESS, goods([{ resource: "c", holder: "express" }])]);
    expect(notes(element)).toEqual([null, "waits for express to pass"]);
  });

  it("tells a person to give a holder with no request one", async () => {
    const { element } = await serving([goods([{ resource: "b", holder: "parked" }])]);
    expect(notes(element)).toEqual(["waits for parked to leave b — give parked a request"]);
  });

  /** A train is left standing in a block, not in a transit. */
  it("names the block a holder in a transit stands in", async () => {
    const { element } = await serving([goods([{ resource: "sw.side", holder: "crosser" }])]);
    expect(notes(element)).toEqual(["waits for crosser to leave d — give crosser a request"]);
  });

  it("says a block held by no train is to read clear", async () => {
    const { element } = await serving([goods([{ resource: "b", holder: "" }])]);
    expect(notes(element)).toEqual(["waits for a sensor of b to read clear"]);
  });

  /** `goods` stands in `a`, which is disputed and not out of use: the
   *  dispatcher names it with holder `""`, and the note asks for the sensor
   *  to read clear (#1492). */
  it("says a train's own disputed block is to read clear", async () => {
    const { element } = await serving([goods([{ resource: "a", holder: "" }])]);
    expect(notes(element)).toEqual(["waits for a sensor of a to read clear"]);
  });

  /** `goods` stands in `a`, whose sensor has not reported: the dispatcher
   *  names no holder, and the note asks for the sensor and not for `goods`
   *  (#1254). */
  it("says a block out of use is to report", async () => {
    const { shell, element } = await serving([goods([{ resource: "a", holder: "" }])]);
    await said(shell, "tc49/layout/state/unknown_sensors", {
      sensors: [{ sensor: "a.A", reason: "no report since start", reported: false }],
    });
    await settled(shell);
    expect(notes(element)).toEqual(["waits for a sensor of a to report"]);
  });

  /** Any one of them moving may free a route. */
  it("joins distinct holders of one kind with or", async () => {
    const local: Listed = { id: "l1", train: "local", depart: "d.A", dest: ["b.B"] };
    const { element } = await serving([
      EXPRESS,
      local,
      goods([
        { resource: "c", holder: "express" },
        { resource: "d", holder: "local" },
        { resource: "sw.side", holder: "express" },
      ]),
    ]);
    expect(notes(element)).toEqual([null, null, "waits for express or local to pass"]);
  });

  it("gives holders of mixed kinds a sentence each", async () => {
    const { element } = await serving([
      EXPRESS,
      goods([
        { resource: "c", holder: "express" },
        { resource: "b", holder: "parked" },
      ]),
    ]);
    expect(notes(element)).toEqual([
      null,
      "waits for express to pass / waits for parked to leave b — give parked a request",
    ]);
  });

  it("shows on an underway row, and goes with the next picture without it", async () => {
    const standing: Listed = {
      ...EXPRESS,
      refused: { reason: "held", obstacles: [{ resource: "b", holder: "parked" }] },
    };
    const { shell, element } = await serving([standing]);
    expect(notes(element)).toEqual(["waits for parked to leave b — give parked a request"]);
    await picture(shell, [EXPRESS]);
    expect(notes(element)).toEqual([null]);
  });

  it("goes with the row when the request completes", async () => {
    const { shell, element } = await serving([goods([{ resource: "b", holder: "parked" }])]);
    await said(shell, "tc49/dispatch/request_completed", { id: "g1" });
    await settled(shell);
    expect(notes(element)).toEqual([]);
  });

  it("goes with the row when the request is cancelled", async () => {
    const { shell, element } = await serving([goods([{ resource: "b", holder: "parked" }])]);
    await picture(shell, []);
    expect(notes(element)).toEqual([]);
  });

  /** The note is in the retained picture, so a page opened after the refusal
   *  shows it: the first picture this page has is the one that carries it. */
  it("shows on the first picture a page has", async () => {
    const { element } = await serving([goods([{ resource: "b", holder: "parked" }])]);
    expect(element.requests.map((row) => row.note)).toEqual([
      ["waits for parked to leave b — give parked a request"],
    ]);
  });
});

/** An underway row whose cancel the dispatcher holds: the train runs on into
 *  the block its move enters and stops there, and only then does the row go
 *  ([#1115](https://github.com/rails49/control/issues/1115)). */
describe("a held cancel", () => {
  beforeEach(brokering);

  afterEach(unbrokered);

  const EXPRESS: Listed = {
    id: "e1",
    train: "express",
    depart: "c.A",
    dest: ["a.B"],
    route: ["c", "sw.side", "a"],
  };

  const CANCELLING: Listed = { ...EXPRESS, cancelling: "B7" };

  async function picture(shell: TcApp, requests: Listed[]): Promise<void> {
    await said(shell, ALLOCATION, {
      trains: { express: "c" },
      occupied: { express: ["c"] },
      locks: { c: "express", "sw.side": "express", a: "express" },
      requests,
    });
    await settled(shell);
  }

  async function serving(requests: Listed[]): Promise<{ shell: TcApp; element: TcRequests }> {
    const shell = await joined();
    await picture(shell, requests);
    const element = running(shell).renderRoot.querySelector("tc-requests")!;
    return { shell, element };
  }

  function states(element: TcRequests): string[] {
    return [...element.renderRoot.querySelectorAll("li .state")].map(
      (state) => state.textContent!.trim(),
    );
  }

  function cancels(element: TcRequests): { disabled: boolean; label: string | null }[] {
    return [...element.renderRoot.querySelectorAll<HTMLButtonElement>("li .cancel")].map(
      (button) => ({ disabled: button.disabled, label: button.getAttribute("label") }),
    );
  }

  it("says where the train stops in place of underway, and its × is disabled", async () => {
    const { element } = await serving([CANCELLING]);
    expect(states(element)).toEqual(["cancelling — stops in B7, or place the train"]);
    expect(cancels(element)).toEqual([{ disabled: true, label: "already cancelling" }]);
  });

  it("leaves an underway row with no held cancel as it was", async () => {
    const { element } = await serving([EXPRESS]);
    expect(states(element)).toEqual(["underway"]);
    expect(cancels(element)).toEqual([{ disabled: false, label: "Cancel request" }]);
  });

  /** Whether by `move_withdrawn` or by the move ending at its sensor, the
   *  request leaves the list, and the mark with it. */
  it("goes with the row when the request leaves the list", async () => {
    const { shell, element } = await serving([CANCELLING]);
    await picture(shell, []);
    expect(states(element)).toEqual([]);
    expect(element.requests).toEqual([]);
  });

  /** The allocation is retained, so a page that connects after the × shows
   *  what one open at the time did. */
  it("shows on the first picture a page has", async () => {
    const { element } = await serving([CANCELLING]);
    expect(element.requests.map((row) => row.cancelling)).toEqual(["B7"]);
  });

  it("is not read where `cancelling` is not a block id", async () => {
    const { element } = await serving([{ ...EXPRESS, cancelling: 7 } as unknown as Listed]);
    expect(states(element)).toEqual(["underway"]);
  });
});

/**
 * The timetable list's editable cells (#2148): a click on an entry's Time,
 * To or Via opens it as an input (look's `look-edit-cell`), and words that
 * pass `edited` and the checks write one `entry_wanted`. A trash icon on each
 * entry's row writes its delete.
 */
describe("the run view's timetable cells", () => {
  beforeEach(brokering);

  afterEach(() => {
    vi.restoreAllMocks();
    unbrokered();
  });

  const ENTRY_WANTED = "tc49/schedule/entry_wanted";

  /** `goods` to `b.A` at 06:02, standing two minutes there. */
  const GOODS: Entry = { at: "06:02", train: "goods", to: ["b.A"], dwell: 2, description: "meets the express" };
  const TURN: Entry = { at: "06:10", train: "goods", turn: true };
  const LATER: Entry = { at: "06:30", train: "local", to: ["b.B"] };
  const ENDED: Entry = { at: "06:01", train: "local", to: ["a.A"] };

  /** The list these make with the three requests:
   *
   *      0  06:02  express  e1, underway
   *      1  06:02  goods    g1, waiting
   *      2         local    l1, waiting, no entry
   *      3  06:10  goods    turn, held
   *      4  06:30  local    later
   *      5  06:01  local    ended
   */
  const ENTRIES: Scheduled[] = [
    { entry: ENDED, state: "ended", round: 0, request: "l0" },
    { entry: { at: "06:02", train: "express", to: ["a.B"] }, state: "out", round: 0, request: "e1" },
    { entry: GOODS, state: "out", round: 0, request: "g1" },
    { entry: TURN, state: "held", round: 0 },
    { entry: LATER, state: "later", round: 0 },
  ];

  /** The scheduler's row for `entries`: each entry's document fields with
   *  what became of it beside them. */
  function row(entries: Scheduled[] = ENTRIES): Record<string, unknown> {
    return {
      timetable: "evening",
      phase: "running",
      record: false,
      start: "06:00",
      repeat: "1d00:00",
      trains: {},
      entries: entries.map(({ entry, ...became }) => ({ ...entry, ...became })),
    };
  }

  /** A joined session on the toy railroad, blocks `a` and `b`, whose picture
   *  holds three requests and whose scheduler has `entries` loaded. */
  async function serving(entries?: Scheduled[]): Promise<{ shell: TcApp; element: TcRequests }> {
    const shell = await joined();
    await said(shell, ALLOCATION, {
      trains: { goods: "a", express: "b", local: "a" },
      occupied: { goods: ["a"], express: ["b"], local: ["a"] },
      locks: { a: "goods" },
      requests: [
        { id: "e1", train: "express", depart: "b.A", dest: ["a.B"], route: ["b", "a"] },
        { id: "g1", train: "goods", depart: "a.B", dest: ["b.A"] },
        { id: "l1", train: "local", depart: "a.A", dest: ["b.B"] },
      ],
    });
    await said(shell, TIMETABLE, row(entries));
    const element = running(shell).renderRoot.querySelector("tc-requests")!;
    return { shell, element };
  }

  const TIMETABLE = "tc49/schedule/state/timetable";

  type Column = "time" | "way" | "via";

  function rows(element: TcRequests): HTMLLIElement[] {
    return [...element.renderRoot.querySelectorAll("li")];
  }

  /** The editable cell in column `column` of the row at `at`, `null` for a
   *  plain cell. */
  function cell(element: TcRequests, at: number, column: string): LookEditCell | null {
    return rows(element)[at]!.querySelector<LookEditCell>(`.${column} look-edit-cell`);
  }

  /** Whether `cell` is an input. */
  function opened(cell: LookEditCell): boolean {
    return input(cell) !== null;
  }

  function input(cell: LookEditCell): SlInput | null {
    return cell.renderRoot.querySelector("sl-input");
  }

  /** Lets every element draw and every awaited step run. */
  async function drawn(): Promise<void> {
    await new Promise((resolve) => setTimeout(resolve, 0));
  }

  /** A click on column `column` of the row at `at`; the cell it opened. */
  async function open(element: TcRequests, at: number, column: Column): Promise<LookEditCell> {
    cell(element, at, column)!.click();
    await drawn();
    return cell(element, at, column)!;
  }

  /** `words` typed in an open cell. */
  function typing(cell: LookEditCell, words: string): void {
    const field = input(cell)!;
    field.value = words;
    field.dispatchEvent(new Event("sl-input", { bubbles: true, composed: true }));
  }

  async function key(cell: LookEditCell, name: string): Promise<void> {
    input(cell)!.dispatchEvent(new KeyboardEvent("keydown", { key: name, bubbles: true, composed: true }));
    await drawn();
  }

  /** `words` typed in column `column` of the row at `at`, and Enter. */
  async function typed(element: TcRequests, at: number, column: Column, words: string): Promise<LookEditCell> {
    const opening = await open(element, at, column);
    typing(opening, words);
    await key(opening, "Enter");
    return opening;
  }

  /** The reason an open cell shows under its words, `null` for none. */
  function reason(cell: LookEditCell): string | null {
    return cell.renderRoot.querySelector(".reason")?.textContent?.trim() ?? null;
  }

  /** Whether a key would go to `cell`'s input. */
  function focused(cell: LookEditCell): boolean {
    return (cell.renderRoot as ShadowRoot).activeElement === input(cell);
  }

  function trash(element: TcRequests, at: number): HTMLElement | null {
    return rows(element)[at]!.querySelector<HTMLElement>(".delete");
  }

  it("draws Time, To and Via of each entry's row as editable cells, To and Via off on a turn-round", async () => {
    const { element } = await serving();
    const editable = rows(element).map((_, at) =>
      (["time", "way", "via"] as const).map((column) => {
        const found = cell(element, at, column);
        return found === null ? "plain" : found.disabled ? "off" : "on";
      }),
    );
    expect(editable).toEqual([
      ["on", "on", "on"],
      ["on", "on", "on"],
      ["plain", "plain", "plain"],
      ["on", "off", "off"],
      ["on", "on", "on"],
      ["on", "on", "on"],
    ]);
  });

  it("draws no editable cell in Train, State or the action", async () => {
    const { element } = await serving();
    expect(element.renderRoot.querySelectorAll(".train look-edit-cell, .state look-edit-cell, .action look-edit-cell")).toHaveLength(0);
  });

  it("reads the entry's words in its cells, the request's start before its ends", async () => {
    const { shell, element } = await serving();
    const [ended, express, goods, turn, later] = ENTRIES;
    await said(shell, TIMETABLE, row([ended!, express!, goods!, turn!, { ...later!, entry: { ...LATER, via: [["a"], ["b.A", "a"]] } }]));
    const words = rows(element).map((li) => [".time", ".way", ".via"].map((part) => read(li.querySelector(part)!)));
    expect(words).toEqual([
      ["06:02", "b.A → a.B", ""],
      ["06:02", "a.B → b.A", ""],
      ["", "a.A → b.B", ""],
      ["06:10", "turn", ""],
      ["06:30", "→ b.B", "a > b.A, a"],
      ["06:01", "→ a.A", ""],
    ]);
  });

  it.each([
    [0, "time"],
    [1, "way"],
    [3, "time"],
    [4, "via"],
    [5, "way"],
  ] as const)("opens the cell of row %i in %s at a click, with the focus", async (at, column) => {
    const { element } = await serving();
    const opening = await open(element, at, column);
    expect(opened(opening)).toBe(true);
    expect(focused(opening)).toBe(true);
    expect(rows(element)[at]!.classList.contains("editing")).toBe(true);
  });

  it.each([
    ["time", "Time"],
    ["way", "To"],
    ["via", "Via"],
  ] as const)("names the input of an open %s cell %s for a screen reader", async (column, name) => {
    const { element } = await serving();
    expect(nameOf(input(await open(element, 4, column))!)).toBe(name);
  });

  it("opens no turn-round's To or Via at a click", async () => {
    const { element } = await serving();
    for (const column of ["way", "via"] as const) {
      expect(opened(await open(element, 3, column))).toBe(false);
    }
  });

  /** `was` is the entry's document fields, with nothing of what became of
   *  it, and `now` keeps its dwell and description. */
  it.each([
    [1, "time", "06:10", GOODS, { ...GOODS, at: "06:10" }],
    [1, "way", "a, b.B", GOODS, { ...GOODS, to: ["a", "b.B"] }],
    [1, "via", "a > b.B, a", GOODS, { ...GOODS, via: [["a"], ["b.B", "a"]] }],
    [1, "time", "1d01:00", GOODS, { ...GOODS, at: "1d01:00" }],
    [5, "time", "06:03", ENDED, { ...ENDED, at: "06:03" }],
  ] as const)("writes one entry_wanted for row %i with %s typed as %j, and closes the cell", async (at, column, words, was, now) => {
    const { element } = await serving();
    const opening = await typed(element, at, column, words);
    expect(written()).toEqual([{ topic: ENTRY_WANTED, payload: { was, now } }]);
    expect(opened(opening)).toBe(false);
  });

  /** The scheduler drops a `was` that leaves out a via the entry has. */
  it.each([
    ["time", "06:40", { at: "06:40" }],
    ["way", "a.B", { to: ["a.B"] }],
  ] as const)("writes `was` and `now` with the entry's via for %s changed", async (column, words, change) => {
    const via = [["a"], ["b.A"]];
    const [ended, express, goods, turn, later] = ENTRIES;
    const { element } = await serving([ended!, express!, goods!, turn!, { ...later!, entry: { ...LATER, via } }]);
    await typed(element, 4, column, words);
    const was = { ...LATER, via };
    expect(written()).toEqual([{ topic: ENTRY_WANTED, payload: { was, now: { ...was, ...change } } }]);
  });

  /** The scheduler drops an entry outside the repeat, and the railroad has
   *  the blocks `a` and `b`. */
  it.each([
    ["time", "05:00", "before the start 06:00"],
    ["time", "1d06:00", "after the last minute, 1d05:59"],
    ["way", "", "no arrival end"],
    ["way", "b.C", "b.C: the end is A or B"],
    ["way", "a, z.A", "the railroad has no block z"],
    ["way", "a, a.A", "a is named twice"],
    ["via", "a >", "a via names no end"],
    ["via", "b.C", "b.C: the end is A or B"],
    ["via", "a > z", "the railroad has no block z"],
    ["via", "b, b.A > a", "b is named twice"],
  ] as const)("writes nothing for %s typed as %j, and keeps the cell open with the words and %j", async (column, words, why) => {
    const { element } = await serving();
    const opening = await typed(element, 1, column, words);
    expect(written()).toEqual([]);
    expect(opened(opening)).toBe(true);
    expect(input(opening)!.value).toBe(words);
    expect(reason(opening)).toBe(why);
  });

  describe("a refused cell", () => {
    /** Row 1's Time, refused as before the start. */
    async function refused(element: TcRequests): Promise<LookEditCell> {
      const opening = await typed(element, 1, "time", "05:00");
      expect(reason(opening)).toBe("before the start 06:00");
      return opening;
    }

    it.each([
      [4, "time"],
      [1, "way"],
    ] as const)("keeps its words and reason, and opens no cell, at a click on row %i's %s", async (at, column) => {
      const { element } = await serving();
      const opening = await refused(element);
      const other = await open(element, at, column);
      expect(opened(other)).toBe(false);
      expect(opened(opening)).toBe(true);
      expect(input(opening)!.value).toBe("05:00");
      expect(reason(opening)).toBe("before the start 06:00");
    });

    it("lets another cell open once Escape closes it", async () => {
      const { element } = await serving();
      await key(await refused(element), "Escape");
      expect(opened(await open(element, 4, "time"))).toBe(true);
    });

    it("lets another cell open once its words are taken", async () => {
      const { element } = await serving();
      const opening = await refused(element);
      typing(opening, "06:10");
      await key(opening, "Enter");
      expect(opened(opening)).toBe(false);
      expect(opened(await open(element, 1, "way"))).toBe(true);
    });

    it("lets another cell open once its words are put back as they were", async () => {
      const { element } = await serving();
      const opening = await refused(element);
      typing(opening, "06:02");
      await key(opening, "Enter");
      expect(opened(opening)).toBe(false);
      expect(opened(await open(element, 4, "time"))).toBe(true);
    });
  });

  it.each(["soon", "25:00", ""])("writes nothing for a time typed as %j, which is no time, and keeps the cell open", async (words) => {
    const { element } = await serving();
    const opening = await typed(element, 1, "time", words);
    expect(written()).toEqual([]);
    expect(opened(opening)).toBe(true);
    expect(input(opening)!.value).toBe(words);
  });

  /** The railroad may no longer have a block the entry names. */
  it.each([
    ["time", " 06:30 "],
    ["way", "z,b.A "],
    ["via", " "],
  ] as const)("writes nothing for %s typed as %j, which changes nothing, and closes the cell", async (column, words) => {
    const [ended, express, goods, turn, later] = ENTRIES;
    const { element } = await serving([ended!, express!, goods!, turn!, { ...later!, entry: { ...LATER, to: ["z", "b.A"] } }]);
    const opening = await typed(element, 4, column, words);
    expect(written()).toEqual([]);
    expect(opened(opening)).toBe(false);
  });

  it("writes nothing at Escape, and closes the cell", async () => {
    const { element } = await serving();
    const opening = await open(element, 1, "time");
    typing(opening, "06:10");
    await key(opening, "Escape");
    expect(written()).toEqual([]);
    expect(opened(opening)).toBe(false);
    expect(rows(element)[1]!.classList.contains("editing")).toBe(false);
  });

  it("writes cancel_wanted and no entry_wanted for the cancel of an out entry's row", async () => {
    const { element } = await serving();
    rows(element)[1]!.querySelector<HTMLButtonElement>(".cancel")!.click();
    await drawn();
    expect(written()).toEqual([{ topic: "tc49/dispatch/cancel_wanted", payload: { id: "g1" } }]);
    expect(opened(cell(element, 1, "time")!)).toBe(false);
  });

  describe("the trash icon", () => {
    it("is on each entry's row, labelled Delete entry, and not on a request no entry went out as", async () => {
      const { element } = await serving();
      expect(rows(element).map((_, at) => trash(element, at) !== null)).toEqual([true, true, false, true, true, true]);
      expect(nameOf(trash(element, 4)!)).toBe("Delete entry");
      expect(trash(element, 4)!.closest("sl-tooltip")!.getAttribute("content")).toBe("Delete entry");
    });

    it("comes after a listed request's cancel", async () => {
      const { element } = await serving();
      const buttons = [...rows(element)[0]!.querySelectorAll(".action sl-button, .action sl-icon-button")];
      expect(buttons.map((button) => button.className)).toEqual(["cancel", "delete"]);
    });

    it("writes one entry_wanted with now null and the entry's via in `was`, asking nothing", async () => {
      const via = [["a", "b"]];
      const [ended, express, goods, turn, later] = ENTRIES;
      const { element } = await serving([ended!, express!, goods!, turn!, { ...later!, entry: { ...LATER, via } }]);
      trash(element, 4)!.click();
      expect(written()).toEqual([{ topic: ENTRY_WANTED, payload: { was: { ...LATER, via }, now: null } }]);
    });

    it("does not pick a waiting row up", async () => {
      const { element } = await serving();
      trash(element, 1)!.dispatchEvent(new PointerEvent("pointerdown", { button: 0, bubbles: true, composed: true }));
      await element.updateComplete;
      expect(element.renderRoot.querySelectorAll("li.held")).toHaveLength(0);
    });
  });

  it("draws no editable cell and no trash icon with no session joined", async () => {
    const element = document.createElement("tc-requests");
    element.timetable = timetableOf(row())!;
    element.requests = ROWS;
    document.body.append(element);
    await element.updateComplete;
    expect(element.renderRoot.querySelectorAll("look-edit-cell, .delete")).toHaveLength(0);
    document.body.replaceChildren();
  });

  /** A row picked up captures the pointer, and a browser may send it the
   *  click that ends the drag. happy-dom lays nothing out: every box is
   *  empty at the origin, so a release 40px down is off the row. */
  it("opens no cell of a waiting row that is dragged", async () => {
    const { element } = await serving();
    const li = rows(element)[1]!;
    const time = cell(element, 1, "time")!;
    time.dispatchEvent(new PointerEvent("pointerdown", { button: 0, bubbles: true, composed: true }));
    li.dispatchEvent(new PointerEvent("pointerup", { clientY: 40, bubbles: true }));
    li.dispatchEvent(new MouseEvent("click", { clientY: 40, bubbles: true }));
    await drawn();
    expect(opened(cell(element, 1, "time")!)).toBe(false);
  });

  /** The row captures the pointer, so the click lands on the row and not on
   *  the cell pressed. happy-dom lays nothing out, so the release reads as a
   *  drop at the end of the list. */
  it("opens the cell of a waiting row pressed and released without a drag", async () => {
    const { element } = await serving();
    const li = rows(element)[1]!;
    cell(element, 1, "way")!.dispatchEvent(new PointerEvent("pointerdown", { button: 0, bubbles: true, composed: true }));
    li.dispatchEvent(new PointerEvent("pointerup", { bubbles: true }));
    li.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    await drawn();
    expect(opened(cell(element, 1, "way")!)).toBe(true);
  });

  describe("while the scheduler's rows change", () => {
    /** The cell at `at` in `column` opened with `words` typed. */
    async function editing(element: TcRequests, at: number, column: Column, words: string): Promise<LookEditCell> {
      const opening = await open(element, at, column);
      typing(opening, words);
      return opening;
    }

    /** Where the open cell is, and that it is `cell` with `words` and the
     *  focus. */
    function kept(element: TcRequests, opening: LookEditCell, words: string): number {
      const at = rows(element).findIndex((li) => li.contains(opening));
      expect(opened(opening)).toBe(true);
      expect(input(opening)!.value).toBe(words);
      expect(focused(opening)).toBe(true);
      return at;
    }

    it("keeps the cell, its words and its focus while another entry ends, and writes the change to its entry", async () => {
      const { shell, element } = await serving();
      const opening = await editing(element, 4, "time", "06:40");
      const [ended, express, ...rest] = ENTRIES;
      await said(shell, TIMETABLE, { ...row([ended!, { ...express!, state: "ended" }, ...rest]), });
      await drawn();
      expect(kept(element, opening, "06:40")).toBe(4);
      expect(written()).toEqual([]);
      await key(opening, "Enter");
      expect(written()).toEqual([{ topic: ENTRY_WANTED, payload: { was: LATER, now: { ...LATER, at: "06:40" } } }]);
    });

    it("keeps the cell while an entry is added above its entry", async () => {
      const { shell, element } = await serving();
      const opening = await editing(element, 4, "via", "a > b");
      const [ended, ...rest] = ENTRIES;
      await said(shell, TIMETABLE, row([ended!, { entry: { at: "06:01", train: "express", to: ["b.A"] }, state: "later", round: 0 }, ...rest]));
      await drawn();
      expect(kept(element, opening, "a > b")).toBe(5);
    });

    /** The entry's row becomes its request's row. */
    it("keeps the cell while its entry goes out", async () => {
      const { shell, element } = await serving();
      const opening = await editing(element, 4, "time", "06:40");
      await said(shell, TIMETABLE, row([...ENTRIES.slice(0, 4), { entry: LATER, state: "out", round: 0, request: "l1" }]));
      await drawn();
      expect(rows(element)[2]!.dataset["id"]).toBe("l1");
      expect(kept(element, opening, "06:40")).toBe(2);
    });

    it("does not scroll to the newest entry while a cell is open, and scrolls a cell that opens into view", async () => {
      const { shell, element } = await serving();
      const scrolled: Element[] = [];
      vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(function (this: Element) {
        scrolled.push(this);
      });
      await open(element, 4, "time");
      expect(scrolled).toEqual([rows(element)[4]]);
      scrolled.length = 0;
      await said(shell, TIMETABLE, row([...ENTRIES.slice(0, 3), { ...ENTRIES[3]!, state: "out", request: "g2" }, ENTRIES[4]!]));
      await drawn();
      expect(scrolled).toEqual([]);
    });

    it("scrolls to the newest entry again once the cell is closed", async () => {
      const { shell, element } = await serving();
      const scrolled: Element[] = [];
      vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(function (this: Element) {
        scrolled.push(this);
      });
      await key(await open(element, 4, "time"), "Escape");
      scrolled.length = 0;
      await said(shell, TIMETABLE, row([...ENTRIES.slice(0, 3), { ...ENTRIES[3]!, state: "out", request: "g2" }, ENTRIES[4]!]));
      await drawn();
      expect(scrolled).toHaveLength(1);
    });
  });
});
