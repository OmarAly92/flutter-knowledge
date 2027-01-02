import { execFile } from 'node:child_process';
import { existsSync, realpathSync, statSync, utimesSync } from 'node:fs';
import { join, relative, resolve, sep } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { DartServer } from './dart-server.mjs';
import { IconNames } from './icon-names.mjs';
import { WINDOWS, changedAfter, dartCommand, datedApps, launchOf, packageConfig, packageName, packagesOf, pathInside, readRecord, readText, sourcesNow, standIns, writeRecord } from './project.mjs';
import { phoneOf } from './phone.mjs';
import { SHARP, TABLET } from './pictures.mjs';
import { Refusal } from './refusal.mjs';
import { VmLine, isNear } from './vm-line.mjs';

const CORE_WIDGETS = 'lib/core/widgets/';
const APP_WIDGET = /^(?:Material|Cupertino|Widgets)App\b/;
const SPACER = /^(?:SizedBox|Spacer|\w*Space|Gap)\b/;
const SOURCE = /((?:file:\/\/|package:)[^\s()]+?\.dart):(\d+):(\d+)/;
const RESTART_FILE = /^lib\/main\w*\.dart$|injection\.dart$/;
const ASSET = /(?:^|\/)assets\//;
const TEXT_FILE = /^assets\/translations\//;
const FACTS = new Set(['constraints', 'size']);
const EVALUATE_IN = 'package:flutter/src/widgets/editable_text.dart';
const GROUP = 'flutter-knowledge';
const drawn = (ratio, read) => `() {
  final done = <Object>[];
  final view = WidgetsBinding.instance.renderViews.first;
  (view.debugLayer! as OffsetLayer)
      .toImage(view.paintBounds, pixelRatio: ${ratio})
      .then((image) => ${read})
      .then((read) => done.add(read), onError: (Object error) => done.add('$error'));
  return done;
}()`;
const PNG = 'image.toByteData(format: ui.ImageByteFormat.png).then((data) => data!.buffer.asUint8List().sublist(0))';
const LIGHTS = (columns) => `image.toByteData().then((data) {
        final bytes = data!.buffer.asUint8List();
        final side = image.width / ${columns};
        final lights = bytes.sublist(0, ${columns} * (image.height / side).floor());
        for (var cell = 0; cell < lights.length; cell += 1) {
          var sum = 0;
          var count = 0;
          for (var y = (cell ~/ ${columns} * side).round(); y < (cell ~/ ${columns} + 1) * side - 1; y += 2) {
            for (var x = (cell % ${columns} * side).round(); x < (cell % ${columns} + 1) * side - 1; x += 2) {
              final at = (y * image.width + x) * 4;
              sum += 2126 * bytes[at] + 7152 * bytes[at + 1] + 722 * bytes[at + 2];
              count += 10000;
            }
          }
          lights[cell] = sum ~/ count;
        }
        image.dispose();
        return lights;
      })`;
