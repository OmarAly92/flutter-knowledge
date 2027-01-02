import { existsSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { basename, dirname, join } from 'node:path';
import { digest } from './app-build.mjs';
import { pathInside, readRecord, writeRecord } from './project.mjs';

const PLACES = ['design', 'designs', 'docs/design', 'docs/designs'];
const DEEP = 4;
const MOST_DESIGNS = 400;
const LARGEST = 4_000_000;
const KIND = 'designs';
const KEPT = '.flutter-knowledge';
const ON_A_PHONE = /^(?:\p{Nd}{1,2}[:.]\p{Nd}{2}(?:\s?[ap]m)?|[\p{Nd}\p{P}\p{S}\s]*)$/iu;
const SCREEN = /([a-z0-9_]+?)_(?:screen|sheet|dialog|page|view)\.dart$/;
const ALIKE = 0.8;
const ALIKE_BY_NAME = 0.3;
const FEWEST = 4;
const FEWEST_BY_NAME = 2;
const MOST_SKINS = 3;
const NUMBER = /\d+(?:\.\d+)?/g;
const SOON = { px: 1.5, place: 8 };

const plain = (text) => text.normalize('NFKC').toLowerCase().replace(/\s+/g, ' ').trim();
const wordsOf = (texts) => new Set(texts.map(plain).filter((text) => !ON_A_PHONE.test(text)));
const numbersIn = (text) => (text.match(NUMBER) ?? []).map(Number);
const shapeOf = (text) => text.replace(NUMBER, '#');

function isNear(one, other, within) {
  if (shapeOf(one) !== shapeOf(other)) return false;
  const others = numbersIn(other);
  return numbersIn(one).every((value, index) => Math.abs(value - others[index]) <= within);
}

function isOfTheSame([kind, name], [otherKind, otherName]) {
  const placeless = (text) => text.replace(/:\d+\)/g, ')');
  return kind === otherKind && isNear(placeless(name), placeless(otherName), SOON.place);
}

export function isSame(one, other) {
  const [off, otherOff] = [one[2], other[2]];
  return isOfTheSame(one, other) && (/ px /.test(off) ? isNear(off, otherOff, SOON.px) : off === otherOff);
}

const isStillOff = (all, one) => all.some((other) => isOfTheSame(one, other) && shapeOf(one[2]) === shapeOf(other[2]));

const isAmong = (all, one) => all.some((other) => isSame(one, other));
const isOf = (texts, [, name]) => texts.some((text) => name === text || name.includes(`"${text}"`));

const facts = new Map();

function factsOf(file) {
  const seen = statSync(file, { throwIfNoEntry: false });
  const date = `${seen?.mtimeMs} ${seen?.size}`;
  const known = facts.get(file);
  if (known?.date === date) return known;
  const found = { date };
  if (seen && seen.size < LARGEST) {
    try {
      const { width, height, scale, texts } = JSON.parse(readFileSync(file, 'utf8'));
      if (width && height && scale && Array.isArray(texts)) Object.assign(found, { words: wordsOf(texts.filter(({ behind }) => !behind).map(({ text }) => text ?? '')) });
    } catch {}
  }
  facts.set(file, found);
  return found;
}

function picturesIn(folder, deep = DEEP) {
  const found = [];
  for (const entry of existsSync(folder) ? readdirSync(folder, { withFileTypes: true }) : []) {
    if (entry.name.startsWith('.') || found.length > MOST_DESIGNS) continue;
    const path = join(folder, entry.name);
    if (entry.isDirectory() && deep > 0) found.push(...picturesIn(path, deep - 1));
    else if (entry.name.endsWith('.png') && existsSync(path.replace(/\.png$/, '.json'))) found.push(path);
  }
  return found;
}

export function designsFor(root, { items }, files) {
  const shown = wordsOf(items.map(({ text }) => text));
  const screens = [...files].map((file) => SCREEN.exec(basename(file))?.[1]).filter(Boolean);
  const designs = PLACES.flatMap((place) => picturesIn(join(root, place))).slice(0, MOST_DESIGNS).map((file) => ({ file, words: factsOf(file.replace(/\.png$/, '.json')).words })).filter(({ words }) => words?.size);
  const times = new Map();
  for (const words of new Map(designs.map((one) => [[...one.words].sort().join('\n'), one.words])).values()) for (const word of words) times.set(word, (times.get(word) ?? 0) + 1);
  const found = designs.flatMap(({ file, words }) => {
    const alike = [...words].filter((word) => shown.has(word));
    const share = alike.length / words.size;
    const name = basename(file, '.png').toLowerCase();
    const isNamed = screens.some((screen) => name === screen || name.startsWith(`${screen}_`));
    const isOne = isNamed ? alike.length >= Math.min(FEWEST_BY_NAME, words.size) && share >= ALIKE_BY_NAME : alike.length >= FEWEST && share >= ALIKE;
    const isItself = screens.includes(name) || alike.some((word) => times.get(word) === 1);
    return isOne && isItself ? [{ path: pathInside(root, file), share, name }] : [];
  });
  const [first, ...rest] = found.sort((one, other) => other.share - one.share || one.name.length - other.name.length);
  return first ? [first, ...rest.filter(({ share }) => share === first.share)].slice(0, MOST_SKINS).map(({ path }) => path) : [];
}

export class Differences {
  #root;
  #path;
  #file;
  #picture;

  constructor(root, path) {
    this.#root = root;
    this.#path = path;
    this.#picture = digest(readFileSync(join(root, path)));
    this.#file = join(root, KEPT, 'design/matches', path.replace(/\.png$/i, '.json'));
  }

  #read(record) {
    return record?.picture === this.#picture ? record : undefined;
  }

  get #own() {
    try {
      return this.#read(JSON.parse(readFileSync(this.#file, 'utf8')));
    } catch {
      return undefined;
    }
  }

  get #told() {
    return this.#read(readRecord(this.#root, KIND)[this.#path]);
  }

  get meant() {
    return this.#own?.meant ?? [];
  }

  get known() {
    const [own, told] = [this.#own, this.#told];
    if (!own && !told) return undefined;
    return [...(own?.meant ?? []), ...(own?.left ?? []).filter((one) => !isAmong(told?.mended ?? [], one)), ...(told?.left ?? [])];
  }

  note(all, gone = []) {
    const mended = (this.#own?.left ?? []).filter((one) => !isStillOff(all, one) && !isOf(gone, one));
    const before = (this.#told?.mended ?? []).filter((one) => !isAmong(mended, one));
    this.#write({ left: all, mended: [...before, ...mended] });
  }

  #write(told) {
    writeRecord(this.#root, { ...readRecord(this.#root, KIND), [this.#path]: { picture: this.#picture, ...told } }, KIND);
  }

  keep(all, isMeant, gone = []) {
    const still = this.meant.filter((one) => isAmong(all, one) || isOf(gone, one));
    const meant = isMeant ? [...still.filter((one) => !isAmong(all, one)), ...all] : still;
    const left = all.filter((one) => !isAmong(meant, one));
    this.#write({ left: [] });
    if (!isMeant && !existsSync(join(this.#root, KEPT))) return this.#write({ left });
    const text = `${JSON.stringify({ picture: this.#picture, ...(meant.length > 0 && { meant }), left }, null, 1)}\n`;
    if (existsSync(this.#file) ? readFileSync(this.#file, 'utf8') === text : left.length + meant.length === 0) return undefined;
    mkdirSync(dirname(this.#file), { recursive: true });
    writeFileSync(this.#file, text);
    return undefined;
  }
}
