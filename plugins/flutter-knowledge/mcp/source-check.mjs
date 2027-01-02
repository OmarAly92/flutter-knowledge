import { execFile } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { openFacts, openFindings } from './analysis.mjs';
import { hashOf } from './app-build.mjs';
import { logRules } from './feedback.mjs';
import { WINDOWS, configFile, dartCommand, packageConfig, pathInside, readRecord, writeRecord } from './project.mjs';
import { TestFiles } from './test-files.mjs';
import { NOT_COMPILED } from './test-report.mjs';

const CONVENTIONS = resolve(dirname(fileURLToPath(import.meta.url)), '..', 'skills', 'flutter-review', 'scripts', 'new_findings.py');
const GENERATED = ['.g.dart', '.freezed.dart', '.mocks.dart', '.gr.dart', '.gen.dart'];
const DESIGN_LIBRARY = /package:(?:material_ui\/material_ui|cupertino_ui\/cupertino_ui)\.dart instead/;
const DESIGN_PACKAGE = /^ {2}(?:material_ui|cupertino_ui):/m;
const MAX_LINES = 12;
const MANY_CALLERS = 60;
const TIME_LIMIT = 100000;
const OPEN_SHARE = 0.5;
const WORTH_WAITING = 2000;
const FACTS_WITHIN = 1500;
const STILL_RUNNING = 'The analysis of the changed files is still running. It comes with the next answer or the final review, so it needs none of your own.';

export function isAuthored(file) {
  return file.endsWith('.dart') && !GENERATED.some((suffix) => file.endsWith(suffix));
}

export function run(command, args, cwd, { timeout, signal, input } = {}) {
  const options = { cwd, timeout, signal, encoding: 'utf8', maxBuffer: Infinity, shell: WINDOWS && command === 'dart' };
  return new Promise((done) => {
    const child = execFile(command, args, options, (error, stdout, stderr) => {
      done({ failed: Boolean(error) && typeof error.code !== 'number', status: error?.code ?? 0, stdout, stderr });
    });
    child.stdin?.on('error', () => {});
    child.stdin?.end(input);
  }).catch(({ code }) => ({ failed: true, status: code, stdout: '', stderr: '' }));
}

export async function analysisFindings(root, files, { withCallers = false, timeout = TIME_LIMIT, ...options } = {}) {
  if (!packageConfig(root)) return null;
  const until = Date.now() + timeout;
  const callers = withCallers ? new TestFiles(root).callers(files) : [];
  const open = await openFindings(root, { ...options, timeout: timeout * OPEN_SHARE });
  const isWhole = open !== null || callers.length > MANY_CALLERS;
  const all = open ?? (await analyzed(root, isWhole ? ['.'] : [...files, ...callers], { ...options, timeout: Math.max(1, until - Date.now()) }));
  const told = all?.map((finding) => ({ ...finding, isCaller: callers.includes(finding.path) }));
  return told && told.filter(({ path, severity, isCaller }) => (isCaller ? severity === 'error' : !isWhole || files.includes(path)));
}

async function analyzed(root, files, options) {
  const { failed, stdout, stderr } = await run(dartCommand(root), ['analyze', '--format=machine', ...files], root, options);
  if (failed) return null;
  return `${stdout}\n${stderr}`.split('\n').flatMap((line) => {
    const [severity, , code, file, row, column, , ...message] = line.split('|');
    if (message.length === 0) return [];
    const path = pathInside(root, file) ?? file;
    return [{ path, line: Number(row), column: Number(column), severity: severity.toLowerCase(), rule: code.toLowerCase(), message: message.join('|').trim() }];
  });
}

export async function conventionFindings(root, files, options) {
  if (process.env.FLUTTER_KNOWLEDGE_CONVENTION_SCAN === '0') return null;
  if (!configFile(root).exists) return null;
  const facts = await openFacts(root, files.filter((file) => file.startsWith('lib/')), { ...options, timeout: (options?.timeout ?? TIME_LIMIT) * OPEN_SHARE, within: FACTS_WITHIN, isOpenOnly: true }).catch(() => null);
  const { failed, status, stdout } = await run('python3', ['-B', CONVENTIONS, '--project', root, ...(facts ? ['--facts', '-'] : []), ...files], root, { ...options, ...(facts && { input: JSON.stringify(facts) }) });
  if (failed || status !== 0) return null;
  try {
    return JSON.parse(stdout);
  } catch {
    return null;
  }
}

export function notToldYet(findings, told) {
  const kind = ({ path, rule, message }) => [path, rule, message].join('\n');
  const counts = {};
  for (const finding of findings) counts[kind(finding)] = (counts[kind(finding)] ?? 0) + 1;
  return { counts, fresh: findings.filter((finding) => counts[kind(finding)] > (told[kind(finding)] ?? 0)) };
}

