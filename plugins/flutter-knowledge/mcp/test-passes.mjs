const HOLDS = 60 * 60000;
const MOST_SEEN = 8;

export class TestPasses {
  #tests = new Map();

  note(tests, seen) {
    for (const test of tests) this.#tests.set(test, { at: Date.now(), seen });
    const kept = new Set([...new Set([...this.#tests.values()].sort((one, other) => other.at - one.at).map((one) => one.seen))].slice(0, MOST_SEEN));
    for (const [test, one] of this.#tests) if (!kept.has(one.seen)) this.#tests.delete(test);
  }

  forget(tests) {
    for (const test of tests) this.#tests.delete(test);
  }

  async holding(chosen, now, { files, changes, built, isExact = false }) {
    const bySeen = new Map();
    for (const test of chosen) {
      const { at, seen } = this.#tests.get(test) ?? {};
      if (seen && Date.now() - at < HOLDS) bySeen.set(seen, [...(bySeen.get(seen) ?? []), test]);
    }
    const holding = new Map();
    for (const [seen, tests] of bySeen) {
      if (seen.basis !== now.basis) continue;
      const since = await changes.since(seen, now);
      if (isExact && since.files.length > 0) continue;
      const reached = new Set(since.files.length > 0 ? await files.reaching(since.files, since, built) : []);
      for (const test of tests) if (!reached.has(test)) holding.set(test, this.#tests.get(test).at);
    }
    return holding;
  }
}
