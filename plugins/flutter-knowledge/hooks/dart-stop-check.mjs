#!/usr/bin/env node

import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, lstatSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { WINDOWS, changedAfter, dartCommand, projectRoot, readRecord, writeRecord } from '../mcp/project.mjs';

const SOURCE_DIRS = ['lib', 'test', 'integration_test', 'test_driver'];
const GENERATED = ['.g.dart', '.freezed.dart', '.mocks.dart', '.gr.dart', '.gen.dart'];
const BLOCKING = new Set(['ERROR', 'WARNING']);
const MAX_ISSUES = 25;
const STARTED = Date.now();
const TIME_LIMIT = 110000;
const HOOKS = dirname(fileURLToPath(import.meta.url));
const CONVENTIONS = resolve(HOOKS, '..', 'skills', 'flutter-review', 'scripts', 'new_findings.py');
const RELOAD_LIMIT = 40000;

function readInput() {
  try {
    return JSON.parse(readFileSync(0, 'utf8') || '{}');
  } catch {
    return {};
  }
}

function run(command, args, cwd, limit) {
  const timeout = Math.max(1, Math.min(limit, STARTED + TIME_LIMIT - Date.now()));
  return spawnSync(command, args, { cwd, encoding: 'utf8', timeout, maxBuffer: Infinity, shell: WINDOWS && command === 'dart' });
}

function gitLines(root, args) {
  const result = run('git', args, root, 20000);
  if (result.error || result.status !== 0) return null;
  return result.stdout.split('\0').filter(Boolean);
}

function changedDartFiles(root) {
  const unstaged = gitLines(root, ['ls-files', '-z', '--modified', '--others', '--exclude-standard']);
  const staged = gitLines(root, ['diff', '-z', '--name-only', '--cached', '--relative']);
  if (unstaged === null || staged === null) return [];
  const files = new Set();
  for (const file of [...unstaged, ...staged]) {
    const path = file.split('/').join(sep);
    if (!SOURCE_DIRS.some((folder) => path.startsWith(folder + sep))) continue;
    if (!path.endsWith('.dart') || GENERATED.some((suffix) => path.endsWith(suffix))) continue;
    const absolute = join(root, path);
    if (!existsSync(absolute) || lstatSync(absolute).isSymbolicLink()) continue;
    files.add(file);
  }
  return [...files].sort();
}

function blockingIssues(output, root) {
  const issues = [];
  for (const line of output.split('\n')) {
    const fields = line.split('|');
    if (fields.length < 8 || !BLOCKING.has(fields[0])) continue;
    const [severity, , , file, row, column] = fields;
    const message = fields.slice(7).join('|').trim();
    const path = relative(root, file).split(sep).join('/');
    issues.push(`${path}:${row}:${column} ${severity.toLowerCase()}: ${message}`);
  }
  return issues;
}

function analysisIssues(root, dart, files) {
  if (!existsSync(join(root, '.dart_tool', 'package_config.json'))) return [];
  const analysis = run(dart, ['analyze', '--format=machine', ...files], root, 100000);
  return analysis.error ? [] : blockingIssues(`${analysis.stdout}\n${analysis.stderr}`, root);
}

function notRaisedYet(findings, root, session) {
  if (!session) return findings;
  const id = createHash('sha256').update(`${session}\n${root}`).digest('hex');
  const record = join(tmpdir(), `flutter-knowledge-${id}.json`);
  if (findings.length === 0 && !existsSync(record)) return [];
  const kind = ({ path, rule, message }) => [path, rule, message].join('\n');
  const counts = {};
  for (const finding of findings) counts[kind(finding)] = (counts[kind(finding)] ?? 0) + 1;
  let raised = {};
  try {
    raised = JSON.parse(readFileSync(record, 'utf8'));
  } catch {}
  try {
    writeFileSync(record, JSON.stringify(counts), { mode: 0o600 });
  } catch {}
  return findings.filter((finding) => counts[kind(finding)] > (raised[kind(finding)] ?? 0));
}

function conventionIssues(root, files, session) {
  if (process.env.FLUTTER_KNOWLEDGE_CONVENTION_SCAN === '0') return [];
  if (!existsSync(join(root, 'flutter-knowledge.yaml'))) return [];
  const result = run('python3', ['-B', CONVENTIONS, '--project', root, ...files], root, 20000);
  if (result.error || result.status !== 0) return [];
  try {
    const findings = notRaisedYet(JSON.parse(result.stdout), root, session);
    return findings.map(({ path, line, rule, message }) => `${path}:${line} ${rule}: ${message}`);
  } catch {
    return [];
  }
}

