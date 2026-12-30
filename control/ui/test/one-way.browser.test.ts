/**
 * The arrow of a one-way block as each view draws it (EDITOR.md#symbol-geometry):
 * where it lies on the sheet, measured in a real browser.
 */

import { afterEach, describe, expect, it } from "vitest";

import "../src/ui/tc-canvas.js";
import type { Drawing, OneWay, SymbolSpec } from "../src/model/drawing.js";
import { Editor } from "../src/model/editor.js";
import { anchorOf, placed, type Point } from "../src/model/geometry.js";
import type { Machine } from "../src/model/machine.js";
import type { Mode, TcCanvas } from "../src/ui/tc-canvas.js";

const TRACK = "rgb(18, 21, 26)";

afterEach(() => {
  document.body.replaceChildren();
});

/** A block in each of its eight placements, by a name that says which. */
function placements(one_way?: OneWay): Record<string, SymbolSpec> {
  return Object.fromEntries(
    ([0, 90, 180, 270] as const).flatMap((rot, column) =>
      [false, true].map((flip, row) => [
        `${rot}${flip ? " flipped" : ""}`,
        {
          kind: "block",
          at: [column * 7, row * 7],
          length: 1000,
          rot,
          flip,
          ...(one_way === undefined ? {} : { one_way }),
        },
      ]),
    ),
  );
}

/** The canvas of one view, on a drawing of those blocks. */
async function drawn(mode: Mode, symbols: Record<string, SymbolSpec>): Promise<TcCanvas> {
  const drawing: Drawing = { drawing: "blocks", symbols, wires: [] };
  const canvas = document.createElement("tc-canvas");
  canvas.style.setProperty("--track", TRACK);
  canvas.mode = mode;
  canvas.drawing = drawing;
  canvas.machine = { shift: () => ({ x: 0, y: 0 }), marks: null } as unknown as Machine;
  if (mode === "edit") canvas.editor = new Editor(drawing);
  document.body.append(canvas);
  await canvas.updateComplete;
  return canvas;
}

function arrows(canvas: TcCanvas, name?: string): SVGPathElement[] {
  const within = name === undefined ? "" : `[data-symbol="${name}"] `;
  return [...canvas.renderRoot.querySelectorAll<SVGPathElement>(`${within}path.one-way`)];
}

/** Where an arrow lies in squares: its tail, and its box. */
function lies(arrow: SVGPathElement): { tail: Point; min: Point; max: Point } {
  const onSheet = arrow.ownerSVGElement!.getScreenCTM()!.inverse().multiply(arrow.getScreenCTM()!);
  const points = Array.from({ length: 101 }, (_, i) =>
    arrow.getPointAtLength((i / 100) * arrow.getTotalLength()).matrixTransform(onSheet),
  );
  const [xs, ys] = [points.map(({ x }) => x), points.map(({ y }) => y)];
  return {
    tail: points[0]!,
    min: { x: Math.min(...xs), y: Math.min(...ys) },
    max: { x: Math.max(...xs), y: Math.max(...ys) },
  };
}

describe.each(["edit", "run"] as const)("a one-way block in %s mode", (mode) => {
  it.each([
    ["A-to-B", "A", "B"],
    ["B-to-A", "B", "A"],
  ] as const)("has one arrow pointing the way trains run, %s, however it is turned", async (one_way, enters, leaves) => {
    const blocks = placements(one_way);
    const canvas = await drawn(mode, blocks);
    for (const [name, spec] of Object.entries(blocks)) {
      const [arrow, ...more] = arrows(canvas, name);
      expect(more, name).toEqual([]);

      const { tail, min, max } = lies(arrow!);
      const [enter, leave] = [anchorOf(spec, enters), anchorOf(spec, leaves)];
      const along = { x: Math.sign(leave.x - enter.x), y: Math.sign(leave.y - enter.y) };
      // From the tail to the middle: ahead along the track and not across it.
      const ahead = {
        x: (min.x + max.x) / 2 - tail.x,
        y: (min.y + max.y) / 2 - tail.y,
      };
      expect(ahead.x * along.x + ahead.y * along.y, name).toBeGreaterThan(0.2);
      expect(ahead.x * along.y - ahead.y * along.x, name).toBeCloseTo(0, 2);

      const [x, y] = spec.at!;
      const { w, h } = placed(spec).footprint;
      expect(min.x, name).toBeGreaterThan(x);
      expect(min.y, name).toBeGreaterThan(y);
      expect(max.x, name).toBeLessThan(x + w);
      expect(max.y, name).toBeLessThan(y + h);
    }
  });

  it("draws it in the track's colour, as a line and not a filled shape", async () => {
    const canvas = await drawn(mode, placements("A-to-B"));
    const { stroke, fill } = getComputedStyle(arrows(canvas)[0]!);
    expect(stroke).toBe(TRACK);
    expect(fill).toBe("none");
  });

  it("has no arrow without a direction", async () => {
    const canvas = await drawn(mode, placements());
    expect(canvas.renderRoot.querySelectorAll("[data-symbol]")).toHaveLength(8);
    expect(arrows(canvas)).toEqual([]);
  });
});
