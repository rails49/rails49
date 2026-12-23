/**
 * The script view: the loaded railroad's script in an editor, with the
 * translator's log beside it. What it does, and when:
 * docs/ui/README.md, "The script".
 */

import { EditorView } from "@codemirror/view";
import { lookTheme } from "@rails49/look";
import "@shoelace-style/shoelace/dist/components/button/button.js";
import { LitElement, html, nothing, type TemplateResult } from "lit";

import { type Logged } from "../log.js";
import {
  APPLIES,
  CANCELS,
  CONFIRMS,
  DISCARDS,
  GONE,
  STOPS,
  UNANSWERED,
  UNAPPLIED,
  type Applied,
  type Opened,
  refusal,
  unapplied,
} from "../script.js";
import "./dccex-divider.js";
import { SHARE } from "./dccex-divider.js";
import "./dccex-log.js";
import { scriptStyles } from "./dccex-script.styles.js";
import { editing, mark } from "./editor.js";

/** The editor's accessible name. */
const LABEL = "script";

export class DccexScript extends LitElement {
  static override readonly styles = [lookTheme, scriptStyles];

  static override readonly properties = {
    loaded: { attribute: false },
    opens: { attribute: false },
    applies: { attribute: false },
    logs: { attribute: false },
    hidden: { type: Boolean, reflect: true },
    share: { state: true },
    railroad: { state: true },
    opened: { state: true },
    edited: { state: true },
    warning: { state: true },
    applying: { state: true },
    became: { state: true },
  };

  /** The railroad `control` has loaded: `null` where a railroad row says none
   *  is, `undefined` where no row has arrived since the page reached the
   *  broker. */
  loaded: string | null | undefined = undefined;

  /** Asks the face for one railroad's script. */
  opens: (railroad: string) => Promise<Opened> = () =>
    Promise.resolve({ text: null, stored: false, says: UNANSWERED });

  /** Asks the face to store one railroad's script. */
  applies: (railroad: string, text: string) => Promise<Applied> = () =>
    Promise.resolve({ applied: false, says: UNANSWERED });

  /** Asks the face for the translator's log from byte `from`. */
  logs: (from: number) => Promise<Logged> = () => Promise.resolve(null);

  /** The log's share of the view, from 0 to 1. At 0 the log is hidden. */
  share = SHARE;

  /** The railroad whose script is open, or `null`. It differs from `loaded`
   *  during an outage, and while unapplied edits keep an unloaded railroad
   *  open. */
  railroad: string | null = null;

  /** What that script opened as, and after an Apply that landed the text
   *  applied. `null` where no railroad is open, and until the face has
   *  answered. */
  opened: Opened | null = null;

  /** What is in the editor. Nothing else holds a copy until Apply. */
  edited = "";

  /** Whether the Apply warning is open. Nothing is sent while it is. */
  warning = false;

  applying = false;

  /** What the last Apply came to, or `null` where this script has had none. */
  became: Applied | null = null;

  #editor: EditorView | null = null;

  /** The railroad the editor's document is of. Another railroad gets a new
   *  document, with a new undo history. */
  #open: string | null = null;

  /** For the tests, which read the editor's state: happy-dom does no
   *  layout. */
  get editor(): EditorView | null {
    return this.#editor;
  }

  override connectedCallback(): void {
    super.connectedCallback();
    window.addEventListener("beforeunload", this.#unloading);
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    window.removeEventListener("beforeunload", this.#unloading);
    this.#editor?.destroy();
    this.#editor = null;
    this.#open = null;
  }

  override render(): TemplateResult {
    return html`
      <div class="split">
        <div class="edits">
          ${this.#unloaded()} ${this.#says()} ${this.#editing()}
          ${this.#controls()}
          ${this.became === null
            ? nothing
            : html`<p
                class=${this.became.applied
                  ? "became applied"
                  : "became failed"}
                aria-live="polite"
              >
                ${this.became.says}
              </p>`}
        </div>
        <dccex-divider
          @divided=${(e: CustomEvent<number>) => {
            this.share = e.detail;
          }}
        ></dccex-divider>
        <dccex-log
          style="flex: 0 0 ${this.share * 100}%"
          ?hidden=${this.share === 0}
          .reads=${this.logs}
          .showing=${!this.hidden && this.share > 0}
        ></dccex-log>
      </div>
    `;
  }

  #unloaded(): TemplateResult | typeof nothing {
    if (!this.#gone()) {
      return nothing;
    }
    return html`
      <div class="unloaded">
        <p class="warns" role="alert">${GONE}</p>
        <sl-button size="large" class="discards" variant="danger" @click=${this.#discards}
          >${DISCARDS}</sl-button
        >
      </div>
    `;
  }

  /** Whether the editor is open on a railroad that is no longer loaded. False
   *  while the railroad is unreported. */
  #gone(): boolean {
    return (
      !this.#unreported() &&
      this.railroad !== null &&
      this.railroad !== this.loaded
    );
  }

