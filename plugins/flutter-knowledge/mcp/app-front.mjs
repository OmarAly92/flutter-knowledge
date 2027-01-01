import { setTimeout as sleep } from 'node:timers/promises';
import { brief } from './app-screen.mjs';
import { OWN, OpenWindow, WINDOW_STEPS } from './open-window.mjs';
import { PhoneScreen } from './phone-screen.mjs';
import { overload } from './shell.mjs';

const SURE_AFTER = 3;
const PACE = 60;
const ANSWER_WAIT = 3000;
const CLOSE_WAIT = 2000;
const PAGE_LOADS = 8000;
const PAGE_CLOSES = 600;
const SHOWN_FOR = 10000;
const WINDOW_WAIT = 5000;
const OPENS_WITHIN = 10000;
const LEAVES_WITHIN = 10000;
const STAYS_AFTER = 1500;
const SHOWS_WITHIN = 1000;
const COVERS_WITHIN = 1500;
const CHANGES_WITHIN = 700;
const MOST_TRIES = 3;
const GONE = new Set(['hidden', 'paused', 'detached']);
const OPENS = /share|pick|permission|authenticat|sign|login|scan|present|show|open/i;
const LEAVES = /[.#/](?:launch|open)(?!Database)/;
const PAGE = /url_launcher\w*\.\w+\.open/i;
const PASSES = /toast|notifications#show/i;
const PICKS = /image_picker.*pick/i;
const FILES = /file_?picker|file_selector/i;
const FOLDERS = /#(?:save|dir)\b|directory/i;
const LOCATES = /location|geolocator/i;
const CHECKS = /local_auth.*authenticate/i;
const SCANS = /mobile_scanner/i;
const VAGUE = /^(?:methods?|events?)(?:_?channel)?$/i;
const CLOSE_PAGE = {
  from: 'package:url_launcher_platform_interface/src/url_launcher_platform.dart',
  source: `() {
  Timer.run(() => UrlLauncherPlatform.instance.closeWebView());
  return '';
}`,
};

const picksFile = (call) => FILES.test(call) && !FOLDERS.test(call);

const isAway = ({ phase }) => Boolean(phase) && phase !== 'resumed';

const channelOf = (call) => call.replace(/\*\d$/, '');

const after = (step = 'look') => (/^(?:look|read)$/i.test(step) ? '' : ` after \`${brief(step)}\``);

function callName(call) {
  const [path, method] = channelOf(call).split('#');
  const name = path.split('/').findLast((part) => !VAGUE.test(part)) ?? path;
  return `\`${method ? `${name}#${method}` : name.split('.').slice(-2).join('.')}\``;
}

const textsOf = ({ items }) => JSON.stringify(items.map(({ text, value }) => [text, value])).replace(/\d+/g, '#');

const callNames = (calls) => [...new Set(calls.map(callName))].join(', ');

export class AppFront {
  #live;
  #app;
  #rest;
  #notes;
  #phoneScreen;
  #calls = [];
  screen;

  constructor(live, app, rest, notes) {
    this.#live = live;
    this.#app = app;
    this.#rest = rest;
    this.#notes = notes;
    this.#phoneScreen = new PhoneScreen(live, app);
  }

  async start({ phase }) {
    const phone = GONE.has(phase) && (await this.#live.phone(this.#app));
    const isGone = phone && !((this.#app.known.window || phone.system === 'iOS') && (await this.#isCovered()));
    const wasAway = this.#app.away || (isGone && (await this.#comeBack()));
    this.#app.away = undefined;
    if (wasAway) this.#notes.push('Another app or the home screen was in front, so this brought the app back.');
  }

  async before(screen) {
    const { known } = this.#app;
    this.screen = screen;
    this.#calls = known.window ?? screen.asked;
    if (known.window === null && !screen.asks?.length && !isAway(screen)) return undefined;
    let window = await this.#window({ isStart: true });
    for (const start = Date.now(); window && !(window instanceof OpenWindow) && this.#phoneScreen.isSame(window, known.shown, this.screen) && Date.now() - start < CLOSE_WAIT; ) window = await this.#window({ isStart: true });
    const isPage = window && [...(known.window ?? []), ...this.screen.asked].some((call) => PAGE.test(call));
    if (window && !window.isFree && !(isPage && (await this.#closePage()))) return Object.assign(window, { isKnown: true });
    const isOpen = () => this.screen.asked.some((call) => known.window?.includes(call));
    for (const start = Date.now(); isOpen() && Date.now() - start < ANSWER_WAIT; ) this.screen = await this.#rest.calm();
    known.window = null;
    return undefined;
  }

  get asksForFile() {
    return this.screen.asked.some(picksFile);
  }

  async after(before, screen, step) {
    this.screen = screen;
    const { asks = [], held, items } = screen;
    if (asks.length > 0) this.#calls = asks;
    const isSilent = held.length === 0 && this.#rest.calls.size > 0 && JSON.stringify(items) === JSON.stringify(before.items);
    const [opensPage, leaves, passes, checks] = [PAGE, LEAVES, PASSES, CHECKS].map((form) => [...this.#rest.calls].some((call) => form.test(call)));
    if (checks && !held.length && !asks.some((call) => CHECKS.test(call)) && !this.#app.known.checked) {
      this.#app.known.checked = true;
      this.#notes.push(`The phone answered the check of the user by itself, as it does when no face or fingerprint is set up.${this.#stepFor([...this.#rest.calls])}`);
    }
    if (asks.length === 0 && !isSilent && !isAway(screen) && !leaves && !passes && !this.#app.away) return undefined;
    const isGone = await this.#isLeaving(leaves ? LEAVES_WITHIN : 0);
    const isLeft = isGone && (leaves || asks.length === 0 || !(await this.#isCovered()));
    const window = !isLeft && (await this.#window({ passes }));
    const isOpen = window instanceof OpenWindow;
    if (isOpen && !(opensPage && window.id === 'page')) return window;
    if (!isLeft && !window) {
      [...this.#rest.calls].filter((call) => LEAVES.test(call)).forEach((call) => this.#rest.calls.delete(call));
      return undefined;
    }
    if (window?.isFree) {
      const { known } = this.#app;
      const isOld = this.#phoneScreen.isStillThere(window, known.passed?.cells) && (!passes || Date.now() - known.passed.at < SHOWN_FOR);
      const what = `something${window.isSmall ? ' small' : ''} over the app`;
      this.#rest.calls.clear();
      known.passed = { cells: window.cells, at: Date.now() };
      if (!isOld) this.#notes.push(`${await this.#system()} showed ${what} for a moment${after(step)}, as the picture shows.`, window.picture);
      else if (passes) this.#notes.push(`${await this.#system()} showed ${what}${after(step)} that looks the same as the one before it.`);
      return undefined;
    }
    if (opensPage && (await this.#closePage(step))) return undefined;
    if ((isLeft || (await this.#isLeaving(0))) && (await this.#return(step))) return undefined;
    return window || this.#phoneScreen.settled(this.screen);
  }

  async read(window) {
    const phone = await this.#live.phone(this.#app);
    let open = window;
    for (let count = 0; count < MOST_TRIES; count += 1) {
      await open.shown();
      const id = await phone.cover();
      const next = id === '' ? await this.#untilAnswered(phone) : id && id !== open.id && this.#opened(phone, id);
      if (id === '' && !next) return undefined;
      if (!next) break;
      open = next;
    }
    return open;
  }

  async answer(window, step) {
    if (await window.take(step)) return window;
    const phone = await this.#live.phone(this.#app);
    for (const start = Date.now(); ; await sleep(PACE)) {
      const id = await phone.cover();
      if (id === '') return this.#untilAnswered(phone);
      if (id && (id !== window.id || Date.now() - start > CHANGES_WITHIN)) return this.#opened(phone, id, window);
      if (Date.now() - start > WINDOW_WAIT) return undefined;
    }
  }

  async #untilAnswered(phone) {
    if (phone.system !== 'iOS') return undefined;
    const isOpen = async () => (await this.#rest.look()).asked.some((call) => this.#calls.includes(call));
    const isAny = (form) => this.#calls.some((call) => form.test(call));
    const most = isAny(/permission/i) ? OPENS_WITHIN : isAny(OPENS) ? WINDOW_WAIT : ANSWER_WAIT;
    for (const start = Date.now(); Date.now() - start < most && (await isOpen()); await sleep(PACE)) {
      const id = await phone.cover();
      if (id) return this.#opened(phone, id);
    }
    return undefined;
  }

  async again(window) {
    const phone = await this.#live.phone(this.#app);
    const id = await phone.cover();
    return id === '' ? this.#untilAnswered(phone) : this.#opened(phone, id ?? window.id, window);
  }

  #opened(phone, id, from) {
    const isSame = from?.id === id;
    return Object.assign(new OpenWindow(phone, id, this.screen, this.#notes), { isKnown: isSame && from.isKnown, before: isSame ? from.before : undefined });
  }

  async stop() {
    const phone = this.#app.phone && (await this.#live.phone(this.#app));
    if (!phone?.waited) return;
    phone.waited = false;
    this.#notes.push(`Android said that the app did not answer for some seconds, and this chose to wait.${overload()}`);
  }

  async close(window) {
    let open = window;
    for (let count = 0; open && count < MOST_TRIES; count += 1) open = await this.answer(open, 'back');
    return open;
  }

  async #isCovered() {
    const phone = await this.#live.phone(this.#app);
    return Boolean(await phone?.cover());
  }

  async about(window, isAsBefore) {
    const { asked } = this.screen;
    const fresh = asked.filter((call) => this.#rest.calls.has(channelOf(call)));
    const calls = callNames(fresh.length > 0 ? fresh : asked);
    const { id, system } = await this.#live.phone(this.#app);
    Object.assign(this.#app.known, { window: asked, shown: window.cells });
    if (window instanceof OpenWindow) {
      if (asked.some((call) => picksFile(call) || [CHECKS, PICKS, SCANS].some((form) => form.test(call)))) this.#notes.push(...this.#untold(asked));
      return `${system} shows a window over the app${calls && ` for ${calls}`}, where ${WINDOW_STEPS} work like in the app${isAsBefore ? '. The last step changed none of its texts and controls' : ''}`;
    }
    return `${system} shows a window over the app${calls && ` for ${calls}`}, which these steps can't reach. Answer it with the simulator's own control (device ${id}), then go on here without a pause: the call waits for the app.${this.#untold(asked).map((hint) => ` ${hint}`).join('')}`;
  }

  #unseen(calls) {
    const quiet = calls.some((call) => !/toast/i.test(call)) ? ', or this one comes without a banner' : '';
    return `The app called ${callNames(calls)}, and nothing of it appeared over the app: its notifications may be off on this phone${quiet}.`;
  }

  #untold(calls) {
    const hint = this.#stepFor(calls).trim();
    return hint && !this.#notes.includes(hint) ? [hint] : [];
  }

  #stepFor(calls) {
    if (calls.some((call) => CHECKS.test(call))) return ' The step `face ok` or `face no` before such a tap answers it for the phone.';
    if (calls.some((call) => PICKS.test(call))) return ' The step `photo` after such a tap gives the app a picture without this window.';
    if (calls.some(picksFile)) return ` ${this.#app.known.filed ?? 'The step `file <path>` puts a file of the project on the phone, where this window finds it.'}`;
    if (calls.some((call) => SCANS.test(call))) return ' The step `scan <code>` after such a tap, in the same call, gives the app a code without a camera or this window.';
    const isUntold = !this.#app.known.placed && calls.some((call) => LOCATES.test(call));
    return isUntold ? ' The step `location <latitude>, <longitude>` before such a tap allows it and says where the phone is.' : '';
  }

  async #system() {
    return (await this.#live.phone(this.#app))?.system ?? 'iOS';
  }

  async #settle() {
    this.#rest.begin();
    this.screen = await this.#rest.calm();
  }

  async #isLeaving(most) {
    const phone = most > 0 && (await this.#live.phone(this.#app));
    for (const start = Date.now(); ; await sleep(PACE)) {
      const screen = await this.#rest.look();
      if (phone?.system === 'iOS' && isAway(screen) && (await phone.cover())) return false;
      if (GONE.has(screen.phase) || this.#app.away) return true;
      if (!screen.phase || Date.now() - start >= (isAway(screen) ? most : Math.min(most, STAYS_AFTER))) return false;
    }
  }

  async #comeBack() {
    const phone = await this.#live.phone(this.#app);
    for (let count = 0; count < MOST_TRIES && (count === 0 || GONE.has((await this.#rest.look()).phase)); count += 1) {
      await phone.front();
      for (const start = Date.now(); GONE.has((await this.#rest.look()).phase) && Date.now() - start < CLOSE_WAIT; ) await sleep(PACE);
    }
    await this.#settle();
    return !GONE.has(this.screen.phase);
  }

  async #return(step) {
    if (!(await this.#live.phone(this.#app))) {
      throw Object.assign(new Error('it took the app to the background, behind another app or the home screen. Open the app again on the phone, then go on.'), { step: true });
    }
    const { picture } = this.#app.away ?? (await this.#phoneScreen.settled(this.screen));
    const isBack = this.#app.away !== undefined || (await this.#comeBack());
    this.#app.away = undefined;
    if (!isBack) return false;
    this.#notes.push(`Another app was in front${after(step)}${picture ? ', as the picture shows' : ''}. This brought the app back.`, ...(picture ? [picture] : []));
    return true;
  }

  async #closePage(step) {
    const isLoading = async () => (await this.#rest.look()).asked.some((call) => PAGE.test(call));
    for (const start = Date.now(); Date.now() - start < PAGE_LOADS && (await isLoading()); ) await sleep(PACE);
    const { picture } = (await this.#live.phone(this.#app)) ? await this.#phoneScreen.settled(this.screen) : {};
    const most = (await this.#system()) === 'iOS' ? MOST_TRIES : 1;
    for (let count = 0; count < most; count += 1) {
      await this.#live.using(this.#app, { close: CLOSE_PAGE }, 'close()');
      await sleep(PAGE_CLOSES);
      await this.#settle();
      if (GONE.has(this.screen.phase) || (await this.#window())) continue;
      const opened = step ? `\`${brief(step)}\` opened a page of the browser over the app` : 'A page of the browser was open over the app';
      this.#notes.push(`${opened}${picture ? ', as the picture shows' : ''}. This closed it${step ? ' again' : ''}.`, ...(picture ? [picture] : []));
      return true;
    }
    return false;
  }

  async #window({ passes = false, isStart = false } = {}) {
    let passing;
    let looks = isStart && this.#app.known.window ? SURE_AFTER : 0;
    for (const start = Date.now(); ; await sleep(PACE)) {
      const { asks = [] } = this.screen;
      const isEarly = isStart || (asks.length > 0 && Date.now() - start < COVERS_WITHIN);
      const window = await this.#phoneScreen.window(this.screen, { isBrief: passes, isEarly, isStart });
      if (window?.id?.startsWith(OWN) && looks < SURE_AFTER) {
        const now = await this.#rest.look();
        const isSame = textsOf(now) === textsOf(this.screen);
        this.screen = { ...now, asks };
        looks += 1;
        if (!isSame) continue;
      }
      if (window?.id) return this.#opened(await this.#live.phone(this.#app), window.id);
      if (window && ((!window.isSmall && !window.hasFocus) || isAway(this.screen))) return window;
      passing = window ? { ...window, isFree: true } : passing;
      const most = asks.some((call) => OPENS.test(call)) ? OPENS_WITHIN : asks.length > 0 ? WINDOW_WAIT : passes && !passing && window !== undefined ? SHOWS_WITHIN : 0;
      if (Date.now() - start >= most) {
        if (window && asks.length > 0 && !window.hasFocus) return window;
        if (window === null && passes && !passing) this.#notes.push(this.#unseen([...this.#rest.calls].filter((call) => PASSES.test(call))));
        if (asks.length > 0) this.#notes.push(`The app waits for the phone to answer ${callNames(asks)}.${window === undefined ? " When that opened a window of the phone, these steps can't reach it." : ''}${this.#stepFor(asks)}`);
        return passing;
      }
      const { asked } = await this.#rest.look();
      if (asks.length > 0 && !asks.some((call) => asked.includes(call))) await this.#settle();
    }
  }
}
