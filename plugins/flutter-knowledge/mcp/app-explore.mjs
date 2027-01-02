import { onlyCounts } from './app-requests.mjs';
import { faultLines, screenLines } from './app-screen.mjs';

export const EXPLORE = /^explore(?:\s+(?:for\s+)?(\d+)\s*(s(?:ec(?:ond)?s?)?|m(?:in(?:ute)?s?)?))?$/i;
export const SENDS_ITSELF = [
  'cloud_firestore', 'firebase_auth', 'firebase_database', 'firebase_storage', 'cloud_functions', 'amplify_flutter', 'realm', 'grpc', 'mqtt_client', 'mqtt5_client', 'cupertino_http', 'cronet_http',
];
const USUAL = 60000;
const LONGEST = 4 * 60000;
const DEEPEST = 7;
const MOST_ALIKE = 2;
const ALIKE = 0.6;
const MOST_NAMED = 12;
const MOST_WORDS = 3;
const MOST_FAULTS = 6;
const TAPPED = new Set(['button', 'tappable', 'link', 'switch', 'checkbox', 'radio', 'tab']);
const KINDS = new Set(['switch', 'checkbox', 'radio', 'button']);
const TOGGLES = new Set(['switch', 'checkbox']);
const LOSES = [
  '(?:sign|log)(?: \\p{L}+){0,3} ?(?:out|off)|exit to app|power settings|delete\\w*|remove|erase|wipe|discard|reset|trash\\w*|(?:recycle |trash |to |to the )bin|^bin$|clear|^empty(?: (?:my|the|your))?(?: \\p{L}+)?$|deactivate|revoke|close (?:my |the |your )?account|pay|buy|purchase|subscribe|unsubscribe',
  'supprimer|effacer|retirer|vider|réinitialiser|(?:se |me )?déconnecter|déconnexion|payer|acheter|eliminar|borrar|quitar|vaciar|restablecer|cerrar sesi[oó]n|salir|pagar|comprar|excluir|apagar|remover|limpar|sair|terminar sess[aã]o',
  'l[oö]schen|entfernen|leeren|zurücksetzen|abmelden|ausloggen|bezahlen|kaufen|elimina\\w*|cancella\\w*|rimuovi|svuota|esci|disconnetti|paga|acquista|verwijder\\w*|wissen|uitloggen|afmelden|betalen|kopen|hapus|padam|keluar|bayar|beli',
  'sil|kald[ıi]r|temizle|s[ıi]f[ıi]rla|(?:oturumu )?kapat|ç[ıi]k[ıi]ş(?: yap)?|öde|sat[ıi]n al|удалить|очистить|сбросить|выйти|выход|оплатить|купить',
].join('|');
const NO_SPACES = 'حذف|امسح|مسح|[إاأ]زال[ةه]|تفريغ|خروج|ادفع|[إا]تمام الدفع|الدفع الآن|شراء|اشترك|[إا]عادة (?:ضبط|تعيين)|پاک|لاگ آؤٹ|हटा|मिटा|लॉग आउट|साइन आउट|删除|刪除|清空|清除|移除|退出|登出|注销|支付|付款|购买|購買|削除|消去|クリア|ログアウト|サインアウト|支払|購入|삭제|지우기|로그아웃|초기화|결제|구매';
const LOSING = new RegExp(`(?<!\\p{L})(?:${LOSES})(?!\\p{L})|${NO_SPACES}`, 'u');
const BEGINS = new RegExp(`^(?:${LOSES})(?!\\p{L})`, 'u');
const LANGUAGE = /^(?:english|arabic|french|german|spanish|turkish|urdu|hindi|(?:ال)?عربي[ةه]?|(?:ال)?[إا]نجليزي[ةه]?|français|deutsch|español|português|italiano|nederlands|türkçe|русский|اردو|فارسی|हिन्दी|中文|日本語|한국어)(?: \([^)]*\))?$/u;
const LEAVES = /^(?:back|close|cancel|dismiss|done|no|not now|keep|رجوع|إغلاق|إلغاء|تم|لا)$/i;
const CHANGING = /\d+|, focused|, selected|has "[^"]*"/g;
const SAMPLES = [
  [/mail|بريد/i, 'mona@example.com'],
  [/phone|mobile|هاتف|جوال|موبايل/i, '01000000000'],
  [/pass|سر/i, 'Trip-2026'],
  [/code|otp|رمز|كود/i, '123456'],
  [/price|amount|weight|height|age|seats|count|number|سعر|مبلغ|وزن|طول|عدد|رقم/i, '5'],
];

