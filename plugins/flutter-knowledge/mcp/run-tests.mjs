#!/usr/bin/env node

import { basename, relative, resolve, sep } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { clearRecord, flutterCall, packageName, projectRoot, readRecord, writeRecord } from './project.mjs';
import { Refusal } from './refusal.mjs';
import { done, endWithAll, overload } from './shell.mjs';
import { ago } from './snapshot.mjs';
import { SCHEME } from './test-compiler.mjs';
import { TestEngine } from './test-engine.mjs';
import { Changes, TestFiles } from './test-files.mjs';
import { TestPasses } from './test-passes.mjs';
import { lineReport, partReport, plainReport, testReport } from './test-report.mjs';
import { endTurn, inTurn } from './turns.mjs';

const LATE = 30 * 60000;
const QUIET = ['--reporter', 'failures-only'];
const UNKNOWN_OPTION = 64;
const NONE_RAN = 79;
const LOOKS_EVERY = 500;
const NOTES_EVERY = 5000;
const STANDS_STILL = 20 * 60000;
const STOPPED = { isGood: false, isStopped: true, text: 'This run was stopped.' };
const STOPPED_RUN = { isStopped: true, results: [] };
const WORTH_TELLING = 10000;
const WORTH_PARTING = 25000;
const WORTH_AN_ANSWER = 20000;
const NEAR = 6000;
const MOST_NEAR = 16;
const FARTHEST = 3;
const MOST_SLOWED = 3;
const HOLDS = 15 * 60000;
const TELLS_LINE_AFTER = 4000;
const MOST_SAID = 4000;
const MOST_NAMED = 6;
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

const isSound = ({ all, ended, faults }) => !ended && !faults && all.every((one) => !one.errors && !one.broken);

function leftBy(run, { key, state }) {
  if (!run) return [];
  if (!run.notes || run.isTold || run.key === key) return run.after;
  if (run.isOver) return [...run.after, `The run that went on by itself had already ended${run.state === state ? '' : ', with the code as it was then'}: ${(run.found?.text ?? run.error.message).slice(0, MOST_SAID)}`];
  const failed = [...run.results.values()].filter(({ all, faults }) => faults || all.some((one) => one.errors)).map(({ file }) => `\`${file}\``);
  const names = [...failed.slice(0, MOST_NAMED), ...(failed.length > MOST_NAMED ? [`${failed.length - MOST_NAMED} more`] : [])].join(', ');
  return [...run.after, `The run that was going on by itself was stopped for this one, after ${run.results.size} of ${run.count} test files${names && `, of which failed: ${names}`}. Send its call again for the rest.`];
}

function later() {
  const made = {};
  made.promise = new Promise((resolve) => (made.resolve = resolve));
  return made;
}

class OpenRun {
  begun = Date.now();
  over = later();
  news = later();
  results = new Map();
  stage = 'looks for the tests';
  count = 0;
  looks = 0;
  waiting = 0;
  still = 0;
  after = [];

  constructor(key, state) {
    this.key = key;
    this.state = state;
  }

  hear({ stage, file, all, ended, isPart }) {
    this.still = 0;
    if (stage) this.stage = stage;
    if (!file) return;
    this.runsSince ??= Date.now();
    const before = isPart ? this.results.get(file) : undefined;
    this.results.set(file, { file, all: [...(before?.all ?? []), ...all], ended: before?.ended || ended, isPart });
  }

  end(found) {
    Object.assign(this, { found, isOver: true });
    this.over.resolve();
  }

  fail(error) {
    Object.assign(this, { error, isOver: true });
    this.over.resolve();
  }
}

export class TestRuns {
  #root;
  #session;
  #engine;
  #open;
  #asking = Promise.resolve();
  #passes = new TestPasses();
  #failed = new Set();
  #toldWait = false;
  #plain;

  constructor(root, session) {
    this.#root = root;
    this.#session = session;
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
    return named || !reached ? found : { ...found, isOwnChoice: true, whose: changes.isCommitted ? 'your last commit' : 'your changes' };
  }