const BUNDLED = `() {
  final done = <Object>[];
  AssetManifest.loadFromAssetBundle(rootBundle)
      .then((manifest) => rootBundle.loadString('FontManifest.json').then((fonts) => done.add([...manifest.listAssets(), fonts].join('\\n'))))
      .then((_) {}, onError: (Object error) => done.add('$error'));
  return done;
}()`;
export const RENEW = `
  void renew(Element element) {
    element.markNeedsBuild();
    element.visitChildren(renew);
  }
`;
const LOOSEN = {
  from: 'package:flutter/src/rendering/object.dart',
  source: `(RenderObject root) {
  var isStuck = false;
  void visit(RenderObject one) {
    isStuck = isStuck || one._debugDoingThisLayout || one._debugDoingThisResize;
    one._debugDoingThisLayout = false;
    one._debugDoingThisResize = false;
    one.visitChildren(visit);
  }
  visit(root);
  return isStuck;
}`,
};
export const MEND = {
  made: { loosen: LOOSEN },
  source: `(RenderObject root) {
  var isBroken = loosen(root) as bool;
  void visit(RenderObject one) {
    isBroken = isBroken || one is RenderBox && !one.hasSize;
    if (!isBroken) one.visitChildren(visit);
  }
  visit(root);
  if (isBroken) root.reassemble();
}`,
};
const NEW_TEXTS = `() {
  ${RENEW}
  final done = <Object>[];
  dynamic store;
  dynamic shown;
  void visit(Element element) {
    final state = element is StatefulElement ? element.state : null;
    final kind = state.runtimeType.toString();
    if (kind == '_EasyLocalizationState') store = state;
    if (kind == '_LocalizationsState') shown = state;
    if (shown == null) element.visitChildren(visit);
  }
  visit(WidgetsBinding.instance.rootElement!);
  Future<void>.value()
      .then((_) => store.localizationController.loadTranslations())
      .then((_) => shown.load(shown.locale))
      .then((_) => Future<void>.delayed(const Duration(milliseconds: 100)))
      .then((_) => renew(WidgetsBinding.instance.rootElement!))
      .then((_) => done.add('shown'), onError: (Object error) => done.add('$error'));
  return done;
}()`;
const MAX_ERRORS = 5;
const MOST_COMPARED = 300;
const ECHOES = 1000;
const KEEPS_TRIES = 6 * 60 * 60000;
const BUILDS_FOR = 30 * 60000;
const START_UP = 10000;
const SCREEN_WAIT = 20000;
const ANSWER_WAIT = 45000;
const STILL_THERE = 2000;
const LATE_AFTER = 3000;
const AWAY_WIDTH = 390;
const GOES_ON = ['None', 'Resume'];
const HTTP = 'dart:_http';
const NOBODY = 'PROXY 127.0.0.1:9';
const TRIED = 'flutter_knowledge.tried';
const HOLDING = 'holding';
const HELD_WITHIN = 5000;
const HOLD_PACE = 40;
const HOLD = (allowed, passes, isTrial) => `(() {
  final known = <String>{${allowed.map(dart).join(', ')}};
  final passing = <Uri>{};
  void tell(Uri uri) => postEvent(${dart(TRIED)}, <String, String>{'method': HttpProfiler._profile.values.last.method, 'uri': '\$uri'});
  final usual = HttpOverrides.runZoned(() => HttpOverrides.current!);
  final hold = HttpOverrides.runZoned(() => HttpOverrides.current!, findProxyFromEnvironment: (uri, environment) {
    final isKnown = (known.contains('\${uri.host}\${uri.path}') && !StackTrace.current.toString().contains('_WebSocketImpl')) || ${passes};
    if (isKnown) {
      passing.add(uri);
      return usual.findProxyFromEnvironment(uri, environment);
    }
    scheduleMicrotask(() => tell(uri));
    return ${dart(NOBODY)};
  });
  final IOOverrides lines = IOOverrides.current ?? IOOverrides.runZoned(() => IOOverrides.current!);
  final others = IOOverrides.runZoned(() => IOOverrides.current!, socketStartConnect: (host, port, {sourceAddress, sourcePort = 0}) {
    if (port != 9 && StackTrace.current.toString().contains('dart:_http')) {
      final asked = HttpProfiler._profile.values.last;
      final uri = asked.uri;
      final isRead = const ['GET', 'HEAD'].contains(asked.method);
      if (!passing.remove(uri) || !(isRead || ${passes})) {
        tell(uri);
        return Future.error(const SocketException('Failed host lookup'));
      }
    }
    return lines.socketStartConnect(host, port, sourceAddress: sourceAddress, sourcePort: sourcePort);
  });
  final before = _httpConnectionHook;
  if (${isTrial}) return 'held';
  IOOverrides.global = others;
  HttpOverrides.global = hold;
  _httpConnectionHook = (uri) {
    before(uri);
    HttpOverrides.global = hold;
  };
  HttpClient.enableTimelineLogging = true;
  return 'held';
})()`;
const GONE = /disappeared|the app is gone/i;
const RESTARTS_WITHIN = 4000;
const RELOADS_WITHIN = 1200;
const STARTS_WITHIN = 5000;
const SERVICES = { hot_reload: 'reloadSources', hot_restart: 'hotRestart' };
const LISTED = /Device: (.+?) - Package:(?: (\w+))?/;
const FRAME_PAUSE = 5;
const DRAWN_WITHIN = 5000;
const FILL_PACE = 15;
const FRAMES_WAIT = 20000;
const IN_A_FRAME = 'in the middle of a frame';
const ZONE = { backingBufferKind: 'Ring', idAssignmentPolicy: 'AlwaysAllocate', capacity: 512 };
const COLOR = /\u001b\[[\d;]*m/g;
const FOLLOWS = /^RenderBox was not laid out|'!_debugDoingThis(?:Layout|Resize)'|'child\.hasSize'/;
const MISFIT = /^\w+ does not meet its constraints\./;
const LOGGED_ERROR = /\[[\w-]*(?:error|exception|critical|fail)[\w-]*\]|\b\w*(?:Exception|Error)\b/i;

function runDart(root, args, timeout) {
  const dart = dartCommand(root);
  const options = { cwd: root, timeout, maxBuffer: 64 * 1024 * 1024, shell: WINDOWS && dart === 'dart' };
  return new Promise((done) => {
    execFile(dart, args, options, (_, stdout) => done(stdout));
  });
}

function real(path) {
  try {
    return realpathSync(resolve(path));
  } catch {
    return resolve(path);
  }
}

async function daemonsSeenFrom(root) {
  let daemons;
  try {
    daemons = JSON.parse(await runDart(root, ['tooling-daemon', '--list', '--machine'], 10000));
  } catch {
    throw new Refusal('`dart tooling-daemon --list` gave no answer. It needs the Dart SDK 3.13 or newer.');
  }
  return daemons.map(({ wsUri, workspaceRoot, workingDirectory, workspaceRoots = [] }) => {
    const folders = [workspaceRoot, workingDirectory, ...workspaceRoots].filter(Boolean).map(real);
    const exact = folders.includes(root);
    return { wsUri, folders, exact, isAbove: exact || folders.some((folder) => pathInside(folder, root)) };
  });
}

async function compileErrors(root) {
  const report = await runDart(root, ['analyze', '--format=machine', 'lib'], 60000);
  return report.split('\n').flatMap((line) => {
    const [severity, , , file, row, column, , ...message] = line.split('|');
    if (severity !== 'ERROR') return [];
    return [`${message.join('|')} (${pathInside(root, real(file)) ?? file}:${row}:${column})`];
  });
}

function logBlocks(text) {
  const blocks = [];
  let box = null;
  const lines = text.replace(COLOR, '').split('\n').map((line) => line.replace(/^flutter: /, '').trim());
  for (const line of lines.filter(Boolean)) {
    if (line.startsWith('┌')) box = [];
    else if (line.startsWith('└')) {
      if (box) blocks.push(box);
      box = null;
    } else if (box) box.push(line.replace(/^│\s*/, ''));
    else blocks.push([line]);
  }
  return box ? [...blocks, box] : blocks;
}

const betweenFrames = (expression) => `SchedulerBinding.instance.schedulerPhase == SchedulerPhase.idle ? (${expression}) : '${IN_A_FRAME}'`;

const isError = ({ extensionKind }) => extensionKind === 'Flutter.Error';

function recordRequests(line, { id }) {
  return line.ask('ext.dart.io.httpEnableTimelineLogging', { isolateId: id, enabled: 'true' }, STILL_THERE).catch(() => {});
}

function valid(answer) {
  if (answer.type === '@Error') throw new Error(answer.message.split('\n').slice(0, 3).join(' '));
  return answer;
}

function distinct(errors) {
  const isCause = ({ line, at }, index) => !FOLLOWS.test(line) && !(MISFIT.test(line) && errors.slice(0, index).some((other) => other.at === at && !MISFIT.test(other.line)));
  const causes = errors.filter(isCause);
  const found = new Map();
  for (const error of causes.length > 0 ? causes : errors) {
    const id = `${error.key} ${error.at}`;
    const known = found.get(id);
    if (known) known.times += 1;
    else found.set(id, { ...error, times: 1 });
  }
  return [...found.values()];
}

export function dart(text) {
  return JSON.stringify(text).replaceAll('$', '\\$');
}

export function errorLines(errors, details = false) {
  const lines = errors.slice(0, MAX_ERRORS).map(({ line, times, details: text }) => {
    const more = details && text.includes('\n') ? `\n${text.slice(text.indexOf('\n') + 1).replace(/^/gm, '  ')}` : '';
    return `${line}${times > 1 ? `, ${times} times` : ''}${more}`;
  });
  return errors.length > MAX_ERRORS ? [...lines, `…and ${errors.length - MAX_ERRORS} more, often caused by the first.`] : lines;
}

export function markTold(root, errors) {
  const record = readRecord(root);
  const told = { ...record.told };
  for (const [key, old] of new Map(errors.map((error) => [error.key, error.old]))) {
    const times = told[key] ?? 0;
    told[key] = times === 0 && old ? 2 : times + 1;
  }
  writeRecord(root, { ...record, told });
}

export class LiveApp {
  #root;
  #name;
  #server;
  #findLimit;
  #limits;
  #uncaught;
  #own;
  #isAside;
  #icons;
  #apps = [];
  #lines = new Map();
  #seen = new Map();
  #redated = new Map();
  #reloaded = false;

  constructor(root, { find = 15000, uncaught = () => [], own = () => null, isAside = false, ...limits } = {}) {
    this.#root = root;
    this.#uncaught = uncaught;
    this.#own = own;
    this.#isAside = isAside;
    this.#name = packageName(root);
    this.#icons = new IconNames(root);
    this.#findLimit = find;
    this.#limits = limits;
  }

  iconName(glyph) {
    return this.#icons.of(glyph);
  }

  close() {
    this.#server?.close();
    for (const line of this.#lines.values()) line.close();
  }

  async find({ all = false } = {}) {
    const known = all ? [] : await this.#known();
    if (known.length > 0) return known;
    try {
      return await this.#search();
    } catch (error) {
      if (!error.silent) throw error;
      return this.#search();
    }
  }

  async #known() {
    const own = this.#own();
    const isNew = own && !this.#apps.some(({ uri }) => uri === own.uri);
    const known = isNew ? [own, ...this.#apps] : this.#apps;
    if (!known.every(({ uri }) => isNear(uri))) return [];
    const reloaded = this.#reloaded;
    this.#reloaded = false;
    const apps = await Promise.all(known.map((app) => (app === own ? this.#starting(app) : this.#again(app, reloaded))));
    const there = apps.filter((app) => app && !app.quiet);
    if (isNew && there.length > 0) return this.#remember(there);
    this.#apps = there.length === apps.length ? there : [];
    return this.#apps;
  }

  async #starting(app) {
    for (const start = Date.now(); this.#own() && Date.now() - start < STARTS_WITHIN; await sleep(100)) {
      const found = await this.#again(app, true);
      if (found) return found;
    }
    return null;
  }

  async #again(app, reloaded) {
    const { uri, device, exact, isolate } = app;
    const there = () => this.ask({ uri }, 'getVM', undefined, STILL_THERE);
    try {
      const { isolates } = await there().catch(async (error) => {
        if (!error.late || !(await this.#wake(app))) throw error;
        return there();
      });
      return !reloaded && isolates[0]?.id === isolate ? app : await this.#inspect({ uri, device, exact, phone: app.phone, away: app.away });
    } catch {
      return null;
    }
  }

  #remember(apps) {
    this.#forget(apps);
    if (!this.#isAside) writeRecord(this.#root, { apps: apps.map(({ uri, device, exact }) => ({ uri, device, exact })) }, 'found');
    this.#apps = apps.filter(({ quiet }) => !quiet);
    return this.#apps;
  }

  loadedAt({ uri }) {
    return readRecord(this.#root).by?.[uri] ?? 0;
  }

  renew(app) {
    const found = this.#apps.find(({ uri }) => uri === app.uri);
    if (found) this.#apps = this.#apps.map((other) => (other === found ? Object.assign(app, { kept: undefined, zone: undefined, known: undefined }, found) : other));
    return found !== undefined;
  }

  async listed() {
    const listed = new Map();
    for (const { wsUri, exact } of (await daemonsSeenFrom(this.#root)).filter(({ isAbove }) => isAbove)) {
      const near = await this.#appsOf(wsUri);
      for (const { uri, name } of near?.every((app) => isNear(app.uri)) ? near : await this.#appsThroughDart(wsUri)) {
        listed.set(uri, { uri, device: LISTED.exec(name)?.[1] ?? 'the device', exact: exact || listed.get(uri)?.exact });
      }
    }
    return [...listed.values()];
  }

  async elsewhere(device) {
    const isIt = ({ name }) => {
      const [, on, from] = LISTED.exec(name) ?? [];
      return on === device && from === this.#name;
    };
    for (const { wsUri, folders, exact } of await daemonsSeenFrom(this.#root).catch(() => [])) {
      if (!exact && (await this.#appsOf(wsUri))?.some(isIt)) return folders[0];
    }
    return null;
  }

  async #appsOf(daemon) {
    if (!isNear(daemon)) return null;
    const line = new VmLine(daemon);
    try {
      return (await line.ask('ConnectedApp.getVmServices', {}, this.#findLimit)).vmServices;
    } catch (error) {
      return error.refused ? null : [];
    } finally {
      line.close();
    }
  }

  async #appsThroughDart(daemon) {
    const answer = await this.#dart('dtd', { command: 'connect', uri: daemon });
    return [...answer.matchAll(/^- name: (.*)\n\s+uri: (\S+)/gm)].map(([, name, uri]) => ({ name, uri }));
  }

  async #search() {
    const own = this.#own();
    const listed = (await this.listed()).filter(({ uri }) => uri !== own?.uri);
    const apps = (await Promise.all([...(own ? [own] : []), ...listed].map((app) => this.#inspect(app)))).filter(Boolean);
    this.#remember(apps);
    if (apps.length > 0 && apps.every(({ quiet }) => quiet)) {
      const asleep = apps.map(({ device }) => device).join(', ');
      throw Object.assign(new Error(`the app on ${asleep} does not answer. It may be in the background or on a locked device. \`drive_app\` starts one on a simulator.`), { asleep });
    }
    return this.#apps;
  }

  #forget(apps) {
    for (const [uri, line] of this.#lines) {
      if (apps.some((app) => app.uri === uri)) continue;
      line.close();
      this.#lines.delete(uri);
    }
  }

  #loadedAt({ uri }) {
    const { at = 0, by } = readRecord(this.#root);
    return by ? (by[uri] ?? 0) : at;
  }

  #since(app) {
    return Math.max(this.#loadedAt(app), launchOf(this.#root, app.uri).begun ?? app.started);
  }

  changed(app) {
    const since = this.#since(app);
    const now = sourcesNow(this.#root);
    const seen = this.#seen.get(app.uri);
    if (!seen) this.#see(app, since, now);
    const isAnother = ({ file, mtimeMs, stamp }) => seen !== undefined && seen.stamps.get(file) !== stamp && (seen.since === since || mtimeMs <= seen.since);
    const there = new Set(now.map(({ file }) => file));
    const gone = [...(seen?.stamps.keys() ?? [])].filter((file) => file.endsWith('.dart') && !there.has(file));
    return [...now.filter((one) => one.mtimeMs > since || isAnother(one)).map(({ file }) => file), ...gone];
  }

  async meet(app) {
    if (this.#seen.has(app.uri) || launchOf(this.#root, app.uri).uri || this.#loadedAt(app) > app.started) return;
    const isOfThatTime = ({ file, mtimeMs }) => file.endsWith('.dart') && mtimeMs <= app.started && mtimeMs > app.started - BUILDS_FOR;
    const files = sourcesNow(this.#root).filter(isOfThatTime).map(({ file }) => file);
    this.#dateAnew(await this.stale(app, files).catch(() => []));
  }

  #askersOf(gone) {
    const names = gone.map((file) => file.split('/').at(-1));
    const asks = (file) => file.endsWith('.dart') && names.some((name) => readText(this.#root, file).includes(name));
    return gone.length > 0 ? sourcesNow(this.#root).map(({ file }) => file).filter(asks) : [];
  }

  #isThere(file) {
    return existsSync(resolve(this.#root, file));
  }

  #see({ uri }, since, sources) {
    this.#seen.set(uri, { since, stamps: new Map(sources.map(({ file, stamp }) => [file, stamp])) });
  }

  #textsOf(files) {
    return new Map(files.filter((file) => file.endsWith('.dart')).map((file) => [file, readText(this.#root, file)]));
  }

  async stale({ uri }, files, loaded = new Map()) {
    const wanted = new Set(files.filter((file) => file.endsWith('.dart') && this.#isThere(file)).slice(0, MOST_COMPARED));
    if (wanted.size === 0) return [];
    const { isolates } = await this.ask({ uri }, 'getVM');
    const app = { uri, isolate: isolates[0]?.id };
    const { scripts = [] } = await this.ask(app, 'getScripts');
    const beside = new Map(packagesOf(this.#root).filter(({ isOwn }) => isOwn).map(({ name, folder }) => [name, folder]));
    const own = scripts.map((script) => ({ id: script.id, file: this.#sourceOf(script.uri, beside) })).filter(({ file }) => wanted.has(file));
    const running = await Promise.all(own.map(async ({ id, file }) => ({ file, ...(await this.ask(app, 'getObject', { objectId: id })) })));
    if (running.some(({ source }) => typeof source !== 'string')) throw new Error('the running code can not be read');
    const plain = (text) => text.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n');
    const isOld = ({ file, source }) => [readText(this.#root, file), loaded.get(file)].every((text) => text === undefined || plain(source) !== plain(text));
    return [...new Set(running.filter(isOld).map(({ file }) => file))];
  }

  #sourceOf(uri, beside) {
    const [, name, inside] = /^package:([^/]+)\/(.+)$/.exec(uri) ?? [];
    const folder = name !== this.#name && beside.get(name);
    return folder ? relative(this.#root, join(folder, 'lib', inside)).split(sep).join('/') : this.path(uri);
  }

  async #proven(app, changed, load) {
    const [at, loaded] = [Date.now(), this.#textsOf(changed)];
    const answer = { at, ...(await load()) };
    const old = answer.done ? await this.stale(app, changed, loaded).catch(() => null) : [];
    if (old === null) return { ...answer, isUnproven: true };
    if (old.length === 0) return answer;
    this.#dateAnew(old);
    const [from, again] = [Date.now(), this.#textsOf(old)];
    await this.#update(app, 'hot_restart');
    const still = await this.stale(app, old, again).catch(() => old);
    this.#dateAnew(still);
    return { ...answer, at: from, restarted: true, old: still };
  }

  #movedIn(app, changed) {
    const loaded = this.#since(app);
    return changed.filter((file) => (statSync(resolve(this.#root, file), { throwIfNoEntry: false })?.mtimeMs ?? Infinity) <= loaded);
  }

  #missedByTheStart(app, changed) {
    const { begun, up } = launchOf(this.#root, app.uri);
    if (begun === undefined || this.#loadedAt(app) > begun) return [];
    const dated = (file) => (file && statSync(resolve(this.#root, file), { throwIfNoEntry: false })?.mtimeMs) || 0;
    const missed = changed.filter((file) => this.#isThere(file) && dated(file) <= up);
    if (missed.length === 0) return [];
    const { file: packages } = packageConfig(this.#root) ?? {};
    const resolved = dated(packages);
    return [
      ...missed.filter((file) => file !== 'pubspec.yaml'),
      ...(missed.includes('pubspec.yaml') ? changedAfter(this.#root, 0).filter((file) => file.startsWith('assets/')) : []),
      ...(resolved > begun && resolved <= up && resolved >= dated('pubspec.yaml') ? [packages] : []),
    ];
  }

  async reload(app, { restart = false, settles = async () => false } = {}) {
    const record = readRecord(this.#root);
    const { errors: before, last, early } = await this.history(app, record.seen?.[app.uri]);
    const changed = this.changed(app);
    const missed = this.#missedByTheStart(app, changed);
    const sources = sourcesNow(this.#root);
    this.#redated.clear();
    this.#dateAnew([...missed, ...this.#movedIn(app, changed), ...this.#askersOf(changed.filter((file) => !this.#isThere(file)))]);
    const isWanted = restart || missed.length > 0;
    const { at, done, restarted, broken, old = [], isUnproven } = await this.#proven(app, changed, () => this.#bringIn(app, changed, isWanted));
    this.#reloaded = true;
    if (!done || old.length > 0) return { app, broken, old, errors: [] };
    this.#see(app, Math.max(at, launchOf(this.#root, app.uri).begun ?? app.started), sources.map((one) => this.#redated.get(one.file) ?? one));
    const most = restarted ? RESTARTS_WITHIN : RELOADS_WITHIN;
    await Promise.race([sleep(most), settles(app).then((settled) => settled || sleep(most))]);
    const { startup = [] } = record;
    const known = new Set([...before.map(({ key }) => key), ...(restarted ? [...startup, ...early] : [])]);
    const { errors } = await this.history(app, last);
    const told = Object.fromEntries(errors.map(({ key }) => [key, record.told?.[key] ?? 0]));
    const seen = { ...record.seen, [app.uri]: last };
    writeRecord(this.#root, { at, by: datedApps(record.by, app.uri, at), seen, told, startup: restarted ? Object.keys(told) : startup, asides: readRecord(this.#root).asides });
    return { app, restarted, isUnproven, fellBack: restarted && !isWanted, errors: errors.map((error) => ({ ...error, old: known.has(error.key), told: told[error.key] })) };
  }

  async #bringIn(app, changed, restart) {
    const newBundle = changed.includes('pubspec.yaml');
    const broken = newBundle ? await compileErrors(this.#root) : [];
    if (broken.length > 0) return { broken };
    const gone = newBundle ? await this.#goneAssets(app) : [];
    const assets = changed.filter((file) => ASSET.test(file));
    const removeStandIns = standIns(this.#root, gone);
    try {
      const kept = restart || changed.some((file) => RESTART_FILE.test(file)) || (await this.#keepsDrawing(app, assets));
      if (!kept && (await this.#update(app, 'hot_reload', assets)) && (await this.#showsTexts(app, assets))) return { done: true, restarted: false };
      if (await this.#update(app, 'hot_restart', assets)) return { done: true, restarted: true };
      const reasons = await compileErrors(this.#root);
      return { broken: reasons, done: reasons.length === 0 && (await this.#update(app, 'hot_restart', assets)), restarted: true };
    } finally {
      removeStandIns();
      if (gone.length > 0) await this.#update(app, 'hot_reload');
    }
  }

  async #bundled(app) {
    const bundled = await this.#later(app, BUNDLED).then((found) => this.#text(app, found)).catch(() => '');
    return [...new Set(bundled.match(/(?<![^\n"])assets\/[^\n"]+/g))];
  }

  async #goneAssets(app) {
    return (await this.#bundled(app)).filter((file) => !existsSync(join(this.#root, file)));
  }

  async #keepsDrawing(app, assets) {
    const drawings = assets.filter((file) => file.endsWith('.svg'));
    return drawings.some((file) => !file.startsWith('assets/')) || (drawings.length > 0 && (await this.#bundled(app)).some((file) => drawings.includes(file)));
  }

  async #showsTexts(app, assets) {
    if (!assets.some((file) => TEXT_FILE.test(file))) return true;
    const shown = await this.#later(app, NEW_TEXTS).catch(() => null);
    return shown?.valueAsString === 'shown';
  }

  #lastReload(app) {
    return Math.max(readRecord(this.#root).seen?.[app.uri] ?? 0, app.started);
  }

  async errors(app) {
    return (await this.history(app, this.#lastReload(app))).errors;
  }

  noteTry({ uri }, from, to, isLast) {
    const { asides = {}, ...record } = readRecord(this.#root);
    const isRecent = ([, end]) => to - end < KEEPS_TRIES;
    const kept = Object.entries({ ...asides, [uri]: [...(asides[uri] ?? []), [from, isLast ? to + ECHOES : to]] }).map(([app, spans]) => [app, spans.filter(isRecent)]);
    writeRecord(this.#root, { ...record, asides: Object.fromEntries(kept.filter(([, spans]) => spans.length > 0)) });
  }

  endTry({ uri }, at) {
    const { asides = {}, ...record } = readRecord(this.#root);
    if (asides[uri]?.at(-1)[1] > at) writeRecord(this.#root, { ...record, asides: { ...asides, [uri]: asides[uri].map(([from, to]) => [from, Math.min(to, at)]) } });
  }

  #isOutsideOfTries({ uri }) {
    const spans = readRecord(this.#root).asides?.[uri] ?? [];
    return ({ timestamp }) => !spans.some(([from, to]) => timestamp > from && timestamp <= to);
  }

  async loggedErrors(app, since = this.#lastReload(app)) {
    const streams = await Promise.all(['Stdout', 'Logging'].map((stream) => this.stream(app, stream)));
    const isOutside = this.#isOutsideOfTries(app);
    const recent = streams.map((history) => history.filter((event) => event.timestamp > since && isOutside(event)));
    const text = recent.map((events) =>
      events.map(({ bytes, logRecord }) => (logRecord ? `${logRecord.message.valueAsString}\n` : Buffer.from(bytes ?? '', 'base64').toString())).join(''),
    );
    const blocks = text.flatMap(logBlocks).filter((block) => LOGGED_ERROR.test(block.slice(0, 2).join(' ')));
    return [...new Set(blocks.map((block) => this.#logged(block)))].slice(-MAX_ERRORS);
  }

  async screen(app) {
    const inspect = (method, args) => this.ask(app, `ext.flutter.inspector.${method}`, args);
    const tree = await inspect('getRootWidgetTree', {
      groupName: GROUP,
      isSummaryTree: 'true',
      withPreviews: 'true',
      fullDetails: 'true',
    });
    const selected = await inspect('getSelectedSummaryWidget', { objectGroup: GROUP }).catch(() => ({}));
    return { widgets: this.#outline(tree.result), selected: selected.result && this.#widget(selected.result) };
  }

  async evaluate(app, expression, options) {
    return this.#text(app, await this.run(app, expression, options));
  }

  async repeat(app, expression, options = {}) {
    const call = async () => {
      const targetId = await this.keep(app, `() => ${options.library ? expression : betweenFrames(expression)}`, options);
      const given = { targetId, selector: 'call', argumentIds: [], disableBreakpoints: true, ...(await this.#passing(app)) };
      return this.#betweenFrames(() => this.ask(app, 'invoke', given));
    };
    const answer = await call();
    if (answer.type !== 'Sentinel') return this.#text(app, answer);
    app.kept.clear();
    return this.#text(app, await call());
  }

  async using(app, made, expression) {
    return this.#text(app, await this.#using(app, made, expression));
  }

  async given(app, made, expression) {
    return this.object(app, (await this.#using(app, made, expression)).id);
  }

  async awaited(app, made, expression, wait) {
    const { id } = await this.#using(app, made, expression);
    const found = await this.#filled(app, id, wait);
    return found && this.#text(app, found);
  }

  #using(app, made, expression) {
    const call = async () => this.run(app, expression, { scope: await this.#scope(app, made) });
    return call().catch((error) => {
      if (!error.refused) throw error;
      app.kept.clear();
      return call();
    });
  }

  keep(app, source, options = {}) {
    const key = JSON.stringify([source, options]);
    app.kept ??= new Map();
    if (!app.kept.has(key)) {
      const kept = this.#make(app, source, options);
      kept.catch(() => app.kept.delete(key));
      app.kept.set(key, kept);
    }
    return app.kept.get(key);
  }

  async #make(app, source, { made, from, library, scope }) {
    const place = from ? app.libraries.find(({ uri }) => uri === from)?.id : library;
    if (from && !place) throw new Error(`the app has no ${from}`);
    return (await this.run(app, source, { library: place, scope: made ? { ...scope, ...(await this.#scope(app, made)) } : scope })).id;
  }

  async #scope(app, made) {
    return Object.fromEntries(await Promise.all(Object.entries(made).map(async ([name, { source, ...options }]) => [name, await this.keep(app, source, options)])));
  }

  async #passing(app) {
    app.zone ??= isNear(app.uri) ? this.ask(app, 'createIdZone', ZONE).then(({ id }) => ({ idZoneId: id }), () => ({})) : {};
    return app.zone;
  }

  async showsScreen(app) {
    for (const start = Date.now(); Date.now() - start < SCREEN_WAIT; await sleep(200)) {
      const shown = await this.evaluate(app, `'\${WidgetsBinding.instance.debugDidSendFirstFrameEvent}'`).catch(() => '');
      if (shown === 'true') return true;
      if (Date.now() - start > SCREEN_WAIT / 4 && (await this.errors(app)).length > 0) return false;
    }
    return false;
  }

  picture(app, scale = `(view.paintBounds.shortestSide / view.flutterView.devicePixelRatio < ${TABLET} ? ${SHARP} : 1)`) {
    return this.#drawn(app, drawn(`${scale} / view.flutterView.devicePixelRatio`, PNG));
  }

  lights(app, columns) {
    return this.#drawn(app, drawn(1, LIGHTS(columns)));
  }

  async #drawn(app, expression) {
    const found = await this.#later(app, expression);
    if (!found) throw new Error('the app drew no picture in 5 seconds');
    if (found.kind === 'String') throw new Error(found.valueAsString);
    return (await this.object(app, found.id)).bytes;
  }

  async #later(app, expression) {
    const { id } = await this.run(app, expression);
    return this.#filled(app, id, DRAWN_WITHIN);
  }

  async #filled(app, id, wait) {
    for (const start = Date.now(); Date.now() - start < wait; await sleep(FILL_PACE)) {
      const [found] = (await this.object(app, id)).elements;
      if (found) return found;
    }
    return undefined;
  }

  async run(app, expression, { library = app.library, scope } = {}) {
    const given = { targetId: library, expression: library === app.library ? betweenFrames(expression) : expression, scope, disableBreakpoints: true };
    return this.#betweenFrames(() => this.ask(app, 'evaluate', given));
  }

  async #betweenFrames(call) {
    for (const start = Date.now(); ; await sleep(FRAME_PAUSE)) {
      const answer = valid(await call());
      if (answer.valueAsString !== IN_A_FRAME) return answer;
      if (Date.now() - start > FRAMES_WAIT) throw new Refusal(`the app has been at work on one frame for ${FRAMES_WAIT / 1000} seconds and can't be read meanwhile. Its console has what it does.`);
    }
  }

  async #text(app, { id, valueAsString, valueAsStringIsTruncated }) {
    return valueAsStringIsTruncated ? (await this.object(app, id)).valueAsString : valueAsString;
  }

  object(app, objectId) {
    return this.ask(app, 'getObject', { objectId });
  }

  async #dart(name, args, limit) {
    if (!this.#server || this.#server.closed) this.#server = new DartServer(this.#root, this.#limits);
    return (await this.#server.call(name, args, limit)).join('\n');
  }

  async #update(app, tool, assets = []) {
    if (await this.#loads(app, tool)) return true;
    this.#dateAnew(assets);
    return false;
  }

  async #loads(app, tool) {
    const line = isNear(app.uri) && this.#line(app);
    const service = line && (await line.service(SERVICES[tool], STILL_THERE).catch(() => undefined));
    if (!service) return /succeeded/i.test(await this.#dart(tool, { appUri: app.uri }));
    try {
      const { type, success } = await line.ask(service, { isolateId: app.isolate, pause: false }, this.#limits.limit ?? ANSWER_WAIT);
      return type === 'Success' || success === true;
    } catch (error) {
      if (!error.refused) throw error;
      return false;
    }
  }

  #dateAnew(files) {
    const now = new Date();
    for (const file of files) {
      const path = resolve(this.#root, file);
      if (!existsSync(path)) continue;
      utimesSync(path, now, now);
      const { ino, mtimeMs, size } = statSync(path);
      this.#redated.set(file, { file, stamp: `${ino} ${mtimeMs} ${size}` });
    }
  }

  ask(app, method, args, limit) {
    const asked = isNear(app.uri) ? this.#askDirectly(app, method, args, limit ?? this.#limits.limit ?? ANSWER_WAIT) : this.#askThroughDart(app, method, args, limit);
    return asked.catch((error) => {
      throw GONE.test(error.message) ? Object.assign(new Refusal(error.message), { gone: true }) : error;
    });
  }

  async #askThroughDart(app, method, args, limit) {
    const given = {
      command: 'callMethod',
      appUri: app.uri,
      method,
      ...(app.isolate && { isolateId: app.isolate }),
      ...(args && { arguments: args }),
    };
    const answer = await this.#dart('vm_service', given, limit);
    try {
      return JSON.parse(answer);
    } catch {
      throw Object.assign(new Error(answer.split('\n')[0].slice(0, 300)), { refused: true });
    }
  }

  async #askDirectly(app, method, args, limit) {
    const line = this.#line(app);
    if (!app.isolate) return line.ask(method, args ?? {}, limit);
    const asked = line.ask(method, { isolateId: app.isolate, ...args }, limit);
    const end = new AbortController();
    const late = sleep(LATE_AFTER, undefined, { signal: end.signal }).then(() => this.#checkIsolate(app), () => {}).then(() => asked);
    try {
      const answer = await Promise.race([asked, late]);
      if (answer.type === 'Sentinel') await this.#checkIsolate(app);
      return answer;
    } catch (error) {
      if (error.refused) await this.#checkIsolate(app);
      throw error;
    } finally {
      end.abort();
    }
  }

  phone(app) {
    app.phone ??= phoneOf(this, app, this.#root).catch(() => undefined);
    return app.phone;
  }

  async #wake(app) {
    const phone = await Promise.race([app.phone, sleep(0)]);
    if (!phone) return false;
    app.waking ??= phone
      .shot(AWAY_WIDTH)
      .catch(() => ({}))
      .then(async ({ picture }) => {
        if (await phone.isInFront?.()) return;
        app.away = { picture };
        await phone.front();
      })
      .finally(() => (app.waking = undefined));
    return app.waking.then(() => true, () => false);
  }

  async #checkIsolate(app) {
    const isolate = this.#line(app).ask('getIsolate', { isolateId: app.isolate }, STILL_THERE);
    const { type, pauseEvent: { kind = 'None', topFrame } = {} } = await isolate.catch(({ late }) => (late && this.#wake(app), {}));
    if (type === 'Sentinel') throw new Refusal('the app was restarted or closed meanwhile, not by this call. Look at it again before you go on.');
    if (GOES_ON.includes(kind)) return;
    const { script, line } = topFrame?.location ?? {};
    const place = script && ` at ${this.path(script.uri) ?? script.uri.split('/').at(-1)}${line ? `:${line}` : ''}`;
    throw new Refusal(`a debugger holds the app${place ?? ''}, so it neither draws nor answers. It goes on when the user resumes it there.`);
  }

  #line({ uri }) {
    if (this.#lines.get(uri)?.closed !== false) {
      const line = new VmLine(uri);
      line.follow('Isolate', ({ kind, isolate }) => kind === 'IsolateRunnable' && recordRequests(line, isolate), STILL_THERE).catch(() => {});
      this.#lines.set(uri, line);
    }
    return this.#lines.get(uri);
  }

  async follow(uri) {
    if (!isNear(uri)) return;
    const line = this.#line({ uri });
    const { isolates } = await line.ask('getVM', {}, STILL_THERE).catch(() => ({ isolates: [] }));
    await Promise.all(isolates.map((isolate) => recordRequests(line, isolate)));
  }

  async #inspect(app) {
    try {
      const isolate = (await this.ask(app, 'getVM', undefined, this.#findLimit)).isolates[0].id;
      const { known } = this.#apps.find((other) => other.uri === app.uri && other.isolate === isolate) ?? {};
      const found = { ...app, isolate, known };
      const { rootLib, startTime, extensionRPCs = [], libraries = [] } = await this.ask(found, 'getIsolate', undefined, this.#findLimit);
      if (!extensionRPCs.includes('ext.flutter.reassemble')) return null;
      const uris = [rootLib.uri, `package:${this.#name}/main.dart`];
      const files = (await this.ask(found, 'lookupResolvedPackageUris', { uris, local: true })).uris.filter(Boolean);
      const ours = files.length === 0 ? app.exact : files.some((uri) => this.path(uri));
      const library = libraries.find(({ uri }) => uri === EVALUATE_IN)?.id;
      return ours ? { ...found, main: rootLib.uri.split('/').at(-1), started: startTime, library, libraries, http: extensionRPCs.includes('ext.dart.io.getHttpProfile') } : null;
    } catch (error) {
      if (error.silent) throw error;
      return error.late && app.exact ? { ...app, quiet: true } : null;
    }
  }

  async stream(app, stream) {
    if (isNear(app.uri)) return this.#line(app).events(stream, this.#limits.limit ?? ANSWER_WAIT);
    return (await this.ask({ uri: app.uri }, 'getStreamHistory', { stream })).history;
  }

  async holding(app, allowed, passes, work) {
    const library = app.libraries.find(({ uri }) => uri === HTTP)?.id;
    const trial = library && isNear(app.uri) && (await this.run(app, HOLD(allowed, passes, true), { library }).catch(() => undefined));
    if (trial?.valueAsString !== 'held') return undefined;
    const line = new VmLine(app.uri);
    const ask = (method, given) => line.ask(method, given, ANSWER_WAIT);
    const flag = (value) => ask('setFlag', { name: 'pause_isolates_on_start', value });
    const hold = async (isolateId) => {
      for (const start = Date.now(); Date.now() - start < HELD_WITHIN; await sleep(HOLD_PACE)) {
        const { runnable, libraries = [] } = await ask('getIsolate', { isolateId });
        const targetId = runnable && libraries.find(({ uri }) => uri === HTTP)?.id;
        if (!targetId) continue;
        await ask('evaluate', { isolateId, targetId, expression: HOLD(allowed, passes, false), disableBreakpoints: true });
        return ask('resume', { isolateId });
      }
      return undefined;
    };
    const tried = [];
    try {
      await line.follow('Debug', ({ kind, isolate }) => kind === 'PauseStart' && hold(isolate.id).catch(() => {}), ANSWER_WAIT);
      await line.follow('Extension', ({ extensionKind, extensionData, isolate }) => extensionKind === TRIED && tried.push({ ...extensionData, isolate: isolate.id }), ANSWER_WAIT);
      writeRecord(this.#root, { uri: app.uri }, HOLDING);
      await flag('true');
      tried.length = 0;
      return await work(() => tried.splice(0).filter(({ isolate }) => isolate !== app.isolate));
    } finally {
      await flag('false').then(() => writeRecord(this.#root, {}, HOLDING), () => {});
      line.close();
    }
  }

  async letGo(app) {
    if (readRecord(this.#root, HOLDING).uri !== app.uri) return;
    writeRecord(this.#root, {}, HOLDING);
    await this.ask(app, 'setFlag', { name: 'pause_isolates_on_start', value: 'false' }).catch(() => {});
  }

  async history(app, since = 0) {
    const history = await this.stream(app, 'Extension');
    const reports = this.#reports(app, history);
    const isOutside = this.#isOutsideOfTries(app);
    return {
      errors: this.distinctErrors(reports.filter((report) => report.timestamp > since && isOutside(report))),
      early: reports.filter(({ timestamp }) => timestamp < app.started + START_UP).map((report) => this.#describe(report).key),
      last: Math.max(history.at(-1)?.timestamp ?? 0, reports.at(-1)?.timestamp ?? 0),
    };
  }

  async errorReports(app) {
    return this.#reports(app, await this.stream(app, 'Extension'));
  }

  #reports(app, history) {
    return [...history.filter(isError), ...this.#uncaught(app)].sort((one, other) => one.timestamp - other.timestamp);
  }

  distinctErrors(reports) {
    const firstSinceReload = reports.findLastIndex(({ extensionData }) => extensionData?.errorsSinceReload === 0);
    return distinct(reports.slice(Math.max(firstSinceReload, 0)).map((report) => this.#describe(report)));
  }

  path(uri) {
    const own = `package:${this.#name}/`;
    if (uri.startsWith(own)) return `lib/${uri.slice(own.length)}`;
    return uri.startsWith('file:') ? pathInside(this.#root, real(fileURLToPath(uri))) : null;
  }

  #place(line) {
    const [, uri, row, column] = SOURCE.exec(line) ?? [];
    const path = uri && this.path(uri);
    return path ? { path, at: `${path}:${row}:${column}` } : null;
  }

  #logged(block) {
    const stack = block.findIndex((line) => /^(?:StackTrace:|#\d)/.test(line));
    const place = block.map((line) => this.#place(line)).find(Boolean);
    const message = (stack < 0 ? block : block.slice(0, stack)).slice(0, 4).join(' ').slice(0, 300);
    return `${message}${place ? ` (${place.at})` : ''}`;
  }

  #describe({ extensionData, uncaught }) {
    return uncaught ? this.#describeUncaught(uncaught) : this.#describeReport(extensionData);
  }

  #describeUncaught(block) {
    const place = block.map((line) => this.#place(line)).find(Boolean);
    return {
      key: `${block[0].replace(/#\w+|\d+/g, '')} ${place?.path ?? ''}`,
      at: place?.at ?? '',
      line: `Uncaught: ${this.#logged(block)}`,
      details: block.join('\n').slice(0, 3000),
    };
  }

  #describeReport(report) {
    const nodes = [];
    const facts = [];
    const visit = (node) => {
      const parts = [...(node.properties ?? []), ...(node.children ?? [])];
      if (node.type === 'DiagnosticableTreeNode') {
        facts.push(...parts.filter(({ name }) => FACTS.has(name)).map(({ name, description }) => `${name}: ${description}`));
        return;
      }
      nodes.push(node);
      parts.forEach(visit);
    };
    report.properties.forEach(visit);
    const summary = nodes.find(({ type }) => type === 'ErrorSummary')?.description ?? report.description;
    const title = summary.split('\n').find((line) => line.trim())?.trim() ?? report.description;
    const places = nodes.flatMap(({ description }) => {
      const place = this.#place(description);
      return place ? [{ ...place, frame: /^#\d/.test(description) }] : [];
    });
    const frames = places.filter(({ frame }) => frame);
    const thrown = frames[0] ?? places[0];
    const widget = places.find(({ frame, path }) => !frame && path !== thrown.path);
    const where = thrown ? ` (${thrown.at}${widget ? `, in the widget at ${widget.at}` : ''})` : '';
    const hints = nodes.filter(({ type }) => type === 'ErrorHint').map(({ description }) => description);
    return {
      key: `${title.replace(/#\w+|\d+/g, '')} ${thrown?.path ?? ''}`,
      at: thrown?.at ?? '',
      line: `${title.slice(0, 200)}${where}`,
      details: [summary, ...facts, ...hints, ...frames.slice(0, 8).map(({ at }) => `called at ${at}`)].join('\n').slice(0, 3000),
    };
  }

  #widget(node) {
    const { file, line } = node.creationLocation ?? {};
    const path = file && this.path(file);
    return path ? { name: node.description.replace(/-\[.*\]$/, ''), text: node.textPreview, path, line } : null;
  }

  #outline(root) {
    let widgets = [];
    const visit = (node, depth, owner) => {
      const app = APP_WIDGET.test(node.description);
      if (app) widgets = [];
      const widget = app ? null : this.#widget(node);
      const shown = widget && !(owner && widget.path.startsWith(CORE_WIDGETS));
      if (shown) widgets.push({ ...widget, depth });
      else if (owner && node.textPreview) owner.text ??= node.textPreview;
      const next = shown ? widgets.at(-1) : app ? null : owner;
      for (const child of node.children ?? []) visit(child, app ? 0 : depth + (shown ? 1 : 0), next);
    };
    visit(root, 0, null);
    const leaf = (index) => (widgets[index + 1]?.depth ?? 0) <= widgets[index].depth;
    return widgets.filter(({ name, text }, index) => text || !leaf(index) || !SPACER.test(name));
  }
}
