import { setTimeout as sleep } from 'node:timers/promises';
import { IosHands } from './ios-hands.mjs';
import { besides, closerOf, extentOf, gapsOf, gridOf, insidesOf, isAlert, isLeaf, isLoading, isOutside, isPage, isPageBar, isPhones, isPressed, isUncovered, kindOf, opensChosen, placed, regionOf, toScreen, toUpright, towardsFiles, windowOf } from './ios-window.mjs';
import { OWN, QUESTION } from './open-window.mjs';
import { Refusal } from './refusal.mjs';
import { overload } from './shell.mjs';

const [COLUMNS, ROWS] = [3, 8];
const PACE = 60;
const OPENS_IN = 450;
const WAKES_WITHIN = 8000;
const STILL_FOR = 120;
const MOVED = 4;
const SHOWN_WITHIN = 6000;
const CLOSES_WITHIN = 900;
const FOCUS_WAIT = 3000;
const MOST_TRIES = 3;
const MOST_ROUNDS = 4;
const [TOUCHED, HELD, STEP, RESTS] = [60, 900, 20, 40];
const [PULLS, STANDS] = [14, 6];
const KEYBOARD = 0.45;
const RETURN_KEY = 40;
const LAST = 20;
const NEAR = 12;
const MOST_POINTS = 100;
const SERVICE = /Service$/;

const plain = (text) => text.replace(/\s+/g, ' ').trim();

const isClear = ({ place, text }) => place === '' && text.length > 2;

const factsOf = (elements) => JSON.stringify(elements.filter(isLeaf).map(({ frame, label, value }) => [...frame.map((place) => Math.round(place / MOVED)), label, value]).sort());

export class IosScreen {
  #app;
  #hands;
  #opened;
  #own;
  #view;
  #field;
  #top = 0;
  #isElsewhere = false;
  #canTouch = true;
  onTouch;
  #others = [];
  #texts = [];

  constructor(id, app) {
    this.id = id;
    this.#app = app;
    this.#hands = IosHands.of(id);
  }