async function untouchedLines(root, files, options) {
  const git = (...args) => run('git', ['-c', 'core.quotePath=false', ...args, '--', ...files], root, options);
  const [diff, tracked] = await Promise.all([git('diff', '--unified=0', '--no-color', '--no-ext-diff', '--relative', 'HEAD'), git('ls-files', '-z')]);
  if (diff.failed || diff.status !== 0) return () => false;
  const committed = new Set(tracked.stdout.split('\0'));
  const changes = {};
  let path = '';
  for (const line of diff.stdout.split('\n')) {
    if (line.startsWith('+++ b/')) path = line.slice('+++ b/'.length);
    const [, start, count = 1] = /^@@ -\S+ \+(\d+)(?:,(\d+))? @@/.exec(line) ?? [];
    if (start) (changes[path] ??= []).push([Number(start), Number(start) + Number(count)]);
  }
  return ({ path, line }) => committed.has(path) && !(changes[path] ?? []).some(([first, end]) => line >= first && line < end);
}

function mattersHere(root) {
  const declared = DESIGN_PACKAGE.test(readFileSync(join(root, 'pubspec.yaml'), 'utf8'));
  return ({ message }) => declared || !DESIGN_LIBRARY.test(message);
}

export class SourceCheck {
  #root;
  #current;
  #told = {};
  #seen = new Map();

  constructor(root) {
    this.#root = root;
  }

  startNew(changed) {
    this.start(changed.filter((file) => isAuthored(file) && this.#seen.get(file) !== hashOf(join(this.#root, file))));
  }

  start(changed) {
    const files = [...new Set([...(this.#current?.files ?? []), ...changed])].filter((file) => file.startsWith('lib/') && isAuthored(file) && existsSync(join(this.#root, file)));
    if (files.length === 0 || (changed.length === 0 && this.#current)) return;
    for (const file of files) this.#seen.set(file, hashOf(join(this.#root, file)));
    this.close();
    const stop = new AbortController();
    const checks = [analysisFindings, conventionFindings, untouchedLines];
    const began = Date.now();
    const work = Promise.all(checks.map((check) => check(this.#root, files, { timeout: TIME_LIMIT, signal: stop.signal })));
    const current = { files, stop, work, due: began + (readRecord(this.#root, 'check').takes ?? 0) };
    work.then(() => this.#current === current && writeRecord(this.#root, { takes: Date.now() - began }, 'check'));
    this.#current = current;
  }

  close() {
    this.#current?.stop.abort();
    this.#current = undefined;
  }

  async report(waits, said) {
    if (!this.#current) return '';
    const { files, work, due } = this.#current;
    const isSoon = waits && due - Date.now() < WORTH_WAITING;
    const done = await Promise.race([work, sleep(isSoon ? WORTH_WAITING : 0, undefined, { ref: false })]);
    if (!done) return waits && !said.startsWith(NOT_COMPILED) ? STILL_RUNNING : '';
    this.#current = undefined;
    const [analysis, conventions, untouched] = done;
    const names = [analysis && 'Analysis', conventions && 'conventions'].filter(Boolean).join(' and ');
    if (!names) return '';
    const title = `${names[0].toUpperCase()}${names.slice(1)} of the ${files.length === 1 ? 'changed Dart file' : `${files.length} changed Dart files`}`;
    const found = [...(analysis ?? []).filter(mattersHere(this.#root)), ...(conventions ?? [])];
    const { counts, fresh } = notToldYet(found, this.#told);
    const others = Object.entries(this.#told).filter(([kind]) => !files.includes(kind.split('\n')[0]));
    this.#told = { ...Object.fromEntries(others), ...counts };
    logRules(this.#root, fresh.filter((finding) => conventions?.includes(finding)));
    const isOlder = (finding) => finding.severity === 'info' && untouched(finding);
    const older = fresh.filter(isOlder);
    const lines = fresh
      .filter((finding) => !isOlder(finding) && !said.includes(`${finding.path}:${finding.line}:${finding.column}`))
      .map(({ path, line, severity, rule, message }) => `- ${path}:${line} ${severity === 'error' ? 'error' : rule}: ${message}`);
    const elsewhere = older.length > 0 ? `On lines this change did not touch: ${amounts(older)}.` : '';
    if (lines.length > 0) {
      const more = lines.length > MAX_LINES ? [`- …and ${lines.length - MAX_LINES} more.`] : [];
      return [`${title}. Fix what your change caused, since the final review stops at it, and only name what is older:`, ...lines.slice(0, MAX_LINES), ...more, elsewhere].filter(Boolean).join('\n');
    }
    const left = found.filter((finding) => !isOlder(finding)).length;
    if (left === 0) return said.startsWith(NOT_COMPILED) ? '' : `${title}: nothing to fix. ${elsewhere}`.trim();
    return fresh.length > older.length ? '' : `${title}: ${left} of the findings named before ${left === 1 ? 'is' : 'are'} still there.`;
  }
}

function amounts(findings) {
  const count = {};
  for (const { rule } of findings) count[rule] = (count[rule] ?? 0) + 1;
  return Object.entries(count).map(([rule, times]) => `${times} ${rule}`).join(', ');
}