  async run(what = {}, { isCancelled = () => false, waits = [Infinity], onLine = () => {} } = {}) {
    const asked = this.#asking.then(() => this.#openFor(what, isCancelled));
    this.#asking = asked.catch(() => {});
    const run = await asked;
    try {
      const found = await this.#answer(run, isCancelled, waits, onLine);
      return found.isStopped || run.after.length === 0 ? found : { ...found, text: [found.text, ...run.after.splice(0)].join('\n') };
    } catch (error) {
      throw Object.assign(error, { message: [error.message, ...run.after.splice(0)].join('\n') });
    }
  }

  async stop() {
    const run = this.#open;
    if (!run || run.isTold) return 'No `run_tests` goes on here.';
    const told = run.isOver ? leftBy(run, { state: run.state }) : [`The run was stopped after ${run.results.size} of ${run.count} test files.`, ...run.after];
    run.after = [];
    await this.#end(run);
    return told.join('\n');
  }

  get #turnKey() {
    return `tests ${process.pid} ${this.#root}`;
  }

  #isWaitedFor() {
    return this.#open?.waiting > 0 && !this.#open.isOver;
  }

  async #openFor(what, isCancelled) {
    const key = JSON.stringify([what.tests ?? [], what.all === true, what.name ?? '', what.pictures ?? 'check']);
    for (;;) {
      const seen = await new Changes(this.#root).snapshot();
      const open = this.#open;
      if (open && !open.isTold && !open.isStopped && !open.error && open.key === key && open.state === seen.state) {
        open.isUrgent ||= what.now === true;
        return open;
      }
      const run = new OpenRun(key, seen.state);
      const choice = await this.#choose(what, seen);
      if (isCancelled()) choice.found = STOPPED;
      if (choice.found || choice.known.size === choice.chosen.length) {
        if (open?.isOver && choice.found !== STOPPED) {
          run.after = leftBy(open, run);
          await this.#end(open);
        }
        this.#start(run, choice);
        return run;
      }
      if (!this.#isWaitedFor()) return this.#takeOver(run, choice, what);
      while (this.#isWaitedFor()) await Promise.race([this.#open.over.promise, sleep(LOOKS_EVERY)]);
    }
  }

  async #choose({ name, pictures = 'check', ...which }, seen) {
    const takes = pictures === 'take';
    const { whose, ...found } = await this.chosen(which);
    const [count, total] = [found.chosen.length, found.files.all.length];
    if (count === 0) return { found: { isGood: true, isKnown: true, chosen: 0, total, text: `No test reaches ${whose}. \`all\` runs the ${total} test files there are.` } };
    const state = name || takes || !seen.isInGit ? undefined : seen.state;
    const last = readRecord(this.#root, 'tests');
    if (state && last.state === state && Date.now() - last.at < HOLDS && found.chosen.every((test) => last.passed.includes(test))) {
      return { found: { isGood: true, isKnown: true, chosen: count, total, text: `${last.said.replace(/(?<=\bs\.) These are what .*/, '')} That was ${ago(last.at)}, and nothing has changed since, so nothing ran again.` } };
    }
    const about = whose && count < total ? ` These are what ${whose} can touch, of ${total} files; \`all\` runs every one, once before you are done.` : '';
    const choice = { ...found, name, takes, seen, state, total, about };
    return { ...choice, known: await this.#knownOf(choice) };
  }

  async #knownOf({ name, takes, chosen, seen, files, changes, isOwnChoice }) {
    return !name && !takes ? this.#passes.holding(chosen, seen, { files, changes, built: this.#runs()?.built, isExact: !isOwnChoice }) : new Map();
  }

  async #takeOver(run, choice, { now }) {
    const before = this.#open;
    const hasLearned = before !== undefined && !before.isOver;
    run.after = leftBy(before, run);
    if (before) before.isReplaced = true;
    await this.#end(before);
    run.isUrgent = now === true;
    this.#open = run;
    const looks = setInterval(() => {
      run.still += LOOKS_EVERY;
      if (run.still >= STANDS_STILL && !this.#plain) this.#stop(Object.assign(run, { isStuck: true }));
    }, LOOKS_EVERY);
    this.#start(run, hasLearned ? { ...choice, known: await this.#knownOf(choice) } : choice).finally(() => {
      clearInterval(looks);
      if (!run.isReplaced) endTurn(this.#turnKey);
    });
    return run;
  }

  #start(run, choice) {
    return (choice.found ? Promise.resolve(choice.found) : this.#go(run, choice))
      .then((found) => this.#close(run, run.isStuck ? { isGood: false, text: `This run was ended, since nothing in it had moved for ${STANDS_STILL / 60000} minutes.${overload()} Send the call again.` } : run.isStopped ? STOPPED : found))
      .catch((error) => run.fail(error));
  }

  async #answer(run, isCancelled, waits, onLine) {
    const wait = waits[Math.min(run.looks, waits.length - 1)];
    const start = Date.now();
    const end = start + wait;
    run.looks += 1;
    run.waiting += 1;
    try {
      while (!run.isOver) {
        if (isCancelled()) {
          if (run.waiting === 1 && run === this.#open) await this.#end(run);
          return STOPPED;
        }
        if (wait === Infinity && run.line && !run.isLineTold) {
          run.isLineTold = true;
          onLine(run.line);
        }
        const hasNews = wait < Infinity && run.isFailing && !run.isNewsTold;
        if (wait < Infinity && run.line && !run.isLineTold && Date.now() - start > TELLS_LINE_AFTER) return this.#inLine(run);
        if (hasNews || Date.now() >= end) return run.line ? this.#inLine(run) : this.#partOf(run);
        const nearest = [run.over.promise, sleep(Math.min(LOOKS_EVERY, end - Date.now()))];
        await Promise.race(run.isNewsTold ? nearest : [...nearest, run.news.promise]);
      }
    } finally {
      run.waiting -= 1;
    }
    run.isTold = true;
    this.#note(run);
    if (run.error) throw run.error;
    return run.found;
  }

  #inLine(run) {
    run.isLineTold = true;
    run.looks = 0;
    run.notes ??= setInterval(() => this.#note(run), NOTES_EVERY);
    this.#note(run);
    return { isGood: false, isPart: true, text: lineReport(run.line) };
  }

  #partOf(run) {
    run.isNewsTold = true;
    run.notes ??= setInterval(() => this.#note(run), NOTES_EVERY);
    this.#note(run);
    const results = [...run.results.values()];
    return { isGood: false, isPart: true, text: partReport({ ...run.how, results, count: run.count, stage: run.stage, seconds: (Date.now() - run.begun) / 1000, left: this.#left(run), plain: run.plain, isFirst: run.isFailing && run.looks === 1 }) + overload() };
  }

  #left(run) {
    const weigh = (files) => (files.length > 0 ? (this.#engine?.lasts(files) ?? 0) : 0);
    const over = weigh([...run.results.keys()]);
    const rest = weigh((run.chosen ?? []).filter((file) => !run.results.has(file)));
    return over > 0 ? rest * Math.min(MOST_SLOWED, Math.max(1, (Date.now() - run.runsSince) / over)) : rest;
  }

  #note(run) {
    if (run.isTold || (!run.notes && !run.isOver)) return void (run.notes && this.#unnote(run));
    const facts = { pid: process.pid, session: this.#session, state: run.state, at: run.begun, done: run.results.size, count: run.count, isPlain: run.plain !== undefined };
    writeRecord(`${this.#root}\n${this.#session ?? ''}`, run.isOver ? { ...facts, isOver: true, isGood: run.found?.isGood === true, said: (run.found?.text ?? `It ended with an error of its own: ${run.error?.message}`).slice(0, MOST_SAID) } : facts, 'test run');
    if (run.isOver) clearInterval(run.notes);
  }

  #unnote(run) {
    clearInterval(run.notes);
    const key = `${this.#root}\n${this.#session ?? ''}`;
    if (readRecord(key, 'test run').pid === process.pid) clearRecord(key, 'test run');
  }

  #close(run, found) {
    if (!found.isStopped && !found.isKnown && !run.isStuck) writeRecord(this.#root, { at: Date.now(), isGood: found.isGood, said: (found.said ?? found.text.split('\n')[0]).slice(0, 200), ...found.proof }, 'tests');
    run.end(found);
    if (run.notes) this.#note(run);
  }

  #stop(run) {
    run.isStopped = true;
    this.#engine?.stop();
    endWithAll(this.#plain);
  }

  async #end(run) {
    if (!run) return;
    if (!run.isOver) {
      this.#stop(run);
      await run.over.promise;
    }
    run.isTold = true;
    if (run.notes) this.#unnote(run);
  }

  async #go(run, { name, takes, seen, files, changes, changed, expected, chosen, known, state, total, about }) {
    const built = this.#runs()?.built;
    const far = files.nearest(chosen.filter((test) => !known.has(test)), [...changed], this.#failed);
    const left = [...far.keys()];
    const how = { root: this.#root, package: packageName(this.#root), takes, changed, about, name, count: left.length, known: known.size > 0 && { count: known.size, at: Math.min(...known.values()) }, isTelling: left.some((test) => files.isAny('splits', test)) };
    Object.assign(run, { how, count: left.length, chosen: left });
    if (left.length > 0) await this.#turn(run, left);
    let made, plain;
    try {
      run.isTesting = left.length > 0 && !run.isStopped && this.#runs() !== undefined;
      made = left.length === 0 || run.isStopped ? { results: [], seconds: 0 } : run.isTesting ? await this.#fast(run, files, far, { name, takes, expected }) : { isBroken: true };
      plain = made.isBroken && !run.isStopped && (await this.#plainly(run, left.length < total ? left : [], { name, takes }));
    } finally {
      run.isTesting = false;
    }
    const now = await changes.snapshot();
    const ended = run.isStopped ? { results: [...run.results.values()].filter(({ isPart }) => !isPart) } : plain?.isGood ? { results: left.map((file) => ({ file, all: [] })) } : made;
    const touched = changes.touched(seen, now);
    if (!name && !takes) await this.#learn(ended, seen, now, { files, changes, built, touched });
    if (run.isStopped) return STOPPED;
    const report = plain ? plainReport({ ...how, ...plain }) : testReport({ ...how, ...made });
    const proof = report.isGood && state && state === now.state && touched.length === 0 ? { state, passed: chosen } : {};
    return { ...report, text: [report.text, ...this.#slowed(files, made)].join('\n'), chosen: chosen.length, total, plain, error: made.error, proof };
  }

  async #turn(run, files) {
    await inTurn({ key: this.#turnKey, kind: 'tests', what: `the tests of \`${basename(this.#root)}\``, lasts: this.#runs()?.lasts(files) ?? (files.length <= 2 ? 30000 : undefined) }, {
      isUrgent: () => run.isUrgent,
      isOver: () => run.isStopped,
      isHandedOn: () => run.isReplaced,
      onWait: (line) => {
        run.line = line;
        run.still = 0;
      },
    });
    run.line = undefined;
  }

  async #learn({ results = [], theirs, errors }, seen, now, { files, changes, built, touched }) {
    if (errors > 0) return;
    const sound = [...results.filter((one) => isSound(one) && !one.isSecond).map(({ file }) => file), ...(theirs?.isGood ? theirs.files : [])];
    const unsound = [...results.filter((one) => !isSound(one)).map(({ file }) => file), ...(theirs && !theirs.isGood ? theirs.files : [])];
    for (const file of sound) this.#failed.delete(file);
    for (const file of unsound) this.#failed.add(file);
    const since = await changes.since(seen, now);
    const meanwhile = { ...since, files: [...new Set([...since.files, ...touched])] };
    const reached = new Set(meanwhile.files.length > 0 ? await files.reaching(meanwhile.files, meanwhile, built) : []);
    this.#passes.forget([...unsound, ...results.filter(({ isSecond }) => isSecond).map(({ file }) => file)]);
    this.#passes.note(sound.filter((file) => !reached.has(file)), seen);
  }

  close() {
    if (this.#open && !this.#open.isOver) this.#stop(this.#open);
    if (this.#open?.notes) this.#unnote(this.#open);
    endWithAll(this.#plain);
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
    if (this.#open?.isTesting) return this.#engine;
    const canRun = TestEngine.canRun(this.#root);
    if (this.#engine && (!canRun || this.#engine.key !== TestEngine.keyOf(this.#root))) this.#closeEngine();
    if (!this.#engine && canRun) this.#engine = new TestEngine(this.#root);
    return this.#engine;
  }

  #parts(tests, far, isWhole) {
    if (isWhole || tests.length < 2 || far.get(tests[0]) > FARTHEST || this.#engine.lasts(tests) < WORTH_PARTING) return [tests];
    const [near, weights] = [new Set(), this.#engine.weights(tests)];
    let lasts = 0;
    for (const [index, test] of tests.entries()) {
      if (near.size === MOST_NEAR || far.get(test) > FARTHEST || (near.size > 0 && lasts + weights[index] > NEAR)) continue;
      near.add(test);
      lasts += weights[index];
    }
    return [[...near], tests.filter((test) => !near.has(test))];
  }

  async #fast(run, files, far, how) {
    const chosen = [...far.keys()];
    const [ours, empty, theirs] = [(test) => files.hasMain(test) && files.settingsOf(test), (test) => !files.hasMain(test), (test) => files.hasMain(test) && !files.settingsOf(test)].map((is) => chosen.filter(is));
    const more = { ...how, fontsOf: (test) => files.fontsOf(test), familiesOf: (test) => files.familiesOf(test), settingsOf: (test) => files.settingsOf(test), isAny: (what, test) => files.isAny(what, test), outside: files.outside, tell: (what) => run.hear(what) };
    const all = { results: [], compile: 0, seconds: 0, errors: 0 };
    for (const some of this.#parts(ours, far, how.takes)) {
      if (run.isStopped) return STOPPED_RUN;
      const go = async (part) => (part.length > 0 ? this.#engine.run(part, { ...more, isMore: all.results.length > 0 }).catch((error) => ({ isBroken: true, error })) : { results: [], seconds: 0 });
      let made = await go(some);
      if (made.errors > 0 && !made.isBroken) made = await this.#withoutBroken(files, some, go, made);
      if (!made.results || made.errors > 0 || made.isStopped) return made;
      const passed = made.results.filter(isSound);
      if (!how.name) this.#engine.learn(passed.map(({ file, all: told }) => [file, factsOf(this.#root, told)]), files.state);
      for (const one of made.results) run.results.set(one.file, one);
      all.results.push(...made.results);
      all.compile += made.compile ?? 0;
      all.seconds += made.seconds;
      if (made.results.some((one) => !isSound(one)) && this.#left(run) > WORTH_AN_ANSWER) {
        run.isFailing = true;
        run.news.resolve();
      }
    }
    all.results.push(...empty.map((file) => ({ file, faults: 'It has no `main`.', all: [] })));
    return theirs.length > 0 && !run.isStopped ? { ...all, theirs: { files: theirs, ...(await this.#plainly(run, theirs, how)) } } : all;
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

  async #plainly(run, files, { name, takes }, quiet = QUIET) {
    const call = ['test', '--no-pub', ...quiet, ...(takes ? ['--update-goldens'] : []), ...(name ? ['--plain-name', name] : []), ...files];
    const [command, args, options] = flutterCall(this.#root, call);
    const start = Date.now();
    run.plain = { count: files.length, since: start, said: '' };
    const told = await done(command, args, { ...options, timeout: LATE, started: (child) => child.stdout?.on('data', (some) => (run.plain.said += some)) && (this.#plain = child) }).then(
      (output) => ({ output, code: 0 }),
      ({ stdout = '', stderr = '', code, killed, message }) => ({ output: `${stdout}\n${stderr}`.trim() || message, code: Number(code) || 1, isLate: killed && Date.now() - start >= LATE }),
    );
    this.#plain = undefined;
    run.still = 0;
    if (told.code === UNKNOWN_OPTION && quiet.length > 0 && !run.isStopped) return this.#plainly(run, files, { name, takes }, []);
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
    const { isGood, isKnown, text, chosen, total, plain } = lists ? await runs.chosen({ tests: args, all }).then((found) => ({ isGood: true, text: found.chosen.join('\n') })) : await runs.run({ tests: args, all, name, pictures: takes ? 'take' : 'check' }, { onLine: (line) => process.stderr.write(`${line}\n`) });
    process.stdout.write(`${isJson ? JSON.stringify({ isGood, isKnown, text, chosen, total, plain }) : text}\n`);
    process.exitCode = isGood ? 0 : 1;
  } catch (error) {
    process.stderr.write(`${error.message}\n`);
    process.exitCode = 2;
  } finally {
    runs?.close();
  }
}
