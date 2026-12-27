import { execFile } from 'node:child_process';
import { existsSync, realpathSync, statSync, utimesSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { DartServer } from './dart-server.mjs';
import { WINDOWS, changedAfter, dartCommand, packageConfig, packageName, pathInside, readRecord, standIns, writeRecord } from './project.mjs';
import { Refusal } from './refusal.mjs';

const CORE_WIDGETS = 'lib/core/widgets/';
const APP_WIDGET = /^(?:Material|Cupertino|Widgets)App\b/;
const SPACER = /^(?:SizedBox|Spacer|\w*Space|Gap)\b/;
const SOURCE = /((?:file:\/\/|package:)[^\s()]+?\.dart):(\d+):(\d+)/;
const RESTART_FILE = /^lib\/main\w*\.dart$|injection\.dart$/;
const TEXT_FILE = /^assets\/translations\//;
const FACTS = new Set(['constraints', 'size']);
const EVALUATE_IN = 'package:flutter/src/widgets/editable_text.dart';
const GROUP = 'flutter-knowledge';
const picture = (scale) => `() {
  final done = <Object>[];
  final view = WidgetsBinding.instance.renderViews.first;
  (view.debugLayer! as OffsetLayer)
      .toImage(view.paintBounds, pixelRatio: ${scale} / view.flutterView.devicePixelRatio)
      .then((image) => image.toByteData(format: ui.ImageByteFormat.png))
      .then((data) => done.add(data!.buffer.asUint8List().sublist(0)), onError: (Object error) => done.add('$error'));
  return done;
}()`;
const BUNDLED = `() {
  final done = <Object>[];
  AssetManifest.loadFromAssetBundle(rootBundle)
      .then((manifest) => rootBundle.loadString('FontManifest.json').then((fonts) => done.add([...manifest.listAssets(), fonts].join('\\n'))))
      .then((_) {}, onError: (Object error) => done.add('$error'));
  return done;
}()`;
const NEW_TEXTS = `() {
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
      .then((_) => WidgetsBinding.instance.reassembleApplication())
      .then((_) => done.add('shown'), onError: (Object error) => done.add('$error'));
  return done;
}()`;
const MAX_ERRORS = 5;
const START_UP = 10000;
const SCREEN_WAIT = 20000;
const COLOR = /\u001b\[[\d;]*m/g;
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

async function daemonsFor(root) {
  let daemons;
  try {
    daemons = JSON.parse(await runDart(root, ['tooling-daemon', '--list', '--machine'], 10000));
  } catch {
    throw new Refusal('`dart tooling-daemon --list` gave no answer. It needs the Dart SDK 3.13 or newer.');
  }
  return daemons.flatMap(({ wsUri, workspaceRoot, workingDirectory, workspaceRoots = [] }) => {
    const folders = [workspaceRoot, workingDirectory, ...workspaceRoots].filter(Boolean).map(real);
    const exact = folders.includes(root);
    return exact || folders.some((folder) => pathInside(folder, root)) ? [{ wsUri, exact }] : [];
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

const isError = ({ extensionKind }) => extensionKind === 'Flutter.Error';

function valid(answer) {
  if (answer.type === '@Error') throw new Error(answer.message.split('\n').slice(0, 3).join(' '));
  return answer;
}

function distinct(errors) {
  const causes = errors.filter(({ line }) => !line.startsWith('RenderBox was not laid out'));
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

  constructor(root, { find = 15000, uncaught = () => [], ...limits } = {}) {
    this.#root = root;
    this.#uncaught = uncaught;
    this.#name = packageName(root);
    this.#findLimit = find;
    this.#limits = limits;
  }

  close() {
    this.#server?.close();
  }

  async find() {
    try {
      return await this.#apps();
    } catch (error) {
      if (!error.silent) throw error;
      return this.#apps();
    }
  }

  async listed() {
    const listed = new Map();
    for (const { wsUri, exact } of await daemonsFor(this.#root)) {
      const answer = await this.#dart('dtd', { command: 'connect', uri: wsUri });
      for (const [, title, uri] of answer.matchAll(/^- name: (.*)\n\s+uri: (\S+)/gm)) {
        const device = /Device: (.+?) - Package:/.exec(title)?.[1] ?? 'the device';
        listed.set(uri, { uri, device, exact: exact || listed.get(uri)?.exact });
      }
    }
    return [...listed.values()];
  }

  async #apps() {
    const apps = (await Promise.all((await this.listed()).map((app) => this.#inspect(app)))).filter(Boolean);
    writeRecord(this.#root, { apps: apps.map(({ uri, device, exact }) => ({ uri, device, exact })) }, 'found');
    if (apps.length > 0 && apps.every(({ quiet }) => quiet)) {
      const asleep = apps.map(({ device }) => device).join(', ');
      throw Object.assign(new Error(`the app on ${asleep} does not answer. It may be in the background or on a locked device. \`drive_app\` starts one on a simulator.`), { asleep });
    }
    return apps.filter(({ quiet }) => !quiet);
  }

  changed(app) {
    const { uri, begun } = readRecord(this.#root, 'launch');
    return changedAfter(this.#root, Math.max(readRecord(this.#root).at ?? 0, uri === app.uri ? begun : app.started));
  }

  #missedByTheStart(app, changed) {
    const { uri, begun, up } = readRecord(this.#root, 'launch');
    if (uri !== app.uri || (readRecord(this.#root).at ?? 0) > begun) return [];
    const dated = (file) => (file && statSync(resolve(this.#root, file), { throwIfNoEntry: false })?.mtimeMs) || 0;
    const missed = changed.filter((file) => dated(file) <= up);
    if (missed.length === 0) return [];
    const { file: packages } = packageConfig(this.#root) ?? {};
    const resolved = dated(packages);
    return [
      ...missed.filter((file) => file !== 'pubspec.yaml'),
      ...(missed.includes('pubspec.yaml') ? changedAfter(this.#root, 0).filter((file) => file.startsWith('assets/')) : []),
      ...(resolved > begun && resolved <= up && resolved >= dated('pubspec.yaml') ? [packages] : []),
    ];
  }

  async reload(app, { restart = false } = {}) {
    const record = readRecord(this.#root);
    const { errors: before, last, early } = await this.history(app, record.seen?.[app.uri]);
    const changed = this.changed(app);
    const missed = this.#missedByTheStart(app, changed);
    this.#dateAnew(missed);
    const isWanted = restart || missed.length > 0;
    const { done, restarted, broken } = await this.#bringIn(app, changed, isWanted);
    if (!done) return { app, broken, errors: [] };
    const at = Date.now();
    await sleep(restarted ? 4000 : 1200);
    const { startup = [] } = record;
    const known = new Set([...before.map(({ key }) => key), ...(restarted ? [...startup, ...early] : [])]);
    const { errors } = await this.history(app, last);
    const told = Object.fromEntries(errors.map(({ key }) => [key, record.told?.[key] ?? 0]));
    const seen = { ...record.seen, [app.uri]: last };
    writeRecord(this.#root, { at, seen, told, startup: restarted ? Object.keys(told) : startup });
    return { app, restarted, fellBack: restarted && !isWanted, errors: errors.map((error) => ({ ...error, old: known.has(error.key), told: told[error.key] })) };
  }

  async #bringIn(app, changed, restart) {
    const newBundle = changed.includes('pubspec.yaml');
    const broken = newBundle ? await compileErrors(this.#root) : [];
    if (broken.length > 0) return { broken };
    const gone = newBundle ? await this.#goneAssets(app) : [];
    const assets = changed.filter((file) => file.startsWith('assets/'));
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
    return drawings.length > 0 && (await this.#bundled(app)).some((file) => drawings.includes(file));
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

  async loggedErrors(app, since = this.#lastReload(app)) {
    const streams = await Promise.all(['Stdout', 'Logging'].map((stream) => this.stream(app, stream)));
    const recent = streams.map((history) => history.filter(({ timestamp }) => timestamp > since));
    const text = recent.map((events) =>
      events.map(({ bytes, logRecord }) => (bytes ? Buffer.from(bytes, 'base64').toString() : `${logRecord.message.valueAsString}\n`)).join(''),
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

  async repeat(app, expression, options) {
    app.kept ??= new Map();
    if (!app.kept.has(expression)) app.kept.set(expression, (await this.run(app, `() => ${expression}`, options)).id);
    const given = { targetId: app.kept.get(expression), selector: 'call', argumentIds: [], disableBreakpoints: true };
    return this.#text(app, valid(await this.ask(app, 'invoke', given)));
  }

  async showsScreen(app) {
    for (const start = Date.now(); Date.now() - start < SCREEN_WAIT; await sleep(200)) {
      const shown = await this.evaluate(app, `'\${WidgetsBinding.instance.debugDidSendFirstFrameEvent}'`).catch(() => '');
      if (shown === 'true') return true;
      if (Date.now() - start > SCREEN_WAIT / 4 && (await this.errors(app)).length > 0) return false;
    }
    return false;
  }

  async picture(app, scale = 1) {
    const found = await this.#later(app, picture(scale));
    if (!found) throw new Error('the app drew no picture in 5 seconds');
    if (found.kind === 'String') throw new Error(found.valueAsString);
    return (await this.#object(app, found.id)).bytes;
  }

  async #later(app, expression) {
    const { id } = await this.run(app, expression);
    for (let count = 0; count < 100; count += 1) {
      const [found] = (await this.#object(app, id)).elements;
      if (found) return found;
      await sleep(50);
    }
    return null;
  }

  async run(app, expression, { library = app.library, scope } = {}) {
    return valid(await this.ask(app, 'evaluate', { targetId: library, expression, scope, disableBreakpoints: true }));
  }

  async #text(app, { id, valueAsString, valueAsStringIsTruncated }) {
    return valueAsStringIsTruncated ? (await this.#object(app, id)).valueAsString : valueAsString;
  }

  #object(app, objectId) {
    return this.ask(app, 'getObject', { objectId });
  }

  async #dart(name, args, limit) {
    if (!this.#server || this.#server.closed) this.#server = new DartServer(this.#root, this.#limits);
    return (await this.#server.call(name, args, limit)).join('\n');
  }

  async #update(app, tool, assets = []) {
    if (/succeeded/i.test(await this.#dart(tool, { appUri: app.uri }))) return true;
    this.#dateAnew(assets);
    return false;
  }

  #dateAnew(files) {
    const now = new Date();
    for (const path of files.map((file) => resolve(this.#root, file))) if (existsSync(path)) utimesSync(path, now, now);
  }

  async ask(app, method, args, limit) {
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
      throw new Error(answer.split('\n')[0].slice(0, 300));
    }
  }

  async #inspect(app) {
    try {
      const isolate = (await this.ask(app, 'getVM', undefined, this.#findLimit)).isolates[0].id;
      const found = { ...app, isolate };
      const { rootLib, startTime, extensionRPCs = [], libraries = [] } = await this.ask(found, 'getIsolate', undefined, this.#findLimit);
      if (!extensionRPCs.includes('ext.flutter.reassemble')) return null;
      const uris = [rootLib.uri, `package:${this.#name}/main.dart`];
      const files = (await this.ask(found, 'lookupResolvedPackageUris', { uris, local: true })).uris.filter(Boolean);
      const ours = files.length === 0 ? app.exact : files.some((uri) => this.path(uri));
      return ours ? { ...found, started: startTime, library: libraries.find(({ uri }) => uri === EVALUATE_IN)?.id, http: extensionRPCs.includes('ext.dart.io.getHttpProfile') } : null;
    } catch (error) {
      if (error.silent) throw error;
      return error.late && app.exact ? { ...app, quiet: true } : null;
    }
  }

  async stream(app, stream) {
    return (await this.ask({ uri: app.uri }, 'getStreamHistory', { stream })).history;
  }

  async history(app, since = 0) {
    const history = await this.stream(app, 'Extension');
    const reports = this.#reports(app, history);
    return {
      errors: this.distinctErrors(reports.filter(({ timestamp }) => timestamp > since)),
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
