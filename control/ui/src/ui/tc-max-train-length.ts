/**
 * The dialog of the railroad's maximum train length (EDITOR.md, GLOSSARY.md):
 * one field in mm, empty where the drawing gives none.
 */

import { LitElement, html, nothing } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { lookTheme } from "@rails49/look";
import "@shoelace-style/shoelace/dist/components/button/button.js";
import "@shoelace-style/shoelace/dist/components/input/input.js";

import { lengthTrouble } from "../model/rules.js";

@customElement("tc-max-train-length")
export class TcMaxTrainLength extends LitElement {
  static override styles = lookTheme;

  @property({ type: Boolean }) open = false;

  /** The drawing's, `null` where it gives none. */
  @property({ attribute: false }) length: number | null = null;

  @state() private draft: number | null = null;

  override willUpdate(changed: Map<string, unknown>): void {
    if (changed.has("open") && this.open) this.draft = this.length;
  }

  override render() {
    if (!this.open) return nothing;
    const trouble = this.trouble;
    return html`
      <look-dialog
        open
        size="small"
        label="Maximum train length"
        @sl-after-hide=${this.close}
      >
        <sl-input
          type="number"
          class=${trouble === null ? "" : "refused"}
          label="Length"
          placeholder="The longest train on the roster counts"
          help-text=${trouble ?? "In mm."}
          value=${String(this.draft ?? "")}
          @sl-input=${(event: Event) => {
            const { value } = event.target as HTMLInputElement;
            this.draft = value === "" ? null : Number(value);
          }}
        ></sl-input>
        <sl-button slot="footer" @click=${this.close}>Cancel</sl-button>
        <sl-button slot="footer" variant="primary" @click=${this.apply}>
          Apply
        </sl-button>
      </look-dialog>
    `;
  }

  /** Why the length in the field will not do, `null` for an empty one. */
  private get trouble(): string | null {
    return this.draft === null ? null : lengthTrouble(this.draft);
  }

  private apply(): void {
    if (this.trouble !== null) return;
    this.dispatchEvent(
      new CustomEvent<number | null>("max-train-length", { detail: this.draft }),
    );
    this.close();
  }

  private close(): void {
    this.dispatchEvent(new CustomEvent("max-train-length-closed"));
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "tc-max-train-length": TcMaxTrainLength;
  }
}
