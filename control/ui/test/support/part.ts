/** Part `index` of `count` of the items. The heaviest go first, each to the part
 *  that weighs least by then. The parts hold every item once. */
export function part<T>(items: readonly T[], weight: (item: T) => number, index: number, count: number): T[] {
  const parts = Array.from({ length: count }, () => ({ weight: 0, items: [] as T[] }));
  for (const item of [...items].sort((a, b) => weight(b) - weight(a))) {
    const lightest = parts.reduce((least, next) => (next.weight < least.weight ? next : least));
    lightest.weight += weight(item);
    lightest.items.push(item);
  }
  return parts[index - 1]!.items;
}
