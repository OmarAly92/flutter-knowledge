import { spawn } from 'node:child_process';
import { copyFileSync, cpSync, existsSync, mkdirSync, readFileSync, readdirSync, renameSync, rmSync, statSync, utimesSync, writeFileSync } from 'node:fs';
import { availableParallelism, constants, loadavg, setPriority, tmpdir } from 'node:os';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { digest, engineOf, filesUnder, hashOf, ownFolders } from './app-build.mjs';
import { hasRoom, isShortOfMemory, noteClosed, noteOpen } from './engines.mjs';
import { eachLine, flutterCall, isRunning, mainCheckout, packageConfig, packageName, readText } from './project.mjs';
import { done, endWithAll } from './shell.mjs';
import { canCompile, SCHEME, TestCompiler } from './test-compiler.mjs';
import { bundledBy } from './test-files.mjs';

const [RUNNER, PICTURES] = ['runner', 'known_pictures'].map((name) => fileURLToPath(new URL(`./tests/${name}.dart`, import.meta.url)));
const STORE = join(tmpdir(), 'flutter-knowledge-tests');
const MOST_STORES = 4;
const STALE = 3 * 24 * 60 * 60000;
const KIND = 'tests';
const SHAPE = 3;
const MARK = '@@fk ';
const BESIDE = 'build/picture_changes';
const STAYS_OPEN = 60000;
const SILENT = 120000;
const PREPARES_WITHIN = 30 * 60000;
const LARGE = 20;
const SHARE = 0.6;
const FULL = 700 * 1024 * 1024;
const MOST_ALONE = 20;
const MOST_RUNS = 30;
const WORTH_SPLITTING = 6000;
const USUAL_TIME = 1500;
const FEW_TIMES = 5;
const PART = 6000;
const MOST_PARTS = 3;
const BESIDES = 1000;
const CLASHES = /\berrno\b|FileSystemException|Address already in use/;
const UNKNOWN_FONTS = 'unknown';
const PLATFORM = { darwin: 'darwin-x64', win32: 'windows-x64' }[process.platform] ?? `linux-${process.arch}`;
const TESTER = `flutter_tester${process.platform === 'win32' ? '.exe' : ''}`;

