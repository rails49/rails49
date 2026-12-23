/**
 * The controls in the heading of the list under the roster
 * ([#1345](https://github.com/rails49/control/issues/1345),
 * [#1357](https://github.com/rails49/control/issues/1357)): a menu with View
 * ([#1380](https://github.com/rails49/control/issues/1380)), New, Load,
 * Rename, Delete, Repeat
 * ([#1368](https://github.com/rails49/control/issues/1368)) and Send to start
 * blocks ([#2118](https://github.com/rails49/rails49/issues/2118)), the Record
 * switch, and one button that plays or pauses the timetable
 * ([#1676](https://github.com/rails49/control/issues/1676),
 * [#2146](https://github.com/rails49/rails49/issues/2146)).
 *
 * The run view puts it in `tc-requests`'s heading and hands it the timetable
 * the scheduler says is loaded, the railroad and the track power.
 *
 * - The menu is `tc-menu`, hung under its button. Each row but Send to
 *   start blocks opens a dialog (`tc-timetable-dialog`). View, Rename and
 *   Repeat are disabled with no timetable loaded. New, Load and Repeat are
 *   disabled while track power is on, and say so as the rail does for a view
 *   that does not open: the scheduler takes them only with power `off`.
 *   Send to start blocks publishes its gesture at once, and is enabled while
 *   a timetable is loaded and not running.
 * - Record is a switch that shows the row's `record`, not the last
 *   press: a flip sends the gesture and puts the switch back until the row
 *   changes. It is disabled with no timetable loaded.
 * - Play or pause is an icon button. It shows a pause icon labelled Stop
 *   while the loaded timetable's phase is `running`, and a play icon labelled
 *   Start in `starting` and in `stopped`; the label is its tooltip and its
 *   accessible name. A press publishes the gesture its label names. It
 *   follows the row, not the last press, and is not drawn with no timetable
 *   loaded.
 *
 * It changes nothing by itself. A press raises `timetable-wanted` with the
 * frame the gesture is (`model/trace.ts`), the run view hands that to the
 * session, and what is drawn afterwards is what `state/timetable` then says.
 *
 * @fires timetable-wanted - `CustomEvent<Frame>`: the gesture to publish.
 */

import "@shoelace-style/shoelace/dist/components/icon-button/icon-button.js";
import "@shoelace-style/shoelace/dist/components/switch/switch.js";
import "@shoelace-style/shoelace/dist/components/tooltip/tooltip.js";
import { LitElement, html, nothing } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { live } from "lit/directives/live.js";

import { powered, type Timetable } from "../model/timetable.js";
import {
  timetableRecordWanted,
  timetableStartWanted,
  timetableStopWanted,
  timetableToStartWanted,
  type Frame,
  type Power,
} from "../model/trace.js";
import "./tc-menu.js";
import type { MenuItem } from "./tc-menu.js";
import { timetableControlsStyles } from "./tc-timetable-controls.styles.js";
import "./tc-timetable-dialog.js";
import type { Asked } from "./tc-timetable-dialog.js";

/** The action of the menu row Send to start blocks. */
const TO_START = "to-start";

@customElement("tc-timetable-controls")
export class TcTimetableControls extends LitElement {
  static override styles = timetableControlsStyles;

  /** The loaded timetable, `null` for none. */
  @property({ attribute: false }) timetable: Timetable | null = null;

  /** The railroad the session is joined to, whose timetables the store has. */
  @property({ attribute: false }) railroad = "";

  /** Track power as the layout last said it, `null` before it has. */
  @property({ attribute: false }) power: Power | null = null;

  /** Whether a session is joined: there is a scheduler to ask and a railroad
   *  to name to the store. */
  @property({ type: Boolean }) live = false;

  /** Where the open menu hangs, in page pixels, `null` while it is shut. */
  @state() private menu: { x: number; y: number } | null = null;

  /** The row whose dialog is open, `null` for none. */
  @state() private asked: Asked | null = null;

  override render() {
    const timetable = this.timetable;
    const record = timetable?.record ?? false;
    return html`
      <sl-icon-button
        class="menu"
        name="three-dots"
        label="Timetable menu"
        aria-haspopup="menu"
        ?disabled=${!this.live}
        @click=${this.open}
      ></sl-icon-button>
      <sl-switch
        class="record"
        size="small"
        .checked=${live(record)}
        ?disabled=${timetable === null}
        @sl-change=${() => {
          this.wanted(timetableRecordWanted(!record));
          this.requestUpdate();
        }}
      >
        Record
      </sl-switch>
      ${timetable === null ? nothing : this.stopOrStart(timetable)}
      <tc-menu
        .at=${this.menu}
        .items=${this.items}
        @menu-action=${this.chose}
        @menu-dismissed=${() => {
          this.menu = null;
        }}
      ></tc-menu>
      ${this.asked === null
        ? nothing
        : html`<tc-timetable-dialog
            .asked=${this.asked}
            .timetable=${timetable}
            .railroad=${this.railroad}
            .power=${this.power}
            @timetable-dialog-closed=${() => {
              this.asked = null;
            }}
          ></tc-timetable-dialog>`}
    `;
  }

  /** The button that shows pause, labelled Stop, while `timetable` runs and
   *  play, labelled Start, otherwise, and publishes the gesture it names. */
  private stopOrStart(timetable: Timetable) {
    const running = timetable.phase === "running";
    const frame = running ? timetableStopWanted() : timetableStartWanted();
    const label = running ? "Stop" : "Start";
    return html`<sl-tooltip content=${label}>
      <sl-icon-button
        class="stop-start"
        name=${running ? "pause-fill" : "play-fill"}
        label=${label}
        @click=${() => this.wanted(frame)}
      ></sl-icon-button>
    </sl-tooltip>`;
  }

  /** The menu's rows. Each row's action is the dialog it opens, or
   *  `TO_START` for Send to start blocks. */
  private get items(): MenuItem[] {
    const shut = powered(this.power);
    const phase = this.timetable?.phase;
    const rows: [string, Asked | typeof TO_START, boolean, string?][] = [
      ["View", "view", this.timetable === null],
      ["New", "new", shut !== "", shut],
      ["Load", "load", shut !== "", shut],
      ["Rename", "rename", this.timetable === null],
      ["Delete", "delete", false],
      ["Repeat", "repeat", this.timetable === null || shut !== "", shut],
      ["Send to start blocks", TO_START, phase === undefined || phase === "running"],
    ];
    return rows.map(([label, action, disabled, reason]) => ({
      label,
      action,
      disabled,
      ...(reason ? { reason } : {}),
    }));
  }

  /** The menu hangs from the bottom left corner of its button. */
  private open = (event: Event): void => {
    const box = (event.currentTarget as Element).getBoundingClientRect();
    this.menu = { x: box.left, y: box.bottom };
  };

  private chose = (event: CustomEvent<string>): void => {
    this.menu = null;
    if (event.detail === TO_START) this.wanted(timetableToStartWanted());
    else this.asked = event.detail as Asked;
  };

  private wanted(frame: Frame): void {
    this.dispatchEvent(
      new CustomEvent<Frame>("timetable-wanted", {
        detail: frame,
        bubbles: true,
        composed: true,
      }),
    );
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "tc-timetable-controls": TcTimetableControls;
  }
}
