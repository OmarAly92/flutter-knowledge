#!/usr/bin/env node

import { createHash } from 'node:crypto';
import { existsSync, lstatSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, sep } from 'node:path';
import { logBug, logRules } from '../mcp/feedback.mjs';
import { changedAfter, dartCommand, projectRoot, readRecord, sessionProject, writeRecord } from '../mcp/project.mjs';
import { analysisFindings, conventionFindings, isAuthored, notToldYet, run } from '../mcp/source-check.mjs';

const SOURCE_DIRS = ['lib', 'test', 'integration_test', 'test_driver'];
const BLOCKING = new Set(['error', 'warning']);
const MAX_ISSUES = 25;
const STARTED = Date.now();
const TIME_LIMIT = 110000;
const RELOAD_LIMIT = 40000;
const NAME = 'dart-stop-check';

let roots = [];

function readInput() {
  try {
    return JSON.parse(readFileSync(0, 'utf8') || '{}');
  } catch {
    return {};
  }
}

function within(limit) {
  return { timeout: Math.max(1, Math.min(limit, STARTED + TIME_LIMIT - Date.now())) };
}

async function gitLines(root, args) {
  const { failed, status, stdout } = await run('git', args, root, within(20000));
  return failed || status !== 0 ? null : stdout.split('\0').filter(Boolean);
}

async function changedDartFiles(root) {
  const [unstaged, staged] = await Promise.all([
    gitLines(root, ['ls-files', '-z', '--modified', '--others', '--exclude-standard']),
    gitLines(root, ['diff', '-z', '--name-only', '--cached', '--relative']),
  ]);
  if (unstaged === null || staged === null) return [];
  const files = new Set();
  for (const file of [...unstaged, ...staged]) {
    const path = file.split('/').join(sep);
    if (!SOURCE_DIRS.some((folder) => path.startsWith(folder + sep))) continue;
    if (!isAuthored(path)) continue;
    const absolute = join(root, path);
    if (!existsSync(absolute) || lstatSync(absolute).isSymbolicLink()) continue;
    files.add(file);
  }
  return [...files].sort();
}

function notRaisedYet(findings, root, session) {
  if (!session) return findings;
  const id = createHash('sha256').update(`${session}\n${root}`).digest('hex');
  const record = join(tmpdir(), `flutter-knowledge-${id}.json`);
  if (findings.length === 0 && !existsSync(record)) return [];
  let raised = {};
  try {
    raised = JSON.parse(readFileSync(record, 'utf8'));
  } catch {}
  const { counts, fresh } = notToldYet(findings, raised);
  try {
    writeFileSync(record, JSON.stringify(counts), { mode: 0o600 });
  } catch {}
  return fresh;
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
      if (live.changed(app).length === 0) continue;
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

async function sourceSections(root, files, session) {
  const [analyzed, scanned] = await Promise.all([analysisFindings(root, files, { withCallers: true, ...within(100000) }), conventionFindings(root, files, within(20000))]);
  const callers = (analyzed ?? []).filter(({ isCaller }) => isCaller);
  const fresh = analyzed || scanned ? notRaisedYet([...(scanned ?? []), ...callers], root, session) : [];
  const told = ({ path, line, column, severity, message }) => `${path}:${line}:${column} ${severity}: ${message}`;
  const analysis = (analyzed ?? []).filter(({ isCaller, severity }) => !isCaller && BLOCKING.has(severity)).map(told);
  const elsewhere = fresh.filter((finding) => callers.includes(finding)).map(told);
  const broken = fresh.filter((finding) => !callers.includes(finding));
  logRules(root, broken, true);
  const conventions = broken.map(({ path, line, rule, message }) => `${path}:${line} ${rule}: ${message}`);
  return {
    compiles: ![...analysis, ...elsewhere].some((issue) => issue.startsWith('lib/') && issue.includes(' error: ')),
    sections: [
      ...section(
        `Dart analysis found ${analysis.length} error/warning issue(s) in the Dart files changed in this project. ` +
          'Fix the ones your change caused before finishing, following the flutter-knowledge conventions; ' +
          'report issues that predate the change instead of fixing them unasked.',
        analysis,
      ),
      ...section(`${elsewhere.length} error(s) in files that use what this project changed. Bring them along, unless they are older than the change:`, elsewhere),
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
        ...section('The running app still has the old code, because the project does not compile. Fix what your change caused:', broken),
        ...section(
          `The running app now has this change and reports ${errors.length} runtime error(s). ` +
            'Fix the ones your change caused and name any other in one line instead of fixing it unasked. ' +
            '`get_runtime_errors` with `details` has the constraints and stack.',
          errorLines(errors),
        ),
      ],
    };
  } catch (error) {
    logBug(root, NAME, error);
    return { sections: [] };
  }
}

async function checked(root, { stop_hook_active: again, session_id: session }) {
  const files = await changedDartFiles(root);
  if (files.length > 0) await run(dartCommand(root), ['format', ...files], root, within(30000));
  const source = files.length === 0 || again === true ? { compiles: true, sections: [] } : await sourceSections(root, files, session);
  const app = source.compiles ? await appSections(root) : { sections: [] };
  const sections = [...source.sections, ...app.sections];
  return { notice: app.notice, sections: sections.length > 0 && roots.length > 1 ? [`In \`${root}\`:`, ...sections] : sections };
}

async function main() {
  if (process.env.FLUTTER_KNOWLEDGE_STOP_HOOK === '0') return;
  const input = readInput();
  const isShared = input.background_tasks?.some(({ type, status }) => type === 'subagent' && status === 'running');
  roots = [...new Set([projectRoot(input.cwd || process.cwd()), !isShared && sessionProject(input.session_id)].filter(Boolean))];
  const found = await Promise.all(roots.map((root) => checked(root, input)));
  const notice = found.map((one) => one.notice).filter(Boolean).join(' ');
  const reason = found.flatMap(({ sections }) => sections).join('\n\n');
  const output = { ...(notice && { systemMessage: notice }), ...(reason && { decision: 'block', reason }) };
  if (Object.keys(output).length > 0) process.stdout.write(JSON.stringify(output));
}

main()
  .catch((error) => logBug(roots[0], NAME, error))
  .catch(() => {});
