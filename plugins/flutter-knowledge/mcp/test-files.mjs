import { existsSync, readFileSync, statSync } from 'node:fs';
import { join, posix, relative, resolve, sep } from 'node:path';
import { digest, engineOf, filesUnder, hashOf, ownFolders } from './app-build.mjs';
import { packageConfig, packageName, packagesOf, readText } from './project.mjs';
import { Refusal } from './refusal.mjs';
import { done } from './shell.mjs';
import { LITERAL, bundledIn, changedConstants, changedTexts, codeOf, constantsIn, formsOfKeys, isFolderOf, namesAsset, wordly } from './test-words.mjs';

const LINK = /^[ \t]*(import|export|part)\s+(?!of\b)([^;]+);/gm;
const DART_FILE = /['"]([^'"\n]+\.dart)['"]/g;
const CLASS = /^[ \t]*(?:(?:abstract|final|sealed|base|interface|mixin)\s+)*(?:class|mixin|enum|extension type)\s+(\w+)/gm;
const WIDGET = /^(?:final\s+|abstract\s+)*class\s+\w+(?:<[^{]*?>)?\s+extends\s+(?:(?:Stateless|Stateful)Widget\b|State<)/;
const PRIVATE = /^(?:(?:abstract|final|sealed|base|const|late|class|enum|mixin|typedef|extension(?: type)?)\s+)*(?:[\w.<>?, ]+\s+)?_\w+/;
const OUTSIDE = /^(?!import\b|export\b|part\b|library\b|[\s/@)}\]]|$).+$/gm;
const SHARES = /^\s+static\s(?!.*\b_\w+\s*[=(;<])/m;
const SUPER = /\b(?:extends|implements|with)\s+([^{]+)/g;
const HEAD = /^(?:\s*(?:\/\/[^\n]*\n|\/\*[\s\S]*?\*\/|#![^\n]*\n|@\w+(?:\((?:[^()'"]|'[^'\n]*'|"[^"\n]*"|\((?:[^()]|\([^()]*\))*\))*\))?|library\b[^;]*;))*/;
const TEST_ON = /@TestOn\(\s*r?(['"])(.*?)\1/;
const OWN_WAY = /@(?:Timeout|Retry|OnPlatform)\b[^\n]*/g;
const LASTS = /@Timeout\(\s*(?:const\s+)?Duration\(([^()]*)\)\s*,?\s*\)/;
const FACTOR = /@Timeout\.factor\(\s*([\d.]+)\s*\)/;
const RETRY = /@Retry\(\s*(\d+)\s*\)/;
const UNITS = { days: 86400000, hours: 3600000, minutes: 60000, seconds: 1000, milliseconds: 1 };
const HERE = new Set(['vm', 'dart-vm', 'flutter', process.platform === 'darwin' ? 'mac-os' : process.platform === 'win32' ? 'windows' : 'linux', ...(process.platform === 'win32' ? [] : ['posix'])]);
const FAMILY = /^[A-Za-z][\w .-]{1,40}$/;
const ABOUT_FONTS = /font|famil/i;
const FAMILY_LINE = /^\s*-?\s*family:\s*["']?([^"'\n#]+?)["']?\s*$/gm;
const FONTS = /\b(?:FontLoader|loadFontFromList|loadAppFonts|GoogleFonts\.)|package:google_fonts\//;
const MAIN = /\bmain\s*\(|^\s*export\b/m;
const PICTURE_TEST = /olden/;
const LANGUAGE = /^(?:\w*[_-])?([a-z]{2})(?:[_-][A-Za-z]{2,4}){0,2}(?:\.\w+)?$/;
const WAIT = /\bFuture(?:<\w+>)?\.delayed\(\s*(?:const\s+)?Duration\(\s*(milli)?seconds:\s*(\d+)\s*\)/g;
const SHORT = 50;
const READS = /\b(?:File|Directory)\(/;
const BUNDLED = /^\s+-\s+(?:(?:asset|path):\s*)?(["']?)([^"'#\n]+?)\1\s*(?:#.*)?$/gm;
const TELLS = /: read it as the person\./;
const SPLITS = /\[#stories\]/;
const FAILURE = /(?:^|\/)failures\/[^/]+\.png$/;
const VARIANT = /\/\d+(?:\.\d+)?x\//;
const FONT_LINE = /^\s+-\s+asset:/;
const GENERATED = /\.gen\.dart$/;
const WIRES = /(?:_injection|_?router|(?:^|\/)main\w*)\.dart$/;
const PLAIN_LINE = /^(?:(?:name|description|version|publish_to|homepage|repository)\s*:|\s*#|\s*$)/;
const NOT_USED = /^(?:test|integration_test|example|doc)\/|\.md$/;
const DEPENDENCY = /^\s{2}(\w+):/;
const MANY = 60;
const CONFIG = 'flutter_test_config.dart';
const NOTHING = 'no_such_word';
const MOST_ASSETS = 300;
const BY_CONTENT = /\.(?:dart|json|arb|ya?ml|lock|txt)$/;
const MOST_KEPT = 1024 * 1024;
const TOP = new Set(['lib', 'assets', 'test', 'packages', 'android', 'ios', 'web', 'pubspec.yaml']);

const sources = new Map();
const slashed = (path) => path.split(sep).join('/');
const isTest = (file) => file.startsWith('test/') && file.endsWith('_test.dart');

const stemOf = (file) => posix.basename(file, '.dart').replace(/_test$/, '');

function ifReadable(read) {
  try {
    return read();
  } catch {
    return undefined;
  }
}

const factsOf = (file) => ifReadable(() => statSync(file, { throwIfNoEntry: false })) ?? {};

function datesOf(file) {
  const { mtimeMs, ctimeMs } = factsOf(file);
  return `${mtimeMs} ${ctimeMs}`;
}

function stampOf(file) {
  const { mtimeMs, size } = factsOf(file);
  if (size === undefined) return undefined;
  return BY_CONTENT.test(file) ? hashOf(file) : `${mtimeMs} ${size}`;
}

function onlyShows(text) {
  const outside = text.match(OUTSIDE) ?? [];
  return outside.some((line) => WIDGET.test(line)) && outside.every((line) => WIDGET.test(line) || PRIVATE.test(line)) && !SHARES.test(text);
}

function runsHere(head) {
  if (/@Skip\b/.test(head)) return false;
  const [, , where] = TEST_ON.exec(head) ?? [];
  if (where === undefined) return true;
  const said = where.replace(/[a-z][\w-]*/gi, (name) => ` ${HERE.has(name)} `);
  if (!/^(?:\s|true|false|&&|\|\||[!()?:])*$/.test(said)) return true;
  try {
    return Boolean(new Function(`return (${said});`)());
  } catch {
    return true;
  }
}

function settingsIn(head) {
  const lasts = LASTS.exec(head)?.[1].split(',').map((part) => part.trim()).filter(Boolean).map((part) => part.split(/\s*:\s*/));
  const isPlain = lasts?.every(([unit, count]) => UNITS[unit] && /^\d+$/.test(count));
  const settings = {
    ...(isPlain && { timeout: lasts.reduce((sum, [unit, count]) => sum + UNITS[unit] * count, 0) }),
    ...(FACTOR.test(head) && { factor: Number(FACTOR.exec(head)[1]) }),
    ...(RETRY.test(head) && { retry: Number(RETRY.exec(head)[1]) }),
  };
  return Object.keys(settings).length === (head.match(OWN_WAY) ?? []).length ? settings : undefined;
}

function pathsIn(text) {
  const paths = [...text.matchAll(LITERAL)].map(([, one, other]) => (one ?? other).replace(/^(?:[^/$]*\$[^/]*\/)+(?=.*\/)/, ''));
  return paths.filter((path) => TOP.has(path.split('/')[0].split('$')[0])).map((path) => path.replace(/\/$/, ''));
}

function isOfOneLanguage(file) {
  const names = new Intl.DisplayNames(['en'], { type: 'language', fallback: 'none' });
  return file.endsWith('.arb') || file.split('/').some((part) => LANGUAGE.test(part) && names.of(LANGUAGE.exec(part)[1]));
}

function familiesIn(text) {
  const lines = FONTS.test(text) ? text : text.split('\n').filter((line) => ABOUT_FONTS.test(line)).join('\n');
  return [...new Set([...lines.matchAll(LITERAL)].map(([, one, other]) => one ?? other).filter((said) => FAMILY.test(said) && !said.endsWith('.dart')))];
}

function waitsIn(text) {
  const waits = [...text.matchAll(WAIT)].map(({ 1: milli, 2: count, index }) => ({ ms: count * (milli ? 1 : 1000), line: text.slice(0, index).split('\n').length }));
  return waits.filter(({ ms }) => ms >= SHORT);
}

function read(root, file, name) {
  const path = join(root, file);
  const { mtimeMs, size } = statSync(path);
  const stamp = `${mtimeMs} ${size}`;
  const known = sources.get(path);
  if (known?.stamp === stamp) return known;
  const text = readFileSync(path, 'utf8');
  const [links, passes, packages] = [[], new Set(), new Set()];
  for (const [, how, clause] of text.matchAll(LINK)) {
    for (const [, target] of clause.matchAll(DART_FILE)) {
      const own = target.startsWith(`package:${name}/`) ? `lib/${target.slice(name.length + 9)}` : target.includes(':') ? '' : posix.normalize(posix.join(posix.dirname(file), target));
      if (own) links.push(own);
      else if (target.startsWith('package:')) packages.add(target.slice(8, target.indexOf('/')));
      if (own && how !== 'import') passes.add(own);
    }
  }
  const reads = file.startsWith('test/') && READS.test(text) ? pathsIn(text) : undefined;
  const head = isTest(file) ? HEAD.exec(text)[0] : '';
  const facts = {
    stamp, links, passes, packages, reads,
    hash: digest(text),
    classes: [...text.matchAll(CLASS)].map(([, own]) => own),
    supers: file.startsWith('lib/') ? [...new Set([...text.matchAll(SUPER)].flatMap(([, names]) => names.match(/\b[A-Z]\w*/g) ?? []))] : [],
    isShown: file.startsWith('lib/') && onlyShows(text),
    isNotHere: !runsHere(head),
    settings: settingsIn(head),
    hasMain: MAIN.test(text),
    loadsFonts: FONTS.test(text),
    families: file.startsWith('test/') ? familiesIn(text) : [],
    comparesPictures: file.startsWith('test/') && PICTURE_TEST.test(text),
    tells: file.startsWith('test/') && TELLS.test(text),
    splits: file.startsWith('test/') && SPLITS.test(text),
    waits: file.startsWith('test/') && !isTest(file) && text.includes('runAsync(') ? waitsIn(text) : [],
  };
  sources.set(path, facts);
  return facts;
}

function changedPackages(before, after) {
  const versions = (text) => new Map([...text.matchAll(/^ {2}([\w-]+):\n((?: {4}.*\n?)+)/gm)].map(([, name, facts]) => [name, facts]));
  const [old, now] = [versions(before), versions(after)];
  return [...new Set([...old.keys(), ...now.keys()])].filter((name) => old.get(name) !== now.get(name));
}

function linesApart(before, after) {
  const [old, now] = [before, after].map((text) => text.split('\n'));
  const [had, has] = [new Set(old), new Set(now)];
  return { gone: old.filter((line) => !has.has(line)), fresh: now.filter((line) => !had.has(line)) };
}

export function bundledBy(folder) {
  const named = [...readText(folder, 'pubspec.yaml').matchAll(BUNDLED)].map(([, , path]) => join(folder, path.trim()));
  return [join(folder, 'pubspec.yaml'), ...['assets', 'fonts'].map((name) => join(folder, name)), ...named].flatMap((path) => {
    const found = statSync(path, { throwIfNoEntry: false });
    return found?.isDirectory() ? filesUnder(path) : found ? [path] : [];
  });
}

export class Changes {
  #root;
  #base;
  #git;

  constructor(root) {
    this.#root = root;
    this.#git = (args, cwd = root) => done('git', ['-c', 'core.quotePath=false', ...args], { cwd }).catch(() => undefined);
  }

  async files(since) {
    this.#base = since ?? 'HEAD';
    const own = packagesOf(this.#root).filter(({ isOwn, folder }) => isOwn && relative(this.#root, folder).startsWith('..')).map(({ folder }) => folder);
    const [first, ...others] = await Promise.all([this.#root, ...own].map((folder) => this.#changedIn(folder)));
    if (!first) return undefined;
    const files = [...new Set([...first, ...others.flatMap((some) => some ?? [])])];
    if (files.length > 0 || since) return files;
    this.isCommitted = true;
    return (await this.#git(['rev-parse', '--verify', '-q', 'HEAD~1'])) ? this.files('HEAD~1') : undefined;
  }

  async snapshot() {
    const [head, listed, top] = await Promise.all([['rev-parse', 'HEAD'], ['--no-optional-locks', 'status', '--porcelain', '-z', '--no-renames', '--untracked-files=all'], ['rev-parse', '--show-toplevel']].map((args) => this.#git(args)));
    const changed = (listed ?? '').split('\0').filter(Boolean).map((line) => join(top.trim(), line.slice(3)));
    const own = ownFolders(this.#root).flatMap((folder) => [...bundledBy(folder), ...['lib', 'test'].flatMap((place) => filesUnder(join(folder, place)))]);
    const stamps = new Map([...new Set([...changed, ...own, packageConfig(this.#root)?.file ?? ''])].sort().map((file) => [file, stampOf(file)]));
    const isKept = (file) => BY_CONTENT.test(file) && (factsOf(file).size ?? Infinity) < MOST_KEPT;
    const texts = new Map(changed.filter(isKept).map((file) => [file, ifReadable(() => readFileSync(file, 'utf8'))]).filter(([, text]) => text !== undefined));
    const state = digest([head, engineOf(this.#root), ...[...stamps].map((one) => one.join(' '))].join('\n'));
    return { isInGit: listed !== undefined, head: head?.trim(), basis: `${engineOf(this.#root)} ${hashOf(packageConfig(this.#root)?.file ?? '')}`, stamps, dates: new Map([...stamps.keys()].map((file) => [file, datesOf(file)])), texts, state };
  }

  async state() {
    const { isInGit, state } = await this.snapshot();
    return isInGit ? state : undefined;
  }

  before(file) {
    return this.#show(this.#base, file);
  }

  touched({ dates }, now) {
    return [...now.dates].filter(([file, date]) => dates.has(file) && dates.get(file) !== date).map(([file]) => slashed(relative(this.#root, file)));
  }

  async since({ head, stamps, texts }, now) {
    const isOther = (file) => stamps.get(file) !== (now.stamps.has(file) ? now.stamps.get(file) : stampOf(file));
    const files = [...new Set([...stamps.keys(), ...now.stamps.keys()])].filter(isOther).map((file) => slashed(relative(this.#root, file)));
    const moved = head && head !== now.head ? ((await this.#git(['diff', '--name-only', '--no-renames', '--relative', head])) ?? '').split('\n').filter((file) => file && !stamps.has(resolve(this.#root, file)) && !now.stamps.has(resolve(this.#root, file))) : [];
    files.push(...moved);
    return { files, before: (file) => texts.get(resolve(this.#root, file)) ?? (head && this.#show(head, file)) };
  }

  #show(base, file) {
    const [folder, name] = file.startsWith('../') ? [resolve(this.#root, posix.dirname(file)), posix.basename(file)] : [this.#root, file];
    return this.#git(['show', `${base}:./${name}`], folder);
  }

  async #changedIn(folder) {
    const [changed, fresh] = await Promise.all([this.#git(['diff', '--name-only', '--no-renames', '--relative', this.#base], folder), this.#git(['ls-files', '--others', '--exclude-standard'], folder)]);
    if (changed === undefined) return undefined;
    const prefix = slashed(relative(this.#root, folder));
    return `${changed}\n${fresh ?? ''}`.split('\n').filter(Boolean).map((file) => (prefix ? `${prefix}/${file}` : file));
  }
}

export class TestFiles {
  #root;
  #facts;
  #homes = new Map();
  #importers = new Map();
  #texts = new Map();
  #fonts;
  #packages;
  #constants = new Map();

  constructor(root) {
    this.#root = root;
    const name = packageName(root);
    const files = ['lib', 'test'].flatMap((folder) => filesUnder(join(root, folder))).filter((file) => file.endsWith('.dart')).map((file) => slashed(relative(root, file)));
    this.#facts = new Map(files.map((file) => [file, read(root, file, name)]));
    for (const [, { links }] of this.#facts) {
      for (const link of links) if (!this.#facts.has(link) && existsSync(join(root, link))) this.#facts.set(link, read(root, link, name));
    }
    for (const [file, { links, classes }] of this.#facts) {
      for (const link of links) this.#importers.set(link, [...(this.#importers.get(link) ?? []), file]);
      if (file.startsWith('lib/')) for (const own of classes) this.#homes.set(own, [...(this.#homes.get(own) ?? []), file]);
    }
  }

  get outside() {
    return [...this.#facts.keys()].filter((file) => !/^(?:lib|test)\//.test(file));
  }

  settingsOf(test) {
    return this.#facts.get(test)?.settings;
  }

  hasMain(test) {
    return this.#facts.get(test)?.hasMain === true;
  }

  fontsOf(test) {
    if (!this.#fonts) {
      this.#fonts = new Map();
      for (const [file, { loadsFonts }] of this.#facts) {
        for (const one of loadsFonts ? this.#from(new Set([file]), undefined, () => false) : []) this.#fonts.set(one, `${this.#fonts.get(one) ?? ''} ${file}`);
      }
    }
    return this.#fonts.get(test) ?? '';
  }

  familiesOf(test) {
    const own = [...readText(this.#root, 'pubspec.yaml').matchAll(FAMILY_LINE)].map(([, name]) => name);
    return [...new Set([...own, ...[...this.#closureOf([test], (file) => file.startsWith('test/'))].flatMap((file) => this.#facts.get(file).families)])];
  }

  isAny(what, test) {
    return [...this.#closureOf([test], (file) => file.startsWith('test/'))].some((file) => this.#facts.get(file)[what]);
  }

  #closureOf(files, goesOn = () => true) {
    const met = new Set(files.filter((file) => this.#facts.has(file)));
    for (const file of met) if (goesOn(file) || files.includes(file)) for (const link of this.#facts.get(file).links) if (this.#facts.has(link)) met.add(link);
    return met;
  }

  get all() {
    return [...this.#facts].filter(([file, { isNotHere }]) => isTest(file) && !isNotHere).map(([file]) => file).sort();
  }

  named(wanted, built) {
    return [...new Set(wanted.flatMap((name) => this.#under(name, built)))];
  }

  #under(name, built) {
    const file = slashed(relative(this.#root, resolve(this.#root, name)));
    if (file.startsWith('lib/')) {
      const starts = this.#facts.has(file) ? [file] : [...this.#facts.keys()].filter((one) => one.startsWith(`${file}/`));
      if (starts.length === 0) throw new Refusal(`there is no \`${file}\`.`);
      const found = this.#reached(new Set(starts), built);
      if (found.length > 0) return found;
      throw new Refusal(`no test reaches \`${file}\`.`);
    }
    const found = this.all.filter((test) => test === file || test.startsWith(`${file}/`) || file === '');
    if (found.length > 0) return found;
    const near = this.all.filter((test) => posix.basename(test, '.dart') === posix.basename(file, '.dart'));
    if (near.length > 0) return near;
    throw new Refusal(`there are no tests under \`${name}\`${statSync(resolve(this.#root, name), { throwIfNoEntry: false }) ? ' that run here' : ''}.`);
  }

  async reaching(files, changes, built) {
    const starts = new Set();
    for (const file of files) {
      const found = await this.#startsOf(file, changes, built);
      if (!found) return this.all;
      found.forEach((one) => starts.add(one));
    }
    return this.#reached(starts, built, new Set(files));
  }

  nearest(tests, changed, first = new Set()) {
    const [near, stems] = [new Map(), new Set(changed.map(stemOf))];
    let edge = changed.filter((file) => this.#facts.has(file));
    for (let far = 0; edge.length > 0; far += 1) {
      for (const file of edge) near.set(file, far);
      edge = [...new Set(edge.flatMap((file) => this.#importers.get(file) ?? []))].filter((file) => !near.has(file));
    }
    const far = new Map(tests.map((test) => [test, first.has(test) ? -2 : stems.has(stemOf(test)) ? -1 : (near.get(test) ?? Infinity)]));
    return new Map([...far].sort(([, one], [, other]) => (one === other ? 0 : one - other)));
  }

  get state() {
    return new Map([...this.#facts].map(([file, { hash }]) => [file, hash.slice(0, 10)]));
  }

  callers(files) {
    const found = new Set();
    for (const waiting = [...files]; waiting.length > 0; ) {
      const file = waiting.pop();
      for (const importer of this.#importers.get(file) ?? []) {
        if (found.has(importer)) continue;
        found.add(importer);
        if (this.#facts.get(importer).passes.has(file)) waiting.push(importer);
      }
    }
    return [...found].filter((file) => !files.includes(file));
  }

  waits(tests) {
    const met = new Set(tests);
    for (const file of met) for (const link of this.#facts.get(file)?.links ?? []) if (link.startsWith('test/')) met.add(link);
    return [...met].flatMap((file) => (this.#facts.get(file)?.waits ?? []).map((wait) => ({ file, ...wait })));
  }

  importersIn(folder, files) {
    const found = new Set(files);
    for (const file of found) for (const importer of this.#importers.get(file) ?? []) if (importer.startsWith(folder)) found.add(importer);
    return this.all.filter((test) => found.has(test));
  }

  #shownBy(names) {
    return new Set([...new Set(names.join(' ').match(/\w+/g))].flatMap((word) => this.#homes.get(word) ?? []));
  }

  async #startsOf(file, changes, built) {
    const knowing = this.#reading((reads) => reads.some((path) => isUnder(file, path)));
    const readers = [...knowing, ...this.#reading((reads, one) => reads.length === 0 && isTest(one))];
    const users = this.#usersOfPackage(file);
    if (users) return [...readers, ...users];
    if (file.endsWith('.dart')) return this.#startsOfDart(file, changes, readers);
    if (file === 'dart_test.yaml') return undefined;
    if (file === 'pubspec.yaml') return this.#startsOfPubspec(changes, readers);
    if (file === 'pubspec.lock') return [...readers, ...this.#importing(changedPackages((await changes.before(file)) ?? '', readText(this.#root, file)))];
    if (FAILURE.test(file)) return [];
    if (file.startsWith('test/')) return [...(knowing.length > 0 ? knowing : this.#besideOf(file, built)), ...this.#askingFor(file)];
    const before = await changes.before(file);
    const texts = file.endsWith('.json') || file.endsWith('.arb') ? changedTexts(before, readText(this.#root, file)) : undefined;
    const told = texts ? [...this.#mentioning(texts), ...this.#putTogether(texts)] : [];
    if (texts && isOfOneLanguage(file) && !this.#isNamed(file)) return [...readers.filter(isTest), ...told];
    const asset = file.replace(VARIANT, '/');
    const isBundled = bundledIn(readText(this.#root, 'pubspec.yaml')).some((path) => path === asset || path === `${posix.dirname(asset)}/`);
    const found = [...told, ...(isBundled ? this.#usersOf(asset) : [])];
    return isBundled && found.length === 0 && before !== undefined ? undefined : [...readers, ...found];
  }

  #askingFor(file) {
    const asking = this.#reading((reads, one) => reads.length === 0 && (isTest(one) || !file.endsWith('.png')));
    const stem = new RegExp(`(?<![\\w-])${wordly([posix.basename(file).replace(/\.\w+$/, '')])}(?![\\w-]|\\.dart)`);
    const naming = file.endsWith('.png') ? [] : [...this.#facts.keys()].filter((one) => one.startsWith('test/') && stem.test(this.#textOf(one)));
    return naming.length > 0 ? [...naming, ...asking.filter(isTest)] : asking;
  }

  #reading(isSo) {
    return [...this.#facts].filter(([file, { reads }]) => reads && isSo(reads, file)).map(([file]) => file);
  }

  #isNamed(asset) {
    return [...this.#facts.keys()].some((file) => file.startsWith('lib/') && this.#textOf(file).includes(asset));
  }

  #usersOfPackage(file) {
    this.#packages ??= packagesOf(this.#root).filter(({ isOwn, folder }) => isOwn && folder !== this.#root).map(({ name, folder }) => ({ name, folder, path: slashed(relative(this.#root, folder)) }));
    const owner = this.#packages.find(({ path }) => path && isUnder(file, path));
    if (!owner) return undefined;
    if (NOT_USED.test(file.slice(owner.path.length + 1))) return [];
    const names = new Set([owner.name]);
    for (const name of names) for (const one of this.#packages) if (new RegExp(`^\\s+${name}:`, 'm').test(readText(one.folder, 'pubspec.yaml'))) names.add(one.name);
    const byName = new RegExp(`packages/(?:${wordly(names)})/|\\bpackage:\\s*['"](?:${wordly(names)})['"]`);
    return [...this.#importing([...names]), ...[...this.#facts.keys()].filter((one) => byName.test(this.#textOf(one)))];
  }

  #besideOf(file, built) {
    const told = file.replace(/_cases\.txt$/, '_test.dart');
    if (told !== file && this.#facts.has(told)) return [told];
    const folders = [posix.dirname(file), posix.dirname(posix.dirname(file))];
    const near = this.all.filter((test) => folders.includes(posix.dirname(test)));
    if (!file.endsWith('.png')) return near;
    const records = built?.records ?? {};
    const own = Object.entries(records).filter(([test, { pictures }]) => this.#facts.has(test) && pictures?.includes(file)).map(([test]) => test);
    return own.length > 0 ? own : this.all.filter((test) => !records[test] && (near.includes(test) || this.isAny('comparesPictures', test)));
  }

  async #startsOfDart(file, changes, readers) {
    if (!/^(?:lib|test)\//.test(file) && !this.#facts.has(file)) return readers;
    const text = readText(this.#root, file);
    const names = constantsIn(text).isList ? changedConstants((await changes.before(file)) ?? '', text) : undefined;
    return names ? [...readers, ...this.#mentioning(names, file)] : [...readers, file];
  }

  async #startsOfPubspec(changes, readers) {
    const before = await changes.before('pubspec.yaml');
    if (before === undefined) return undefined;
    const { gone, fresh } = linesApart(before, readText(this.#root, 'pubspec.yaml'));
    const isAsset = (line) => bundledIn(line).length > 0 && !FONT_LINE.test(line);
    const users = gone.filter(isAsset).map((line) => this.#usersOfAll(bundledIn(line)[0]));
    const names = [...gone, ...fresh].filter((line) => !PLAIN_LINE.test(line) && !isAsset(line)).map((line) => DEPENDENCY.exec(line)?.[1]);
    return names.every(Boolean) && users.every((some) => some.length > 0) ? [...readers, ...this.#importing(names), ...users.flat()] : undefined;
  }

  #importing(names) {
    return [...this.#facts].filter(([, { packages }]) => names.some((name) => packages.has(name))).map(([file]) => file);
  }

  #mentioning(names, home) {
    const [told, found] = [new Set(names), new Set()];
    for (let words = [...told]; words.length > 0; ) {
      const mention = new RegExp(`\\.(?:${wordly(words.map((word) => word.replaceAll('.', '_')))})\\b|['"](?:${wordly(words)})['"]|\\b(?:${wordly(words.filter((word) => word.endsWith('.values')).concat(NOTHING))})\\b`);
      words = this.#namesFor(mention, found, home, words).filter((name) => !told.has(name));
      words.forEach((name) => told.add(name));
    }
    return [...found];
  }

  #putTogether(keys) {
    return [...this.#facts.keys()].filter((file) => formsOfKeys(this.#textOf(file)).some((form) => keys.some((key) => form.test(key))));
  }

  #usersOfAll(asset) {
    const files = asset.endsWith('/') ? filesUnder(join(this.#root, asset)).map((file) => slashed(relative(this.#root, file))) : [];
    return files.length > 0 && files.length <= MOST_ASSETS ? files.flatMap((file) => this.#usersOf(file)) : this.#usersOf(asset);
  }

  #usersOf(asset) {
    const [found, names, folders] = [new Set(), new Set(), new Set()];
    for (const file of this.#facts.keys()) {
      const { known, words, entries, getters, body } = this.#constantsOf(file);
      for (const [name, value] of [...known, ...getters]) {
        if (namesAsset(value, words, asset)) [name, entries.get(name)].filter(Boolean).forEach((one) => names.add(one));
        else if (isFolderOf(value, words, asset)) folders.add(name);
      }
      if (namesAsset(body, words, asset)) found.add(file);
    }
    const byFolder = new RegExp(`\\.(?:${wordly([...folders, NOTHING])})\\b`);
    for (const file of this.#facts.keys()) if (byFolder.test(codeOf(this.#textOf(file)))) found.add(file);
    return [...found, ...this.#mentioning(names)];
  }

  #namesFor(mention, found, home, words = []) {
    return [...this.#facts.keys()].flatMap((file) => {
      const { known, entries, code, rest } = this.#constantsOf(file);
      const own = words.filter((word) => known.has(word));
      if (own.length === 0 && !mention.test(this.#textOf(file))) return [];
      const bare = new RegExp(`(?<![.\\w])(?:${wordly(own.concat(NOTHING))})\\b`);
      if (file !== home && (mention.test(rest) || bare.test(code))) found.add(file);
      const names = [...known].filter(([, value]) => mention.test(value) || bare.test(codeOf(value))).map(([name]) => name);
      return names.flatMap((name) => (entries.has(name) ? [name, entries.get(name)] : [name]));
    });
  }

  #constantsOf(file) {
    if (!this.#constants.has(file)) this.#constants.set(file, constantsIn(this.#textOf(file), GENERATED.test(file)));
    return this.#constants.get(file);
  }

  #textOf(file) {
    if (!this.#texts.has(file)) this.#texts.set(file, readText(this.#root, file));
    return this.#texts.get(file);
  }

  #reached(starts, { records = {}, changedSince = () => new Set() } = {}, changed = new Set()) {
    const seen = new Map();
    const known = new Set();
    const { state } = this;
    const others = new Map();
    for (const [test, { names = [], run }] of Object.entries(records)) {
      if (!this.#facts.has(test)) continue;
      const shown = this.#shownBy(names);
      if (!others.has(run)) others.set(run, [...changedSince(run, state)].filter((file) => !changed.has(file)));
      const later = others.get(run);
      const closure = later.length > 0 ? this.#closureOf([test, ...shown], (file) => !this.#isWire(file)) : new Set();
      if (!later.some((file) => closure.has(file) || posix.basename(file) === CONFIG)) known.add(test);
      for (const file of shown) seen.set(file, (seen.get(file) ?? new Set()).add(test));
    }
    const found = this.#walk(starts, seen);
    for (const test of this.#from(starts, undefined, () => false)) if (!known.has(test)) found.add(test);
    return this.all.filter((test) => found.has(test));
  }

  #walk(starts, seen) {
    const isWire = (file) => this.#isWire(file);
    const [wires, loose] = [new Set([...starts].filter(isWire)), new Map()];
    const found = this.#from(new Set([...starts].filter((file) => !wires.has(file))), seen, isWire, loose);
    for (const [file, homes] of loose) {
      if (homes.length > 0 && this.#from(new Set(homes), seen, isWire).size > 0) continue;
      this.#importers.get(file).filter(isWire).forEach((importer) => wires.add(importer));
    }
    for (const test of wires.size > 0 ? this.#from(wires, seen, () => false) : []) found.add(test);
    return found;
  }

  #from(starts, seen, isWire, loose) {
    const [met, found] = [new Set(), new Set()];
    for (let edge = [...starts]; edge.length > 0; ) {
      const next = [];
      for (const file of edge) {
        if (met.has(file)) continue;
        met.add(file);
        if (isTest(file)) found.add(file);
        if (posix.basename(file) === CONFIG) this.all.filter((test) => test.startsWith(`${posix.dirname(file)}/`)).forEach((test) => found.add(test));
        seen?.get(file)?.forEach((test) => found.add(test));
        const isShown = seen && this.#facts.get(file)?.isShown;
        if (!starts.has(file) && (isShown || isWire(file))) continue;
        const importers = this.#importers.get(file) ?? [];
        next.push(...importers.filter((importer) => !isShown || isTest(importer)));
        const isOnlyWired = importers.length > 0 && importers.every((importer) => this.#isWire(importer) || isTest(importer));
        if (!seen || !isOnlyWired) continue;
        const homes = (this.#facts.get(file)?.supers ?? []).flatMap((name) => this.#homes.get(name) ?? []);
        next.push(...homes);
        if (!isShown) loose?.set(file, homes);
      }
      edge = next;
    }
    return found;
  }

  #isWire(file) {
    return file.startsWith('lib/') && (WIRES.test(file) || (this.#facts.get(file)?.links.length ?? 0) > MANY);
  }
}

function isUnder(file, path) {
  const start = path.split('$')[0];
  return file === path || file.startsWith(`${path}/`) || (start !== path && start.length > 3 && file.startsWith(start));
}
