import { spawn } from 'node:child_process';
import { setTimeout as sleep } from 'node:timers/promises';
import { builtNow, filesOfBuild, lastBuild, lockedAt, nativeChange, plugins } from './app-build.mjs';
import { isCalled, isOpenedHere, leaveDevice, openDevice, pickDevice } from './devices.mjs';
import { changedAfter, eachLine, flutterCall, readRecord, release, writeRecord } from './project.mjs';
import { Refusal } from './refusal.mjs';
import { parseRun, runArgs } from './run-config.mjs';

const WAIT = 200000;
const STOP_WAIT = 10000;
const LOST_WAIT = 1500;
const LAST_LINES = 100;
const KEPT_LINES = 3000;
const SHOWN_LINES = 25;
const LOST_SHOWN = 5;
const LOST_LINES = 60;
const CRASH = /\b(?:crash|fatal|abort|exception|error|usage description|signal \d+)/i;
const STACK_LINES = 40;
const UNUSED = 60 * 60000;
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
  #now = null;
  #args;
  #changed = [];
  #devices = new Set();
  #turn = Promise.resolve();
  #used = Date.now();
  #check;
  #closed = false;

  constructor(root) {
    this.#root = root;
    this.#check = setInterval(() => this.#rest(), 60000);
    this.#check.unref();
  }

  owns({ uri }) {
    return this.#now?.up === true && this.#now.uri === uri;
  }

  used() {
    this.#used = Date.now();
  }

  news() {
    if (this.#isBuilding()) return `${this.#progress()} \`drive_app\` waits for it.`;
    const { problem, lost } = this.#now ?? {};
    if (problem) this.#now = null;
    return problem ?? (lost === undefined ? null : `The app closed by itself. \`drive_app\` starts it again.${this.#takeLost()}`);
  }

  async lost() {
    const now = this.#now;
    if (!now?.up) return null;
    await Promise.race([now.gone.then(() => sleep(2 * LAST_LINES)), sleep(LOST_WAIT, undefined, { ref: false })]);
    return now.ended ? this.news() : null;
  }

  isOutdated(app) {
    return this.owns(app) && this.#hasNewNativeCode();
  }

  open(...given) {
    const turn = this.#turn.then(() => this.#open(...given));
    this.#turn = turn.catch(() => {});
    return turn;
  }

  async #open(find, { step, walks, device: named }) {
    const wanted = parseRun(step ?? '');
    const args = wanted.name || wanted.args.length > 0 ? runArgs(this.#root, wanted) : null;
    let asleep;
    const apps = await find().catch((error) => {
      if (!error.asleep) throw error;
      asleep = error.asleep;
      return [];
    });
    if (apps.length === 0) wanted.device ??= named;
    const before = this.#now;
    const ours = apps.find((app) => this.owns(app));
    const isThere = (app) => isCalled({ id: app === ours ? before.device.id : '', name: app.device }, wanted.device);
    const there = wanted.device ? apps.find(isThere) : (ours ?? apps[0]);
    const other = args !== null && `${args}` !== `${this.#args}`;
    const native = ours !== undefined && this.#hasNewNativeCode();
    if (there && !(there === ours && (other || native))) return { device: wanted.device && there.device };
    const goesOn = this.#isBuilding() && !other && (!wanted.device || isCalled(before.device, wanted.device));
    if (before?.problem && step === undefined && changedAfter(this.#root, before.begun).length === 0) {
      this.#now = null;
      return { answer: before.problem };
    }
    const lost = before?.lost !== undefined && ` It had closed by itself.${before.lost}`;
    if (!goesOn) await this.#start(wanted.device, args ?? this.#args ?? runArgs(this.#root, wanted), !native && !before?.ended);
    const { device, args: taken } = this.#now;
    if (!walks) {
      return { answer: `Starting the app on ${device.name}${shownArgs(taken)}: some seconds, or a few minutes when it has to be built from scratch. Go on with the task: the next \`drive_app\` waits for it and loads what you change until then.` };
    }
    const until = Date.now() + WAIT;
    let problem = await this.#ready(until);
    if (!problem && this.#hasNewNativeCode()) {
      await this.#start(device.id, taken);
      problem = await this.#ready(until);
    }
    if (problem) return { answer: problem };
    const place = `${device.name}${(await isOpenedHere(device.id)) ? ', a simulator without a window' : ''}${shownArgs(taken)}`;
    const why = [asleep && ` The one on ${asleep} does not answer.`, native && ' Its native code is new, so it was built again.', lost];
    const files = this.#changed.splice(0).map((file) => `\`${file}\``);
    if (files.length > 0) why.push(` The build itself changed ${files.join(', ')}: leave that and name it in your answer.`);
    return { started: `Started the app on ${place}.${why.filter(Boolean).join('')}` };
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
    return `The app is still starting on ${device.name} (${doing}, ${Math.round((Date.now() - begun) / 1000)} s so far).`;
  }

  #takeLost() {
    const { lost } = this.#now;
    this.#now.lost = '';
    return lost;
  }

  #hasNewNativeCode() {
    const { device, native, begun } = this.#now;
    return `${plugins(this.#root, device.platform)}` !== native || nativeChange(this.#root, device.platform) > begun;
  }

  async #start(wanted, args, reuse) {
    const device = await pickDevice(this.#root, wanted, [...this.#devices].at(-1));
    if (this.#closed) {
      release(device.id, 'device');
      throw new Refusal('this session has moved on to another project.');
    }
    await this.#stop();
    for (const id of this.#devices) if (id !== device.id) this.#leave(id);
    this.#devices.add(device.id);
    const now = { device, args, native: `${plugins(this.#root, device.platform)}`, begun: Date.now(), doing: 'opening the simulator', console: [] };
    this.#now = now;
    this.#args = args;
    now.done = this.#run(now, reuse && device.simulator).catch((error) => {
      Object.assign(now, { ended: true, problem: error.message });
    });
  }

  async #run(now, reuse) {
    await openDevice(now.device);
    if (now.left) return;
    const before = await filesOfBuild(this.#root);
    now.last = reuse && lastBuild(this.#root, now.args);
    if (now.last) await this.#launch(Object.assign(now, { doing: 'opening the last build' }), ['--use-application-binary', now.last.app]).catch(() => {});
    if (!now.up && !now.left) await this.#launch(Object.assign(now, { doing: 'starting the build', last: null, console: [], begun: Date.now() }), []);
    this.#changed.push(...(await filesOfBuild(this.#root)).filter((file) => !before.includes(file)));
  }

  async #launch(now, more) {
    if (now.left) return;
    const test = now.device.id === 'flutter-tester' ? ['--show-test-device'] : [];
    now.child = spawn(...flutterCall(this.#root, [...test, 'run', '--machine', ...more, '-d', now.device.id, ...now.args]));
    now.child.stdin.on('error', () => {});
    now.gone = new Promise((done) => {
      now.child.on('error', done);
      now.child.on('exit', done);
    });
    await new Promise((ready, refuse) => {
      eachLine(now.child.stderr, (line) => this.#hear(now, line));
      eachLine(now.child.stdout, (line) => this.#hear(now, line) && ready());
      now.gone.then(() => sleep(LAST_LINES)).then(() => {
        if (now.up) Object.assign(now, { ended: true, lost: this.#lines(now.console.slice(-LOST_LINES).filter(({ line }) => CRASH.test(line)), LOST_SHOWN) });
        refuse(new Error(`The app could not be started on ${now.device.name}${shownArgs(now.args)}:${this.#lines(now.console, SHOWN_LINES)}`));
      });
    });
  }

  #hear(now, line) {
    const { event, params = {} } = eventIn(line) ?? {};
    if (!event) {
      now.console.push({ at: Date.now(), line: line.replace(LOG_MARK, '') });
      if (now.console.length > KEPT_LINES) now.console.shift();
    }
    if (event === 'app.start') Object.assign(now, { id: params.appId, locked: lockedAt(this.#root) });
    if (event === 'app.debugPort') now.uri = params.wsUri;
    if (event === 'app.progress' && params.message) now.doing = params.message.replace(/\.+$/, '');
    if (event !== 'app.started') return false;
    Object.assign(now, { up: true, upAt: Date.now() });
    if (!changedAfter(this.#root, now.begun).includes('pubspec.yaml')) now.native = `${plugins(this.#root, now.device.platform)}`;
    const { begun, builtAt, locked } = now.last ?? { ...now, builtAt: now.upAt };
    writeRecord(this.#root, { uri: now.uri, args: now.args, begun, up: now.upAt, builtAt, locked, build: now.device.simulator && builtNow(this.#root) }, 'launch');
    writeRecord(this.#root, { ...readRecord(this.#root), at: begun });
    return true;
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
    now.left = true;
    if (now.up) now.child.stdin.write(`[{"id":1,"method":"app.stop","params":{"appId":"${now.id}"}}]\n`);
    else now.child?.kill();
    return Promise.race([now.gone, sleep(STOP_WAIT, undefined, { ref: false })]);
  }

  #leave(id) {
    leaveDevice(id);
    this.#devices.delete(id);
  }

  #rest() {
    const at = Math.max(this.#used, readRecord(this.#root).at ?? 0);
    if (this.#now?.up && Date.now() - at > UNUSED) this.#end();
  }

  #end() {
    this.#stop();
    for (const id of this.#devices) this.#leave(id);
  }
}
