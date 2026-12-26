import { describe, expect, it } from "vitest";

import { part } from "./support/part.js";

const SIZES = [1, 9, 2, 8, 3, 7, 4, 6, 5, 40];

/** The part's items, smallest first. */
const items = (index: number, count: number): number[] =>
  part(SIZES, (size) => size, index, count).sort((a, b) => a - b);

describe("one part of the test files", () => {
  it("holds each file once over all the parts", () => {
    const sorted = [...SIZES].sort((a, b) => a - b);
    for (const count of [1, 2, 3]) {
      const parts = SIZES.slice(0, count).map((_, i) => items(i + 1, count));
      expect(parts.flat().sort((a, b) => a - b)).toEqual(sorted);
    }
  });

  it("weighs about what the other weighs", () => {
    expect(items(1, 2)).toEqual([1, 2, 40]);
    expect(items(2, 2)).toEqual([3, 4, 5, 6, 7, 8, 9]);
  });
});
