import { setTimeout as sleep } from 'node:timers/promises';
import { loopsAmong } from './app-loops.mjs';
import { EXACT_LOOK, LOOK, PARTS, readScreen } from './app-screen.mjs';
import { WebPages } from './app-web.mjs';
import { Refusal } from './refusal.mjs';

const PACE = 40;
const SAME_FOR = 1000;
const CALM_WAIT = 4000;
const REQUEST_WAIT = 10000;
const SOON = 1000;
const QUIET = 150;
const MOST_QUIET = 600;
const AFTER_REPLY = 400;
const LASTS = 250;
const ASK_AGAIN = 500;
const HANGS = 2;
const SAME_LINE = 4;

const wordsOf = ({ text }) => text.replace(/\d+/g, '#');
const isTold = ({ kind, text, place }) => (kind === 'text' || kind === 'label') && text !== '' && place === '';

const isLoading = ({ items, loads }) => loads || items.some(({ kind }) => kind === 'progress indicator');

function notAmong(items, others) {
  const words = new Set(others.map(wordsOf));
  return items.filter((item) => !words.has(wordsOf(item)));
}

function goneFrom(before, now) {
  const [gone, fresh] = [notAmong(before.filter(isTold), now), notAmong(now, before)];
  if (gone.length > before.length / 2) return [];
  return gone.filter((item) => !fresh.some(({ y }) => Math.abs(y - item.y) <= SAME_LINE));
}

export class AppRest {
  #live;
  #app;
  #requests;
  #slow = new Set();
  #from;
  #names = new Map();
  #shown = '';
  #begun = 0;
  #taken = 0;
  #since = 0;
  #answer = 0;
  #replied = false;
  #lasting = new Map();
  #last = [];
  #before = new Set();
  calls = new Set();
  pages;

  constructor(live, app, requests) {
    this.#live = live;
    this.#app = app;
    this.#requests = requests;
    this.pages = new WebPages(live, app);
    app.known ??= { endless: new Set(), asked: new Map(), loading: 0, restless: false };
  }

  begin() {
    this.#begun = Date.now();
    this.#from = undefined;
    this.#taken = 0;
    this.#before = new Set(this.#last.map(wordsOf));
    this.calls.clear();
  }

  async look() {
    const start = Date.now();
    const [screen, { now, open }] = await Promise.all([this.#read(), this.#requests.pending(this.#from)]);
    this.#answer = Date.now() - start;
    this.#from ??= now - (start - (this.#begun || start)) * 1000;
    await this.#learnLoops(screen, start);
    this.#last = screen.items;
    screen.called.forEach((call) => this.calls.add(call));
    this.#forgetHanging(open);
    const isHeard = ({ name, isRepeat }) => (isRepeat || this.#app.known.hanging?.get(name) >= HANGS) && !isLoading(screen);
    const waiting = [...open.filter((one) => !isHeard(one)).map(({ id }) => id), ...screen.coming].filter((id) => !this.#slow.has(id));
    this.#names = new Map(open.map(({ id, name, age }) => [id, { name, age }]));
    if (screen.drawn) this.#date(screen, start, waiting.length > 0);
    const soon = this.#taken + SOON - screen.at;
    return { ...screen, waiting, holds: waiting.length > 0 || this.#isAtIt(screen), expects: this.#expects(screen), soon: screen.due.some((rest) => rest < soon) };
  }

  async #learnLoops({ moving, ...screen }, now) {
    const { endless } = this.#app.known;
    const fresh = moving.filter((tick) => !endless.has(tick));
    this.#lasting = new Map(fresh.map((tick) => [tick, this.#lasting.get(tick) ?? now + LASTS]));
    const lasting = fresh.filter((tick) => this.#lasting.get(tick) <= now);
    if (lasting.length === 0 || isLoading(screen)) return;
    lasting.forEach((tick) => this.#lasting.set(tick, now + ASK_AGAIN));
    (await loopsAmong(lasting, this.#live, this.#app).catch(() => [])).forEach((tick) => endless.add(tick));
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
    let passing = [];
    let free = start;
    let hadTimer = false;
    for (;;) {
      await sleep(PACE);
      const screen = await this.look();
      const now = Date.now();
      const same = screen.at - this.#since;
      if (screen.waiting.length > 0) free = now;
      if (screen.drawn && screen.waiting.length === 0) {
        const isQuiet = !quiet || (!screen.soon && !hadTimer && same >= this.#pause(screen) && screen.loading <= this.#app.known.loading);
        if (!screen.holds && isQuiet) return this.#withBrief(screen, passing);
        if (screen.soon && !this.#isMoving(screen)) passing = screen.items;
        const comesIn = screen.turns && screen.holds;
        if ((same > SAME_FOR && !screen.soon && !comesIn) || now - free > (comesIn ? REQUEST_WAIT : CALM_WAIT)) return this.#withBrief(this.#accept(screen), passing);
      }
      hadTimer = screen.soon;
      if (!screen.drawn && now - start > CALM_WAIT) throw new Refusal('the app draws nothing any more, so an error has stopped it. `hot_reload` with `restart` starts it again.');
      if (now - start > REQUEST_WAIT) {
        screen.waiting.forEach((id) => this.#slow.add(id));
        if (!isLoading(screen)) this.#noteHanging(screen.waiting);
        return this.#accept(screen);
      }
    }
  }

  #noteHanging(waiting) {
    const hanging = (this.#app.known.hanging ??= new Map());
    const names = new Set(waiting.map((id) => this.#names.get(id)?.name).filter((name) => name?.startsWith('GET ')));
    for (const name of names) hanging.set(name, (hanging.get(name) ?? 0) + 1);
  }

  #forgetHanging(open) {
    const still = new Set(open.map(({ id }) => id));
    for (const [id, { name, age }] of this.#names) if (!still.has(id) && age < REQUEST_WAIT) this.#app.known.hanging?.delete(name);
  }

  #withBrief(screen, passing) {
    const brief = goneFrom(passing, screen.items).filter((item) => !this.#before.has(wordsOf(item)));
    return brief.length > 0 ? { ...screen, brief: brief.map(({ text }) => text) } : screen;
  }

  async #read() {
    this.#app.look ??= await this.#kindOfLook();
    const screen = readScreen(await this.#live.repeat(this.#app, ...this.#app.look), (glyph) => this.#live.iconName(glyph));
    const { held = [] } = this.#app.known;
    const isHeld = (call) => held.some((channel) => call.startsWith(channel));
    return this.pages.into({ ...screen, asked: screen.asked.filter((call) => !isHeld(call)), held: screen.asked.filter(isHeld) });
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

  #isMoving({ exact, busy, moving }) {
    const { endless, restless } = this.#app.known;
    return (busy && !restless) || (exact && moving.some((tick) => !endless.has(tick)));
  }

  #isAtIt(screen) {
    const { drawn, exact, asked } = screen;
    return !drawn || this.#isMoving(screen) || (exact && asked.some((call) => !this.#app.known.asked.has(call)));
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
