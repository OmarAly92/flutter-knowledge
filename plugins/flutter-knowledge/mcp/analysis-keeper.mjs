#!/usr/bin/env node

import { spawn } from 'node:child_process';
import { existsSync, readFileSync, readdirSync, rmSync, statSync } from 'node:fs';
import { connect, createServer } from 'node:net';
import { basename, dirname, extname, join, resolve } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { digest, filesUnder, hashOf } from './app-build.mjs';
import { hasRoom, isShortOfMemory, noteClosed, noteOpen } from './engines.mjs';
import { bundledIn } from './test-words.mjs';
import { dartCommand, eachLine, packageConfig, packagesOf, pathInside, readText } from './project.mjs';

const KIND = 'analysis';
const STAYS_OPEN = 2 * 60000;
const ASKED_WITHIN = 10000;
const FIRST_WAIT = 5 * 60000;
const STARTS_WITHIN = 30000;
const LONGEST = 4 * 60000;
const BEGINS_WITHIN = 3000;
const MOST_TRIES = 6;
const AGAIN_AFTER = 400;
const INTERRUPTED = /An error occurred|nconsistent/;
const NO_SOURCES = new Set(['build', 'ios', 'android', 'macos', 'windows', 'linux', 'node_modules', 'coverage']);
const OPTIONS = 'analysis_options.yaml';
const INCLUDES = /^include:([^\n]*(?:\n[ \t]*-[^\n]*)*)/m;
const SEVERITIES = [, 'error', 'warning', 'info', 'info'];
const STATUS = '$/analyzerStatus';
const COMPLETE = 'dart/workspace/analysis/complete';
const LANGUAGES = { '.dart': 'dart', '.yaml': 'yaml' };
const OUTLINE = 'dart/textDocument/publishOutline';
const FACTS_WITHIN = 60000;
const AT_ONCE = 8;
const LONGEST_HEAD = 8;
const DECLARES = /^[ \t]*(?:(?:abstract|base|final|interface|sealed|mixin)\s+)*(?:class|mixin|enum|typedef|extension\s+type)\s[^{;]*/gm;
const KNOWN_BASES = { Widget: [], StatelessWidget: ['Widget'], StatefulWidget: ['Widget'], PreferredSizeWidget: ['Widget'], State: [], Cubit: ['BlocBase'], Bloc: ['BlocBase'], Equatable: [], Object: [] };
const NO_WIDGETS = new Set(['void', 'bool', 'int', 'double', 'num', 'String', 'Object', 'Never', 'Null', 'Future', 'FutureOr', 'Stream', 'Map', 'Function', 'Duration', 'DateTime', 'Color', 'TextStyle', 'EdgeInsets', 'BoxDecoration']);
const MOST_ABOVE = 60;
const GIVES_BACK = /(?:=>|\breturn)\s*(?:const\s+|new\s+)?$/;
const MEMBERS = new Set(['METHOD', 'GETTER', 'FUNCTION']);
const CLASSES = new Set(['CLASS', 'MIXIN', 'ENUM']);

function textBetween(rows, start, end) {
  if (start.line === end.line) return rows[start.line].slice(start.character, end.character);
  return [rows[start.line].slice(start.character), ...rows.slice(start.line + 1, end.line), rows[end.line].slice(0, end.character)].join('\n');
}

const plainName = ({ name }) => name.replace(/<.*$/s, '');
const declaredIn = (text) => (text.match(DECLARES) ?? []).join('\n');

function withoutTypes(text) {
  const shorter = text.replace(/<[^<>]*>/g, '');
  return shorter === text ? text : withoutTypes(shorter);
}

class LanguageServer {
  #child;
  #parts = [];
  #size = 0;
  #asked = new Map();
  #waiting = new Set();
  #tellsWhenDone = false;
  #version = 0;
  #outlines = new Map();
  #above = new Map();
  #facts = new Map();
  #declared = new Map();
  found = new Map();
  isAnalyzing = false;

  constructor(root) {
    this.#child = spawn(dartCommand(root), ['language-server', '--protocol=lsp', '--client-id=flutter-knowledge', '--suppress-analytics'], { cwd: root, stdio: ['pipe', 'pipe', 'ignore'] });
    this.gone = new Promise((done) => this.#child.on('error', done).on('exit', done));
    this.#child.stdin.on('error', () => {});
    this.#child.stdout.on('data', (chunk) => this.#take(chunk));
    this.ready = this.#open(pathToFileURL(root).href);
  }

  async #open(uri) {
    const initialized = this.#ask('initialize', {
      processId: process.pid,
      rootUri: uri,
      capabilities: { textDocument: { publishDiagnostics: {} } },
      initializationOptions: { onlyAnalyzeProjectsWithOpenFiles: false, suggestFromUnimportedLibraries: false, outline: true },
      workspaceFolders: [{ uri, name: 'project' }],
    });
    const { capabilities } = (await Promise.race([initialized, this.gone])) ?? {};
    this.#tellsWhenDone = capabilities?.experimental?.workspaceAnalysisComplete !== undefined;
    this.#say({ method: 'initialized', params: {} });
    await this.#until(() => this.isAnalyzing, STARTS_WITHIN);
    await this.#until(() => !this.isAnalyzing, FIRST_WAIT);
    await this.#done(uri);
  }

  async take(changes) {
    if (changes.length === 0) return;
    this.#forget(changes.filter(({ uri }) => uri.endsWith('.dart')));
    const [first] = changes;
    for (const { uri, text } of changes) this.#say({ method: 'textDocument/didOpen', params: { textDocument: { uri, languageId: LANGUAGES[extname(uri)] ?? 'plaintext', version: (this.#version += 1), text } } });
    await this.#done(first.uri);
    for (const { uri } of changes) this.#say({ method: 'textDocument/didClose', params: { textDocument: { uri } } });
    await this.#done(first.uri);
  }

  async #done(uri) {
    if (this.#tellsWhenDone) {
      for (let count = 0; count < 2; count += 1) await Promise.race([this.#ask(COMPLETE, {}), this.gone]);
      return;
    }
    await Promise.race([this.#ask('textDocument/foldingRange', { textDocument: { uri } }), this.gone]);
    await this.#until(() => this.isAnalyzing, BEGINS_WITHIN);
    await this.#until(() => !this.isAnalyzing, FIRST_WAIT);
  }

  async #steadily(method, params, uri) {
    let last;
    for (let count = 1; ; count += 1) {
      await this.#done(uri);
      const told = (await Promise.race([this.#ask(method, params), this.gone])) ?? {};
      const said = JSON.stringify(told);
      const isInterrupted = INTERRUPTED.test(told.problem);
      if (count === MOST_TRIES || (said === last && !isInterrupted)) return told;
      if (isInterrupted) await sleep(AGAIN_AFTER);
      last = said;
    }
  }

  async edits(method, params, uri) {
    const { problem, changes = {}, documentChanges = [] } = await this.#steadily(method, params, uri);
    if (problem) return { problem };
    return { edits: Object.fromEntries([...Object.entries(changes), ...documentChanges.filter(({ textDocument }) => textDocument).map(({ textDocument, edits }) => [textDocument.uri, edits])].map(([uri, edits]) => [fileURLToPath(uri), edits])) };
  }

  async facts(files, within) {
    const until = Date.now() + within;
    const all = files.map((file) => ({ file, uri: pathToFileURL(file).href, text: readFileSync(file, 'utf8') })).map((one) => ({ ...one, mark: digest(one.text) }));
    const isKnown = ({ uri, mark }) => this.#facts.get(uri)?.mark === mark;
    const left = all.filter((one) => !isKnown(one));
    while (left.length > 0 && Date.now() < until) await this.#learn(left.splice(0, AT_ONCE), until);
    return all.filter(isKnown).map(({ file, uri }) => [file, this.#facts.get(uri).facts]);
  }

  async #learn(files, until) {
    const isLate = () => sleep(Math.max(0, until - Date.now()), undefined, { ref: false });
    for (const { uri, text } of files) {
      this.#outlines.delete(uri);
      this.#declared.set(uri, declaredIn(text));
      this.#say({ method: 'textDocument/didOpen', params: { textDocument: { uri, languageId: 'dart', version: (this.#version += 1), text } } });
    }
    await Promise.race([this.#done(files[0].uri), isLate()]);
    const read = files.filter(({ uri }) => this.#outlines.has(uri)).map(async (one) => this.#facts.set(one.uri, { mark: one.mark, facts: await this.#factsOf(one) }));
    await Promise.race([Promise.all(read), isLate()]);
    for (const { uri, mark } of files) {
      if (Date.now() < until && !this.#outlines.has(uri)) this.#facts.set(uri, { mark, facts: { classes: [], members: [] } });
      this.#say({ method: 'textDocument/didClose', params: { textDocument: { uri } } });
    }
  }

  #forget(changes) {
    const isOther = changes.filter(({ uri, text }) => {
      const before = this.#declared.get(uri);
      this.#declared.set(uri, declaredIn(text));
      return before !== this.#declared.get(uri);
    });
    if (isOther.length === 0) return;
    this.#facts.clear();
    this.#above.clear();
  }

  async #factsOf({ uri, text }) {
    const [classes, members] = [[], []];
    const rows = text.split('\n');
    const read = (node, owner) => {
      const { kind, name, range, returnType = '' } = node.element;
      if (CLASSES.has(kind)) {
        classes.push(this.#baseOf(uri, rows, range.start).then((above) => ({ name, line: range.start.line + 1, above })));
        for (const child of node.children ?? []) read(child, name);
      } else if (MEMBERS.has(kind) && range) {
        const before = textBetween(rows, node.range.start, range.start);
        members.push(this.#typeOf(uri, node, returnType, rows, before).then((type) => ({ name, kind, owner, line: range.start.line + 1, isOverride: /@override\b/.test(before), ...type })));
      }
    };
    for (const node of this.#outlines.get(uri).children ?? []) read(node);
    return { classes: await Promise.all(classes), members: await Promise.all(members) };
  }

  async #baseOf(uri, rows, { line, character }) {
    const rest = `${rows[line].slice(character)}\n${rows.slice(line + 1, line + LONGEST_HEAD).join('\n')}`;
    const head = withoutTypes(/^\w+[^{;]*(?=[{;])/.exec(rest)?.[0] ?? '');
    const [, base] = /\bextends\s+(?:\w+\.)?(\w+)/.exec(head) ?? [];
    if (head && !/\bextends\b|=/.test(head)) return [];
    if (KNOWN_BASES[base]) return [base, ...KNOWN_BASES[base]];
    return this.#classesAbove(uri, { line, character });
  }

  async #typeOf(uri, node, returnType, rows, before) {
    if (!returnType || returnType === 'dynamic') {
      const isGiven = (text) => GIVES_BACK.test(text) && text.split(/[([]/).length === text.split(/[)\]]/).length;
      const made = (node.children ?? []).find(({ element, range }) => element.kind === 'CONSTRUCTOR_INVOCATION' && isGiven(textBetween(rows, node.element.range.end, range.start)));
      return { returns: returnType, above: made ? [made.element.name.split(/[.(<]/)[0], 'Widget'] : [] };
    }
    const [, inner = returnType] = /^(?:List|Iterable|Set)<(.+)>\??$/.exec(returnType) ?? [];
    const plain = inner.replace(/\?$/, '').replace(/<.*$/s, '');
    const bare = plain.split('.').at(-1);
    if (NO_WIDGETS.has(bare) || /[()]/.test(inner)) return { returns: returnType, above: [bare] };
    if (KNOWN_BASES[bare]) return { returns: returnType, above: [bare, ...KNOWN_BASES[bare]] };
    const at = before.lastIndexOf(returnType) + returnType.indexOf(inner) + plain.lastIndexOf(bare);
    const own = before.slice(0, at).split('\n');
    const { line, character } = node.range.start;
    const position = own.length > 1 ? { line: line + own.length - 1, character: own.at(-1).length } : { line, character: character + at };
    return { returns: returnType, above: [bare, ...(await this.#classesAbove(uri, position, bare))] };
  }

  async #classesAbove(uri, position, name) {
    const first = await Promise.race([this.#ask('textDocument/prepareTypeHierarchy', { textDocument: { uri }, position }), this.gone]);
    const [item] = Array.isArray(first) ? first : [];
    if (!item || (name && plainName(item) !== name)) return [];
    const key = `${item.uri} ${plainName(item)}`;
    if (!this.#above.has(key)) this.#above.set(key, this.#allAbove(item));
    return this.#above.get(key);
  }

  async #allAbove(item) {
    const names = new Set();
    for (let level = [item]; level.length > 0 && names.size < MOST_ABOVE; ) {
      const told = await Promise.all(level.map((one) => Promise.race([this.#ask('typeHierarchy/supertypes', { item: one }), this.gone])));
      level = told.flatMap((some) => (Array.isArray(some) ? some : [])).filter((one) => plainName(one) !== 'Object' && !names.has(plainName(one)));
      for (const one of level) names.add(plainName(one));
    }
    return [...names];
  }

  close() {
    this.#child.kill();
  }

  #until(isSo, limit) {
    if (isSo()) return Promise.resolve();
    return new Promise((done) => {
      const end = () => {
        clearTimeout(timer);
        this.#waiting.delete(look);
        done();
      };
      const look = () => isSo() && end();
      const timer = setTimeout(end, limit);
      this.#waiting.add(look);
      this.gone.then(end);
    });
  }

  #ask(method, params) {
    const id = this.#asked.size + 1;
    return new Promise((done) => {
      this.#asked.set(id, done);
      this.#say({ id, method, params });
    });
  }

  #say(message) {
    const text = Buffer.from(JSON.stringify({ jsonrpc: '2.0', ...message }));
    this.#child.stdin.write(Buffer.concat([Buffer.from(`Content-Length: ${text.length}\r\n\r\n`), text]));
  }

  #take(chunk) {
    this.#parts.push(chunk);
    this.#size += chunk.length;
    while (this.#size > 0) {
      const all = this.#parts.length > 1 ? Buffer.concat(this.#parts) : this.#parts[0];
      this.#parts = [all];
      const start = all.indexOf('\r\n\r\n') + 4;
      const length = start > 3 && Number(/content-length: *(\d+)/i.exec(all.subarray(0, start).toString())?.[1]);
      if (!length || all.length < start + length) return;
      this.#parts = [all.subarray(start + length)];
      this.#size = all.length - start - length;
      this.#hear(JSON.parse(all.subarray(start, start + length).toString()));
    }
  }

  #hear({ id, method, params, result, error }) {
    if (method && id !== undefined) return void this.#say({ id, result: method === 'workspace/configuration' ? params.items.map(() => null) : null });
    if (id !== undefined) return void this.#asked.get(id)?.(error ? { problem: error.message } : result);
    if (method === 'textDocument/publishDiagnostics') {
      if (params.diagnostics.length > 0) this.found.set(params.uri, params.diagnostics);
      else this.found.delete(params.uri);
    }
    if (method === OUTLINE) this.#outlines.set(params.uri, params.outline);
    if (method === STATUS) this.isAnalyzing = params.isAnalyzing;
    for (const look of [...this.#waiting]) look();
  }
}

function optionsAbove(root) {
  for (let folder = root; ; folder = dirname(folder)) {
    if (existsSync(join(folder, OPTIONS))) return join(folder, OPTIONS);
    if (dirname(folder) === folder) return join(root, OPTIONS);
  }
}

function includedBy(file, packages) {
  const said = INCLUDES.exec(readText(file))?.[1] ?? '';
  return [...said.matchAll(/[^\s"',[\]]+\.yaml/g)].map(([path]) => {
    const [, name, rest] = /^package:(\w+)\/(.+)$/.exec(path) ?? [];
    const folder = packages.find((one) => one.name === name)?.folder;
    return name ? folder && join(folder, 'lib', rest) : resolve(dirname(file), path);
  }).filter(Boolean);
}

class Keeper {
  #root;
  #server;
  #stamps;
  #missing = '';
  #settings;

  constructor(root) {
    this.#root = root;
  }

  async answer({ rename, facts, within = FACTS_WITHIN }) {
    const found = await this.#findings();
    if (facts && found) {
      const told = await this.#server.facts(facts.map((file) => join(this.#root, file)).filter((file) => existsSync(file)), within);
      return Object.fromEntries(told.map(([file, some]) => [pathInside(this.#root, file), some]));
    }
    if (!rename || !found) return found;
    const { file, line, column, name } = rename;
    const uri = pathToFileURL(file).href;
    return this.#server.edits('textDocument/rename', { textDocument: { uri }, position: { line: line - 1, character: column - 1 }, newName: name }, uri);
  }

  async #findings() {
    const { stamps, settings } = this.#look();
    if (settings !== this.#settings) this.#renew(settings, stamps);
    await this.#server.ready;
    await this.#server.take(this.#changes());
    return [...this.#server.found].flatMap(([uri, all]) => this.#toldOf(pathInside(this.#root, fileURLToPath(uri)), all));
  }

  close() {
    this.#server?.close();
  }

  #renew(settings, stamps) {
    this.#server?.close();
    this.#settings = settings;
    this.#stamps = stamps;
    const server = new LanguageServer(this.#root);
    this.#server = server;
    server.gone.then(() => server === this.#server && end());
  }

  #look() {
    const entries = readdirSync(this.#root, { withFileTypes: true }).filter(({ name }) => !name.startsWith('.') && !NO_SOURCES.has(name)).map((entry) => ({ path: join(this.#root, entry.name), isFolder: entry.isDirectory() }));
    const packages = packagesOf(this.#root).filter(({ isOwn }) => isOwn);
    const others = packages.filter(({ folder }) => folder !== this.#root && !pathInside(this.#root, folder)).map(({ folder }) => join(folder, 'lib'));
    const files = [...entries.flatMap(({ path, isFolder }) => (isFolder ? filesUnder(path) : [path])), ...others.flatMap(filesUnder)];
    const stamps = new Map([join(this.#root, 'pubspec.yaml'), ...files.filter((file) => file.endsWith('.dart'))].map((file) => [file, hashOf(file)]));
    const options = new Set([optionsAbove(this.#root), ...files.filter((file) => basename(file) === OPTIONS)]);
    for (const file of options) for (const included of includedBy(file, packages)) options.add(included);
    const { ino, birthtimeMs } = statSync(this.#root);
    const missing = bundledIn(readText(this.#root, 'pubspec.yaml')).filter((path) => !existsSync(join(this.#root, path))).join('\n');
    return { stamps, missing, settings: [ino, birthtimeMs, ...[...options, packageConfig(this.#root)?.file].map((file) => file && `${file} ${hashOf(file)}`)].join('\n') };
  }

  #changes() {
    const { stamps: now, missing } = this.#look();
    const pubspec = join(this.#root, 'pubspec.yaml');
    const changed = new Set([...now.keys(), ...this.#stamps.keys()].filter((file) => now.get(file) !== this.#stamps.get(file)));
    if (missing !== this.#missing) changed.add(pubspec);
    this.#stamps = now;
    this.#missing = missing;
    return [...changed].map((file) => ({ uri: pathToFileURL(file).href, text: existsSync(file) ? `${readFileSync(file, 'utf8')}${file === pubspec ? '\n' : ''}` : '' }));
  }

  #toldOf(path, diagnostics) {
    return (path ? diagnostics : []).map(({ range: { start }, severity, code, message }) => {
      const [said, ...advice] = message.split('\n');
      return { path, line: start.line + 1, column: start.character + 1, severity: SEVERITIES[severity] ?? 'info', rule: `${code ?? ''}`.toLowerCase(), message: said, advice: advice.join(' ') };
    });
  }
}

const [root, place] = [resolve(process.argv[2]), process.argv[3]];
const keeper = new Keeper(root);
let line = Promise.resolve();
let waiting = 0;
let idle;

function end() {
  keeper.close();
  noteClosed(KIND);
  rmSync(place, { force: true });
  process.exit(0);
}

async function answer(socket, wish) {
  clearTimeout(idle);
  const limit = setTimeout(end, LONGEST);
  const found = existsSync(join(root, 'pubspec.yaml')) ? await keeper.answer(wish).catch(() => null) : null;
  clearTimeout(limit);
  await new Promise((done) => socket.end(`${JSON.stringify({ answer: found })}\n`, done));
  waiting -= 1;
  const isOver = !found || !hasRoom(KIND) || (await isShortOfMemory());
  if (waiting > 0) return;
  if (isOver) end();
  noteOpen(KIND);
  idle = setTimeout(end, STAYS_OPEN);
}

function serve(isSecond) {
  const server = createServer((socket) => {
    socket.on('error', () => {});
    eachLine(socket, (text) => {
      waiting += 1;
      line = line.then(() => answer(socket, JSON.parse(text)));
    });
  });
  server.on('error', () => {
    if (isSecond) process.exit(0);
    connect(place)
      .on('connect', () => process.exit(0))
      .on('error', () => {
        rmSync(place, { force: true });
        serve(true);
      });
  });
  server.listen(place, () => noteOpen(KIND));
}

process.on('SIGTERM', end).on('SIGINT', end);
idle = setTimeout(end, ASKED_WITHIN);
serve(false);