  async cover({ hurry = false, isCovered = false } = {}) {
    if (hurry && !this.#hands.isUp) {
      this.#hands.ready();
      return undefined;
    }
    for (const start = Date.now(); ; await sleep(PACE)) {
      const id = await this.#idNow();
      if (id !== null || !isCovered || this.#isElsewhere || Date.now() - start > WAKES_WITHIN) return id;
    }
  }

  async #idNow() {
    const front = await this.#hands.ask('front', { app: this.#app });
    this.#isElsewhere = false;
    if (!front?.pid) return front && null;
    const id = await this.#idOf({ elements: [], ...front });
    if (id === '') this.#opened = undefined;
    else if (id && id !== this.#opened?.id) this.#opened = { id, pid: front.pid, at: Date.now() };
    return id;
  }

  async #ask(what, more) {
    return { elements: [], hits: [], ...(await this.#hands.ask(what, more)) };
  }

  async #hit(points) {
    const all = { elements: [], hits: [] };
    for (let from = 0; from < points.length; from += MOST_POINTS) {
      const { elements, hits } = await this.#ask('at', { points: points.slice(from, from + MOST_POINTS) });
      all.elements.push(...elements);
      all.hits.push(...hits);
    }
    return all;
  }

  async #facts() {
    return (await this.#hands.ready()) ?? { screen: [1, 1] };
  }

  async window({ top } = {}) {
    this.#top = top ?? this.#top;
    return this.#isQuestion ? this.#question() : this.#page();
  }

  async tap(item) {
    await this.#comeIn();
    this.#field = item.kind === 'field' ? item : undefined;
    if (item.isFocused) return undefined;
    if (this.#isQuestion) {
      const { screen, quarter } = this.#view;
      this.#tell([toScreen([item.x, item.y], screen, quarter)], screen, quarter);
      return this.#choose(item);
    }
    if (!(await this.#touch([item, TOUCHED]))) await this.#ask('press', { key: item.key });
    return this.#field ? undefined : (await this.#effect()) !== 'gone';
  }

  towards(items) {
    return towardsFiles(items);
  }

  opener(items) {
    return opensChosen(items);
  }

  async touchAt(how, from, to, held = HELD) {
    if (!(await this.#hands.ready())) return false;
    const { screen } = await this.#facts();
    const { elements } = await this.#ask('trees', { pids: [this.#app] });
    const points = gridOf(screen, COLUMNS, ROWS);
    const { hits } = await this.#ask('at', { points });
    const seen = hits.map((key, index) => ({ key, point: points[index] })).filter(({ key }) => key !== null);
    const { quarter, shift: [across, down] } = placed(elements, seen, screen, { size: elements[0]?.frame.slice(2) });
    const at = ({ x, y }, pause) => [...toScreen([x + across, y + down], screen, quarter), pause];
    if (to) return this.#send(this.#way(from, to).map(([place, pause]) => at(place, pause)), quarter);
    const tap = (pause) => this.#send([at(from, 0), at(from, pause)], quarter);
    return how === 'twice' ? (await tap(TOUCHED)) && tap(TOUCHED) : tap(how === 'hold' ? held : TOUCHED);
  }

  async hold(item) {
    await this.#comeIn();
    if (!(await this.#touch([item, HELD]))) this.#cannot('hold');
  }

  async swipe(from, to) {
    await this.#comeIn();
    if (!(await this.#touch(...this.#way(from, to)))) this.#cannot('scroll');
  }

  #way(from, to) {
    const at = (part) => ({ x: from.x + (to.x - from.x) * part, y: from.y + (to.y - from.y) * part });
    const way = Array.from({ length: PULLS }, (_, index) => [at((index + 1) / PULLS), STEP]);
    const rest = Array.from({ length: STANDS }, (_, index) => [at(1 - (index % 2) / 500), RESTS]);
    return [[from, 0], ...way, ...rest, [to, RESTS]];
  }

  async type(text) {
    const { key, marks, value: before } = this.#field;
    const isIn = (value) => (marks.includes('obscured') ? [...value].length === [...text].length : value === text);
    for (const start = Date.now(); ; await sleep(PACE)) {
      const { value = '' } = await this.#ask('type', { key, text });
      if (isIn(value) || (Date.now() - start > FOCUS_WAIT && value !== before)) return;
      if (Date.now() - start > FOCUS_WAIT) throw new Error('iOS did not take the typed text.');
    }
  }

  async submit() {
    if (!this.#view) await this.window();
    const { quarter, extent: [wide, high], screen } = this.#view;
    const points = gridOf([wide, high * KEYBOARD], 9, 10).map(([x, y]) => toScreen([x, y + high * (1 - KEYBOARD)], screen, quarter));
    const { hits, elements } = await this.#ask('at', { points });
    const key = elements.find(({ name }) => /^return$/i.test(name))?.key;
    const [x, y] = points[hits.indexOf(key)] ?? [];
    if (key === undefined || !(await this.#send([[x, y, 0], [x, y, TOUCHED]], quarter))) await this.#ask('key', { usage: RETURN_KEY });
  }

  async back() {
    const id = this.#opened?.id;
    const { items } = await this.window();
    const closer = closerOf(items, this.#isQuestion);
    if (closer) return this.tap(closer);
    if (items.length === 0 && (await this.#changesFrom(id))) return undefined;
    const { elements } = await this.#ask('trees', { pids: [this.#app] });
    const outside = elements.find(isOutside);
    if (outside) return this.#ask('press', outside);
    if (!this.#own && items.length > 0 && (await this.#pullDown(items))) return undefined;
    throw new Refusal(`nothing in this window of iOS closes it. Its buttons are ${items.filter(({ marks }) => marks.includes('button')).map(({ text }) => `"${text}"`).join(', ') || 'not known'}.`);
  }

  get isOwn() {
    return Boolean(this.#own);
  }

  forget() {
    this.#own = this.#opened = undefined;
  }

  async showsOthers(items) {
    this.#others = await this.#foreignParts(items);
    return items.some(isClear) && this.#others.some(isPressed);
  }

  async hasAlert() {
    const { screen } = await this.#facts();
    return isAlert(this.#others, (await this.#size()) ?? screen);
  }

  keepOwn() {
    const all = [...new Set(this.#others.map(({ label }) => label))];
    const own = all.filter((label) => !this.#texts.includes(plain(label)));
    return this.#keep({ id: `${OWN}${all[0]}`, labels: own.length > 0 ? own : all });
  }

  async liesOver(items, places) {
    if (!(await this.#hands.ready())) return undefined;
    this.#others = await this.#foreignParts(items);
    if (this.#others.length > 0) return this.keepOwn();
    const { elements } = await this.#ask('at', { points: places });
    const process = elements.find((element) => element.pid !== this.#app && !isPhones(element))?.process;
    return process && this.#keep({ id: process, places });
  }

  async #foreignParts(items) {
    const { elements } = await this.#ask('trees', { pids: [this.#app] });
    const shown = items.filter(isClear);
    this.#texts = items.map(({ text }) => plain(text));
    const parts = elements.filter((element) => isLeaf(element) && element.label);
    const isOurs = ({ label, frame: [left, top, wide, high] }) =>
      shown.some(({ text, x, y }) => plain(label).includes(plain(text)) && x >= left - NEAR && x <= left + wide + NEAR && y >= top - NEAR && y <= top + high + NEAR);
    return parts.some(isOurs) ? [] : parts;
  }

  #keep(own) {
    this.#own = own;
    this.#opened = { id: own.id, pid: this.#app, at: Date.now() };
    return own.id;
  }

  get #isQuestion() {
    return this.#opened?.id.startsWith(QUESTION) ?? false;
  }

  async #idOf(front) {
    if (front.pid === this.#app) return (await this.#kept()) ?? (isUncovered(front) ? '' : ((await this.#foreign()) ?? ''));
    const kind = isPhones(front) ? kindOf(front) : SERVICE.test(front.process) ? 'service' : 'app';
    this.#isElsewhere = kind === 'home' || kind === 'app';
    if (kind === QUESTION) return `${QUESTION} ${front.elements.map(({ label }) => label).join(' ')}`;
    if (kind !== 'service') return kind === 'bar' ? ((await this.#foreign()) ?? null) : null;
    this.#own = undefined;
    return front.process;
  }

  async #kept() {
    const { id, labels, places } = this.#own ?? {};
    if (!id) return undefined;
    const { elements } = await (labels ? this.#ask('trees', { pids: [this.#app] }) : this.#ask('at', { points: places }));
    const seen = new Set(elements.map(({ label }) => label));
    const isOpen = labels ? labels.filter((label) => seen.has(label)).length * 2 >= labels.length : elements.some(({ process }) => process === id);
    if (!isOpen) this.#own = undefined;
    return isOpen ? id : undefined;
  }

  async #foreign() {
    const others = (await this.#coarse()).elements;
    return others.some(isPage) ? 'page' : others[0]?.process;
  }

  async #coarse() {
    const { screen } = await this.#facts();
    return this.#at(gridOf(screen, COLUMNS, ROWS));
  }

  async #at(points) {
    const { hits, elements } = await this.#hit(points);
    const isIn = this.#own?.labels ? ({ pid }) => pid === this.#app : (element) => element.pid !== this.#app && !isPhones(element);
    const others = elements.filter(isIn);
    const keys = new Set(others.map(({ key }) => key));
    return { elements: others, hits: hits.map((key, index) => ({ key: keys.has(key) ? key : null, point: points[index] })) };
  }

  async #question() {
    const { screen } = await this.#facts();
    let last;
    for (const start = Date.now(); ; await sleep(PACE)) {
      const { elements } = await this.#ask('trees', { pids: [this.#opened?.pid ?? 0] });
      this.#view = { ...placed(elements, [], screen), screen };
      const window = windowOf(this.#view.elements, screen, true);
      const texts = JSON.stringify(window.items.map(({ text }) => text));
      if ((texts === last && window.items.length > 0) || Date.now() - start > SHOWN_WITHIN) return window;
      last = texts;
    }
  }

  async #page() {
    const { screen } = await this.#facts();
    const size = await this.#size();
    let look = await this.#look(size);
    for (const start = Date.now(); Date.now() - start < SHOWN_WITHIN; ) {
      await sleep(STILL_FOR);
      const next = await this.#look(size);
      const isGone = next.elements.length === 0 && look.elements.length === 0;
      const isStill = isGone || (next.elements.some(isLeaf) && factsOf(next.elements) === factsOf(look.elements) && !isLoading(next.elements));
      look = next;
      if (isStill) break;
    }
    const { hits, elements } = look;
    if (elements.length === 0) return { items: [] };
    const facts = factsOf(elements);
    const place = () => placed(elements, hits, screen, { top: this.#top, size });
    let view = place();
    const region = regionOf(view);
    const tested = [];
    const test = async (points) => {
      if (points.length === 0) return false;
      tested.push(...points);
      const more = await this.#at(points.map((point) => toScreen(point, screen, view.quarter)));
      await this.#add({ hits, elements }, more);
      view = place();
      return true;
    };
    await test(insidesOf(view.elements.filter((element) => !isPageBar(element))));
    for (let round = 0; round < MOST_ROUNDS && (await test(gapsOf(view.elements, region, tested))); ) round += 1;
    await test(besides(view.elements));
    this.#view = { ...view, screen, size, facts };
    return windowOf(view.elements, view.extent);
  }

  async #size() {
    const { elements: [app] } = await this.#ask('trees', { pids: [this.#app] });
    return app?.frame.slice(2);
  }

  async #look(size) {
    const { screen } = await this.#facts();
    const seen = { hits: [], elements: [] };
    await this.#add(seen, await this.#coarse());
    const { elements, quarter } = placed(seen.elements, seen.hits, screen, { size });
    const inside = insidesOf(elements.filter(isPageBar)).map((point) => toScreen(point, screen, quarter));
    if (inside.length > 0) await this.#add(seen, await this.#at(inside));
    return seen;
  }

  async #add({ hits, elements }, more) {
    const known = new Set(elements.map(({ key }) => key));
    const pids = [...new Set(more.elements.map(({ pid }) => pid))].filter((pid) => !elements.some((element) => element.pid === pid));
    const { elements: trees } = pids.length > 0 ? await this.#ask('trees', { pids }) : { elements: [] };
    for (const element of [...trees, ...more.elements]) {
      if (known.has(element.key)) continue;
      known.add(element.key);
      elements.push(element);
    }
    hits.push(...more.hits);
  }

  async #comeIn() {
    const rest = OPENS_IN - (Date.now() - (this.#opened?.at ?? 0));
    if (rest > 0) await sleep(rest);
  }

  #touch(...stops) {
    const [[start, held], ...rest] = stops;
    const { screen, quarter } = this.#view;
    const at = ({ x, y }, pause) => [...toScreen([x, y], screen, quarter), pause];
    return this.#send(rest.length > 0 ? stops.map(([place, pause]) => at(place, pause)) : [at(start, 0), at(start, held)], quarter);
  }

  #tell(points, screen, quarter) {
    const [wide, high] = extentOf(screen, quarter);
    let after = 0;
    points.forEach(([across, down, pause = 0], index) => {
      const [x, y] = toUpright([across, down], screen, quarter);
      after += pause;
      this.onTouch?.({ x: x / wide, y: y / high, isPull: index > 0, isWide: wide > high, after });
    });
  }

  async #send(points, quarter) {
    const { screen } = await this.#facts();
    const [wide, high] = screen;
    this.#tell(points, screen, quarter);
    const { done, touches } = await this.#ask('touch', { shares: points.map(([x, y, pause]) => [x / wide, y / high, pause]) });
    this.#canTouch = touches !== false;
    return Boolean(done);
  }

  async #choose({ key }) {
    const id = this.#opened?.id;
    for (let tries = 0; tries < MOST_TRIES; tries += 1) {
      await this.#ask('press', { key });
      if (await this.#changesFrom(id)) return;
    }
  }

  async #effect() {
    const id = this.#opened?.id;
    const before = this.#view.facts;
    for (const start = Date.now(); Date.now() - start < CLOSES_WITHIN; await sleep(PACE)) {
      if ((await this.cover()) !== id) return 'gone';
      if (factsOf((await this.#look(this.#view.size)).elements) !== before) return 'changed';
    }
    return undefined;
  }

  async #pullDown(items) {
    const id = this.#opened?.id;
    const { extent: [wide, high] } = this.#view;
    const top = { x: wide / 2, y: Math.min(...items.map(({ y }) => y)) };
    return (await this.#touch(...this.#way(top, { x: wide / 2, y: high - LAST }))) && this.#changesFrom(id);
  }

  async #changesFrom(id) {
    for (const start = Date.now(); Date.now() - start < CLOSES_WITHIN; await sleep(PACE)) if ((await this.cover()) !== id) return true;
    return false;
  }

  #cannot(step) {
    if (!this.#canTouch) throw new Refusal(`\`${step}\` needs touches, which this version of Xcode does not let the tool send. \`tap\` works without them.`);
    throw new Refusal(`the touch did not reach the phone, as on a busy computer. Send the step again.${overload()}`);
  }
}
