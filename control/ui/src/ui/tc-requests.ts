/**
 * The list under the roster: the loaded timetable's entries and every request
 * the dispatcher holds, as a table, with a cancel on each request, a trash
 * icon on each entry, an entry's Time, To and Via edited in place, and a drag
 * to reorder the waiting ones
 * ([ADR-0080](../../../docs/adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).
 * What it shows and when is in [PANEL.md](../../../docs/ui/PANEL.md).
 *
 * It works nothing out. The requests and the timetable arrive as data
 * (`Panel.requestList`, `Panel.timetable`). The rows, what typed words make
 * of an entry (`entryTyped`) and what a drag asks are `model/timetable.ts`'s
 * answer, a row's cells are `requests-row.ts`'s, and which cell is open is
 * `cell-editing.ts`'s. This says which cell was clicked and which row was let
 * go where. It raises `entry-changed` for words that change an entry and for
 * the trash icon, and `request-reordered` only where a drag is a move, so a
 * refused drag sends nothing and the row stays where it was.
 */

import type { LookEditDetail } from "@rails49/look";
import { LitElement, html, nothing, type PropertyValues } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { ifDefined } from "lit/directives/if-defined.js";
import { keyed } from "lit/directives/keyed.js";

import type { TrainColour } from "../colour.generated.js";
import type { RequestRow } from "../model/requests.js";
import {
  done,
  entryTyped,
  listRows,
  moving,
  newest,
  rowOf,
  type Entry,
  type ListRow,
  type Timetable,
} from "../model/timetable.js";
import { CellEditing } from "./cell-editing.js";
import { cells, note, type CellField, type RowActions } from "./requests-row.js";
import { requestsStyles } from "./tc-requests.styles.js";

/** What a row asks of its entry: the entry as it reads, and as it should
 *  read, `null` to delete it. */
export interface EntryChange {
  was: Entry;
  now: Entry | null;
}

/** A row's cancel or "joined" pressed: the request the row shows. */
export interface RequestPress {
  id: string;
}

/** A row let go somewhere else in the list: `reorder_wanted`'s payload. */
export interface RequestReorder {
  id: string;
  before: string | null;
}

@customElement("tc-requests")
export class TcRequests extends LitElement {
  static override styles = requestsStyles;

  /** The requests, in the order the dispatcher serves them. */
  @property({ attribute: false }) requests: readonly RequestRow[] = [];

  /** The loaded timetable, `null` for none. */
  @property({ attribute: false }) timetable: Timetable | null = null;

  /** Each train's colour, from the trains read, for the dot before its name
   *  (#1410). A train missing from it has its dot in the hint colour. */
  @property({ attribute: false }) colours: ReadonlyMap<string, TrainColour> = new Map();

  /** The names of the railroad's blocks, which To and Via take. */
  @property({ attribute: false }) blocks: readonly string[] = [];

  /** Whether a press means anything: only a joined session has a dispatcher
   *  to send a cancel or a move to. */
  @property({ type: Boolean }) live = false;

  /** The row being dragged, so it reads as picked up. */
  @state() private held: string | null = null;

  /** The rows drawn, top to bottom. */
  private rows: ListRow[] = [];

  /** The timetable last handed in, `null` for none. */
  private was: Timetable | null = null;

  /** Which cell is open. */
  private readonly editor = new CellEditing(this);

  protected override willUpdate(changed: PropertyValues<this>): void {
    if (changed.has("requests") || changed.has("timetable")) {
      this.rows = listRows(this.timetable, this.requests);
      this.editor.follow(this.rows);
    }
    this.editor.place(this.rows, this.timetable);
  }

  /** The open row is drawn apart from the rows before and after it, and all
   *  rows with one template: its `li` and its cells are kept while rows are
   *  added, taken away or changed round it, and made again only when another
   *  row opens. */
  override render() {
    const rows = this.rows;
    const { at } = this.editor;
    const open = rows[at];
    const before = open === undefined ? rows : rows.slice(0, at);
    const after = open === undefined ? [] : rows.slice(at + 1);
    return html`
      ${this.heading()}
      <div class="table">
        <div class="columns">
          <span class="time">Time</span>
          <span class="train">Train</span>
          <span class="way">To</span>
          <span class="via">Via</span>
          <span class="state">State</span>
          <span class="action"></span>
        </div>
        ${rows.length === 0
          ? html`<p class="hint">${this.timetable === null ? "no requests" : "no entries"}</p>`
          : html`
              <ul>
                ${before.map((row) => this.row(row, false))}
                ${open === undefined ? nothing : keyed(this.editor.rowsOpened, this.row(open, true))}
                ${after.map((row) => this.row(row, false))}
              </ul>
            `}
      </div>
    `;
  }

  /** Each timetable handed in scrolls the list to its newest entry
   *  (`newest`), unless a cell is an input. */
  protected override updated(changed: PropertyValues<this>): void {
    this.editor.scroll();
    if (!changed.has("timetable")) return;
    const at = newest(this.was, this.timetable);
    this.was = this.timetable;
    if (at === null || this.editor.editing) return;
    const row = rowOf(this.rows, this.timetable!.entries[at]!);
    this.renderRoot.querySelectorAll("li")[row]?.scrollIntoView({ block: "start" });
  }

