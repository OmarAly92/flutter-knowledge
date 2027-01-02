import { statSync } from 'node:fs';
import { basename, join } from 'node:path';
import { digest } from './app-build.mjs';
import { INSPECTOR, placesIn } from './app-match.mjs';
import { LOADS, ON_STAGE, faultsIn } from './app-screen.mjs';
import { errorLines } from './live-app.mjs';
import { readRecord, readText, writeRecord } from './project.mjs';
import { Changes } from './test-files.mjs';

const KIND = 'tried';
const RESTS_TIMES = 30;
const [LEAST_REST, MOST_REST] = [10000, 3 * 60000];
const MOST_LINES = 12;
const MOST_NAMED = 3;
const LEARNED_FOR = 24 * 60 * 60000;
const MOST_KEPT = 3;
const MOST_FILES = 300;
const SHOWS = /\bextends\s+(?:(?:Stateless|Stateful|Inherited)Widget\b|State<)/;
const LANGUAGE = /`[\w-]+`/;
const PLACED = /\.dart\)/;
const MADE = /\.(?:g|gen|freezed)\.dart$/;

const SHOWN = `() {
  ${ON_STAGE}
  final files = <String>{};
  void visit(Element element) {
    final dynamic place = _getCreationLocation(element.widget);
    if (place != null) files.add(place.file as String);
    for (final child in onStage(element)) visit(child);
  }
  visit(WidgetsBinding.instance.rootElement!);
  return files.join('\\n');
}()`;

const keyOf = (line) => line.replace(/(\.dart)(?::\d+){1,2}\)/g, '$1)').replace(/\d+(?:\.\d+)?/g, '#');

function codeIn(root, file) {
  const text = readText(root, file);
  return text && digest(text.replace(/\s+/g, '').replace(/,(?=[)\]}])/g, ''));
}

function isDue(last, hash) {
  const rest = Math.min(MOST_REST, Math.max(LEAST_REST, (last?.took ?? 0) * RESTS_TIMES));
  return !last?.hash || (last.hash !== hash && (!last.isClean || Date.now() - last.at > rest));
}

export const isLoading = ({ items, loads = 0, waiting = [] }) => loads === LOADS || items.some(({ kind }) => kind === 'progress indicator') || (loads > 0 && waiting.length > 0);

function placeOf({ x, y, isOff }, places) {
  if (isOff) return '';
  const around = places.filter((one) => one.lines.length > 0 && x >= one.x && x <= one.x + one.w && y >= one.y && y <= one.y + one.h).sort((one, other) => one.w * one.h - other.w * other.h);
  const lines = around[0]?.lines ?? [];
  const at = lines.find((line) => !line.startsWith('lib/core/')) ?? lines[0];
  return at ? ` (${at})` : '';
}

function named(files) {
  const names = files.slice(0, MOST_NAMED).map((file) => `\`${basename(file)}\``);
  const more = files.length - names.length;
  return `${names.length > 1 && more === 0 ? `${names.slice(0, -1).join(', ')} and ${names.at(-1)}` : names.join(', ')}${more > 0 ? ` and ${more} more` : ''}`;
}

const lower = (title) => `${title[0].toLowerCase()}${title.slice(1)}`;

export class AppTries {
  #live;
  #app;
  #root;
  #files = [];
  #title;
  shown = new Set();

  constructor(live, app, root) {
    this.#live = live;
    this.#app = app;
    this.#root = root;
  }