function worthTelling({ told, old }) {
  return told < 2 && (!old || told === 1);
}

async function reloadApps(root) {
  const { at = 0, tried = 0 } = readRecord(root);
  const found = { broken: [], errors: [], restarted: false };
  if (changedAfter(root, Math.max(at, tried)).length === 0) return found;
  const { LiveApp, markTold } = await import('../mcp/live-app.mjs');
  const live = new LiveApp(root);
  const limit = setTimeout(() => live.close(), Math.min(RELOAD_LIMIT, STARTED + TIME_LIMIT - Date.now()));
  try {
    for (const app of await live.find()) {
      if (changedAfter(root, Math.max(at, app.started)).length === 0) continue;
      const { broken = [], errors, restarted } = await live.reload(app);
      const known = new Set(found.errors.map(({ key }) => key));
      found.broken = broken;
      found.errors.push(...errors.filter((error) => worthTelling(error) && !known.has(error.key)));
      found.restarted ||= restarted === true;
    }
  } finally {
    clearTimeout(limit);
    live.close();
    markTold(root, found.errors);
    writeRecord(root, { ...readRecord(root), tried: Date.now() });
  }
  return found;
}

function section(intro, issues) {
  if (issues.length === 0) return [];
  const shown = issues.slice(0, MAX_ISSUES).map((issue) => `- ${issue}`);
  const more = issues.length > MAX_ISSUES ? [`…and ${issues.length - MAX_ISSUES} more.`] : [];
  return [[intro, ...shown, ...more].join('\n')];
}

function sourceSections(root, dart, files, session) {
  const conventions = conventionIssues(root, files, session);
  const analysis = analysisIssues(root, dart, files);
  return {
    compiles: !analysis.some((issue) => issue.includes(' error: ')),
    sections: [
      ...section(
        `Dart analysis found ${analysis.length} error/warning issue(s) in the Dart files changed in this project. ` +
          'Fix the ones your change caused before finishing, following the flutter-knowledge conventions; ' +
          'report issues that predate the change instead of fixing them unasked.',
        analysis,
      ),
      ...section(
        `Changes in this project break ${conventions.length} flutter-knowledge convention(s) that the last commit did not. ` +
          'Fix the ones your change added, or say why one does not apply.',
        conventions,
      ),
    ],
  };
}

async function appSections(root) {
  if (process.env.FLUTTER_KNOWLEDGE_HOT_RELOAD === '0') return { sections: [] };
  try {
    const { broken, errors, restarted } = await reloadApps(root);
    const { errorLines } = await import('../mcp/live-app.mjs');
    return {
      notice: restarted ? 'Hot restarted the running app, because a hot reload does not apply this change.' : undefined,
      sections: [
        ...section('The app the user is running still has the old code, because the project does not compile. Fix what your change caused:', broken),
        ...section(
          `The app the user is running now has this change and reports ${errors.length} runtime error(s). ` +
            'Fix the ones your change caused and name any other in one line instead of fixing it unasked. ' +
            '`get_runtime_errors` with `details` has the constraints and stack.',
          errorLines(errors),
        ),
      ],
    };
  } catch {
    return { sections: [] };
  }
}

async function main() {
  if (process.env.FLUTTER_KNOWLEDGE_STOP_HOOK === '0') return;
  const input = readInput();
  const root = projectRoot(input.cwd || process.cwd());
  if (!root) return;
  const dart = dartCommand(root);
  const files = changedDartFiles(root);
  if (files.length > 0) run(dart, ['format', ...files], root, 30000);
  const again = input.stop_hook_active === true;
  const source = files.length === 0 || again ? { compiles: true, sections: [] } : sourceSections(root, dart, files, input.session_id);
  const app = source.compiles ? await appSections(root) : { sections: [] };
  const reason = [...source.sections, ...app.sections].join('\n\n');
  const output = { ...(app.notice && { systemMessage: app.notice }), ...(reason && { decision: 'block', reason }) };
  if (Object.keys(output).length > 0) process.stdout.write(JSON.stringify(output));
}

main().catch(() => {
  process.exitCode = 0;
});
