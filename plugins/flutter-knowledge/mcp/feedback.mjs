import { createHash } from 'node:crypto';
import { closeSync, constants, existsSync, fstatSync, mkdirSync, openSync, readFileSync, readSync, realpathSync, renameSync, rmSync, statSync, writeFileSync, writeSync } from 'node:fs';
import { release } from 'node:os';
import { basename, dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { feedbackPage, partOf } from './feedback-page.mjs';
import { configFile, folderAbove, pathInside, sdkVersions } from './project.mjs';
import { inputWithoutSecrets, typedTexts, withoutSecrets } from './secrets.mjs';

export const KINDS = ['bug', 'improvement', 'idea', 'correction'];
export const WEIGHTS = ['high', 'medium', 'low'];
const KEPT = { all: WEIGHTS, balanced: ['high', 'medium'], important: ['high'], off: [] };
const OFF = ['off', 'none', 'no', 'false'];
const FAULTS = ['bug', 'correction'];
const WORTH = {
  all: 'everything you notice, small things too: what broke or misled you, what works but could be clearer, shorter or faster, and each idea for a tool, a case or a rule',
  balanced: 'whatever broke, misled you or cost you a detour, a false alarm too, and what works but would have made this task clearly shorter or surer another way: a case a tool could take too, a missing rule, a clearer text',
  important: 'only what stopped you, led you to a wrong result or cost you minutes',
};
const PLUGIN = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const FOLDER = join('.flutter-knowledge', 'logs');
const LINES = 'feedback.jsonl';
const PAGE = 'feedback.md';
const MOST_BYTES = 2_000_000;
const MOST_READ = 60_000;
const MOST_TEXT = 1200;
const MOST_TITLE = 140;
const MOST_INPUT = 1000;
const MOST_CALLS = 15;
const SHOWN_CALLS = 2;
const FRAMES = 4;
const TRIES = 5;
const NEW_LINE = 10;
const SYSTEMS = { darwin: 'macOS', win32: 'Windows', linux: 'Linux' };

function read(...path) {
  try {
    return readFileSync(join(...path), 'utf8');
  } catch {
    return '';
  }
}

export function feedbackLevel(root) {
  if (process.env.FLUTTER_KNOWLEDGE_FEEDBACK === '0') return 'off';
  const [, level = ''] = /^feedback:[ \t]*["']?(\w+)/m.exec(read(root, configFile(root).name)) ?? [];
  if (OFF.includes(level.toLowerCase())) return 'off';
  return Object.hasOwn(KEPT, level.toLowerCase()) ? level.toLowerCase() : 'balanced';
}

function keepsCounts(root) {
  return configFile(root).exists && ['all', 'balanced'].includes(feedbackLevel(root));
}

export function worthATicket(root) {
  return WORTH[root ? feedbackLevel(root) : 'balanced'];
}

function pluginVersion() {
  try {
    return JSON.parse(read(PLUGIN, '.claude-plugin/plugin.json')).version;
  } catch {
    return '';
  }
}

export function mainCheckout(root) {
  const top = folderAbove(root, '.git');
  const [, link] = (top && /^gitdir: (.+)$/m.exec(read(top, '.git'))) || [];
  const common = link && read(resolve(top, link), 'commondir').trim();
  if (!common) return root;
  const repository = resolve(top, link, common);
  const same = join(dirname(repository), relative(top, root));
  return basename(repository) === '.git' && existsSync(join(same, 'pubspec.yaml')) ? same : root;
}

function openLog(root) {
  const folder = join(root, FOLDER);
  mkdirSync(folder, { recursive: true });
  if (!pathInside(realpathSync(root), realpathSync(folder))) throw new Error('the folder of the log leads out of the project');
  if (!existsSync(join(folder, '.gitignore'))) writeFileSync(join(folder, '.gitignore'), '*\n');
  return folder;
}

function append(file, line) {
  const opened = openSync(file, constants.O_RDWR | constants.O_APPEND | constants.O_CREAT | (constants.O_NOFOLLOW ?? 0), 0o644);
  try {
    const last = Buffer.from([NEW_LINE]);
    const { size } = fstatSync(opened);
    if (size > 0) readSync(opened, last, 0, 1, size - 1);
    writeSync(opened, `${last[0] === NEW_LINE ? '' : '\n'}${JSON.stringify(line)}\n`);
  } finally {
    closeSync(opened);
  }
}

function replace(file, text) {
  const next = `${file}.${process.pid}`;
  writeFileSync(next, text);
  renameSync(next, file);
}

function linesOf(folder) {
  return read(folder, LINES).split('\n').flatMap((line) => {
    try {
      const value = JSON.parse(line);
      return value && typeof value === 'object' && typeof value.id === 'string' && typeof value.at === 'string' ? [value] : [];
    } catch {
      return [];
    }
  });
}

function sum(first = {}, second = {}) {
  return Object.fromEntries([...new Set([...Object.keys(first), ...Object.keys(second)])].map((key) => [key, (first[key] ?? 0) + (second[key] ?? 0)]));
}

function merged(lines) {
  const found = new Map();
  for (const { times = 1, last, versions, ...line } of lines) {
    const known = found.get(line.id);
    const seen = versions ?? [line.plugin].filter(Boolean);
    if (known) {
      known.times += times;
      known.at = known.at < line.at ? known.at : line.at;
      known.last = [known.last, last ?? line.at].sort().at(-1);
      known.versions = [...new Set([...known.versions, ...seen])];
      if (line.late) known.late = (known.late ?? 0) + line.late;
      for (const [name, use] of Object.entries(line.use ?? {})) known.use = { ...known.use, [name]: sum(known.use?.[name], use) };
    } else if (line.kind) {
      found.set(line.id, { ...line, times, last: last ?? line.at, versions: [...new Set(seen)] });
    }
  }
  return [...found.values()];
}

function renewPage(folder) {
  const file = join(folder, LINES);
  for (let count = 0; count < TRIES; count += 1) {
    const { size } = statSync(file);
    replace(join(folder, PAGE), feedbackPage([{ entries: merged(linesOf(folder)) }]));
    if (statSync(file).size === size) return;
  }
}

function newestOf(folder) {
  const lines = merged(linesOf(folder)).sort((a, b) => b.last.localeCompare(a.last)).map((entry) => JSON.stringify(entry));
  let size = 0;
  return `${lines.filter((line) => (size += Buffer.byteLength(line) + 1) < MOST_BYTES / 2).reverse().join('\n')}\n`;
}

function keepSmall(file) {
  const next = `${file}.${process.pid}`;
  for (let count = 0; count < TRIES && statSync(file).size >= MOST_BYTES; count += 1) {
    const { size } = statSync(file);
    writeFileSync(next, newestOf(dirname(file)));
    if (statSync(file).size === size) renameSync(next, file);
  }
  rmSync(next, { force: true });
}

function cut(text, most = MOST_TEXT) {
  const whole = text.trim();
  return whole.length <= most ? whole : `${whole.slice(0, Math.ceil(most * 0.7)).trimEnd()} … ${whole.slice(-Math.floor(most * 0.3)).trimStart()}`;
}

function clean(text, root, most = MOST_TEXT) {
  return cut(withoutSecrets(cut(`${text ?? ''}`, MOST_READ), root), most);
}

function machine(root, harness) {
  return { ...(harness && { harness }), system: `${SYSTEMS[process.platform] ?? process.platform} ${release()}`, ...sdkVersions(root), node: process.versions.node };
}

function add(root, key, entry, again = {}) {
  if (feedbackLevel(root) === 'off') return null;
  const id = createHash('sha256').update(key).digest('hex').slice(0, 10);
  const at = new Date().toISOString();
  const plugin = pluginVersion();
  for (const place of new Set([mainCheckout(root), root])) {
    try {
      const folder = openLog(place);
      const file = join(folder, LINES);
      const known = linesOf(folder).some((line) => line.id === id && line.kind);
      append(file, known ? { id, at, plugin, ...again } : { id, at, plugin, ...entry, ...again });
      keepSmall(file);
      renewPage(folder);
      return join(place === root ? '' : place, FOLDER, PAGE);
    } catch {}
  }
  return null;
}

function oneOf(names, said, other) {
  const word = /[a-z]+/i.exec(`${said ?? ''}`)?.[0].toLowerCase();
  return names.includes(word) ? word : other;
}

export function writeTicket(root, { part, kind, weight, title, calls = [], harness, ...told }) {
  const line = (text, most) => clean(text, root, most).replace(/\s+/g, ' ');
  const [happened, better] = [told.happened, told.better].map((text) => clean(text, root));
  const name = line(title, MOST_TITLE) || line(happened.split(/(?<=[.!?])\s/)[0], MOST_TITLE);
  if (!name) return { failed: true, answer: 'A ticket needs a `title` and what `happened`.' };
  const place = line(part, 80).replace(/^\S*(?:__|flutter-knowledge:)/, '');
  const from = partOf(place) || 'plugin';
  const what = oneOf(KINDS, kind, 'improvement');
  const heavy = oneOf(WEIGHTS, weight, 'medium');
  const level = feedbackLevel(root);
  if (!KEPT[level].includes(heavy) && !(level === 'balanced' && FAULTS.includes(what))) {
    const kept = { off: 'no tickets', important: 'only tickets of high weight', balanced: 'improvements and ideas of high or medium weight' }[level];
    return { answer: `Not written: with \`feedback: ${level}\` this project keeps ${kept}. Go on with the task.` };
  }
  const entry = { kind: what, part: from, ...(place !== from && place && { place }), weight: heavy, title: name, ...(happened && { happened }), ...(better && { better }), ...(calls.length > 0 && { calls }), on: machine(root, harness) };
  const page = add(root, [from, what, name.toLowerCase(), happened, better].join('\n'), entry);
  return page ? { answer: `Written to ${page}. Go on with the task.` } : { failed: true, answer: 'The ticket could not be written, so name this in your answer to the user.' };
}

function framesOf(error) {
  const lines = `${error.stack ?? ''}`.split('\n').filter((line) => /^\s+at /.test(line) && !line.includes('node:'));
  return lines.map((line) => line.trim().replace(/^at /, '').replace(/file:\/\//, '').replaceAll(`${PLUGIN}/`, '')).slice(0, FRAMES);
}

function alike(text) {
  return text.replace(/`[^`]*`|"[^"]*"|'[^']*'|“[^”]*”/g, '').replace(/\S*[/\\]\S*/g, '').replace(/\d+/g, '#').replace(/\s+/g, ' ').trim();
}

export function logFailure(root, part, error, { calls = [], harness, stack = framesOf(error) } = {}) {
  const happened = clean([error.name !== 'Error' && error.name, error.message].filter(Boolean).join(': '), root);
  const entry = {
    kind: 'bug', part, weight: 'high', title: cut(happened.split('\n')[0], MOST_TITLE), itself: true, happened,
    ...(stack.length > 0 && { stack: stack.map((line) => withoutSecrets(line, root)) }), ...(calls.length > 0 && { calls }), on: machine(root, harness),
  };
  return add(root, [part, 'failed', alike(happened), stack[0]].join('\n'), entry);
}

export function logBug(root, part, error) {
  if (root && [TypeError, ReferenceError, RangeError, SyntaxError].some((kind) => error instanceof kind)) logFailure(root, part, error);
}

export function logRefused(root, part, message, call) {
  if (!keepsCounts(root)) return;
  const title = clean(message, root, 300);
  add(root, [part, 'refused', alike(title.split(/(?<=\.)\s/)[0])].join('\n'), { kind: 'refused', part, title, ...(call && { calls: [call] }) });
}

export function logRules(root, findings, atTheEnd = false) {
  if (findings.length === 0 || !keepsCounts(root)) return;
  for (const rule of new Set(findings.map((finding) => finding.rule))) {
    const found = findings.filter((finding) => finding.rule === rule);
    const { path, line, message } = found[0];
    add(root, ['rule', rule].join('\n'), { kind: 'rule', part: rule, title: clean(`${path}:${line} ${message}`, root, 300) }, { times: found.length, ...(atTheEnd && { late: found.length }) });
  }
}

function wordsOf(text) {
  return new Set(text.toLowerCase().match(/[\p{L}\d_]{4,}/gu));
}

function callsAbout({ part, title, happened }, calls) {
  const told = wordsOf(`${title} ${happened}`);
  const known = calls.filter(({ tool }) => `${part}`.includes(tool)).map((call) => ({ call, words: wordsOf(`${call.input} ${call.answer}`) }));
  const shared = ({ words }) => [...told].filter((word) => words.has(word)).reduce((all, word) => all + 1 / known.filter((one) => one.words.has(word)).length, 0);
  const closest = known.map((one, index) => ({ ...one, index, score: shared(one) })).filter(({ score }) => score > 0).sort((a, b) => b.score - a.score || b.index - a.index);
  const shown = closest.length > 0 ? closest.slice(0, SHOWN_CALLS).sort((a, b) => a.index - b.index) : known.slice(-1);
  return shown.map(({ call }) => call);
}

export class Journal {
  #root;
  #harness;
  #calls = [];
  #usage = {};

  constructor(root, harness) {
    this.#root = root;
    this.#harness = harness;
  }

  add(tool, input, content, took, outcome) {
    const said = content.filter(({ type }) => type === 'text').map((part) => part.text).join('\n');
    const text = typedTexts(input).reduce((left, typed) => left.replaceAll(typed, '(typed)'), said);
    const call = {
      tool,
      input: cut(JSON.stringify(inputWithoutSecrets(input, this.#root)), MOST_INPUT),
      answer: clean(text, this.#root),
      seconds: Math.round(took / 100) / 10,
    };
    this.#calls = [...this.#calls, call].slice(-MOST_CALLS);
    this.#usage[tool] = sum(this.#usage[tool], { calls: 1, seconds: call.seconds, ...(outcome && { [outcome]: 1 }) });
    return call;
  }

  ticket(told) {
    return writeTicket(this.#root, { ...told, harness: this.#harness, calls: callsAbout(told, this.#calls) }).answer;
  }

  failed(tool, error, call) {
    return logFailure(this.#root, tool, error, { calls: [call], harness: this.#harness });
  }

  refused(tool, message, call) {
    logRefused(this.#root, tool, message, call);
  }

  close() {
    const use = this.#usage;
    this.#usage = {};
    if (Object.keys(use).length === 0 || !keepsCounts(this.#root)) return;
    for (const one of Object.values(use)) one.seconds = Math.round(one.seconds * 10) / 10;
    add(this.#root, 'usage', { kind: 'usage' }, { use });
  }
}

export function readFeedback(path) {
  const folder = [path, join(path, 'logs'), join(path, FOLDER)].find((place) => existsSync(join(place, LINES)));
  if (!folder) return null;
  const whole = resolve(folder);
  return { project: whole.endsWith(FOLDER) ? resolve(whole, '../..') : whole, entries: merged(linesOf(folder)) };
}
