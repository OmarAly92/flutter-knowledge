import { setTimeout as sleep } from 'node:timers/promises';
import { AppExplore } from './app-explore.mjs';
import { REFUSED_LATELY, RENEWAL } from './app-fakes.mjs';
import { isChange, onlyCounts, urlOf } from './app-requests.mjs';

const WATCHED = 6000;
const WATCH_PACE = 400;
const OF_A_START = 10000;
const MOST_NAMED = 6;
const QUEUED = /sync|batch|bulk|queue|outbox|offline|pending|changes/i;
const SIGNS_IN = /\b(?:password|passcode|otp|verification code|one[- ]time code)\b|كلمة (?:السر|المرور)|رمز (?:التحقق|التأكيد)|كود (?:التحقق|التفعيل)/i;

const pathOf = ({ uri }) => urlOf(uri).pathname;
const nameOf = (one) => `${one.method} ${pathOf(one)}`;
const placeOf = (one) => `${urlOf(one.uri).hostname}${pathOf(one)}`;
const isAnswered = ({ response }) => Boolean(response?.statusCode);
const isQueue = (one) => QUEUED.test(pathOf(one));
const someOf = (all) => `${[...all].slice(0, MOST_NAMED).map((one) => `\`${one}\``).join(', ')}${[...all].length > MOST_NAMED ? ' and more' : ''}`;
const asksToSignIn = ({ items }) => items.some(({ kind, text, marks, place }) => kind === 'field' && place === '' && (marks.includes('obscured') || SIGNS_IN.test(text)));

export class AppAlone {
  #live;
  #app;
  #requests;
  #fakes;
  #hands;
  #held = new Set();
  #elsewhere = () => [];
  #watches;
  kept;

  constructor({ live, app, requests, fakes, watches = WATCHED }, hands) {
    this.#watches = watches;
    this.#live = live;
    this.#app = app;
    this.#requests = requests;
    this.#fakes = fakes;
    this.#hands = hands;
  }

  async walk(step) {
    const earlier = new Set((await this.#requests.since()).map(({ id }) => id));
    const [asksFirst, reads] = [asksToSignIn(this.#hands.screen()), await this.#reads()];
    await this.#fakes.holdBack();
    const explorer = new AppExplore(step, { ...this.#hands, held: () => this.#heldBack(), leaked: () => this.#leaked(earlier) });
    const lost = (told) => (error) => {
      const { verdict, lines } = told();
      throw Object.assign(error, { found: [`\`${step}\` had found: ${verdict}`, ...lines.map((line) => `- ${line}`)] });
    };
    const { verdict, lines } = await this.#through(explorer, reads).catch(async (error) => {
      if (!error.gone) await this.#end().catch(() => {});
      return lost(() => explorer.told(error.gone))(error);
    });
    lines.push(...(await this.#end().catch(lost(() => ({ verdict, lines })))));
    if (!asksFirst && !this.#app.known?.cutOff && asksToSignIn(this.#hands.screen())) lines.push(`it asks to sign in now, which it did not before. One of these may have been the renewal of its session, and was refused: ${someOf(this.#held)}`);
    return { verdict, lines };
  }

  async #through(explorer, reads) {
    let found;
    const walk = async (tried) => {
      this.#elsewhere = tried;
      found = await explorer.run();
      return true;
    };
    if (!(await this.#live.holding(this.#app, reads, RENEWAL('uri.path', REFUSED_LATELY), walk))) await walk(() => []);
    this.#elsewhere = () => [];
    return found;
  }

  async #heldBack() {
    const elsewhere = this.#elsewhere().map((one) => ({ request: nameOf(one), isChange: isChange(one) }));
    const some = [...(await this.#fakes.heldBack()), ...elsewhere];
    for (const { request, isLate } of some) if (!isLate) this.#held.add(request.trim());
    return some;
  }

  async #leaked(earlier) {
    const leak = (await this.#requests.since()).find((one) => isChange(one) && isAnswered(one) && !earlier.has(one.id) && !this.#fakes.isRenewal(one));
    return leak && nameOf(leak);
  }

  async #reads() {
    const answered = (await this.#requests.recorded()).filter(isAnswered);
    const paths = new Set([...this.#held].map((request) => request.replace(/^\S+ /, '')));
    const changed = new Set(answered.filter(isChange).map(placeOf));
    return [...new Set(answered.filter((one) => !isChange(one) && !paths.has(pathOf(one)) && !changed.has(placeOf(one))).map(placeOf))];
  }

  async #end() {
    const isHeld = this.#held.size > 0;
    try {
      const { kept = [], sent = [] } = (isHeld && (await this.#startWatched())) || {};
      if (kept.length === 0) await this.#hands.startAnew();
      await this.#hands.settle();
      if (kept.length > 0) {
        this.kept = kept;
        return [`the app keeps what it could not send and tries again as soon as it starts: ${someOf(kept)}. Nothing of that reached the server`];
      }
      const later = isHeld ? (await this.#requests.since()).filter((one) => isChange(one) && isAnswered(one) && (this.#held.has(nameOf(one)) || isQueue(one))) : [];
      const all = new Set([...sent, ...later.map(nameOf)]);
      return ['it started the app anew at the end, so it is on its first screen', ...(all.size > 0 ? [`${someOf(all)} reached the server when the app started anew. If that brings along something of this walk, this app is not one to go round alone`] : [])];
    } catch (error) {
      if (error.gone) throw error;
      (this.#app.known ??= {}).cutOff = true;
      return [`it could not start the app anew: ${error.message.replace(/\.$/, '')}. Until then the app is cut off from its server, so the next call tries that first`];
    }
  }

  async #startWatched() {
    const atItsStart = (one) => isChange(one) && isAnswered(one) && one.startTime / 1000 - this.#app.started < OF_A_START;
    const usual = new Set((await this.#requests.recorded()).filter(atItsStart).map(nameOf));
    const isTold = (one) => isChange(one) && !this.#fakes.isRenewal(one) && !onlyCounts(pathOf(one)) && (this.#held.has(nameOf(one)) || isQueue(one) || !usual.has(nameOf(one)));
    return this.#live.holding(this.#app, await this.#reads(), RENEWAL('uri.path', REFUSED_LATELY), async (elsewhere) => {
      await this.#hands.startAnew();
      for (const start = Date.now(); ; await sleep(WATCH_PACE)) {
        const tried = (await this.#requests.since()).filter(isTold);
        const kept = new Set([...tried.filter((one) => !isAnswered(one)), ...elsewhere().filter(isTold)].map(nameOf));
        if (kept.size > 0 || Date.now() - start > this.#watches) return { kept: [...kept], sent: tried.filter(isAnswered).map(nameOf) };
      }
    });
  }
}