  /** Whether no railroad row has arrived since the page reached the broker.
   *  That is an outage and not an unload, so what is open stays open. */
  #unreported(): boolean {
    return this.loaded === undefined;
  }

  #says(): TemplateResult | typeof nothing {
    const says = this.opened === null ? "" : this.opened.says;
    return says === "" ? nothing : html`<p class="says">${says}</p>`;
  }

  /** An empty place, which `updated` puts the editor in. Lit does not draw the
   *  editor: a redraw would lose its selection and undo history. */
  #editing(): TemplateResult | typeof nothing {
    if (this.opened === null || this.opened.text === null) {
      return nothing;
    }
    return html`<div class="editing"></div>`;
  }

  /** Put the editor in its place, or take it away where there is none. The
   *  document is replaced only for another railroad. */
  protected override updated(): void {
    const into = this.renderRoot.querySelector(".editing");
    if (into === null) {
      this.#editor?.destroy();
      this.#editor = null;
      this.#open = null;
      return;
    }
    if (this.#editor === null) {
      this.#editor = new EditorView({
        parent: into,
        state: editing(this.edited, LABEL, this.#typed),
      });
    } else if (this.#open !== this.railroad) {
      this.#editor.setState(editing(this.edited, LABEL, this.#typed));
    }
    this.#open = this.railroad;
  }

  /** Apply and its warning. The second press is the only guard before the
   *  railroad stops: the face and the store do not ask. */
  #controls(): TemplateResult | typeof nothing {
    if (this.opened === null || this.opened.text === null) {
      return nothing;
    }
    return html`
      <div class="controls">
        <sl-button
          size="large"
          class="applies"
          variant="primary"
          ?disabled=${this.applying ||
          this.warning ||
          this.#gone() ||
          this.#unreported()}
          @click=${() => {
            this.warning = true;
          }}
          >${APPLIES}</sl-button
        >
        ${unapplied(this.edited, this.opened.text)
          ? html`<span class="unapplied">${UNAPPLIED}</span>`
          : nothing}
      </div>
      ${this.warning
        ? html`
            <div class="warning">
              <p class="warns" role="alert">${STOPS}</p>
              <sl-button
                size="large"
                class="confirms"
                variant="danger"
                ?disabled=${this.applying}
                @click=${() => {
                  void this.#applied();
                }}
                >${CONFIRMS}</sl-button
              >
              <sl-button size="large" class="cancels" @click=${this.#cancels}
                >${CANCELS}</sl-button
              >
            </div>
          `
        : nothing}
    `;
  }

  /** Open the loaded railroad's script, unless it is open already or the editor
   *  holds unapplied edits of another. */
  protected override willUpdate(): void {
    const loaded = this.loaded;
    if (loaded === undefined) {
      this.warning = false;
      return;
    }
    if (loaded === this.railroad) {
      return;
    }
    // An Apply in flight does not keep the railroad open: edits typed since the
    // press, and a text the face refuses, are lost.
    if (
      this.opened !== null &&
      unapplied(this.edited, this.opened.text) &&
      !this.applying
    ) {
      this.warning = false;
      return;
    }
    void this.#shows(loaded);
  }

  readonly #discards = (): void => {
    // Never `undefined` here: the control is drawn only where `#gone()`.
    void this.#shows(this.loaded ?? null);
  };

  readonly #cancels = (): void => {
    this.warning = false;
  };

  /** Open one railroad's script, or nothing for `null`. Discards what is in
   *  the editor. */
  async #shows(railroad: string | null): Promise<void> {
    this.railroad = railroad;
    this.warning = false;
    this.became = null;
    this.opened = null;
    this.edited = "";
    if (railroad === null) {
      return;
    }
    const shown = await this.opens(railroad);
    if (this.railroad !== railroad) {
      // Another railroad was loaded while the face was asked.
      return;
    }
    this.opened = shown;
    this.edited = shown.text ?? "";
  }

  /** Apply what is in the editor, and mark the line a refusal names. Does
   *  nothing while an Apply is in flight. */
  async #applied(): Promise<void> {
    const railroad = this.railroad;
    if (this.applying || railroad === null || this.#gone()) {
      return;
    }
    // Before the `await`, so that a second press in the same turn is refused.
    this.applying = true;
    this.warning = false;
    const applied = this.edited;
    try {
      const became = await this.applies(railroad, applied);
      if (this.railroad !== railroad) {
        // Another railroad was loaded while this one was applied.
        return;
      }
      this.became = became;
      if (this.#editor !== null) {
        mark(this.#editor, became.applied ? null : refusal(became.says));
      }
      if (became.applied) {
        this.opened = { text: applied, stored: true, says: "" };
      }
    } finally {
      this.applying = false;
    }
  }

  readonly #typed = (text: string): void => {
    this.edited = text;
  };

  readonly #unloading = (event: BeforeUnloadEvent): void => {
    if (this.opened !== null && unapplied(this.edited, this.opened.text)) {
      event.preventDefault();
    }
  };
}

customElements.define("dccex-script", DccexScript);

declare global {
  interface HTMLElementTagNameMap {
    "dccex-script": DccexScript;
  }
}