const quoted = (text) => `"${text.length > 40 ? `${text.slice(0, 39)}…` : text}"`;
const alike = (title, step) => `${title} ${step}`.replace(/[\d٠-٩]+/g, '#');
const shownLines = (screen) => screenLines(screen).map((line) => line.replace(CHANGING, ''));
const wordsOf = (name) => name.replace(/[\s_\-./]+/g, ' ').replace(/(\p{Ll})(\p{Lu})/gu, '$1 $2').toLowerCase().trim();
export const isLosing = (name) => LOSING.test(wordsOf(name));
const isShort = (name) => wordsOf(name).split(' ').length <= MOST_WORDS || BEGINS.test(wordsOf(name));
const losesBy = (names) => names.find((name) => isLosing(name) && (names.length === 1 || isShort(name)));

const isTapped = ({ kind, marks }) => KINDS.has(kind) || marks.some((mark) => TAPPED.has(mark));
const isShown = ({ place, text, web }) => place === '' && text && !web;
const isEmpty = ({ value, marks }) => value === '' || (marks.includes('obscured') && value === '0');
const isOn = (screen, { name, kind }) => screen.items.find((item) => item.text === name && item.kind === kind)?.marks.includes('on');
const isTurned = (before, screen, target) => TOGGLES.has(target.kind) && isOn(before, target) === !isOn(screen, target) && isOn(screen, target) !== undefined;

function titleOf(screen) {
  const texts = screen.items.filter(({ kind, text, place }) => place === '' && text && (kind === 'text' || kind === 'label'));
  return (texts.find((item) => !isTapped(item)) ?? texts[0])?.text ?? 'a screen without a text';
}

