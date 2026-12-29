import { brief, quoted } from './app-screen.mjs';
import { choose, chooseField, severalNote, takesTouches } from './step-target.mjs';
import { BACK_STEP, ENTER_STEP, HOLD_STEP, SCROLL_STEP, SCROLL_TO_STEP, SUBMIT_STEP, TAP_STEP } from './step-text.mjs';

const EDGE = 0.2;
const TO_REACH = 3;
const TO_FIND = 10;
const ROLES = { allow: /^(?:allow|accept|ok|yes)\b/i, deny: /^(?:deny|refuse|don['’]?t allow|no)\b/i };
export const WINDOW_STEPS = '`tap`, `hold`, `enter`, `submit`, `scroll` and `back`';

const textsOf = ({ items }) => JSON.stringify(items.map(({ text, value }) => [text, value]));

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

export class OpenWindow {
  #phone;
  #width;
  #notes;
  #shown;

  constructor(phone, id, width, notes) {
    this.#phone = phone;
    this.id = id;
    this.#width = width;
    this.#notes = notes;
  }

  async shown() {
    this.#shown ??= await this.#phone.window(this.#width);
    return this.#shown;
  }

  async take(step) {
    const [, target] = SCROLL_TO_STEP.exec(step) ?? [];
    const [, way] = SCROLL_STEP.exec(step) ?? [];
    const [, field, text = ''] = ENTER_STEP.exec(step) ?? [];
    if (target) await this.#reach(target, step, TO_FIND);
    if (way) await this.#scroll(way.toLowerCase());
    if (field) await this.#enter(field, text);
    if (!target && !way && !field) await this.#touch(step);
    return Boolean(target || way || field);
  }

  static isBlind(step) {
    return BACK_STEP.test(step) || SUBMIT_STEP.test(step);
  }

  async #touch(step) {
    const [, twice, name] = TAP_STEP.exec(step) ?? [];
    const [, held] = HOLD_STEP.exec(step) ?? [];
    if (BACK_STEP.test(step)) return this.#phone.back();
    if (SUBMIT_STEP.test(step)) return this.#phone.submit();
    if (held) return this.#phone.hold(await this.#reach(held, step), this.#shown.scale);
    if (name && !twice) return this.#phone.tap(await this.#reach(name, step), this.#shown.scale);
    return this.#refuse(`a window of Android is open over the app, where only ${WINDOW_STEPS} work. \`back\` or \`reopen\` closes it.`);
  }

  async #enter(name, text) {
    const field = await this.#find(({ items }) => chooseField(items, name).field, TO_REACH);
    if (!field) {
      const count = this.#shown.items.filter(({ kind }) => kind === 'field').length;
      this.#refuse(`the open window of Android has no such field. ${count === 0 ? 'It shows none.' : `\`enter #1: …\` types into its ${count === 1 ? 'only' : 'first'} one.`}`);
    }
    await this.#phone.tap(field, this.#shown.scale);
    await this.#phone.type(text, field.marks.includes('obscured') ? Number(field.value) : field.value.length);
    this.#shown = undefined;
  }

  async #reach(name, step, most = TO_REACH) {
    const pick = ({ items }) => {
      const role = byRole(items, name);
      const ways = [() => choose(items.filter(takesTouches), name), () => role && { item: role }, () => choose(items, name)];
      return ways.map((way) => way()).find((found) => found?.item);
    };
    const { item, exact, ...others } = (await this.#find(pick, most)) ?? this.#refuse(`the open window of Android has nothing with that text${this.#shown.area ? ', and scrolling did not bring it up' : ''}.`);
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
    if (!area) this.#refuse('the open window of Android has nothing that scrolls.');
    await this.#phone.swipe(...pull(area, way), scale);
    this.#shown = undefined;
  }

  #refuse(message) {
    throw Object.assign(new Error(message), { step: true });
  }
}
