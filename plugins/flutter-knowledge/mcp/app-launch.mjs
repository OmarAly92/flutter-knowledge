import { spawn } from 'node:child_process';
import { setTimeout as sleep } from 'node:timers/promises';
import { isLocked } from './android-phone.mjs';
import { afterBuild, bundleInputs, changedByBuild, codeIn, codeOf, compiledSince, dateAnew, differences, dropBuild, filesOfBuild, findBuild, isStored, leftOut, named, nativeInputs, needsBothArchitectures, onlyForThisMac, openFrom, preparedInputs, renewBuild, resolvePackages, stampsOf, storeBuild, useBuild, waitingApp } from './app-build.mjs';
import { TEST_DEVICE, allowAhead, canRenew, installMark, isMeant, isOpenedHere, leaveDevice, noteInstalled, onDevice, openDevice, pickDevice, removeApp, renewInstalled, runsHere } from './devices.mjs';
import { LAUNCHES, changedAfter, claim, datedApps, eachLine, flutterCall, packageName, packagesOf, readRecord, release, writeRecord } from './project.mjs';
import { Refusal } from './refusal.mjs';
import { endWithAll, overload } from './shell.mjs';
import { parseRun, runArgs } from './run-config.mjs';
import { inTurn } from './turns.mjs';
import { VmLine, isNear } from './vm-line.mjs';