  /** "Timetable", and the loaded timetable's name beside it. The run view
   *  puts the heading's controls in the slot (`tc-timetable-controls`). */
  private heading() {
    return html`
      <header>
        <h2>Timetable</h2>
        ${this.timetable === null
          ? nothing
          : html`<span class="name">${this.timetable.name}</span>`}
        <slot name="controls"></slot>
      </header>
    `;
  }

  /**
   * One row: its cells and its "waits for" line (`requests-row.ts`).
   *
   * - An entry that is not out, or whose request the dispatcher does not
   *   list, is no request, so it has no cancel and is not picked up.
   * - A waiting request can be picked up; an underway one cannot, having
   *   started.
   *
   * `open` is the open row, whose cell may be an input.
   */
  private row(row: ListRow, open: boolean) {
    const { entry, request } = row;
    const pickable = this.live && request?.state === "waiting";
    const colour = this.colours.get(request?.train ?? entry!.train);
    const classes =
      request === undefined
        ? ["still", done(row) ? "done" : ""]
        : [request.state, this.held === request.id ? "held" : "", pickable ? "" : "still"];
    if (open && this.editor.editing) classes.push("editing");
    return html`
      <li
        data-id=${ifDefined(request?.id)}
        class=${classes.filter(Boolean).join(" ")}
        @pointerdown=${(event: PointerEvent) => this.pick(event, request)}
        @pointerup=${(event: PointerEvent) => this.drop(event, request?.id)}
        @pointercancel=${() => (this.held = null)}
        @click=${{ handleEvent: (event: MouseEvent) => this.editor.clicked(event, entry, open), capture: true }}
        @keydown=${(event: KeyboardEvent) => open && this.editor.key(event)}
        @sl-blur=${() => open && this.editor.left()}
      >
        ${cells(row, this.actions(), colour)} ${note(row)}
      </li>
    `;
  }

  /** What a row's buttons need: whether a press means anything, and what
   *  each press raises. */
  private actions(): RowActions {
    return {
      live: this.live,
      arrived: (id) => this.arrived(id),
      cancel: (id) => this.cancel(id),
      edit: (event, entry, field) => this.edit(event, entry, field),
      remove: (entry) => this.ask(entry, null),
    };
  }

  /** Words typed in the cell of `field` of `was`'s row (`entryTyped`):
   *  refused words keep the cell open with the reason, and an entry as it
   *  should read raises `entry-changed`. */
  private edit(event: CustomEvent<LookEditDetail>, was: Entry, field: CellField): void {
    const now = entryTyped(was, field, event.detail.words, this.timetable!, this.blocks);
    this.editor.typed(event, typeof now === "string" ? now : null);
    if (now !== null && typeof now !== "string") this.ask(was, now);
  }

  /** What a row asks of `was`. The event goes on to the view, which sends
   *  it. */
  private ask(was: Entry, now: Entry | null): void {
    this.editor.asked(was, now);
    this.dispatchEvent(
      new CustomEvent<EntryChange>("entry-changed", {
        detail: { was, now },
        bubbles: true,
        composed: true,
      }),
    );
  }

  /** A press on a waiting request's row takes hold of it. The row captures
   *  the pointer, so the release lands here wherever it happens. */
  private pick(event: PointerEvent, request: RequestRow | undefined): void {
    this.editor.press(event);
    if (event.button !== 0 || !this.live || request?.state !== "waiting") return;
    (event.currentTarget as Element).setPointerCapture?.(event.pointerId);
    this.held = request.id;
  }

  /** The release: the row lands in front of the first row whose middle is
   *  below the pointer, or at the end below them all. */
  private drop(event: PointerEvent, id: string | undefined): void {
    if (id === undefined || this.held !== id) return;
    this.held = null;
    const boxes = [...this.renderRoot.querySelectorAll("li")].map((row) =>
      row.getBoundingClientRect(),
    );
    const below = boxes.findIndex((box) => event.clientY < box.top + box.height / 2);
    this.move(id, below === -1 ? boxes.length : below);
  }

  /** The row of request `id` let go at position `at` of the list: one
   *  `request-reordered`, or nothing where the drag is refused or moves
   *  nothing (`model/timetable.ts`). */
  move(id: string, at: number): void {
    const wanted = moving(this.rows, this.requests, id, at);
    if (wanted === null) return;
    this.dispatchEvent(
      new CustomEvent<RequestReorder>("request-reordered", {
        detail: { id, before: wanted.before },
        bubbles: true,
        composed: true,
      }),
    );
  }

  private cancel(id: string): void {
    this.dispatchEvent(
      new CustomEvent<RequestPress>("request-cancelled", {
        detail: { id },
        bubbles: true,
        composed: true,
      }),
    );
  }

  private arrived(id: string): void {
    this.dispatchEvent(
      new CustomEvent<RequestPress>("request-arrived", {
        detail: { id },
        bubbles: true,
        composed: true,
      }),
    );
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "tc-requests": TcRequests;
  }
}
