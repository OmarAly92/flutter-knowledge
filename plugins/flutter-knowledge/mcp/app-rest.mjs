import { setTimeout as sleep } from 'node:timers/promises';
import { EXACT_LOOK, LOOK, PARTS, readScreen } from './app-screen.mjs';
import { Refusal } from './refusal.mjs';

const PACE = 40;
const SAME_FOR = 1000;
const CALM_WAIT = 4000;
const REQUEST_WAIT = 10000;
const SOON = 1000;
const QUIET = 150;
const MOST_QUIET = 600;
const AFTER_REPLY = 400;

export class AppRest {
  #live;
  #app;
  #requests;
  #slow = new Set();
  #shown = '';
  #begun = 0;
  #taken = 0;
  #since = 0;
  #answer = 0;
  #replied = false;

  constructor(live, app, requests) {
    this.#live = live;
    this.#app = app;
    this.#requests = requests;
    app.known ??= { endless: new Set(), asked: new Map(), loading: 0, restless: false };
  }

  begin() {
    this.#begun = Date.now();
    this.#taken = 0;
  }

  async look() {
    const start = Date.now();
    const [screen, pending] = await Promise.all([this.#read(), this.#requests.pending()]);
    this.#answer = Date.now() - start;
    const waiting = pending.filter((id) => !this.#slow.has(id));
    if (screen.drawn) this.#date(screen, start, waiting.length > 0);
    const soon = this.#taken + SOON - screen.at;
    return { ...screen, waiting, holds: waiting.length > 0 || this.#isAtIt(screen), expects: this.#expects(screen), soon: screen.due.some((rest) => rest < soon) };
  }

  #date(screen, start, waits) {
    const { at, keyboard, items, asked } = screen;
    this.#begun ||= start;
    if (this.#taken === 0) this.#taken = this.#since = at - (start - this.#begun);
    const shown = `${keyboard}\n${items.map(({ text, place, value }) => `${text} ${place} ${value}`).join('\n')}`;
    const isNew = shown !== this.#shown;
    this.#replied = waits || (this.#replied && !isNew);
    if (waits || isNew) [this.#shown, this.#since] = [shown, at];
    this.#forgetAnswered(asked);
  }

  async calm(quiet = false) {
    const start = Date.now();
    let free = start;
    for (;;) {
      await sleep(PACE);
      const screen = await this.look();
      const now = Date.now();
      const same = screen.at - this.#since;
      if (screen.waiting.length > 0) free = now;
      if (screen.drawn && screen.waiting.length === 0) {
        const isQuiet = !quiet || (!screen.soon && same >= this.#pause(screen) && screen.loading <= this.#app.known.loading);
        if (!screen.holds && isQuiet) return screen;
        if ((same > SAME_FOR && !screen.soon) || now - free > CALM_WAIT) return this.#accept(screen);
      }
      if (!screen.drawn && now - start > CALM_WAIT) throw new Refusal('the app draws nothing any more, so an error has stopped it. `hot_restart` starts it again.');
      if (now - start > REQUEST_WAIT) {
        screen.waiting.forEach((id) => this.#slow.add(id));
        return this.#accept(screen);
      }
    }
  }

  async #read() {
    this.#app.look ??= await this.#kindOfLook();
    return readScreen(await this.#live.repeat(this.#app, ...this.#app.look));
  }

  async #kindOfLook() {
    try {
      await this.#live.repeat(this.#app, EXACT_LOOK, { made: PARTS });
      return [EXACT_LOOK, { made: PARTS }];
    } catch (error) {
      if (error.late) throw error;
      return [LOOK];
    }
  }

  #forgetAnswered(open) {
    const { asked } = this.#app.known;
    [...asked.keys()].filter((call) => !open.includes(call)).forEach((call) => asked.delete(call));
  }

  #expects({ asked }) {
    const now = Date.now();
    return asked.some((call) => now - (this.#app.known.asked.get(call) ?? now) < REQUEST_WAIT);
  }

  #isAtIt({ drawn, exact, busy, moving, asked }) {
    const { endless, asked: told, restless } = this.#app.known;
    if (!drawn || (busy && !restless)) return true;
    if (!exact) return false;
    return moving.some((tick) => !endless.has(tick)) || asked.some((call) => !told.has(call));
  }

  #pause({ exact }) {
    return exact ? Math.min(MOST_QUIET, Math.max(this.#replied ? AFTER_REPLY : QUIET, 10 * this.#answer)) : MOST_QUIET;
  }

  #accept(screen) {
    const { known } = this.#app;
    const asks = screen.asked.filter((call) => !known.asked.has(call));
    screen.moving.forEach((tick) => known.endless.add(tick));
    asks.forEach((call) => known.asked.set(call, Date.now()));
    known.loading = screen.loading;
    known.restless ||= screen.exact && screen.busy;
    return { ...screen, asks };
  }
}
