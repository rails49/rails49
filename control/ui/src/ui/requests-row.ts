/**
 * A row of the timetable list (`tc-requests`, #1393): its cells, and the
 * "waits for" line under a refused request. The list draws the table and
 * its column headings, and puts these in each row.
 *
 * The cells are Time, Train, To, Via, State and the action, in that order,
 * each a `span` named for its column (`.time`, `.train`, `.way`, `.via`,
 * `.state`, `.action`). A row has all six, empty where it has nothing for
 * one.
 *
 * Where a press means anything, Time, To and Via of a row with an entry are
 * look's editable cell (`look-edit-cell`) holding the entry's words,
 * its input named for a screen reader by the column's heading, and To and
 * Via are disabled on a turn-round. A cell's `look-edit` goes to
 * the list's `edit` with the entry and the field. Every other cell is plain.
 *
 * - **Time**: the entry's, on an entry's row and on a request an entry went
 *   out as. A request no entry went out as has none.
 * - **Train**: the row's train, after a dot in its colour (`train-dot.ts`,
 *   #1410).
 * - **To**: `→ <ends>` for an entry, `turn` for a turn-round,
 *   `<from> → <to>` for a request, and `→ <to>` for a chained request whose
 *   earlier one is no longer listed. Ends are joined with `, `. On a
 *   request an entry went out as, `<to>` is the entry's arrival ends. Only
 *   the ends, or `turn`, are the editable cell. A request that joins a train
 *   reads `<from> → <block> joining <train>`.
 * - **Via**: the entry's or the request's vias in the entry editor's words:
 *   the ends of one via joined with `, `, and vias with ` > `. Empty where
 *   there are none.
 * - **State**: the entry's state, or the request's `waiting` or `underway`,
 *   and `cancelling — stops in <block>, or place the train` while the
 *   dispatcher holds its cancel (#1115, #1596).
 * - **Action**, where a press means anything: on a request, the cancel, off
 *   while a cancel is held. A join's row from its last move's grant shows
 *   "joined" alone, whose press goes to `arrived` with the request's id. Then
 *   on a row with an entry the trash icon, "Delete entry" as its tooltip and
 *   its accessible name. A press on any of them does not reach the row, so it
 *   picks nothing up.
 *
 * The note is *driven by a throttle* where a throttle holds the request's
 * train (#1442), then a line per sentence of the request's `note` (#1114),
 * and nothing on any other row.
 */

import "@rails49/look";
import type { LookEditDetail } from "@rails49/look";
import "@shoelace-style/shoelace/dist/components/button/button.js";
import "@shoelace-style/shoelace/dist/components/icon-button/icon-button.js";
import "@shoelace-style/shoelace/dist/components/tooltip/tooltip.js";
import "@shoelace-style/shoelace/dist/components/visually-hidden/visually-hidden.js";
import { html, nothing, type TemplateResult } from "lit";

import type { TrainColour } from "../colour.generated.js";
import { blockOf } from "../model/panel.js";
import { viaWords, type Entry, type Field, type ListRow } from "../model/timetable.js";
import { dot } from "./train-dot.js";

/** The fields of an entry its row's cells edit. */
export type CellField = Extract<Field, "at" | "to" | "via">;

/** Each cell's column heading, which names its input for a screen reader. */
const HEADINGS: Record<CellField, string> = { at: "Time", to: "To", via: "Via" };

/** What a row's cells and buttons need from the list. */
export interface RowActions {
  /** Whether a press means anything: only a joined session has a dispatcher
   *  to send it to and a scheduler to send a change to. */
  live: boolean;
  /** A join's "joined" pressed. */
  arrived(id: string): void;
  cancel(id: string): void;
  /** Words typed in the cell of `field` of `entry`'s row. */
  edit(event: CustomEvent<LookEditDetail>, entry: Entry, field: CellField): void;
  /** The trash icon of `entry`'s row pressed. */
  remove(entry: Entry): void;
}

/** The row's six cells, its train's dot in `colour`: the train's colour in
 *  the trains read, `undefined` for a train missing from it. */
export function cells(
  { entry, state, request }: ListRow,
  actions: RowActions,
  colour: TrainColour | undefined,
): TemplateResult {
  const said =
    request === undefined
      ? state
      : request.cancelling === undefined
        ? request.state
        : `cancelling — stops in ${request.cancelling}, or place the train`;
  const before = request === undefined ? (entry!.to === undefined ? "" : "→ ") : `${start(request.from)}→ `;
  const to = entry?.to ?? request?.to;
  const cell = (field: CellField, words: string, disabled = false) =>
    entry === undefined || !actions.live
      ? words
      : html`<look-edit-cell
          class="edit"
          .value=${words}
          label=${HEADINGS[field]}
          ?disabled=${disabled}
          @look-edit=${(event: CustomEvent<LookEditDetail>) => actions.edit(event, entry, field)}
        ></look-edit-cell>`;
  const turn = entry?.turn === true;
  const way =
    request?.join === undefined
      ? cell("to", to === undefined ? "turn" : ends(to), turn)
      : `${blockOf(request.to[0]!)} joining ${request.join}`;
  return html`
    <span class="time">${entry === undefined ? nothing : cell("at", entry.at)}</span>
    <span class="train">${dot(colour)}${request?.train ?? entry?.train}</span>
    <span class="way">${before}${way}</span>
    <span class="via">${cell("via", viaWords((entry ?? request)?.via ?? []), turn)}</span>
    <span class="state">${said}</span>
    <span class="action">${buttons(entry, request, actions)}</span>
  `;
}

/** The line under a request: *driven by a throttle* where a throttle holds
 *  its train (#1442), then a line per sentence of what a refused request
 *  waits for. */
export function note({ request }: ListRow): TemplateResult {
  const lines = [...(request?.taken ? ["driven by a throttle"] : []), ...(request?.note ?? [])];
  return html`${lines.map((sentence) => html`<span class="note">${sentence}</span>`)}`;
}

/** Where a request starts, and the space before its arrow; nothing where it
 *  has no start. */
function start(from: readonly string[]): string {
  return from.length === 0 ? "" : `${ends(from)} `;
}

function ends(at: readonly string[]): string {
  return at.join(", ");
}

/** A request's cancel, or a join's "joined" once its last move is granted,
 *  then an entry's trash icon, where a press means anything. */
function buttons(
  entry: Entry | undefined,
  request: ListRow["request"],
  { live, arrived, cancel, remove }: RowActions,
) {
  if (!live) return nothing;
  const stop = (event: PointerEvent) => event.stopPropagation();
  const granted = request?.joinGranted === true;
  return html`
    ${request !== undefined && granted
      ? html`<sl-button
          class="joined"
          variant="text"
          size="small"
          @pointerdown=${stop}
          @click=${() => arrived(request.id)}
        >
          <span aria-hidden="true">joined</span>
          <sl-visually-hidden>Train has joined</sl-visually-hidden>
        </sl-button>`
      : nothing}
    ${request === undefined || granted
      ? nothing
      : html`<sl-icon-button
          class="cancel"
          name="x-lg"
          label=${request.cancelling === undefined ? "Cancel request" : "already cancelling"}
          ?disabled=${request.cancelling !== undefined}
          @pointerdown=${stop}
          @click=${() => cancel(request.id)}
        ></sl-icon-button>`}
    ${entry === undefined
      ? nothing
      : html`<sl-tooltip content="Delete entry">
          <sl-icon-button
            class="delete"
            name="trash"
            label="Delete entry"
            @pointerdown=${stop}
            @click=${() => remove(entry)}
          ></sl-icon-button>
        </sl-tooltip>`}
  `;
}