  async due() {
    const changes = new Changes(this.#root);
    const changed = ((await changes.files()) ?? []).filter((file) => file.endsWith('.dart') && !MADE.test(file) && !/^(?:test|integration_test)\//.test(file));
    if (changes.isCommitted || changed.length === 0) return { sizes: [], designs: [], states: [] };
    const shown = (this.shown = await this.#shown());
    const { files = {} } = readRecord(this.#root, KIND);
    this.#files = changed.filter((file) => shown.has(file)).map((file) => ({ file, hash: codeIn(this.#root, file) })).filter(({ hash }) => hash);
    const dueBy = (isOne) => this.#files.filter(isOne).map(({ file }) => file);
    const due = dueBy(({ file, hash }) => isDue(files[file], hash));
    if (due.length === 0) this.#rest();
    return { sizes: due, designs: dueBy(({ file, hash }) => isDue(files[file]?.designs, hash)), states: dueBy(({ file, hash }) => isDue(files[file]?.states, hash)) };
  }

  knows(trait) {
    return Date.now() - (readRecord(this.#root, KIND).traits?.[trait] ?? 0) < LEARNED_FOR;
  }

  learn(trait) {
    const record = readRecord(this.#root, KIND);
    const known = Object.entries({ ...record.traits, [trait]: Date.now() }).filter(([, at]) => Date.now() - at < LEARNED_FOR);
    writeRecord(this.#root, { ...record, traits: Object.fromEntries(known) }, KIND);
  }

  async wasOpen() {
    await this.due();
    this.#rest(true);
  }

  async asked(kind) {
    await this.due();
    if (this.#files.length > 0) this.#write(readRecord(this.#root, KIND), kind, true);
  }

  #rest(isNew = false) {
    const { files = {}, ...record } = readRecord(this.#root, KIND);
    const fresh = this.#files.filter(({ file, hash }) => (isNew || files[file]?.hash) && ![files[file]?.hash, files[file]?.seen].includes(hash));
    if (fresh.length > 0) writeRecord(this.#root, { ...record, files: { ...files, ...Object.fromEntries(fresh.map(({ file, hash }) => [file, { ...files[file], seen: hash }])) } }, KIND);
  }

  async #shown() {
    const library = this.#app.libraries.find(({ uri }) => uri === INSPECTOR)?.id;
    if (!library) return new Set();
    const uris = await this.#live.repeat(this.#app, SHOWN, { library });
    return new Set(uris.split('\n').filter(Boolean).map((uri) => this.#live.path(uri)).filter(Boolean));
  }

  async faults({ items }, known) {
    const told = new Set(faultsIn(known).map(({ text }) => text));
    const fresh = [...new Map(faultsIn(items).filter(({ text }) => !told.has(text)).map((fault) => [fault.text, fault])).values()];
    if (fresh.length === 0) return [];
    const places = await placesIn(this.#live, this.#app, this.#root).catch(() => []);
    return fresh.map((fault) => `${fault.text}${placeOf(fault, places)}`);
  }

  #keyOf(line) {
    return PLACED.test(line.replace(/(?::\d+){1,2}\)/g, ')')) ? keyOf(line) : `${keyOf(line)} on ${keyOf(this.#title ?? '')}`;
  }

  note(views, { screen, took } = {}) {
    this.#title = screen?.items.find(({ kind: what, text }) => what === 'text' && text)?.text;
    const found = new Map();
    for (const { title, faults = [], errors = [] } of views) {
      for (const line of [...faults, ...errorLines(errors)]) found.set(line, [...new Set([...(found.get(line) ?? []), lower(title)])]);
    }
    const counts = new Map();
    for (const line of found.keys()) counts.set(this.#keyOf(line), (counts.get(this.#keyOf(line)) ?? 0) + 1);
    const record = readRecord(this.#root, KIND);
    const mine = this.#files.map(({ file }) => file);
    const isElsewhere = ([key, one]) => !counts.has(key) && !one.files.some((file) => mine.includes(file));
    const before = record.told ?? {};
    const isFresh = ([line]) => counts.get(this.#keyOf(line)) > (before[this.#keyOf(line)]?.count ?? 0);
    const told = (one) => ({ line: one[0], titles: one[1] });
    const fresh = [...found].filter(isFresh).map(told);
    const all = Object.fromEntries([...Object.entries(before).filter(isElsewhere), ...[...counts].map(([key, count]) => [key, { count, files: mine }])]);
    this.#write({ ...record, told: all }, 'sizes', fresh.length === 0, took);
    return { fresh, kept: [...found].filter((one) => !isFresh(one)).map(told) };
  }

  noteDesign(isClean, took) {
    this.#write(readRecord(this.#root, KIND), 'designs', isClean, took);
  }

  #write({ files = {}, told = {}, traits }, kind, isClean, took) {
    const at = Date.now();
    const noted = ({ file, hash }) => (kind === 'sizes' ? { ...files[file], seen: undefined, hash, at, isClean, took } : { ...files[file], [kind]: { hash, at, isClean, took } });
    const all = Object.entries({ ...files, ...Object.fromEntries(this.#files.map((one) => [one.file, noted(one)])) });
    const lastOf = ({ at: tried = 0, states, designs }) => Math.max(tried, states?.at ?? 0, designs?.at ?? 0);
    writeRecord(this.#root, { files: Object.fromEntries(all.sort(([, one], [, other]) => lastOf(one) - lastOf(other)).slice(-MOST_FILES)), told, traits }, KIND);
  }

  unseen({ step, path, isOpened, person }, files) {
    const [first, ...more] = [...(isOpened ? ['back'] : []), `states ${path}: ${step}`];
    const again = [person ? `as ${person}: ${first}` : first, ...more].map((one) => `\`${one}\``);
    return `Nobody has seen this screen loading, empty or failed since ${named(files)} changed. ${isOpened ? `The steps ${again.join(' and ')} show` : `The step ${again[0]} shows`} all three in one call, unless a story of this flow does.`;
  }

  report({ fresh: lines, kept }, files, views) {
    const shown = kept.slice(0, MOST_KEPT).map(({ line, titles }) => `${line}, ${titles[0]}`).join('; ');
    const still = kept.length > 0 && `Still there, as named before: ${shown}${kept.length > MOST_KEPT ? `; and ${kept.length - MOST_KEPT} more` : ''}.`;
    if (lines.length === 0) return still ? `${named(files)} changed, so this screen was tried again. ${still}` : undefined;
    const languages = [...new Set(views.map(({ title }) => LANGUAGE.exec(title)?.[0]).filter(Boolean))].join(' and ');
    return [
      `${named(files)} changed, so this screen was also tried on a small phone${languages ? `, with large text and in ${languages}` : ' and with large text'}. What breaks there:`,
      ...lines.slice(0, MOST_LINES).map(({ line, titles }) => `- ${line}, ${titles[0]}${titles.length > 1 ? ` and ${titles.length - 1} more of these` : ''}`),
      ...(lines.length > MOST_LINES ? [`- …and ${lines.length - MOST_LINES} more`] : []),
      'Fix what your change caused, and name what is older in one line instead.',
      still,
    ].filter(Boolean).join('\n');
  }
}

export async function untried(root, since) {
  const changes = new Changes(root);
  const changed = ((await changes.files()) ?? []).filter((file) => file.startsWith('lib/') && file.endsWith('.dart') && !MADE.test(file));
  if (changes.isCommitted) return [];
  const { files = {} } = readRecord(root, KIND);
  const isNew = (file) => (statSync(join(root, file), { throwIfNoEntry: false })?.mtimeMs ?? 0) > since;
  return changed.filter((file) => isNew(file) && SHOWS.test(readText(root, file))).map((file) => ({ file, hash: codeIn(root, file) })).filter(({ file, hash }) => ![files[file]?.hash, files[file]?.seen].includes(hash));
}
