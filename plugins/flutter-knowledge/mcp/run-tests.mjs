#!/usr/bin/env node

import { relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { flutterCall, packageName, projectRoot, readRecord, writeRecord } from './project.mjs';
import { Refusal } from './refusal.mjs';
import { done, endWithAll } from './shell.mjs';
import { ago } from './snapshot.mjs';
import { SCHEME } from './test-compiler.mjs';
import { TestEngine } from './test-engine.mjs';
import { Changes, TestFiles } from './test-files.mjs';
import { plainReport, testReport } from './test-report.mjs';

const LATE = 30 * 60000;
const QUIET = ['--reporter', 'failures-only'];
const UNKNOWN_OPTION = 64;
const NONE_RAN = 79;
const LOOKS_EVERY = 500;
const STOPPED = { isGood: false, isStopped: true, text: 'This run was stopped.' };
const WORTH_TELLING = 10000;
const HOLDS = 15 * 60000;
const OURS = /^(?:entry|runner)\.dart$|\/flutter_test-\w+\//;
const FAULT = new RegExp(`^(?:${SCHEME}:///)?(\\S+?\\.dart):\\d+:\\d+: Error: `);

function faultsIn(lines) {
  const faults = new Map();
  for (const line of lines) {
    const [, file] = FAULT.exec(line) ?? [];
    if (file && !faults.has(file)) faults.set(file, line.replace(`${SCHEME}:///`, ''));
  }
  return faults;
}

function factsOf(root, all) {
  const pictures = [...new Set(all.map(({ picture }) => picture).filter(Boolean))].map((picture) => relative(root, picture).split(sep).join('/'));
  return { names: [...new Set(all.flatMap(({ built = [] }) => built))], ...(pictures.length > 0 && { pictures }) };
}

export class TestRuns {
  #root;
  #engine;
  #last = Promise.resolve();
  #toldWait = false;
  #isStopped = false;
  #plain;

  constructor(root) {
    this.#root = root;
  }

  async changed() {
    return (await new Changes(this.#root).files()) ?? [];
  }

  async chosen({ tests = [], all = false }) {
    const files = new TestFiles(this.#root);
    if (files.all.length === 0) throw new Refusal('this project has no tests under `test/`.');
    const named = tests.length > 0 ? files.named(tests, this.#runs()?.built) : all ? files.all : undefined;
    const changes = new Changes(this.#root);
    const changed = await changes.files();
    const reached = changed && (await files.reaching(changed, changes, this.#runs()?.built));
    const found = { files, changes, changed: new Set(changed), expected: new Set(reached), chosen: named ?? reached ?? files.all };
    return named || !reached ? found : { ...found, whose: changes.isCommitted ? 'your last commit' : 'your changes' };
  }

  run(what = {}, isCancelled = () => false) {
    const run = this.#last.then(() => this.#watched(what, isCancelled)).then((found) => {
      if (!found.isStopped && !found.isKnown) writeRecord(this.#root, { at: Date.now(), isGood: found.isGood, said: found.text.split('\n')[0].slice(0, 200), ...found.proof }, 'tests');
      return found;
    });
    this.#last = run.catch(() => {});
    return run;
  }

  async #watched(what, isCancelled) {
    this.#isStopped = isCancelled();
    if (this.#isStopped) return STOPPED;
    const looks = setInterval(() => isCancelled() && this.#stop(), LOOKS_EVERY);
    try {
      const found = await this.#run(what);
      return this.#isStopped ? STOPPED : found;
    } finally {
      clearInterval(looks);
    }
  }

  #stop() {
    this.#isStopped = true;
    this.#engine?.stop();
    endWithAll(this.#plain);
  }

  async #run({ name, pictures = 'check', ...which }) {
    const takes = pictures === 'take';
    const { files, changes, changed, expected, chosen, whose } = await this.chosen(which);
    const total = files.all.length;
    if (chosen.length === 0) return { isGood: true, chosen: 0, total, text: `No test reaches ${whose}. \`all\` runs the ${total} test files there are.` };
    const state = name || takes ? undefined : await changes.state();
    const last = readRecord(this.#root, 'tests');
    if (state && last.state === state && Date.now() - last.at < HOLDS && chosen.every((test) => last.passed.includes(test))) {
      return { isGood: true, isKnown: true, chosen: chosen.length, total, text: `${last.said.replace(/(?<=\bs\.) These are what .*/, '')} That was ${ago(last.at)}, and nothing has changed since, so nothing ran again.` };
    }
    const about = whose && chosen.length < total ? ` These are what ${whose} can touch, of ${total} files; \`all\` runs every one, once before you are done.` : '';
    const how = { root: this.#root, package: packageName(this.#root), takes, changed, about, name, count: chosen.length, isTelling: chosen.some((test) => files.isAny('splits', test)) };
    const made = this.#runs() ? await this.#fast(files, chosen, { name, takes, expected }) : { isBroken: true };
    if (this.#isStopped) return STOPPED;
    const plain = made.isBroken && (await this.#plainly(chosen.length < total ? chosen : [], { name, takes }));
    const report = plain ? plainReport({ ...how, ...plain }) : testReport({ ...how, ...made });
    const proof = report.isGood && state && state === (await changes.state()) ? { state, passed: chosen } : {};
    return { ...report, text: [report.text, ...this.#slowed(files, made)].join('\n'), chosen: chosen.length, total, plain, error: made.error, proof };
  }

  close() {
    this.#stop();
    this.#closeEngine();
  }

  #closeEngine() {
    this.#engine?.close();
    this.#engine = undefined;
  }

  #slowed(files, { results = [] }) {
    if (this.#toldWait) return [];
    const [longest] = files.waits(results.map(({ file }) => file)).sort((one, other) => other.ms - one.ms);
    const pictures = longest && results.filter(({ file }) => files.waits([file]).some(({ file: helper, line }) => helper === longest.file && line === longest.line)).reduce((sum, { all }) => sum + new Set(all.map(({ picture }) => picture).filter(Boolean)).size, 0);
    if (!pictures || pictures * longest.ms < WORTH_TELLING) return [];
    this.#toldWait = true;
    return [`\`${longest.file}:${longest.line}\` waits ${longest.ms} ms for real before each picture, ${Math.round((pictures * longest.ms) / 1000)} s in all for these ${pictures}. \`pumpUntilLoaded\` of the \`golden-tests\` skill waits only while something loads.`];
  }

  #runs() {
    if (this.#engine && this.#engine.key !== TestEngine.keyOf(this.#root)) this.#closeEngine();
    if (!this.#engine && TestEngine.canRun(this.#root)) this.#engine = new TestEngine(this.#root);
    return this.#engine;
  }

  async #fast(files, chosen, how) {
    const [ours, empty, theirs] = [(test) => files.hasMain(test) && files.settingsOf(test), (test) => !files.hasMain(test), (test) => files.hasMain(test) && !files.settingsOf(test)].map((is) => chosen.filter(is));
    const more = { ...how, fontsOf: (test) => files.fontsOf(test), familiesOf: (test) => files.familiesOf(test), settingsOf: (test) => files.settingsOf(test), isAny: (what, test) => files.isAny(what, test), outside: files.outside };
    const run = async (some) => (some.length > 0 ? this.#engine.run(some, more).catch((error) => ({ isBroken: true, error })) : { results: [], seconds: 0 });
    let made = await run(ours);
    if (made.errors > 0 && !made.isBroken) made = await this.#withoutBroken(files, ours, run, made);
    if (!made.results || made.errors > 0 || made.isStopped) return made;
    const passed = made.results.filter(({ all, ended, faults }) => !ended && !faults && all.every((one) => !one.errors && !one.broken));
    if (!how.name) this.#engine.learn(passed.map(({ file, all }) => [file, factsOf(this.#root, all)]), files.state);
    made.results.push(...empty.map((file) => ({ file, faults: 'It has no `main`.', all: [] })));
    return theirs.length > 0 ? { ...made, theirs: { files: theirs, ...(await this.#plainly(theirs, how)) } } : made;
  }

  async #withoutBroken(files, chosen, run, made) {
    const faults = faultsIn(made.lines);
    const own = [...faults].find(([file]) => OURS.test(file));
    if (own) return { isBroken: true, error: new Error(`The runner of the tests does not compile here: ${own[1]}`) };
    const out = new Set([...faults.keys()].every((file) => file.startsWith('test/')) ? files.importersIn('test/', faults.keys()) : []);
    const left = chosen.filter((test) => !out.has(test));
    if (faults.size === 0 || left.length === chosen.length) return made;
    const rest = await run(left);
    if (!rest.results || rest.errors > 0) return made;
    const reason = (test) => [...faults].filter(([file]) => files.importersIn('test/', [file]).includes(test)).map(([, said]) => said).join('\n');
    return { ...rest, results: [...rest.results, ...[...out].filter((test) => chosen.includes(test)).map((file) => ({ file, faults: reason(file), all: [] }))], seconds: made.seconds + rest.seconds };
  }

  async #plainly(files, { name, takes }, quiet = QUIET) {
    const call = ['test', '--no-pub', ...quiet, ...(takes ? ['--update-goldens'] : []), ...(name ? ['--plain-name', name] : []), ...files];
    const [command, args, options] = flutterCall(this.#root, call);
    const start = Date.now();
    const told = await done(command, args, { ...options, timeout: LATE, started: (child) => (this.#plain = child) }).then(
      (output) => ({ output, code: 0 }),
      ({ stdout = '', stderr = '', code, message }) => ({ output: `${stdout}\n${stderr}`.trim() || message, code: Number(code) || 1 }),
    );
    if (told.code === UNKNOWN_OPTION && quiet.length > 0 && !this.#isStopped) return this.#plainly(files, { name, takes }, []);
    return { ...told, isGood: told.code === 0, isNone: Boolean(name) && told.code === NONE_RAN, call: ['flutter', ...call], seconds: (Date.now() - start) / 1000 };
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = process.argv.slice(2);
  const valued = (flag) => (args.includes(flag) ? args.splice(args.indexOf(flag), 2)[1] : undefined);
  const has = (flag) => args.includes(flag) && args.splice(args.indexOf(flag), 1).length > 0;
  const [folder, name] = [valued('--project') ?? '.', valued('--name')];
  const [all, takes, lists, isJson] = ['--all', '--take', '--list', '--json'].map(has);
  const root = projectRoot(resolve(folder));
  const runs = root && new TestRuns(root);
  for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP']) {
    process.on(signal, () => {
      runs?.close();
      process.exit(1);
    });
  }
  try {
    if (!root) throw new Refusal(`\`${folder}\` is no Flutter project.`);
    const { isGood, isKnown, text, chosen, total, plain } = lists ? await runs.chosen({ tests: args, all }).then((found) => ({ isGood: true, text: found.chosen.join('\n') })) : await runs.run({ tests: args, all, name, pictures: takes ? 'take' : 'check' });
    process.stdout.write(`${isJson ? JSON.stringify({ isGood, isKnown, text, chosen, total, plain }) : text}\n`);
    process.exitCode = isGood ? 0 : 1;
  } catch (error) {
    process.stderr.write(`${error.message}\n`);
    process.exitCode = 2;
  } finally {
    runs?.close();
  }
}
