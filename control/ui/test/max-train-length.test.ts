// @vitest-environment happy-dom

/**
 * The dialog of the maximum train length (EDITOR.md#maximum-train-length), and
 * its way from the rail to the drawing and into the store.
 */

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import type SlInput from "@shoelace-style/shoelace/dist/components/input/input.js";

import "../src/ui/tc-max-train-length.js";
import "../src/ui/tc-app.js";
import type { Drawing } from "../src/model/drawing.js";
import type { TcApp } from "../src/ui/tc-app.js";
import type { TcMaxTrainLength } from "../src/ui/tc-max-train-length.js";
import { DERIVES, STOCK, brokering, joined, said, stored, unbrokered } from "./support/session.js";
import { inside, pressed, serving, session, settled, shows, type Answers } from "./support/shell.js";

async function opened(length: number | null): Promise<TcMaxTrainLength> {
  const dialog = document.createElement("tc-max-train-length");
  dialog.length = length;
  dialog.open = true;
  document.body.append(dialog);
  await dialog.updateComplete;
  return dialog;
}

function field(dialog: TcMaxTrainLength): SlInput {
  return dialog.renderRoot.querySelector<SlInput>("sl-input")!;
}

async function typed(dialog: TcMaxTrainLength, value: string): Promise<void> {
  field(dialog).value = value;
  field(dialog).dispatchEvent(new CustomEvent("sl-input"));
  await dialog.updateComplete;
}

function press(dialog: TcMaxTrainLength, word: string): void {
  const buttons = [...dialog.renderRoot.querySelectorAll("sl-button")];
  (buttons.find((one) => one.textContent!.trim() === word) as HTMLElement).click();
}

/** Press a button, and answer with what the dialog raised, in order. */
function raised(dialog: TcMaxTrainLength, word: string): (number | null | "closed")[] {
  const events: (number | null | "closed")[] = [];
  dialog.addEventListener("max-train-length", (event) =>
    events.push((event as CustomEvent<number | null>).detail),
  );
  dialog.addEventListener("max-train-length-closed", () => events.push("closed"));
  press(dialog, word);
  return events;
}

describe("the dialog", () => {
  it("is not drawn while it is shut", async () => {
    const dialog = document.createElement("tc-max-train-length");
    document.body.append(dialog);
    await dialog.updateComplete;
    expect(dialog.renderRoot.querySelector("look-dialog")).toBeNull();
  });

  it("shows an empty field on a drawing that gives none, and what counts then", async () => {
    const dialog = await opened(null);
    expect(dialog.renderRoot.querySelectorAll("sl-input")).toHaveLength(1);
    expect(field(dialog).type).toBe("number");
    expect(field(dialog).value).toBe("");
    expect(field(dialog).placeholder).toBe("The longest train on the roster counts");
    expect(raised(dialog, "Apply")).toEqual([null, "closed"]);
  });

  it("hands back the length typed, as a number", async () => {
    const dialog = await opened(null);
    await typed(dialog, "1800");
    expect(raised(dialog, "Apply")).toEqual([1800, "closed"]);
  });

  it("shows the drawing's length and hands back none once it is cleared", async () => {
    const dialog = await opened(1800);
    expect(field(dialog).value).toBe("1800");
    await typed(dialog, "");
    expect(raised(dialog, "Apply")).toEqual([null, "closed"]);
  });

  it.each(["0", "-5", "12.5"])("refuses %s beside the field, and stays open", async (value) => {
    const dialog = await opened(1800);
    await typed(dialog, value);
    expect(field(dialog).helpText).toBe("a length is a positive whole number of millimetres");
    expect(raised(dialog, "Apply")).toEqual([]);
  });

  it("changes nothing on Cancel, and shows the drawing's length when opened again", async () => {
    const dialog = await opened(1800);
    await typed(dialog, "2400");
    expect(raised(dialog, "Cancel")).toEqual(["closed"]);

    dialog.open = false;
    await dialog.updateComplete;
    dialog.open = true;
    await dialog.updateComplete;
    expect(field(dialog).value).toBe("1800");
  });
});

describe("the rail's Maximum train length", () => {
  const POWER = "tc49/layout/state/power";

  beforeEach(brokering);

  afterEach(unbrokered);

  /** The Edit view with track power off, and the store behind it. */
  async function editor(
    read: (name: string) => Drawing = stored,
  ): Promise<{ shell: TcApp; store: Answers }> {
    const store = serving({
      drawings: ["toy"],
      rosterOf: () => STOCK,
      read,
      review: () => Promise.resolve(DERIVES),
    });
    const shell = await joined("edit");
    await said(shell, POWER, { power: "off" });
    return { shell, store };
  }

  function dialog(shell: TcApp): TcMaxTrainLength {
    return inside(shell, "tc-max-train-length") as TcMaxTrainLength;
  }

  /** A length typed in the dialog the rail opens, and applied. */
  async function set(shell: TcApp, value: string): Promise<void> {
    await pressed(shell, "max-train-length");
    await typed(dialog(shell), value);
    press(dialog(shell), "Apply");
    await settled(shell);
  }

  it("opens the dialog on the drawing's length", async () => {
    const { shell } = await editor((name) => ({ ...stored(name), max_train_length: 1800 }));
    expect(dialog(shell).open).toBe(false);
    await pressed(shell, "max-train-length");
    expect(field(dialog(shell)).value).toBe("1800");
  });

  it("sets the drawing's length, which Undo takes back, and closes", async () => {
    const { shell } = await editor();
    await set(shell, "1800");
    expect(session(shell).drawing.max_train_length).toBe(1800);
    expect(dialog(shell).open).toBe(false);

    await pressed(shell, "undo");
    expect(session(shell).drawing).not.toHaveProperty("max_train_length");
  });

  it("is saved with the drawing, and is absent from it once cleared", async () => {
    const { shell, store } = await editor();
    await set(shell, "1800");
    await shows(shell, "run");
    expect(store.saved.at(-1)!.body).toMatchObject({ drawing: "toy", max_train_length: 1800 });

    await shows(shell, "edit");
    await set(shell, "");
    await shows(shell, "run");
    expect(store.saved).toHaveLength(2);
    expect(store.saved.at(-1)!.body).not.toHaveProperty("max_train_length");
  });

  it("goes when track power comes on, changing nothing", async () => {
    const { shell } = await editor();
    await pressed(shell, "max-train-length");
    await said(shell, POWER, { power: "on" });
    expect(dialog(shell).open).toBe(false);
    expect(session(shell).drawing).not.toHaveProperty("max_train_length");
  });
});