function targetsOf(screen) {
  const found = new Map();
  const shown = screen.items.filter(isShown);
  for (const item of shown) {
    if (!isTapped(item) || item.marks.includes('disabled') || item.marks.includes('selected')) continue;
    const card = item.kind === 'text' && item.value ? `card ${item.value}` : item;
    if (found.has(card)) {
      found.get(card).names.push(item.text);
      continue;
    }
    const same = shown.filter(({ text }) => text === item.text);
    found.set(card, { name: item.text, names: [item.text], kind: item.kind, path: item.look?.path, step: `tap ${item.text}${same.length > 1 ? ` #${same.indexOf(item) + 1}` : ''}` });
  }
  const all = [...found.values()];
  return all.filter(({ step }, index) => all.findIndex((other) => other.step === step) === index).sort((one, other) => LEAVES.test(one.name) - LEAVES.test(other.name));
}

function asksToLose(screen) {
  return screen.behind > 0 && screen.items.some((item) => isShown(item) && !isTapped(item) && isLosing(item.text));
}

function builtOf(screen) {
  return new Set(screen.items.filter(({ place, look }) => place === '' && look?.path).map(({ look }) => look.path));
}

function isAlike(one, other) {
  const both = [...one].filter((path) => other.has(path)).length;
  return both >= ALIKE * (one.size + other.size - both);
}

function sampleFor(field) {
  return SAMPLES.find(([form]) => form.test(field.text))?.[1] ?? 'Mona';
}

export class AppExplore {
  #hands;
  #until;
  #screens = new Map();
  #tried = new Set();
  #stayed = new Set();
  #again = new Set();
  #led = new Map();
  #told = new Set();
  #found = { errors: [], silent: new Set(), idle: new Set(), left: new Set(), filled: new Set(), faults: [] };
  #count = { taps: 0, held: 0, unknown: 0 };
  #stop = '';
  #last = '';
  #begun = Date.now();

  constructor(step, hands) {
    const [, amount, unit = ''] = EXPLORE.exec(step);
    this.#hands = hands;
    this.#until = Date.now() + Math.min(LONGEST, amount ? Number(amount) * (/^m/i.test(unit) ? 60000 : 1000) : USUAL);
  }

  async run() {
    let screen = await this.#hands.look();
    await this.#newErrors();
    let way = [];
    while (Date.now() < this.#until && !this.#stop && !this.#hands.isCancelled()) {
      const here = await this.#seen(screen, way);
      const target = way.length < DEEPEST ? this.#next(here, screen) : undefined;
      if (target) {
        const after = await this.#try(here, target, screen);
        screen = after ?? (await this.#hands.look());
        way = this.#wayTo(screen, [...way, target.step]);
        continue;
      }
      const before = here.key;
      if (way.length === 0 || (await this.#hands.take('back'))) break;
      screen = await this.#hands.look();
      if (this.#keyOf(screen) === before) break;
      way = this.#wayTo(screen, way.slice(0, -1));
    }
    return this.told();
  }

  told(isLost = false) {
    return { verdict: this.#verdict(Date.now() - this.#begun), lines: [...(isLost && this.#last ? [`the app closed after ${this.#last}`] : []), ...this.#lines()] };
  }

  #wayTo(screen, otherwise) {
    const title = titleOf(screen);
    const known = this.#screens.get(this.#keyOf(screen)) ?? [...this.#screens.values()].filter((one) => one.title === title).sort((one, two) => one.way.length - two.way.length)[0];
    return known?.way ?? otherwise;
  }

  #keyOf(screen) {
    return JSON.stringify([titleOf(screen).replace(CHANGING, ''), shownLines(screen).slice(0, 10)]);
  }

  async #seen(screen, way) {
    const key = this.#keyOf(screen);
    const title = titleOf(screen);
    if (!this.#screens.has(key)) {
      const isKnown = [...this.#screens.values()].some((other) => other.title === title);
      this.#screens.set(key, { key, title, way });
      if (!isKnown) await this.#fits(title, way);
    }
    return this.#screens.get(key);
  }

  async #fits(title, way) {
    for (const { view, screen } of await this.#hands.fit()) {
      const fresh = faultLines(screen.items).filter((line) => !this.#told.has(line));
      fresh.forEach((line) => this.#told.add(line));
      if (fresh.length > 0) this.#found.faults.push({ title, way, view, fresh: fresh.slice(0, MOST_FAULTS) });
    }
    await this.#newErrors(`on ${quoted(title)} in another size or language`);
  }

  #next(here, screen) {
    const isAsked = asksToLose(screen);
    const open = targetsOf(screen).filter(({ name, names }) => {
      if (isAsked ? LEAVES.test(name) : losesBy(names) === undefined && !names.some((one) => LANGUAGE.test(wordsOf(one)))) return true;
      this.#found.left.add(losesBy(names) ?? name);
      return false;
    });
    const target = open.find(({ step, path }) => !this.#tried.has(alike(here.title, step)) && !this.#leadsToTheSame(here.title, path));
    if (target) return target;
    const fields = screen.items.filter((item) => item.kind === 'field' && item.place === '' && !item.web && isEmpty(item) && !item.marks.includes('read-only') && !item.marks.includes('disabled'));
    if (fields.length === 0 || this.#tried.has(alike(here.title, 'filled'))) return undefined;
    this.#tried.add(alike(here.title, 'filled'));
    for (const { step } of open) if (this.#stayed.has(alike(here.title, step))) this.#tried.delete(alike(here.title, step));
    return { fields, step: 'filling the form' };
  }

  #leadsToTheSame(title, path) {
    const led = this.#led.get(`${title} ${path}`) ?? [];
    return path !== undefined && led.length >= MOST_ALIKE && led.every((one) => isAlike(one, led[0]));
  }

  async #try(here, target, before) {
    this.#tried.add(alike(here.title, target.step));
    if (target.fields) {
      this.#found.filled.add(here.title);
      for (const field of target.fields) if (Date.now() < this.#until) await this.#hands.take(`enter ${field.text}: ${sampleFor(field)}`);
      return this.#hands.look();
    }
    const place = `\`${target.step}\` on ${quoted(here.title)}`;
    this.#last = place;
    await this.#sent();
    this.#count.taps += 1;
    if (await this.#hands.take(target.step)) return undefined;
    const screen = await this.#hands.look();
    const led = `${here.title} ${target.path}`;
    this.#led.set(led, [...(this.#led.get(led) ?? []), builtOf(screen)]);
    await this.#newErrors(`after ${place}`);
    const held = await this.#sent();
    this.#stop = await this.#hands.leaked();
    if (held.some(({ isLate }) => isLate) && !this.#again.has(place)) {
      this.#again.add(place);
      this.#tried.delete(alike(here.title, target.step));
      return screen;
    }
    const isSame = JSON.stringify(screen.items) === JSON.stringify(before.items) && !screen.brief?.length;
    if (this.#keyOf(screen) === here.key) this.#stayed.add(alike(here.title, target.step));
    const change = held.find(({ request, isChange }) => isChange && !onlyCounts(request.replace(/^\S+ /, '')));
    if (isSame && change && !this.#again.has(place)) this.#found.silent.add(`${place}, which sends \`${change.request}\``);
    else if (isSame && !change && held.every(({ isChange }) => isChange) && !this.#hands.asked()) this.#found.idle.add(place);
    return isTurned(before, screen, target) ? this.#putBack(target, screen) : screen;
  }

  async #putBack({ step }, screen) {
    if (this.#stop || (await this.#hands.take(step))) return screen;
    return this.#hands.look();
  }

  async #sent() {
    const held = await this.#hands.held();
    for (const { isChange, isLate } of held) if (!isLate) this.#count[isChange ? 'held' : 'unknown'] += 1;
    return held;
  }

  async #newErrors(place) {
    const fresh = (await this.#hands.errors()).filter(({ key }) => !this.#told.has(key));
    for (const { key, line } of fresh) {
      this.#told.add(key);
      if (place) this.#found.errors.push(`${place}: ${line}`);
    }
  }

  #verdict(took) {
    const { taps, held } = this.#count;
    const titles = new Set([...this.#screens.values()].map(({ title }) => title));
    const sent = held > 0 ? `${held} ${held === 1 ? 'change was' : 'changes were'} held back with a made-up refusal` : 'no change to hold back';
    return `${titles.size} ${titles.size === 1 ? 'screen' : 'screens'} and ${taps} ${taps === 1 ? 'tap' : 'taps'} in ${Math.round(took / 1000)} s; ${sent}`;
  }

  #lines() {
    const { errors, silent, idle, left, filled, faults } = this.#found;
    const { unknown } = this.#count;
    const some = (all, told = (one) => one) => `${[...all].slice(0, MOST_NAMED).map(told).join(', ')}${all.size > MOST_NAMED ? ` and ${all.size - MOST_NAMED} more` : ''}`;
    const titles = new Set([...this.#screens.values()].map(({ title }) => title));
    return [
      ...(this.#stop ? [`stopped, because \`${this.#stop}\` reached the server: this app sends it past everything that could hold it back`] : []),
      ...errors.map((line) => `error ${line}`),
      ...faults.map(({ title, way, view, fresh }) => `${quoted(title)}${way.length > 0 ? ` (${way.map((step) => `\`${step}\``).join(', ')})` : ''}, ${view[0].toLowerCase()}${view.slice(1)}: ${fresh.join('; ')}`),
      ...(silent.size > 0 ? [`says nothing when a change is refused: ${some(silent)}`] : []),
      ...(idle.size > 0 ? [`nothing happened after ${some(idle)}`] : []),
      ...(unknown > 0 ? [`${unknown} ${unknown === 1 ? 'request was' : 'requests were'} held back too, since nothing told whether they change something, so some screens may have looked offline`] : []),
      ...(left.size > 0 ? [`left alone: ${some(left, quoted)}`] : []),
      ...(filled.size > 0 ? [`filled in with samples: ${some(filled, quoted)}. What the app keeps of them on the phone itself stays`] : []),
      ...(titles.size > 0 ? [`seen: ${some(titles, quoted)}`] : []),
      ...(Date.now() >= this.#until ? ['the time was over before everything was tried: `explore 3 minutes` goes further, and steps before it lead to the part that is left'] : []),
    ];
  }
}
