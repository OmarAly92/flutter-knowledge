import { TOUCHED } from './app-screen.mjs';

const MORE_WORDS = 2;
const NAMELESS = new Set(['text', 'read aloud']);
const HAND_MADE = new Set(['checkbox', 'radio', 'switch']);
const UNWRITTEN = new Set(['label', 'icon', 'image', 'picture']);
const AS_PRINTED = /^(?:(icon|label|image|picture|box|text|button|field|switch|checkbox|radio|slider|wheel|slide handle|native)\s+(?=\S)|(after|beside)\s+(?="))/i;
const SPELLINGS = { ى: 'ي', ة: 'ه', ٱ: 'ا' };
const NEGATED = "(?<!(?<![\\p{L}\\p{M}\\p{N}])(?:don ?t|don['’]t|do not|not|never|لا|عدم)\\s)";
export const NUMBER = /^\s*#?(\d+)\s*$/;
const COUNTED = /^(.*?)(?:\s+#(\d+))?$/s;
const POINT = /^(?:at\s+)?(\d+)\s*,\s*(\d+)$/i;

const folded = (text) =>
  plain(text)
    .normalize('NFD')
    .replace(/[\u0300-\u036f\u0653-\u0655]/g, '')
    .normalize('NFC')
    .replace(/[ىةٱ]/g, (letter) => SPELLINGS[letter])
    .replace(/[٠-٩۰-۹]/g, (digit) => digit.charCodeAt(0) & 15);

export const wordsOf = (text) => ` ${(folded(text).match(/[\p{L}\p{M}\p{N}]+/gu) ?? []).join(' ')} `;

const lettersOf = (text) => wordsOf(text).trim().replace(/(?<!\p{N}) | (?!\p{N})/gu, '');

export const plain = (text) => text.replace(/[\u200e\u200f\u2066-\u2069\u0640\u064b-\u065f\u0670]/g, '').toLowerCase().replace(/\s+/g, ' ').replace(/^["'`]|["'`]$/g, '').replace(/:$/, '').trim();

export function holds(shown, text) {
  return new RegExp(`${NEGATED}(?<![\\p{L}\\p{M}\\p{N}])${text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\p{L}\\p{M}\\p{N}])`, 'u').test(shown);
}

export function pointOf(text) {
  const [, x, y] = POINT.exec(text.trim()) ?? [];
  return x && { x: Number(x), y: Number(y) };
}

export function takesTouches({ kind, marks }) {
  return TOUCHED.has(kind) || ['button', 'link', 'tappable'].some((mark) => marks.includes(mark));
}

export function isHandle({ kind }) {
  return kind === 'slide handle';
}

export function isSlider({ kind }) {
  return kind === 'slider';
}

export function isWheel({ kind }) {
  return kind === 'wheel';
}

function namesItsOwn(label, items) {
  return label.kind === 'read aloud' && items.some(({ kind, index }) => kind !== 'read aloud' && index > label.index && index < Number(label.value));
}

function ofKind(items, text) {
  const shown = items.filter(({ place }) => place === '');
  const buttons = text === 'button' ? shown.filter(({ marks }) => marks.includes('button')) : [];
  if (buttons.length === 1) return buttons;
  const alike = shown.filter(({ kind }) => kind === text && !NAMELESS.has(kind));
  return alike.length > 0 || !HAND_MADE.has(text) ? alike : shown.filter(({ kind }) => kind === 'box');
}

function asPrinted(items, wanted, toTouch) {
  const [prefix, printed = '', side] = AS_PRINTED.exec(wanted);
  const rest = wanted.slice(prefix.length);
  const kind = printed.toLowerCase();
  const some = items.filter((item) => (side ? item.beside || item.title : item.kind === kind || item.marks.includes(kind)));
  const named = some.map((item) => ({ ...item, text: (!side && item.text) || item.beside || item.title || '' }));
  const own = choose(named, rest, toTouch);
  return own.item ? { ...own, item: some[named.indexOf(own.item)] } : choose(items, rest, toTouch);
}

export function severalNote(step, { count, used, next }) {
  return `${count} things match \`${step}\`; it used ${used > 1 ? `#${used}` : 'the first'}. Add #${next} for the ${next > used ? 'next' : 'other'}.`;
}

function chooseCard(items, wanted) {
  const [, name, number] = COUNTED.exec(wanted.trim());
  const words = wordsOf(name).trim();
  const texts = items.filter(({ kind, value, place }) => kind === 'text' && value && place === '');
  const cards = [...new Set(texts.map(({ value }) => value))].map((card) => texts.filter(({ value }) => value === card));
  const found = words ? cards.filter((card) => holds(wordsOf(card.map(({ text }) => text).join(' ')).trim(), words)) : [];
  return { item: found[(number ?? 1) - 1]?.[0], count: number ? 0 : found.length, used: 1, next: 2, exact: true };
}

export function choose(items, wanted, toTouch = false) {
  const written = chooseAmong(items.filter(({ isGlyph }) => !isGlyph), wanted, toTouch);
  if (written.item) return written;
  const drawn = chooseAmong(items.filter(({ isGlyph }) => isGlyph), wanted, toTouch);
  if (drawn.item) return drawn;
  const printed = AS_PRINTED.test(wanted.trim()) ? asPrinted(items, wanted.trim(), toTouch) : written;
  const card = printed.item ? printed : chooseCard(items, wanted);
  return card.item ? { ...written, ...card } : printed;
}

function chooseAmong(items, wanted, toTouch) {
  const [, name, count] = COUNTED.exec(wanted.trim());
  const text = plain(name);
  const [words, letters] = [wordsOf(name).trim(), lettersOf(name)];
  const equals = [items.filter((item) => plain(item.text) === text), letters ? items.filter((item) => lettersOf(item.text) === letters) : []];
  const equal = equals.find(({ length }) => length > 0) ?? [];
  const parts = items.filter((item) => holds(plain(item.text), text));
  const same = [equal, parts].find(({ length }) => length > 0) ?? items.filter((item) => words && holds(wordsOf(item.text).trim(), words));
  const seen = same.filter(({ place }) => place === '');
  const free = [...seen, ...same.filter(({ place }) => place === 'off')];
  const all = free.length > 0 ? free : same;
  const named = all.filter((item) => !namesItsOwn(item, all));
  const found = named.length > 0 || !toTouch ? named : ofKind(items, text);
  const counted = found[count - 1] ?? free.find((item) => item === same[count - 1]);
  const touching = toTouch ? found.filter(takesTouches) : [];
  const touched = [...touching.filter(({ kind }) => !UNWRITTEN.has(kind)), ...touching.filter(({ kind }) => UNWRITTEN.has(kind))];
  const beside = toTouch && touched.length === 0 ? items.filter((item) => HAND_MADE.has(item.kind) && item.place === '' && found.some(({ text }) => text === item.beside)) : [];
  const picked = [touched, beside, found].find(({ length }) => length > 0) ?? found;
  return {
    item: count ? counted : picked[0],
    count: count ? 0 : picked.filter(({ place }) => place === '').length || picked.length,
    used: found.indexOf(picked[0]) + 1,
    next: found.indexOf(picked[1]) + 1,
    name: name.trim().replace(/^["'`]|["'`]$/g, ''),
    exact: equal.length > 0 || picked[0]?.text === '',
  };
}

function namesInPart(title, wanted) {
  const [whole, part] = [wordsOf(title), wordsOf(wanted)];
  return part.trim() !== '' && whole.startsWith(part) && whole.slice(part.length).trim().split(' ').length <= MORE_WORDS;
}

export function chooseTitled(some, wanted) {
  const named = some.map((one) => ({ ...one, text: one.text || (one.title ?? '') }));
  const { item, ...rest } = choose(named, wanted);
  return { item: some[named.indexOf(item)], ...rest };
}

export function chooseField(items, wanted) {
  const fields = items.filter(({ order }) => order !== undefined);
  const [, number] = NUMBER.exec(wanted) ?? [];
  const counted = fields[number - 1] ?? (number && fields.find(({ text }) => plain(text) === plain(wanted)));
  if (number) return { field: counted };
  const own = chooseTitled(fields, wanted);
  const titled = fields.find(({ title }) => title && plain(title) === plain(wanted));
  if (own.item && (own.exact || !titled)) return { field: own.item };
  if (titled) return { field: titled };
  const near = fields.find(({ title }) => title && namesInPart(title, wanted));
  if (near) return { field: near, guessed: true };
  const { item: above, exact } = choose(items.filter(({ kind, under }) => kind !== 'field' && !under), wanted);
  const field = exact && above ? fields.find(({ index }) => index > above.index) : undefined;
  return { field, guessed: field && items.some(({ kind, text, index }) => index > above.index && index < field.index && kind === 'text' && /\p{L}/u.test(text)) };
}
