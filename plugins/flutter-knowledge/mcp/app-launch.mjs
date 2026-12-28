import { spawn } from 'node:child_process';
import { setTimeout as sleep } from 'node:timers/promises';
import { afterBuild, bundleInputs, changedByBuild, codeOf, dateAnew, differences, dropBuild, filesOfBuild, findBuild, leftOut, named, nativeInputs, preparedInputs, resolvePackages, stampsOf, storeBuild, useBuild } from './app-build.mjs';
import { isCalled, isOpenedHere, leaveDevice, noteInstalled, openDevice, pickDevice, removeApp, runsHere } from './devices.mjs';
import { changedAfter, eachLine, flutterCall, packagesOf, readRecord, writeRecord } from './project.mjs';
import { Refusal } from './refusal.mjs';
import { parseRun, runArgs } from './run-config.mjs';

const WAIT = 200000;
const STOP_WAIT = 10000;
const LOST_WAIT = 1500;
const RESTART_WAIT = 60000;
const LAST_LINES = 100;
const KEPT_LINES = 3000;
const SHOWN_LINES = 25;
const LOST_SHOWN = 5;
const LOST_LINES = 60;
const CRASH = /\b(?:crash|fatal|abort|exception|error|usage description|signal \d+)/i;
const BROKEN = /\.dart:\d+:\d+: Error: /;
const COMPILES = /^Running (?:Xcode build|Gradle task)/;
const IN_KEYCHAIN = new Set(['flutter_secure_storage', 'firebase_auth']);
const STACK_LINES = 40;
const UNUSED = 60 * 60000;
const HELD = new Map();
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
    'App failed to start',
    '\\[IMPORTANT:flutter/.*',
    'Swift Package Manager is currently disabled.*',
    '#\\d+ .*',
    '<asynchronous suspension>',
  ].join('|')})$`,
);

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

export class AppLaunch {
  #root;
  #of;
  #now = null;
  #args;
  #changed = [];
  #devices = new Set();
  #turn = Promise.resolve();
  #calls = 0;
  #used = 0;
  #check;
  #closed = false;
  #storing;
  #follow;

  constructor(root, name, follow) {
    this.#root = root;
    this.#follow = follow;
    this.#of = name ? ` of \`${name}\`` : '';
    this.#check = setInterval(() => this.rest(), 60000);
    this.#check.unref();
  }

  owns({ uri }) {
    return this.#now?.up === true && this.#now.uri === uri;
  }

  get own() {
    const { up, ended, uri, device } = this.#now ?? {};
    return up && !ended ? { uri, device: device.name, exact: true } : null;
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

  news() {
    if (this.#isBuilding()) return `${this.#progress()} \`drive_app\` waits for it.`;
    const { problem, lost } = this.#now ?? {};
    if (problem) this.#now = null;
    return problem ?? (lost === undefined ? null : `The app${this.#of} closed by itself. \`drive_app\` starts it again.${this.#takeLost()}`);
  }

  async lost() {
    const now = this.#now;
    if (!now?.up) return null;
    await Promise.race([now.gone.then(() => sleep(2 * LAST_LINES)), sleep(LOST_WAIT, undefined, { ref: false })]);
    return now.ended ? this.news() : null;
  }

  isOutdated(app) {
    return this.owns(app) && this.#newInputs().length > 0;
  }

  async open(find, { step, walks, fresh, device: called, elsewhere, makeRoom }) {
    const wanted = parseRun(step ?? '');
    const args = wanted.name || wanted.args.length > 0 ? runArgs(this.#root, wanted) : null;
    let asleep;
    const apps = await find().catch((error) => {
      if (!error.asleep) throw error;
      asleep = error.asleep;
      return [];
    });
    if (apps.length === 0 || fresh) wanted.device ??= called;
    const until = Date.now() + WAIT;
    if (fresh && this.#isBuilding()) await this.#ready(until);
    const before = this.#now;
    const ours = apps.find((app) => this.owns(app));
    const isThere = (app) => isCalled({ id: app === ours ? before.device.id : '', name: app.device }, wanted.device);
    const there = wanted.device ? apps.find(isThere) : (ours ?? apps[0]);
    const other = args !== null && `${args}` !== `${this.#args}`;
    const outdated = ours === undefined ? [] : this.#newInputs();
    if (there && there !== ours && fresh && wanted.device) throw new Refusal(`\`fresh\` takes the app and its data off the phone, and the one on ${there.device} was not started here. Without a device it takes a simulator where nothing gets lost.`);
    if (there && !fresh && !(there === ours && (other || outdated.length > 0))) {
      return { device: wanted.device && there.device, started: there === ours && !before.isTold ? await this.#arrival() : undefined };
    }
    const goesOn = this.#isBuilding() && !other && (!wanted.device || isCalled(before.device, wanted.device));
    if (before?.problem && step === undefined && changedAfter(this.#root, before.begun).length === 0) {
      this.#now = null;
      return { answer: before.problem };
    }
    if (!goesOn) {
      const because = [asleep && ` The one on ${asleep} does not answer.`, before?.lost !== undefined && ` It had closed by itself.${before.lost}`];
      await this.#start(wanted.device, args ?? this.#args ?? runArgs(this.#root, wanted), { fresh, because, unlike: before?.build && before.lost && before.build, elsewhere, makeRoom });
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
    const { device, args, fresh, because, reasons = [], unopened } = this.#now;
    const [asleep, lost, kept] = because;
    this.#now.isTold = true;
    const place = `${device.name}${(await isOpenedHere(device.id)) ? ', a simulator without a window' : ''}${shownArgs(args)}${fresh ? ', installed anew without its old data' : ''}`;
    const stays = fresh && device.platform === 'ios' && packagesOf(this.#root).map(({ name }) => name).filter((name) => IN_KEYCHAIN.has(name));
    const why = [asleep, kept, stays?.length > 0 && ` iOS keeps what ${stays.map((name) => `\`${name}\``).join(' and ')} saved even so, such as a sign-in.`, reasons.length > 0 && ` It had to be built again, since this changed: ${named(reasons)}.`, unopened && ' Its last build did not open, so it was built again.', lost];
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

  async #start(wanted, args, { fresh, because = [], unlike, elsewhere, makeRoom }) {
    const { device: last, up, ended } = this.#now ?? {};
    const goesOn = up && !ended && (wanted ? [last.id, last.name].includes(wanted) : !fresh || last.ours);
    if (!goesOn) await makeRoom?.();
    const isHeld = (id) => HELD.has(id) && HELD.get(id) !== this;
    const device = goesOn ? { ...last, open: true } : await pickDevice(this.#root, wanted, { last: [...this.#devices].at(-1), isHeld, fresh });
    const holder = isHeld(device.id) ? HELD.get(device.id) : null;
    HELD.set(device.id, this);
    const reason = await this.#reasonAgainst(device, args, { fresh, goesOn, holder, elsewhere: wanted && elsewhere });
    if (reason) {
      if (holder) HELD.set(device.id, holder);
      else if (!this.#devices.has(device.id)) this.#leave(device.id);
      throw new Refusal(reason);
    }
    await holder?.#giveUp(device.id);
    await this.#stop();
    for (const id of this.#devices) if (id !== device.id) this.#leave(id);
    this.#devices.add(device.id);
    const [asleep, lost, kept = fresh && last && last.id !== device.id && !last.ours && ` The app on ${last.name} was there before, so it keeps its data.`] = because;
    const now = { device, args, fresh, because: [asleep, lost, kept], begun: Date.now(), doing: 'opening the simulator', console: [], asked: new Map() };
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
    const folder = elsewhere && (await runsHere(this.#root, device)) && (await elsewhere(device.name));
    if (folder) return `the app of \`${folder}\` is open on ${device.name}, started by another \`flutter run\`. Give that folder as \`project\` to use it, or take another simulator for this one.`;
    const { main, files = [] } = (await leftOut(this.#root, args, device.platform)) ?? {};
    const them = files.length === 1 ? 'it' : 'them';
    return files.length > 0 && `git ignores ${files.map((file) => `\`${file}\``).join(', ')}, so this worktree came without ${them}. Copy ${them} from \`${main}\`, then send the same steps again.`;
  }

  async #run(now) {
    await Promise.all([openDevice(now.device), resolvePackages(this.#root), this.#storing]);
    if (now.left) return;
    const { build, reasons } = now.device.simulator ? findBuild(this.#root, now.args) : {};
    if (now.fresh) {
      await removeApp(this.#root, now.device, now.args, build?.app);
      now.device.ours = true;
    }
    if (build) {
      await this.#openLast(now, build).catch(async (error) => {
        await this.#endChild(now);
        if (now.console.some(({ line }) => BROKEN.test(line))) throw error;
        now.unopened = true;
      });
    }
    if (now.up || now.left) return;
    const before = await filesOfBuild(this.#root);
    this.#begin(now, { doing: 'starting the build', build: null, reasons });
    await this.#launch(now, []);
    if (now.left) return;
    this.#markUp(now);
    if (now.device.simulator) this.#storing = storeBuild(this.#root, now).catch(() => {});
    const after = await filesOfBuild(this.#root);
    this.#changed.push(...changedByBuild(before, (await now.prepared) ?? after, after));
  }

  #begin(now, more) {
    const native = nativeInputs(this.#root, now.device.platform);
    Object.assign(now, { uri: undefined, console: [], begun: Date.now(), native, after: native, ...(now.device.simulator && { bundle: bundleInputs(this.#root, now.args), code: codeOf(this.#root), stamps: stampsOf(this.#root) }), ...more });
  }

  #compiles(now) {
    const native = nativeInputs(this.#root, now.device.platform);
    Object.assign(now, { native: preparedInputs(now.native, native), after: native, prepared: filesOfBuild(this.#root) });
  }

  async #openLast(now, build) {
    this.#begin(now, { doing: 'opening the last build', build });
    await this.#launch(now, ['--use-application-binary', build.app]);
    if (!build.isCurrent) {
      dateAnew(this.#root, [...build.changed, ...changedAfter(this.#root, now.begun)]);
      now.begun = Date.now();
      const { code } = await this.#ask(now, 'app.restart', { fullRestart: true });
      if (code !== 0) throw new Error(`The current code could not be loaded on ${now.device.name}:${this.#lines(now.console, SHOWN_LINES)}`);
    }
    useBuild(build);
    this.#markUp(now, build.isCurrent ? Date.now() : now.begun);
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
    if (now.uri) this.#ask(now, 'app.stop');
    else now.child.kill();
    await Promise.race([now.gone, sleep(STOP_WAIT, undefined, { ref: false })]);
  }

  #markUp(now, up = Date.now()) {
    Object.assign(now, { up: true, after: afterBuild(this.#root, now, nativeInputs(this.#root, now.device.platform)) });
    noteInstalled(this.#root, now.device);
    writeRecord(this.#root, { uri: now.uri, args: now.args, begun: now.begun, up }, 'launch');
    writeRecord(this.#root, { ...readRecord(this.#root), at: now.begun });
  }

  async #launch(now, more) {
    if (now.left) return;
    const test = now.device.id === 'flutter-tester' ? ['--show-test-device'] : [];
    const child = spawn(...flutterCall(this.#root, [...test, 'run', '--machine', ...more, '-d', now.device.id, ...now.args]));
    child.stdin.on('error', () => {});
    now.child = child;
    now.gone = new Promise((done) => {
      child.on('error', done);
      child.on('exit', done);
    });
    await new Promise((ready, refuse) => {
      eachLine(child.stderr, (line) => this.#hear(now, line));
      eachLine(child.stdout, (line) => this.#hear(now, line) === 'app.started' && ready());
      now.gone.then(() => sleep(LAST_LINES)).then(() => {
        if (now.up && now.child === child) Object.assign(now, { ended: true, lost: this.#lines(now.console.slice(-LOST_LINES).filter(({ line }) => CRASH.test(line)), LOST_SHOWN) });
        refuse(new Error(`The app could not be started on ${now.device.name}${shownArgs(now.args)}:${this.#lines(now.console, SHOWN_LINES)}`));
      });
    });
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
      now.uri = params.wsUri;
      this.#follow(now.uri);
    }
    if (event === 'app.progress' && params.message) now.doing = params.message.replace(/\.+$/, '');
    if (event === 'app.progress' && COMPILES.test(params.message)) this.#compiles(now);
    return event;
  }

  #lines(console, count) {
    const lines = console.map(({ line }) => line.trim()).filter((line) => !CHATTER.test(line));
    return lines.slice(-count).map((line) => `\n  ${line.slice(0, 300)}`).join('');
  }

  async #ready(until) {
    const now = this.#now;
    await Promise.race([now.done, sleep(Math.max(0, until - Date.now()), undefined, { ref: false })]);
    if (now.up && !now.ended) return null;
    if (now.ended) {
      this.#now = null;
      return now.problem;
    }
    return `${this.#progress()} None of the steps was taken. Go on with other work and send them again: the call waits for the app.`;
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
    const at = Math.max(this.#used, readRecord(this.#root).at ?? 0);
    if (this.#now?.up && this.#calls === 0 && Date.now() - at > after) await this.#end();
  }

  #end() {
    const ending = this.#stop();
    for (const id of this.#devices) this.#leave(id);
    return ending;
  }
}
