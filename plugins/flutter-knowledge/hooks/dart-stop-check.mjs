#!/usr/bin/env node

import { createHash } from 'node:crypto';
import { existsSync, lstatSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, sep } from 'node:path';
import { logBug, logRules } from '../mcp/feedback.mjs';
import { changedAfter, clearRecord, dartCommand, isRunning, projectRoot, readRecord, servedSince, sessionProject, writeRecord } from '../mcp/project.mjs';
import { analysisFindings, conventionFindings, isAuthored, notToldYet, run } from '../mcp/source-check.mjs';

const SOURCE_DIRS = ['lib', 'test', 'integration_test', 'test_driver'];
const BLOCKING = new Set(['error', 'warning']);
const MAX_ISSUES = 25;
const STARTED = Date.now();
const TIME_LIMIT = 110000;
const RELOAD_LIMIT = 40000;
const NAME = 'dart-stop-check';
const MOST_HOLDS = 6;
const MOST_UNTRIED = 6;
const MOST_TOLD = 300;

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
  const found = { broken: [], errors: [], old: [], restarted: false };
  if (changedAfter(root, Math.max(at, tried)).length === 0) return found;
  const { LiveApp, markTold } = await import('../mcp/live-app.mjs');
  const live = new LiveApp(root);
  const limit = setTimeout(() => live.close(), Math.min(RELOAD_LIMIT, STARTED + TIME_LIMIT - Date.now()));
  try {
    for (const app of await live.find()) {
      await live.meet(app);
      if (live.changed(app).length === 0) continue;
      const { broken = [], old = [], errors, restarted } = await live.reload(app);
      found.old.push(...old);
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
    const { broken, errors, old, restarted } = await reloadApps(root);
    const { errorLines } = await import('../mcp/live-app.mjs');
    return {
      notice: restarted ? 'Hot restarted the running app, because a hot reload does not apply this change.' : undefined,
      sections: [
        ...section('The running app still has the old code, because the project does not compile. Fix what your change caused:', broken),
        ...section('The running app still has the old code of these files, also after a restart, so nothing that it shows proves your change. `drive_app` starts it anew:', [...new Set(old)]),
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

async function testRunOf(root, session) {
  const key = [`${root}\n${session}`, `${root}\n`].find((one) => isRunning(readRecord(one, 'test run').pid));
  if (!key) return undefined;
  const run = readRecord(key, 'test run');
  if (!run.isOver || run.state === undefined) return { ...run, key };
  const { Changes } = await import('../mcp/test-files.mjs');
  return { ...run, key, isOld: (await new Changes(root).snapshot()).state !== run.state };
}

function testSections(root, session, again, run) {
  if (!run) return [];
  const { key: place, at, done, count, isOver, isOld, isPlain, said } = run;
  if (isOver) {
    clearRecord(place, 'test run');
    return [isOld ? `The \`run_tests\` that went on by itself has ended, but the code has changed since it began, so this is about the older one. Send the same call again:\n${said}` : `The \`run_tests\` that went on by itself has ended:\n${said}`];
  }
  const key = `${root}\n${session}`;
  const last = readRecord(key, 'test hold');
  const { holds, done: before } = last.at === at ? last : { holds: 0, done: -1 };
  if (again === true && (holds >= MOST_HOLDS || (!isPlain && done <= before))) return [];
  writeRecord(key, { at, done, holds: holds + 1 }, 'test hold');
  return [`\`run_tests\` still runs: ${count - done} of ${count} test files are left. Send the same call again for the rest before you report.`];
}

async function untriedSections(root, session, again) {
  if (process.env.FLUTTER_KNOWLEDGE_TRY_SCREENS === '0' || again === true || !session || !readRecord(session, 'driven').at) return [];
  const key = `${root}\n${session}`;
  const { told = [] } = readRecord(key, 'untried');
  const { untried } = await import('../mcp/app-tries.mjs');
  const fresh = (await untried(root, servedSince(root, session))).map(({ file, hash }) => ({ file, mark: `${file} ${hash}` })).filter(({ mark }) => !told.includes(mark));
  if (fresh.length === 0) return [];
  writeRecord(key, { told: [...told, ...fresh.map(({ mark }) => mark)].slice(-MOST_TOLD) }, 'untried');
  const names = fresh.slice(0, MOST_UNTRIED).map(({ file }) => `\`${file}\``).join(', ');
  const more = fresh.length > MOST_UNTRIED ? ` and ${fresh.length - MOST_UNTRIED} more` : '';
  return [`Not on the screen of the app since they changed, so never tried on a small phone, with large text or in another language: ${names}${more}. Open where they show once with \`drive_app\`, which tries them by itself, or say in your report that they were not tried.`];
}

async function checked(root, { stop_hook_active: again, session_id: session }, isShared) {
  const notSeen = isShared ? [] : await untriedSections(root, session, again).catch(() => []);
  const tests = await testRunOf(root, session);
  const files = await changedDartFiles(root);
  if (files.length > 0 && (!tests || tests.isOver)) await run(dartCommand(root), ['format', ...files], root, within(30000));
  const source = files.length === 0 || again === true ? { compiles: true, sections: [] } : await sourceSections(root, files, session);
  const app = source.compiles ? await appSections(root) : { sections: [] };
  const sections = [...source.sections, ...app.sections, ...notSeen, ...(isShared ? [] : testSections(root, session, again, tests))];
  return { notice: app.notice, sections: sections.length > 0 && roots.length > 1 ? [`In \`${root}\`:`, ...sections] : sections };
}

async function main() {
  if (process.env.FLUTTER_KNOWLEDGE_STOP_HOOK === '0') return;
  const input = readInput();
  const isShared = input.background_tasks?.some(({ type, status }) => type === 'subagent' && status === 'running');
  roots = [...new Set([projectRoot(input.cwd || process.cwd()), !isShared && sessionProject(input.session_id)].filter(Boolean))];
  const found = await Promise.all(roots.map((root) => checked(root, input, isShared)));
  const notice = found.map((one) => one.notice).filter(Boolean).join(' ');
  const reason = found.flatMap(({ sections }) => sections).join('\n\n');
  const output = { ...(notice && { systemMessage: notice }), ...(reason && { decision: 'block', reason }) };
  if (Object.keys(output).length > 0) process.stdout.write(JSON.stringify(output));
}

main()
  .catch((error) => logBug(roots[0], NAME, error))
  .catch(() => {});