const STOPPED = { isStopped: true, errors: 0, results: [], seconds: 0 };
const PLAIN_SETTINGS = /^\s*(?:#.*|tags:|[\w-]+:\s*(?:\{\s*\})?|concurrency:.*|platforms:\s*\[\s*vm\s*\])\s*$/gm;

const CHANGES = [
  ["import 'goldens.dart';", "import 'goldens.dart';\nimport 'known_pictures.dart';"],
  ['        final ByteData? bytes = await image.toByteData(format: ui.ImageByteFormat.png);\n', '        final String? verdict = await KnownPictures.judge(testNameUri, image, shown);\n        if (verdict != null) {\n          return verdict.isEmpty ? null : verdict;\n        }\n        final ByteData? bytes = await image.toByteData(format: ui.ImageByteFormat.png);\n'],
  ['          await goldenFileComparator.update(testNameUri, bytes.buffer.asUint8List());\n', '          await goldenFileComparator.update(testNameUri, bytes.buffer.asUint8List());\n          KnownPictures.learn(testNameUri, shown);\n'],
  ["            testNameUri,\n          );\n          return success ? null : 'does not match';", "            testNameUri,\n          );\n          if (success) {\n            KnownPictures.learn(testNameUri, shown);\n          }\n          return success ? null : 'does not match';"],
  ['    final TestWidgetsFlutterBinding binding = TestWidgetsFlutterBinding.instance;\n    return binding.runAsync<String?>(() async {', '    final Element? shown = item is Finder ? item.evaluate().single : null;\n    final TestWidgetsFlutterBinding binding = TestWidgetsFlutterBinding.instance;\n    return binding.runAsync<String?>(() async {'],
];

const PICTURES_SHAPE = digest(readFileSync(PICTURES));
const slashed = (path) => path.split(sep).join('/');
const isIn = (path) => !path.startsWith('..') && !/^[A-Za-z]:/.test(path);
const ownerOf = (name) => Number(/^run-(\d+)-/.exec(name)?.[1]);

function entriesIn(folder) {
  try {
    return readdirSync(folder).map((name) => ({ name, path: join(folder, name), at: statSync(join(folder, name), { throwIfNoEntry: false })?.mtimeMs ?? 0 }));
  } catch {
    return [];
  }
}

function sweep(store) {
  const remove = ({ path }) => rmSync(path, { recursive: true, force: true });
  entriesIn(store).filter(({ name, at }) => (ownerOf(name) ? !isRunning(ownerOf(name)) : /^(?:pictures|flutter_test)-/.test(name) && !name.endsWith(PICTURES_SHAPE) && Date.now() - at > STALE)).forEach(remove);
  const others = entriesIn(STORE).filter(({ path }) => path !== store).sort((one, other) => other.at - one.at);
  const unused = others.filter(({ at }, index) => index >= MOST_STORES - 1 || Date.now() - at > STALE);
  unused.filter(({ path }) => !entriesIn(path).some(({ name }) => ownerOf(name) && isRunning(ownerOf(name)))).forEach(remove);
}


function readJson(file, otherwise) {
  try {
    return JSON.parse(readFileSync(file, 'utf8'));
  } catch {
    return otherwise;
  }
}

function isDoubtful({ all, ended }, isExpected) {
  const pictures = new Set(all.filter(({ state }) => state === 'differs' || state === 'missing').map(({ picture }) => picture)).size;
  return ended || all.some(({ broken }) => broken) || (pictures > 0 && !isExpected) || all.filter(({ errors }) => errors).length > pictures;
}

function together(all) {
  const now = all.filter(({ late }) => late === undefined);
  for (const { late, errors } of all.filter((one) => one.late !== undefined)) {
    const at = now.findLastIndex(({ test }) => test === late);
    if (at < 0) now.push({ test: late, ms: 0, errors, prints: [], isLate: true });
    else now[at] = { ...now[at], isLate: now[at].isLate ?? !now[at].errors, errors: [...(now[at].errors ?? []), ...errors], prints: now[at].prints ?? [] };
  }
  return now;
}

const isClean = ({ all, ended }) => !ended && all.every(({ broken, errors }) => !broken && !errors);

const sumOf = (tests) => tests.reduce((sum, [, ms]) => sum + ms, 0);

function split(tests, count) {
  const parts = Array.from({ length: count }, (_, index) => ({ names: [], ms: index === 0 ? BESIDES : 0 }));
  for (const [name, ms] of [...tests].sort((one, two) => two[1] - one[1])) {
    const least = parts.reduce((one, two) => (two.ms < one.ms ? two : one));
    least.names.push(name);
    least.ms += ms;
  }
  return parts.slice(1).map(({ names }) => names);
}

function joined(results) {
  const files = new Map();
  for (const one of results) files.set(one.job.file, [...(files.get(one.job.file) ?? []), one]);
  return [...files.values()].map((parts) => {
    if (parts.length === 1) return parts[0];
    const [tests, others, sayings] = [[], [], []];
    for (const { all } of parts.sort((one, two) => Boolean(one.job.only) - Boolean(two.job.only))) {
      const before = new Set(tests.map(({ test }) => test));
      const said = all.filter((one) => one.said !== undefined);
      if (!sayings.some((some) => JSON.stringify(some) === JSON.stringify(said))) sayings.push(said);
      for (const one of all.filter(({ said: line }) => line === undefined)) {
        if (one.test === undefined) others.push(one);
        else if (!before.has(one.test)) tests.push(one);
        else if (one.errors && !tests.some(({ test, errors }) => test === one.test && errors)) tests[tests.findIndex(({ test }) => test === one.test)] = one;
      }
    }
    const { only, except, ...job } = parts[0].job;
    const all = [...tests.sort((one, two) => one.at - two.at), ...others, ...sayings.flat()];
    return { ...parts[0], job: { ...job, isSplit: true }, all, ended: parts.some(({ ended }) => ended), took: parts.reduce((sum, { took }) => sum + took, 0) };
  });
}

const isClash = ({ job, all }) => job.isSplit === true && all.some(({ errors = [] }) => errors.some(({ error }) => CLASHES.test(error)));

const loadOfCore = () => loadavg()[0] / availableParallelism();

function workersFor(jobs, isShort) {
  const load = loadOfCore();
  const room = load > 4 ? 0.3 : load > 2 ? 0.45 : SHARE;
  return Math.min(jobs, isShort ? 2 : Math.max(2, Math.round(availableParallelism() * room)));
}

function goLater(pid) {
  try {
    setPriority(pid, constants.priority.PRIORITY_BELOW_NORMAL);
  } catch {}
}

class Worker {
  #child;
  #told;
  #silence;

  constructor(command, args, options, isLater) {
    this.#child = spawn(command, args, { ...options, stdio: ['pipe', 'pipe', 'ignore'] });
    this.#child.stdin.on('error', () => {});
    this.#child.on('error', () => this.#end()).on('exit', () => this.#end());
    if (isLater) goLater(this.#child.pid);
    eachLine(this.#child.stdout, (line) => this.#hear(line));
  }

  take(job) {
    return new Promise((ready) => {
      this.#told = { all: [], ready };
      this.#listen();
      this.#child.stdin.write(`${JSON.stringify(job)}\n`);
    });
  }

  close() {
    clearTimeout(this.#silence);
    this.#child.kill();
  }

  #listen() {
    clearTimeout(this.#silence);
    this.#silence = setTimeout(() => this.close(), loadOfCore() > 4 ? 3 * SILENT : SILENT);
  }

  #hear(line) {
    const start = line.indexOf(MARK);
    if (start < 0 || !this.#told) return;
    this.#listen();
    const one = JSON.parse(line.slice(start + MARK.length));
    if (!one.over) return void this.#told.all.push(one);
    this.isFull = one.memory > FULL;
    this.#finish({});
  }

  #end() {
    this.isGone = true;
    this.#finish({ ended: true });
  }

  #finish(how) {
    clearTimeout(this.#silence);
    const { all, ready } = this.#told ?? {};
    this.#told = undefined;
    ready?.({ all: together(all ?? []), ...how });
  }
}

export class TestEngine {
  #root;
  #cache;
  #store;
  #own;
  #compiler;
  #config;
  #stamps = new Map();
  #idle;
  #workers = new Set();
  #preparing;
  #isCompiling = false;
  #isStopped = false;

  constructor(root) {
    this.#root = resolve(root);
    this.#cache = join(fileURLToPath(packageConfig(root)?.flutterRoot ?? 'file:///'), 'bin/cache');
    this.#config = packageConfig(root).file;
    this.key = TestEngine.keyOf(root);
    const versions = readFileSync(this.#config, 'utf8').replaceAll(pathToFileURL(this.#root).href, '');
    const place = slashed(relative(mainCheckout(root) ?? root, root));
    this.#store = join(STORE, digest([SHAPE, resolve(mainCheckout(root) ?? root), place.startsWith('..') ? '' : place, engineOf(root), digest(versions)].join('\n')));
    this.#own = join(this.#store, `run-${process.pid}-${digest(this.#root)}`);
  }

  static keyOf(root) {
    const { file } = packageConfig(root) ?? {};
    return file && `${hashOf(file)} ${engineOf(root)}`;
  }

  static canRun(root) {
    const cache = join(fileURLToPath(packageConfig(root)?.flutterRoot ?? 'file:///'), 'bin/cache');
    const settings = readText(root, 'dart_test.yaml').replace(PLAIN_SETTINGS, '').trim();
    return settings === '' && canCompile(cache) && existsSync(join(cache, 'artifacts/engine', PLATFORM, TESTER));
  }

  async run(files, how = {}) {
    this.#isStopped = false;
    try {
      return await this.#run(files, how);
    } finally {
      for (const worker of this.#workers) this.#end(worker);
      await this.#rest();
    }
  }

  stop() {
    this.#isStopped = true;
    endWithAll(this.#preparing);
    if (this.#isCompiling) this.#shut();
    for (const worker of this.#workers) worker.close();
  }

  async #run(files, { name, takes = false, expected = new Set(), fontsOf = () => '', familiesOf = () => [], settingsOf = () => ({}), isAny = () => false, outside = [], isMore = false, tell = () => {} }) {
    clearTimeout(this.#idle);
    const start = Date.now();
    await this.#prepare(() => tell({ stage: 'bundles the assets' }));
    tell({ stage: 'compiles the tests' });
    this.#isCompiling = true;
    const made = this.#isStopped ? STOPPED : await this.#compile(files, outside).finally(() => (this.#isCompiling = false));
    if (this.#isStopped) return STOPPED;
    if (made.errors > 0) return { ...made, results: [], seconds: (Date.now() - start) / 1000 };
    const compiled = Date.now();
    tell({ stage: 'runs the first of them' });
    if (!isMore) rmSync(join(this.#root, BESIDE), { recursive: true, force: true });
    const known = this.#read('fonts.json');
    const own = files.map((file, index) => ({ file: index, name, takes, root: this.#root, fonts: known[file] ?? (fontsOf(file) ? undefined : 0), loads: fontsOf(file), ...(fontsOf(file) && { families: familiesOf(file) }), ...settingsOf(file), isOwn: isAny('tells', file) }));
    const jobs = name || takes ? own : await this.#split(own, files, (file) => isAny('splits', file));
    const share = (some, isAlone) => this.#share(made.file, some, files, isAlone, ({ job, all, ended }) => tell({ file: files[job.file], all, ended, isPart: Boolean(job.only || job.except) }));
    let results = joined(await share(jobs));
    const clashing = results.filter(isClash).map(({ job }) => job);
    if (clashing.length > 0) results = [...results.filter(({ job }) => !clashing.includes(job)), ...(await share(clashing))];
    const mixed = new Set(results.filter(({ isMixed }) => isMixed).map(({ job }) => job));
    if (mixed.size > 0) results = [...results.filter(({ job }) => !mixed.has(job)), ...(await share([...mixed], true))];
    const isSure = ({ job, all, ended }) => job.isOwn || (files.length === 1 && !ended && !all.some(({ broken }) => broken));
    const doubtful = takes ? [] : results.filter((one) => !isSure(one) && isDoubtful(one, expected.has(files[one.job.file]))).map(({ job }) => job);
    if (doubtful.length > 0) {
      const again = (await share(doubtful, doubtful.length <= MOST_ALONE)).filter(({ isMixed }) => !isMixed);
      results = results.map((one) => again.find(({ job }) => job === one.job) ?? one).map((one) => ({ ...one, isSecond: doubtful.includes(one.job) && isClean(one) }));
    }
    if (this.#isStopped) return STOPPED;
    results.sort((one, two) => one.job.file - two.job.file);
    const sure = results.filter(({ ended }) => !ended && !name);
    this.#keep('times.json', sure.map(({ job, took }) => [files[job.file], took]));
    this.#keep('fonts.json', sure.map(({ job, fonts }) => [files[job.file], fonts]));
    const lasting = sure.map(({ job, all }) => {
      const parts = jobs.filter(({ file, only }) => file === job.file && only).map(({ only }) => only);
      return [files[job.file], { times: all.filter(({ ms }) => ms > 0).map(({ test, ms }) => [test, ms]), parts, isWhole: clashing.includes(job) || this.#read('tests.json')[files[job.file]]?.isWhole }];
    });
    this.#keep('tests.json', lasting.filter(([, { times }]) => sumOf(times) >= WORTH_SPLITTING));
    return { results: results.map(({ job, ...rest }) => ({ file: files[job.file], ...rest })), compile: (compiled - start) / 1000, seconds: (Date.now() - start) / 1000 };
  }

  close() {
    clearTimeout(this.#idle);
    this.#shut();
    for (const worker of this.#workers) worker.close();
    this.#workers.clear();
    rmSync(this.#own, { recursive: true, force: true });
  }

  async #rest() {
    if (this.#compiler && ((await isShortOfMemory()) || !hasRoom(KIND))) this.#shut();
    if (!this.#compiler) return;
    noteOpen(KIND);
    this.#idle = setTimeout(() => this.#shut(), STAYS_OPEN);
    this.#idle.unref();
  }

  #shut() {
    this.#compiler?.close();
    this.#compiler = undefined;
    noteClosed(KIND);
  }

  async #prepare(begins) {
    if (!existsSync(this.#own)) sweep(this.#store);
    for (const folder of [this.#own, join(this.#store, `pictures-${PICTURES_SHAPE}`)]) mkdirSync(folder, { recursive: true, mode: 0o700 });
    utimesSync(this.#store, new Date(), new Date());
    const files = new Set(ownFolders(this.#root).flatMap(bundledBy));
    const state = digest([this.key, ...[...files].map((file) => `${relative(this.#root, file)} ${hashOf(file)}`)].join('\n'));
    const place = join(this.#root, 'build/unit_test_assets');
    const known = join(place, '.flutter-knowledge');
    if (existsSync(join(place, 'AssetManifest.bin')) && readJson(known, '') === state) return;
    const empty = join(this.#root, 'build/flutter_knowledge_assets_test.dart');
    mkdirSync(join(this.#root, 'build'), { recursive: true });
    writeFileSync(empty, "import 'package:flutter_test/flutter_test.dart';\nvoid main() => test('bundles the assets', () {});\n");
    const [command, args, options] = flutterCall(this.#root, ['test', '--no-pub', empty]);
    begins();
    try {
      await done(command, args, { ...options, timeout: PREPARES_WITHIN, started: (child) => (this.#preparing = child) });
    } finally {
      this.#preparing = undefined;
      rmSync(empty, { force: true });
    }
    writeFileSync(known, JSON.stringify(state));
  }

  #flutterTest() {
    const from = join(this.#cache, '../../packages/flutter_test');
    const to = join(this.#store, `flutter_test-${PICTURES_SHAPE}`);
    if (!existsSync(to)) {
      const making = `${this.#own}-flutter_test`;
      cpSync(join(from, 'lib'), join(making, 'lib'), { recursive: true });
      copyFileSync(join(from, 'pubspec.yaml'), join(making, 'pubspec.yaml'));
      copyFileSync(PICTURES, join(making, 'lib/src/known_pictures.dart'));
      const matchers = join(making, 'lib/src/_matchers_io.dart');
      const text = CHANGES.reduce((code, [old, next]) => (code.split(old).length === 2 ? code.replace(old, () => next) : ''), readFileSync(matchers, 'utf8'));
      if (text) writeFileSync(matchers, text);
      try {
        renameSync(making, to);
      } catch {
        rmSync(making, { recursive: true, force: true });
      }
    }
    return pathToFileURL(to).href;
  }

  #packages() {
    const test = this.#flutterTest();
    const { packages, ...rest } = readJson(this.#config, {});
    const base = pathToFileURL(`${dirname(this.#config)}/`).href;
    const own = pathToFileURL(`${this.#root}/`).href;
    const moved = packages.map((one) => {
      const place = new URL(one.rootUri.endsWith('/') ? one.rootUri : `${one.rootUri}/`, base).href;
      return { ...one, rootUri: one.name === 'flutter_test' ? test : place.startsWith(own) ? `${SCHEME}:///${place.slice(own.length)}` : place };
    });
    const file = join(this.#own, 'packages.json');
    writeFileSync(file, JSON.stringify({ ...rest, packages: moved }));
    return file;
  }

  #entry(files) {
    const configs = [...new Set(files.map((file) => this.#configOf(file)).filter(Boolean))];
    const uri = (file) => `${SCHEME}:///${file}`;
    const lines = [
      "import 'runner.dart';",
      ...configs.map((file, index) => `import '${uri(file)}' as c${index};`),
      ...files.map((file, index) => `import '${uri(file)}' as t${index};`),
      'final files = <TestFile>[',
      ...files.map((file, index) => {
        const config = configs.indexOf(this.#configOf(file));
        return `  ('${pathToFileURL(join(this.#root, file)).href}', () => ${config < 0 ? `t${index}.main()` : `c${config}.testExecutable(t${index}.main)`}),`;
      }),
      '];',
      'void main() => serve();',
      "@pragma('vm:entry-point')",
      'Future<void> unit() => runUnit(files);',
    ];
    const [entry, runner] = ['entry.dart', 'runner.dart'].map((name) => join(this.#own, name));
    writeFileSync(entry, `${lines.join('\n')}\n`);
    if (!existsSync(runner)) copyFileSync(RUNNER, runner);
  }

  #configOf(file) {
    for (let folder = file.split('/').slice(0, -1); folder.length > 0; folder = folder.slice(0, -1)) {
      const config = [...folder, 'flutter_test_config.dart'].join('/');
      if (existsSync(join(this.#root, config))) return config;
    }
    return undefined;
  }

  async #compile(files, outside) {
    this.#entry(files);
    const base = join(this.#store, 'base.dill');
    const { changed, stamps } = this.#changed(outside);
    if (!this.#compiler || this.#compiler.isGone) {
      const start = join(this.#own, 'start.dill');
      if (existsSync(base)) copyFileSync(base, start, constants.fs?.COPYFILE_FICLONE ?? 2);
      this.#compiler = new TestCompiler({
        cache: this.#cache, roots: [this.#root, this.#own], packages: this.#packages(), output: join(this.#own, 'out.dill'), start: existsSync(start) && start,
      });
    }
    const made = await this.#compiler.compile(`${SCHEME}:///entry.dart`, [`${SCHEME}:///entry.dart`, ...changed]);
    if (made.errors > 0) {
      if (!this.#compiler.hasCompiled) this.#shut();
      return made;
    }
    this.#stamps = stamps;
    const size = (file) => statSync(file, { throwIfNoEntry: false })?.size ?? 0;
    if (size(made.file) >= size(base)) {
      copyFileSync(made.file, `${this.#own}.dill`, 2);
      renameSync(`${this.#own}.dill`, base);
    }
    return made;
  }

  #changed(outside) {
    const stamps = new Map();
    const files = ownFolders(this.#root).flatMap((folder) => ['lib', 'test'].flatMap((place) => filesUnder(join(folder, place)))).filter((file) => file.endsWith('.dart'));
    for (const file of [...files, ...outside.map((one) => join(this.#root, one))]) stamps.set(file, hashOf(file));
    const names = new Set([...this.#stamps.keys(), ...stamps.keys()]);
    const changed = [...names].filter((file) => this.#stamps.get(file) !== stamps.get(file)).map((file) => {
      const own = slashed(relative(this.#root, file));
      return isIn(own) ? `${SCHEME}:///${own}` : pathToFileURL(file).href;
    });
    return { changed, stamps };
  }

  #worker(dill, isLater) {
    const engine = join(this.#cache, 'artifacts/engine', PLATFORM);
    const assets = join(this.#root, 'build/unit_test_assets');
    const args = [
      '--disable-vm-service', '--enable-checked-mode', '--verify-entry-points', '--enable-software-rendering', '--skia-deterministic-rendering', '--non-interactive', '--use-test-fonts', '--disable-asset-fonts',
      `--packages=${this.#config}`, `--flutter-assets-dir=${assets}`, dill,
    ];
    const env = { ...process.env, FK_PICTURES: join(this.#store, `pictures-${PICTURES_SHAPE}`), FK_BESIDE: join(this.#root, BESIDE), FLUTTER_TEST: 'true', APP_NAME: packageName(this.#root), UNIT_TEST_ASSETS: assets, FONTCONFIG_FILE: this.#fonts() };
    const worker = new Worker(join(engine, TESTER), args, { cwd: this.#root, env }, isLater);
    this.#workers.add(worker);
    return worker;
  }

  #end(worker) {
    worker.close();
    this.#workers.delete(worker);
  }

  #fonts() {
    const file = join(this.#own, 'fonts.conf');
    if (!existsSync(file)) writeFileSync(file, `<fontconfig>\n  <dir>${join(this.#cache, 'artifacts/material_fonts')}</dir>\n  <cachedir>/var/cache/fontconfig</cachedir>\n</fontconfig>\n`);
    return file;
  }

  lasts(files) {
    return this.weights(files).reduce((sum, weight) => sum + weight, 0);
  }

  weights(files) {
    const testers = workersFor(Infinity, false);
    return this.#weights(files).map((weight) => weight / testers);
  }

  #weights(files) {
    const times = this.#read('times.json');
    const known = Object.values(times).sort((one, other) => one - other);
    const usual = known.length < FEW_TIMES ? USUAL_TIME : known[Math.floor(known.length / 2)];
    return files.map((file) => times[file] ?? usual + (statSync(join(this.#root, file), { throwIfNoEntry: false })?.size ?? 0) / 10);
  }

  async #split(jobs, files, isSplit) {
    const known = this.#read('tests.json');
    const room = workersFor(Infinity, await isShortOfMemory());
    const each = Math.max(PART, this.#weights(files).reduce((sum, weight) => sum + weight, 0) / room);
    return jobs.flatMap((job) => {
      const { times = [], parts = [], isWhole } = (isSplit(files[job.file]) && known[files[job.file]]) || {};
      const count = Math.min(room, MOST_PARTS, times.length, Math.ceil(sumOf(times) / each));
      if (isWhole || count < 2) return [job];
      const names = new Set(times.map(([name]) => name));
      const others = parts.length === count - 1 && parts.flat().every((name) => names.has(name)) ? parts : split(times, count);
      return [{ ...job, except: others.flat() }, ...others.map((only) => ({ ...job, only }))];
    });
  }

  async #share(dill, jobs, files, isAlone, tell) {
    const weights = this.#weights(files);
    const weight = ({ file }) => weights[file];
    const waiting = [...jobs].sort((one, other) => weight(other) - weight(one));
    const results = [];
    const tally = new Map();
    const usually = (loads) => (tally.get(loads) ?? 0) >= 0;
    const fits = ({ loaded, isUsed }) => waiting.findIndex(({ fonts, loads, isOwn }) => !(isUsed && isOwn) && (!loaded || (loaded.fonts !== UNKNOWN_FONTS && loads === loaded.loads && (fonts === undefined ? usually(loads) : fonts === loaded.fonts))));
    const work = async () => {
      let worker;
      while (waiting.length > 0 && !this.#isStopped) {
        if (worker && (isAlone || worker.isGone || worker.isFull || fits(worker) < 0)) {
          this.#end(worker);
          worker = undefined;
        }
        worker ??= this.#worker(dill, jobs.length > LARGE);
        const [job] = waiting.splice(fits(worker), 1);
        worker.isUsed = true;
        const start = Date.now();
        const { all, ended } = await worker.take(job);
        const fonts = all.find((one) => one.fonts)?.fonts ?? 0;
        const isMixed = worker.loaded !== undefined && (fonts === 0 || fonts === UNKNOWN_FONTS || fonts !== worker.loaded.fonts || job.loads !== worker.loaded.loads);
        if (fonts !== 0) worker.loaded ??= { fonts, loads: job.loads };
        if (job.fonts === undefined) tally.set(job.loads, (tally.get(job.loads) ?? 0) + (fonts === 0 ? -1 : 1));
        results.push({ job, all, ended, fonts, isMixed, took: Date.now() - start });
        if (!this.#isStopped && !isMixed) tell({ job, all, ended });
      }
      if (worker) this.#end(worker);
    };
    await Promise.all(Array.from({ length: workersFor(jobs.length, await isShortOfMemory()) }, work));
    return results;
  }

  #read(name) {
    return readJson(join(this.#store, name), {});
  }

  get built() {
    const { files = [], runs = {} } = this.#read('runs.json');
    const later = new Map();
    const changedSince = (run, state) => {
      if (!later.has(run)) {
        const then = new Map(files.map((file, index) => [file, runs[run]?.[index] ?? '']));
        later.set(run, new Set([...state].filter(([file, hash]) => then.get(file) !== hash).map(([file]) => file)));
      }
      return later.get(run);
    };
    return { records: this.#read('built.json'), changedSince };
  }

  learn(entries, state) {
    if (entries.length === 0) return;
    const run = `${Date.now().toString(36)}-${process.pid}`;
    this.#keep('built.json', entries.map(([file, facts]) => [file, { ...facts, run }]));
    const { files = [], runs = {} } = this.#read('runs.json');
    const at = new Map(files.map((file, index) => [file, index]));
    for (const file of state.keys()) if (!at.has(file)) at.set(file, at.size);
    const hashes = Array.from({ length: at.size }, () => '');
    for (const [file, hash] of state) hashes[at.get(file)] = hash;
    const used = new Set(Object.values(this.#read('built.json')).map((one) => one.run));
    const kept = Object.entries(runs).filter(([id]) => used.has(id)).slice(1 - MOST_RUNS);
    this.#write('runs.json', { files: [...at.keys()], runs: { ...Object.fromEntries(kept), [run]: hashes } });
  }

  #keep(name, entries) {
    this.#write(name, { ...this.#read(name), ...Object.fromEntries(entries) });
  }

  #write(name, value) {
    const making = `${this.#own}.json`;
    writeFileSync(making, JSON.stringify(value));
    renameSync(making, join(this.#store, name));
  }
}