const WAIT = 200000;
const STOP_WAIT = 10000;
const LOST_WAIT = 1500;
const RESTART_WAIT = 60000;
const CODE_LIMIT = 2000;
const LAST_LINES = 100;
const KEPT_LINES = 3000;
const SHOWN_LINES = 25;
const LOST_SHOWN = 5;
const LOST_LINES = 60;
const CRASH = /\b(?:crash|fatal|abort|exception|error|usage description|signal \d+)/i;
const BROKEN = /\.dart:\d+:\d+: Error: /;
const NOT_OPENED = /Activity class \S+ does not exist/;
const OTHER_ARCHITECTURE = 'x86_64';
const NO_FLUTTER = '`flutter` is not on the PATH of these tools. A `pub get` with the Flutter of this project, such as `fvm flutter pub get`, tells them where it is.';
const OPENS_WITHIN = 90000;
const COMPILES = /^Running (?:Xcode build|Gradle task)/;
const IN_KEYCHAIN = new Set(['flutter_secure_storage', 'firebase_auth']);
const STACK_LINES = 40;
const UNUSED = 60 * 60000;
const HELD = new Map();
const TELLS_LINE_AFTER = 4000;
const LOOKS_AGAIN = 500;
const LONGEST_BUILD = 20 * 60000;
const FOLDERS = new Set();
const LOG_MARK = /^(?:flutter: |[VDIWEF]\/flutter\s*\(\s*\d+\): )|(?:\u001b|\\\^\[)\[[\d;]*m/g;
const CHATTER = new RegExp(
  `^(?:${[
    '↳?',
    'Launching .* in debug mode\\.\\.\\.',
    'Xcode build done\\..*',
    'Failed to build iOS app',
    "(?:Error output from Xcode build|Xcode's output):",
    '\\*\\* BUILD FAILED \\*\\*',
    'Writing result bundle at path:|.*xcresult_bundle',
    'note: .*',
    'Target \\w+ failed: .*',
    'Failed to package .*',
    'Command PhaseScriptExecution failed .*',
    'Could not build the application .*',
    'Error launching application on .*',
    'FAILURE: Build failed with an exception\\.',
    '\\* Try:|> (?:Run with --|Get more help at ).*',
    'BUILD FAILED in .*',
    'Running Gradle task .*',
    'Error: Gradle task \\w+ failed with exit code \\d+',
    'App failed to start',
    '\\[IMPORTANT:flutter/.*',
    'Swift Package Manager is currently disabled.*',
    '#\\d+ .*',
    '<asynchronous suspension>',
  ].join('|')})$`,
);

const listed = (things) => things.join(', ').replace(/, (?=[^,]*$)/, ' and ');

const storing = new Set();

function untilStored(task) {
  const ended = task.finally(() => storing.delete(ended));
  storing.add(ended);
  return ended;
}

export const stored = (within) => Promise.race([Promise.all(storing), sleep(within)]);

export function closed(during, of = '') {
  return `The app${of} closed by itself${during ? ` during ${during}` : ''}. \`drive_app\` starts it again.`;
}

function eventIn(line) {
  if (!line.startsWith('[{')) return null;
  try {
    return JSON.parse(line)[0];
  } catch {
    return null;
  }
}

function shownArgs(args) {
  return args.length > 0 ? ` with \`${args.join(' ').replace(/(--dart-define[= ][\w-]+)=\S*/g, '$1')}\`` : '';
}

async function hasNoCode(uri) {
  if (!uri || !isNear(uri)) return false;
  const line = new VmLine(uri);
  try {
    return (await line.ask('getVM', {}, CODE_LIMIT)).isolates.length === 0;
  } catch {
    return false;
  } finally {
    line.close();
  }
}

async function slowedBy({ uri }) {
  const held = (await hasNoCode(uri)) && ' It is open, but none of its Dart code has begun: native code still holds it up, such as a package that waits for the phone at the start.';
  return `${held || ''}${overload()}`;
}

function tellsLine(now, line) {
  if (!now.line) sleep(TELLS_LINE_AFTER, undefined, { ref: false }).then(() => now.line && now.tellLine());
  Object.assign(now, { doing: 'waiting for its turn to build', line });
}

async function aloneIn(root, now) {
  const start = Date.now();
  let isOurs = false;
  const takes = () => {
    isOurs = !FOLDERS.has(root) && claim(root, 'building');
    if (isOurs) FOLDERS.add(root);
    return isOurs;
  };
  while (!now.left && !takes() && Date.now() - start < LONGEST_BUILD) {
    tellsLine(now, 'Another build runs in this folder, and two at once would spoil each other, so this one begins when it is done.');
    await sleep(LOOKS_AGAIN);
  }
  const leave = () => {
    if (!isOurs) return;
    isOurs = false;
    FOLDERS.delete(root);
    release(root, 'building');
  };
  return Object.assign(leave, { hasWaited: now.line !== undefined });
}

const targetIn = (args) => args.map((arg, index) => /^(?:-t|--target)$/.test(args[index - 1]) ? arg : /^--target=(.+)$/.exec(arg)?.[1]).find(Boolean) ?? 'lib/main.dart';

function turnToBuild(now, what) {
  return inTurn({ key: `build ${process.pid} ${now.begun}`, kind: 'build', what }, {
    isUrgent: () => now.isUrgent === true,
    isOver: () => now.left,
    onWait: (line) => tellsLine(now, line),
  });
}

function startsEmpty({ ours, simulator, emulator, name }) {
  if (ours) return '`fresh`';
  return simulator || emulator ? `\`run -d ${name}\` and then \`fresh\`` : undefined;
}

export class AppLaunch {
  #root;
  #package;
  #of;
  #now = null;
  #failed;
  #args;
  #changed = [];
  #devices = new Set();
  #last;
  #turn = Promise.resolve();
  #calls = 0;
  #used = 0;
  #kept = new Map();
  #check;
  #closed = false;
  #storing;
  #follow;
  #record;

  constructor(root, name, follow, record = LAUNCHES[0]) {
    this.#root = root;
    this.#package = packageName(root);
    this.#follow = follow;
    this.#record = record;
    this.#of = name ? ` of \`${name}\`` : '';
    this.#check = setInterval(() => this.rest(), 60000);
    this.#check.unref();
  }

  owns({ uri }) {
    return this.#now?.up === true && this.#now.uri === uri;
  }

  on(apps, wanted) {
    return onDevice(this.#root, apps, wanted, (app) => (this.owns(app) ? this.#now.device : { name: app.device }));
  }

  async #appOn(wanted, apps, find) {
    const [app] = await this.on(apps, wanted);
    return app ?? (apps.length > 0 ? (await this.on(await find({ all: true }).catch(() => []), wanted))[0] : undefined);
  }

  get own() {
    const { up, ended, uri, device } = this.#now ?? {};
    return up && !ended ? { uri, device: device.name, exact: true } : null;
  }

  async closeWith(app, kept) {
    if (!this.owns(app)) return undefined;
    const { device } = this.#now;
    const empty = startsEmpty(device);
    this.#kept.set(device.id, { requests: kept, empty });
    await this.#end();
    return `So the app is closed now. ${empty ? `${empty} starts it without its old data, and a` : 'A'} usual start sends what it kept.`;
  }

  async endIt(app) {
    if (!this.owns(app)) return false;
    await this.#stop();
    return true;
  }

  use(work) {
    this.#calls += 1;
    const turn = this.#turn.then(work).finally(() => {
      this.#calls -= 1;
      this.#used = Date.now();
    });
    this.#turn = turn.catch(() => {});
    return turn;
  }

  isUsedWithin(time) {
    return this.#calls > 0 || Date.now() - this.#used < time;
  }

  news(during = '') {
    if (this.#isBuilding()) return `${this.#progress()} \`drive_app\` waits for it.`;
    const { problem, lost } = this.#now ?? {};
    if (problem) this.#toldFailure();
    return problem ?? (lost === undefined ? null : `${closed(during, this.#of)}${this.#takeLost()}`);
  }

  async lost(during) {
    const now = this.#now;
    if (!now?.up) return null;
    await Promise.race([now.gone.then(() => sleep(2 * LAST_LINES)), sleep(LOST_WAIT, undefined, { ref: false })]);
    return now.ended ? this.news(during) : null;
  }

  isOutdated(app) {
    return this.owns(app) && this.#newInputs().length > 0;
  }

  async open(find, { step, walks, fresh, device: called, elsewhere, makeRoom, isUrgent }) {
    if (isUrgent && this.#now) this.#now.isUrgent = true;
    const wanted = parseRun(step ?? '');
    const args = wanted.name || wanted.args.length > 0 ? runArgs(this.#root, wanted) : null;
    let asleep;
    const isUnderWay = this.#isBuilding();
    const apps = await find().catch((error) => {
      if (!error.asleep) throw error;
      asleep = error.asleep;
      return [];
    });
    wanted.device ??= called;
    const until = Date.now() + WAIT;
    if (fresh && this.#isBuilding()) {
      const told = await this.#ready(until);
      if (this.#isBuilding()) return { answer: told };
    }
    const before = this.#now;
    const ours = apps.find((app) => this.owns(app));
    const failed = called || (fresh && !this.#failed?.ours) ? undefined : this.#failed;
    const there = wanted.device ? await this.#appOn(wanted.device, apps, find) : (ours ?? (isUnderWay || before?.problem || failed ? undefined : apps[0]));
    const other = args !== null && `${args}` !== `${this.#args}`;
    const outdated = ours === undefined ? [] : this.#newInputs();
    if (there && there !== ours && fresh && wanted.device) throw new Refusal(`\`fresh\` takes the app and its data off the phone, and the one on ${there.device} was not started here. Without a device it takes a simulator where nothing gets lost.`);
    if (there && !fresh && !(there === ours && (other || outdated.length > 0))) {
      this.#failed = undefined;
      const started = there === ours && !before.isTold ? await this.#arrival() : undefined;
      const kept = step === undefined || started ? undefined : 'The app was already running, so this went on from the screen it was on. `reopen` starts it at its first one.';
      return { device: wanted.device && there.device, started, kept };
    }
    const goesOn = isUnderWay && !other && (!wanted.device || (await isMeant(this.#root, before.device, wanted.device)));
    if (before?.problem && step === undefined && changedAfter(this.#root, before.begun).length === 0) {
      this.#toldFailure();
      return { answer: before.problem };
    }
    if (!goesOn) {
      const because = [asleep && ` The one on ${asleep} does not answer.`, before?.lost !== undefined && ` It had closed by itself.${before.lost}`];
      this.#failed = undefined;
      await this.#start(wanted.device ?? failed?.id, args ?? this.#args ?? runArgs(this.#root, wanted), { fresh, because, unlike: before?.build && before.lost && before.build, elsewhere, makeRoom, isUrgent });
    }
    const { device, args: taken } = this.#now;
    if (!walks) {
      return { answer: `Starting the app${this.#of} on ${device.name}${shownArgs(taken)}: some seconds, or a few minutes when it has to be built from scratch. Go on with the task: the next \`drive_app\` waits for it and loads what you change until then.` };
    }
    let problem = await this.#ready(until);
    if (!problem && this.#newInputs().length > 0) {
      await this.#start(device.id, taken, { fresh: this.#now.fresh, because: this.#now.because });
      problem = await this.#ready(until);
    }
    return problem ? { answer: problem } : { started: await this.#arrival() };
  }

  async #arrival() {
    const { device, args, fresh, because, reasons = [], unopened, allowed = [] } = this.#now;
    const things = (await Promise.all(allowed)).flat();
    const [asleep, lost, kept] = because;
    this.#now.isTold = true;
    const place = `${device.name}${(await isOpenedHere(device.id)) ? ', a simulator without a window' : ''}${shownArgs(args)}${fresh ? ', installed anew without its old data' : ''}`;
    const stays = fresh && device.platform === 'ios' && packagesOf(this.#root).map(({ name }) => name).filter((name) => IN_KEYCHAIN.has(name));
    const why = [asleep, kept, things.length > 0 && ` It is new on this simulator, so iOS was told that it may use ${listed(things)} and asks for none of it. \`fresh\` starts it with every question.`, stays?.length > 0 && ` iOS keeps what ${stays.map((name) => `\`${name}\``).join(' and ')} saved even so, such as a sign-in.`, reasons.length > 0 && ` It had to be built again, since this changed: ${named(reasons)}.`, unopened && ' Its last build did not open, so it was built again.', lost];
    const files = this.#changed.splice(0).map((file) => `\`${file}\``);
    if (files.length > 0) why.push(` The build itself changed ${files.join(', ')}: leave that and name it in your answer.`);
    return `Started the app${this.#of} on ${place}.${why.filter(Boolean).join('')}`;
  }

  uncaught(app) {
    if (!this.owns(app)) return [];
    return this.#now.console.flatMap(({ at, line }, index, all) => {
      const [, message] = /Unhandled Exception: (.*)/.exec(line) ?? [];
      if (message === undefined) return [];
      const after = all.slice(index + 1, index + STACK_LINES).map((next) => next.line);
      const end = after.findIndex((text, place) => !/^#\d/.test(text) && /^#\d/.test(after[place - 1] ?? ''));
      return [{ timestamp: at, uncaught: [message, ...(end < 0 ? after : after.slice(0, end))] }];
    });
  }

  close() {
    this.#closed = true;
    clearInterval(this.#check);
    this.#end();
  }

  #isBuilding() {
    return this.#now !== null && !this.#now.up && !this.#now.ended;
  }

  #toldFailure() {
    this.#failed = this.#now.device;
    this.#now = null;
  }

  #progress() {
    const { device, doing, begun } = this.#now;
    return `The app${this.#of} is still starting on ${device.name} (${doing}, ${Math.round((Date.now() - begun) / 1000)} s so far).`;
  }

  #takeLost() {
    const { lost } = this.#now;
    this.#now.lost = '';
    return lost;
  }

  #newInputs() {
    const { device, native, after } = this.#now;
    return differences(nativeInputs(this.#root, device.platform), native, after);
  }

  async #start(wanted, args, { fresh, because = [], unlike, elsewhere, makeRoom, isUrgent }) {
    const { device: last, up, ended } = this.#now ?? {};
    const goesOn = up && !ended && (wanted ? [last.id, last.name, last.asked].includes(wanted) : !fresh || last.ours);
    if (!goesOn) await makeRoom?.();
    const isHeld = (id) => id !== TEST_DEVICE.id && HELD.has(id) && HELD.get(id) !== this;
    const device = goesOn ? { ...last, open: true, installed: undefined } : await pickDevice(this.#root, wanted, { last: this.#last, isHeld, fresh });
    const holder = isHeld(device.id) ? HELD.get(device.id) : null;
    HELD.set(device.id, this);
    const reason = await this.#reasonAgainst(device, args, { fresh, goesOn, holder, elsewhere: wanted && elsewhere });
    if (reason) {
      if (holder) HELD.set(device.id, holder);
      else if (!this.#devices.has(device.id)) this.#leave(device.id);
      throw new Refusal(reason);
    }
    for (const [id, unsent] of this.#kept) if (id !== device.id || fresh) unsent.isTold = false;
    await holder?.#giveUp(device.id);
    await this.#stop();
    for (const id of this.#devices) if (id !== device.id) this.#leave(id);
    this.#devices.add(device.id);
    this.#last = device.asked ?? device.id;
    const [asleep, lost, kept = fresh && last && last.id !== device.id && !last.ours && ` The app on ${last.name} was there before, so it keeps its data.`] = because;
    const now = { device, args, fresh, isUrgent, because: [asleep, lost, kept], begun: Date.now(), doing: 'opening the simulator', console: [], asked: new Map() };
    now.inLine = new Promise((done) => (now.tellLine = done));
    this.#now = now;
    this.#args = args;
    if (unlike) dropBuild(unlike);
    now.done = this.#run(now).catch((error) => {
      Object.assign(now, { ended: true, problem: error.message });
    });
  }

  async #reasonAgainst(device, args, { fresh, goesOn, holder, elsewhere }) {
    if (this.#closed) return 'this session has moved on to another project.';
    if (fresh && device.platform && !device.simulator && !device.emulator) return `\`fresh\` takes the app and its data off the phone, and ${device.name} is a real one.`;
    if (holder?.#calls > 0 || holder?.#isBuilding()) return `the app${holder.#of || ' of this session'} is in use on ${device.name} right now. Without \`-d\` this one opens on a free simulator.`;
    if (goesOn) return null;
    const unsent = fresh ? undefined : this.#kept.get(device.id);
    if (unsent && !unsent.isTold) {
      unsent.isTold = true;
      return `\`explore\` closed this app, since it keeps what it could not send, here ${unsent.requests.map((one) => `\`${one}\``).join(', ')}, and sends it at its next start. ${unsent.empty ? `Put ${unsent.empty} first to start without its old data, or send` : 'Send'} the same call again, and the server gets it.`;
    }
    const folder = elsewhere && (await runsHere(this.#root, device)) && (await elsewhere(device.name));
    if (folder) return `the app of \`${folder}\` is open on ${device.name}, started by another \`flutter run\`. Give that folder as \`project\` to use it, or take another simulator for this one.`;
    const { main, files = [] } = (await leftOut(this.#root, args, device.platform)) ?? {};
    const them = files.length === 1 ? 'it' : 'them';
    return files.length > 0 && `git ignores ${files.map((file) => `\`${file}\``).join(', ')}, so this worktree came without ${them}. Copy ${them} from \`${main}\`, then send the same steps again.`;
  }

  async #run(now) {
    await Promise.all([openDevice(this.#root, now.device), resolvePackages(this.#root), this.#storing]);
    if (now.left) return;
    const { build, reasons } = isStored(now.device) ? findBuild(this.#root, now.args, now.device) : {};
    if (now.fresh) {
      await removeApp(this.#root, now.device, now.args, build);
      now.device.ours = true;
    } else if (now.device.simulator && now.device.ours && now.device.installed === 0) {
      now.isFirst = true;
      now.allowed = [await allowAhead(this.#root, now.device.id, false)];
    }
    if (now.left) return;
    if (build) await this.#tryLast(now, build);
    if (now.up || now.left) return;
    const leave = await aloneIn(this.#root, now);
    const { waited, end } = await turnToBuild(now, `a build of \`${this.#package}\``);
    const free = () => {
      leave();
      end();
    };
    Object.assign(now, { line: undefined, isLineTold: true });
    now.built = () => setTimeout(free, OPENS_WITHIN).unref();
    try {
      const made = (waited || leave.hasWaited) && !now.unopened && isStored(now.device) ? findBuild(this.#root, now.args, now.device) : {};
      if (made.build && !now.left) await this.#tryLast(now, made.build);
      if (!now.up && !now.left) await this.#buildAnew(now, made.reasons ?? reasons);
    } finally {
      Promise.resolve(this.#storing).finally(free);
    }
  }

  async #tryLast(now, build) {
    await this.#openLast(now, build).catch(async (error) => {
      await this.#endChild(now);
      if (now.console.some(({ line }) => BROKEN.test(line))) throw error;
      now.unopened = true;
    });
  }

  async #buildAnew(now, reasons) {
    const before = await filesOfBuild(this.#root);
    await this.#build(now, reasons);
    if (now.left) return;
    this.#markUp(now);
    if (isStored(now.device)) this.#storing = untilStored(storeBuild(this.#root, now).catch(() => {}));
    const after = await filesOfBuild(this.#root);
    this.#changed.push(...changedByBuild(before, (await now.prepared) ?? after, after));
  }

  async #build(now, reasons) {
    const start = { doing: 'starting the build', build: null, reasons };
    const quick = now.device.simulator && onlyForThisMac(this.#root);
    this.#begin(now, start);
    if (!quick) return this.#launch(now, []);
    return this.#launch(now, [], quick).catch((error) => {
      if (now.left || !now.console.some(({ line }) => line.includes(OTHER_ARCHITECTURE))) throw error;
      needsBothArchitectures(this.#root);
      this.#begin(now, start);
      return this.#launch(now, []);
    });
  }

  #begin(now, more) {
    const native = nativeInputs(this.#root, now.device.platform);
    Object.assign(now, { uri: undefined, whenOpen: undefined, putBack: undefined, console: [], begun: Date.now(), native, after: native, ...(isStored(now.device) && { bundle: bundleInputs(this.#root, now.args, now.device), code: codeOf(this.#root), stamps: stampsOf(this.#root) }), ...more });
  }

  #compiles(now) {
    const native = nativeInputs(this.#root, now.device.platform);
    Object.assign(now, { native: preparedInputs(now.native, native), after: native, prepared: filesOfBuild(this.#root) });
  }

  async #openLast(now, build) {
    this.#begin(now, { doing: 'opening the last build', build });
    const { begun: start, code } = now;
    let installed = start;
    const waiting = build.isCurrent || !canRenew(this.#root) ? undefined : await waitingApp(this.#root, build).catch(() => undefined);
    now.whenOpen = waiting && (() => renewInstalled(this.#root, now.device, { code: codeIn(build.app), assets: [], name: build.id }).catch(() => {}));
    const isOpen = openFrom(build, now.device.id);
    await this.#launch(now, ['--use-application-binary', waiting ?? build.app]).finally(isOpen);
    if (!build.isCurrent) {
      const meanwhile = changedAfter(this.#root, start);
      dateAnew(this.#root, [...build.changed, ...meanwhile]);
      now.begun = Date.now();
      if (meanwhile.length === 0) installed = now.begun;
      const { code } = await this.#ask(now, 'app.restart', { fullRestart: true });
      if (code !== 0) throw new Error(`The current code could not be loaded on ${now.device.name}:${this.#lines(now.console, SHOWN_LINES)}`);
    }
    useBuild(build);
    this.#markUp(now, build.isCurrent ? Date.now() : now.begun, build.isCurrent ? installed : null);
    if (!build.isCurrent) this.#storing = untilStored(this.#renew(now, build, start, code).then((renewed) => this.#noteCode(now, renewed ? installed : 0, renewed), () => {}));
  }

  async #renew({ device, args, putBack }, build, start, current) {
    await putBack;
    const isAnother = [...HELD.values()].some((other) => other !== this && other.#startedBeside(this.#root, args, start));
    const code = isAnother ? undefined : compiledSince(this.#root, start, targetIn(args));
    if (!code) return false;
    const renewed = await renewInstalled(this.#root, device, { code, assets: build.changed, name: build.id }).catch(() => false);
    await renewBuild(this.#root, build, code, current).catch(() => {});
    return renewed;
  }

  #startedBeside(root, args, start) {
    return this.#now !== null && this.#root === root && `${this.#now.args}` !== `${args}` && !(this.#now.upAt < start);
  }

  #ask(now, method, params) {
    const id = now.asked.size + 1;
    const answer = new Promise((done) => {
      now.asked.set(id, done);
    });
    now.child.stdin.write(`${JSON.stringify([{ id, method, params: { appId: now.id, ...params } }])}\n`);
    return Promise.race([answer, now.gone.then(() => ({})), sleep(RESTART_WAIT, {}, { ref: false })]);
  }

  async #endChild(now) {
    if (!now.child || now.left) return;
    if (!now.uri && now.whenOpen) untilStored(now.whenOpen());
    if (now.uri) this.#ask(now, 'app.stop');
    else endWithAll(now.child);
    await Promise.race([now.gone, sleep(STOP_WAIT, undefined, { ref: false })]);
  }

  #markUp(now, up = Date.now(), code = now.begun) {
    this.#kept.delete(now.device.id);
    Object.assign(now, { up: true, upAt: Date.now(), after: afterBuild(this.#root, now, nativeInputs(this.#root, now.device.platform)) });
    writeRecord(this.#root, { uri: now.uri, args: now.args, begun: now.begun, up }, this.#record);
    noteInstalled(this.#root, now.device).catch(() => {});
    if (code !== null) this.#noteCode(now, code);
    const { by, ...record } = readRecord(this.#root);
    writeRecord(this.#root, { ...record, at: Math.max(record.at ?? 0, now.begun), by: datedApps(by, now.uri, now.begun) });
  }

  #noteCode(now, code, renewed = false) {
    const { id, name, platform, dataPath, emulator } = now.device;
    const note = (mark) => mark && this.#now === now && writeRecord(this.#root, { ...readRecord(this.#root, this.#record), installed: { id, name, platform, dataPath, emulator, code, mark, renewed } }, this.#record);
    installMark(this.#root, now.device).then(note).catch(() => {});
  }

  async #launch(now, more, settings) {
    if (now.left) return;
    const test = now.device.id === 'flutter-tester' ? ['--show-test-device'] : [];
    const [command, args, options] = flutterCall(this.#root, [...test, 'run', '--machine', ...more, '-d', now.device.id, ...now.args]);
    const child = spawn(command, args, { ...options, env: { ...settings, ...process.env } });
    child.stdin.on('error', () => {});
    now.child = child;
    now.gone = new Promise((done) => {
      child.on('error', ({ code, message }) => done(now.console.push({ at: Date.now(), line: code === 'ENOENT' ? NO_FLUTTER : message })));
      child.on('exit', done);
    });
    await new Promise((ready, refuse) => {
      eachLine(child.stderr, (line) => this.#hear(now, line));
      eachLine(child.stdout, (line) => this.#hear(now, line) === 'app.started' && ready());
      now.gone.then(() => sleep(LAST_LINES)).then(async () => {
        if (now.up && now.child === child) Object.assign(now, { ended: true, lost: this.#crashIn(now.console.slice(-LOST_LINES)) });
        refuse(new Error(`The app could not be started on ${now.device.name}${shownArgs(now.args)}:${await this.#whyNot(now)}`));
      });
    });
  }

  async #whyNot({ console, device }) {
    const isLockedUp = console.some(({ line }) => NOT_OPENED.test(line)) && (await isLocked(this.#root, device.id));
    return isLockedUp ? ' it is locked, and Android opens no app before the first unlock after it was switched on. Unlock it, then send this again.' : this.#lines(console, SHOWN_LINES);
  }

  #hear(now, line) {
    const { event, id, result, params = {} } = eventIn(line) ?? {};
    if (id !== undefined) now.asked.get(id)?.(result ?? {});
    else if (!event) {
      now.console.push({ at: Date.now(), line: line.replace(LOG_MARK, '') });
      if (now.console.length > KEPT_LINES) now.console.shift();
    }
    if (event === 'app.start') now.id = params.appId;
    if (event === 'app.debugPort') {
      if (now.isFirst && !now.uri) now.allowed.push(allowAhead(this.#root, now.device.id, true));
      if (!now.uri) now.putBack = now.whenOpen?.();
      now.uri = params.wsUri;
      this.#follow(now.uri);
    }
    if (event === 'app.progress' && params.message) now.doing = params.message.replace(/\.+$/, '');
    if (event === 'app.progress' && COMPILES.test(params.message)) {
      this.#compiles(now);
      now.compiling = params.id;
    } else if (event === 'app.progress' && params.finished && params.id === now.compiling) now.built?.();
    return event;
  }

  #crashIn(console) {
    const own = `(package:${this.#package}/`;
    const place = console.map(({ line }) => line).find((line) => /^#\d/.test(line) && line.includes(own));
    return `${this.#lines(console.filter(({ line }) => CRASH.test(line)), LOST_SHOWN)}${place ? `\n  in lib/${place.slice(place.indexOf(own) + own.length).replace(/\).*$/, '')}` : ''}`;
  }

  #lines(console, count) {
    const lines = console.map(({ line }) => line.trim()).filter((line) => !CHATTER.test(line));
    return lines.slice(-count).map((line) => `\n  ${line.slice(0, 300)}`).join('');
  }

  async #ready(until) {
    const now = this.#now;
    const inLine = now.isLineTold ? [] : [now.inLine];
    await Promise.race([now.done, sleep(Math.max(0, until - Date.now()), undefined, { ref: false }), ...inLine]);
    if (now.up && !now.ended) return null;
    if (now.ended) {
      this.#toldFailure();
      return now.problem;
    }
    if (now.line) {
      now.isLineTold = true;
      return `Nothing is built yet. ${now.line} None of the steps was taken. Tell the user so in one line and go on with other work: the build begins by itself, and the same steps wait for it. When the user says to start now, put \`run now\` before them, never by yourself.`;
    }
    return `${this.#progress()}${await slowedBy(now)} None of the steps was taken. Go on with other work and send them again: the call waits for the app.`;
  }

  #stop() {
    const now = this.#now;
    this.#now = null;
    if (!now || now.left) return undefined;
    const ending = this.#endChild(now);
    now.left = true;
    return ending;
  }

  #leave(id) {
    leaveDevice(id);
    HELD.delete(id);
    this.#devices.delete(id);
  }

  async #giveUp(id) {
    await this.#stop();
    this.#devices.delete(id);
  }

  async rest(after = UNUSED) {
    const at = Math.max(this.#used, (this.#record === LAUNCHES[0] && readRecord(this.#root).at) || 0);
    if (this.#now?.up && this.#calls === 0 && Date.now() - at > after) await this.#end();
  }

  #end() {
    const ending = this.#stop();
    for (const id of this.#devices) this.#leave(id);
    return ending;
  }
}
