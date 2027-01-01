import { brief, quoted } from './app-screen.mjs';
import { overload } from './shell.mjs';
import { choose, chooseField, severalNote, takesTouches, wordsOf } from './step-target.mjs';
import { BACK_STEP, ENTER_STEP, HOLD_STEP, SCROLL_STEP, SCROLL_TO_STEP, SUBMIT_STEP, TAP_STEP } from './step-text.mjs';

const EDGE = 0.2;
const TO_REACH = 3;
const TO_FIND = 10;
export const QUESTION = 'question';
export const OWN = 'own ';
const ANSWER = /^(?:allow|accept|ok|yes|once|deny|refuse|no|don ?t allow|do not allow)$/;
const ROLES = { allow: /^(?:allow|accept|ok|yes|while using)\b/i, deny: /^(?:deny|refuse|don['’]?t allow|no)\b/i };
export const WINDOW_STEPS = '`tap`, `hold`, `enter`, `submit`, `scroll` and `back`';

const textsOf = ({ items }) => JSON.stringify(items.map(({ text, value }) => [text, value]));
const stateOf = ({ items }) => JSON.stringify(items.map(({ kind, text, value, marks }) => [kind, text, value, marks]));

function pull({ left, top, right, bottom }, way) {
  const [x, y] = [(left + right) / 2, (top + bottom) / 2];
  const [wide, high] = [(right - left) * (0.5 - EDGE), (bottom - top) * (0.5 - EDGE)];
  const [dx, dy] = { down: [0, high], up: [0, -high], right: [wide, 0], left: [-wide, 0] }[way];
  return [{ x: x + dx, y: y + dy }, { x: x - dx, y: y - dy }];
}

function byRole(items, name) {
  const [role] = Object.entries(ROLES).find(([, form]) => form.test(name)) ?? [];
  return role && items.find((item) => item.role === role);
}

function namesButton(items, name) {
  const words = wordsOf(name).trim().split(' ').filter((word) => word !== 'the');
  const buttons = items.filter(takesTouches);
  return choose(buttons, name).exact || ANSWER.test(words.join(' ')) || (words.length > 1 && buttons.some(({ text }) => words.every((word) => wordsOf(text).includes(` ${word} `))));
}

function pickIn(items, name) {
  const role = byRole(items, name);
  const named = choose(items.filter(takesTouches), name);
  return [named.exact && named, role && { item: role }, named, choose(items, name)].find((found) => found?.item);
}

export class OpenWindow {
  #phone;
  #screen;
  #notes;
  #shown;
  isKnown = false;
  before;

  constructor(phone, id, screen, notes) {
    this.#phone = phone;
    this.id = id;
    this.#screen = screen;
    this.#notes = notes;
  }

  async shown() {
    this.#shown ??= await this.#phone.window(this.#screen).catch((error) => (error.isUnread ? this.#untold(error) : Promise.reject(error)));
    return this.#shown;
  }

  async #untold({ message }) {
    const { picture } = await this.#phone.shot(this.#screen.width).catch(() => ({}));
    const said = `${this.#phone.system} shows a window over the app and ${message}${picture ? '. The picture shows it' : ''}.${overload()}`;
    throw Object.assign(new Error(said), { step: true, isUnread: true, window: { picture } });
  }

  async isAsBefore() {
    return this.before !== undefined && stateOf(await this.shown()) === this.before;
  }

  async take(step) {
    this.before = undefined;
    const [, target] = SCROLL_TO_STEP.exec(step) ?? [];
    const [, way] = SCROLL_STEP.exec(step) ?? [];
    const [, field, text = ''] = ENTER_STEP.exec(step) ?? [];
    if (target) await this.#reach(target, step, TO_FIND);
    if (way) await this.#scroll(way.toLowerCase());
    if (field) await this.#enter(field, text);
    if (target || way || field) return true;
    const isStillOpen = (await this.#touch(step)) === true;
    this.before = this.#shown && stateOf(this.#shown);
    if (isStillOpen) this.#shown = undefined;
    return isStillOpen;
  }

  isBlind(step) {
    return (this.isKnown || !this.id.startsWith(QUESTION)) && (BACK_STEP.test(step) || SUBMIT_STEP.test(step));
  }

  async takes(step) {
    const { items } = await this.shown();
    const [, , name = HOLD_STEP.exec(step)?.[1]] = TAP_STEP.exec(step) ?? [];
    const [, field] = ENTER_STEP.exec(step) ?? [];
    if (name) return this.#means(name) && Boolean(pickIn(items.filter(takesTouches), name));
    return field ? Boolean(chooseField(items, field).field) : this.isKnown && [BACK_STEP, SUBMIT_STEP, SCROLL_STEP, SCROLL_TO_STEP].some((form) => form.test(step));
  }

  #means(name) {
    const { items, grants } = this.#shown;
    return this.isKnown || !(grants || this.id.startsWith(QUESTION)) || namesButton(items, name);
  }

  async question() {
    const { items, grants, refuses } = await this.shown();
    return grants && { asked: items[0].text, allow: grants, deny: refuses };
  }

  async #touch(step) {
    const [, twice, name] = TAP_STEP.exec(step) ?? [];
    const [, held] = HOLD_STEP.exec(step) ?? [];
    if (BACK_STEP.test(step)) return this.#phone.back();
    if (SUBMIT_STEP.test(step)) return this.#phone.submit();
    if (held) return this.#phone.hold(await this.#reach(held, step), this.#shown.scale);
    if (name && !twice) return this.#phone.tap(await this.#reach(name, step), this.#shown.scale);
    return this.#refuse(`a window of ${this.#phone.system} is open over the app, where only ${WINDOW_STEPS} work. \`back\` or \`reopen\` closes it.`);
  }

  async #enter(name, text) {
    const field = await this.#find(({ items }) => chooseField(items, name).field, TO_REACH);
    if (!field) {
      const count = this.#shown.items.filter(({ kind }) => kind === 'field').length;
      this.#refuse(`the open window of ${this.#phone.system} has no such field. ${count === 0 ? 'It shows none.' : `\`enter #1: …\` types into its ${count === 1 ? 'only' : 'first'} one.`}`);
    }
    await this.#phone.tap(field, this.#shown.scale);
    await this.#phone.type(text, field.marks.includes('obscured') ? Number(field.value) : field.value.length);
    this.#shown = undefined;
  }

  async #reach(name, step, most = TO_REACH) {
    const pick = ({ items }) => (this.#means(name) ? pickIn(items, name) : undefined);
    const { item, exact, ...others } = (await this.#find(pick, most)) ?? this.#refuse(`the open window of ${this.#phone.system} has nothing with that text${this.#shown.area ? ', and scrolling did not bring it up' : ''}.`);
    if (!exact) this.#notes.push(`\`${brief(step)}\` used ${quoted(item.text)}.`);
    if (others.count > 1) this.#notes.push(severalNote(brief(step), others));
    return item;
  }

  async #find(pick, most) {
    for (let left = most; ; left -= 1) {
      const shown = await this.shown();
      const found = pick(shown);
      if (found || left === 0 || !shown.area) return found;
      await this.#scroll('down');
      if (textsOf(await this.shown()) === textsOf(shown)) return undefined;
    }
  }

  async #scroll(way) {
    const { area, scale } = await this.shown();
    if (!area) this.#refuse(`the open window of ${this.#phone.system} has nothing that scrolls.`);
    await this.#phone.swipe(...pull(area, way), scale);
    this.#shown = undefined;
  }

  #refuse(message) {
    throw Object.assign(new Error(message), { step: true });
  }
}
