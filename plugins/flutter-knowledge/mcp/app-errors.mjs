const READ_EVERY = 60000;

export class AppErrors {
  #live;
  #app;
  #moments;
  #read;
  #reports = [];
  #skipped = new Set();

  constructor(live, app, start) {
    this.#live = live;
    this.#app = app;
    this.#moments = [start];
    this.#read = start;
  }

  async mark(moment) {
    this.#moments.push(Math.max(moment, this.#moments.at(-1)));
    if (moment - this.#read > READ_EVERY) await this.#take(moment);
  }

  async skip(moment) {
    this.#skipped.add(this.#moments.length - 1);
    await this.mark(moment);
  }

  async found() {
    await this.#take(Infinity);
    const all = this.#moments.slice(1).map((moment, index, { length }) => {
      const until = index === length - 1 ? Infinity : moment;
      return this.#live.distinctErrors(this.#reports.filter(({ timestamp }) => timestamp > this.#moments[index] && timestamp <= until));
    });
    return all.filter((_, index) => !this.#skipped.has(index));
  }

  async #take(until) {
    const reports = await this.#live.errorReports(this.#app);
    this.#reports.push(...reports.filter(({ timestamp }) => timestamp > this.#read && timestamp <= until));
    this.#read = until;
  }
}
