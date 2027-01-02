#!/usr/bin/env node

import { spawnSync } from 'node:child_process';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { openFacts, openFindings } from './analysis.mjs';
import { flutterCall, projectRoot } from './project.mjs';

const LONGEST = 500000;
const [FACTS_WITHIN, ANSWERS_WITHIN] = [20000, 60000];

export function likeFlutter(findings, seconds) {
  const sorted = [...findings].sort((one, other) => (one.path === other.path ? one.line - other.line || one.column - other.column : one.path < other.path ? -1 : 1));
  const lines = sorted.map(({ severity, message, advice = '', path, line, column, rule }) => `${severity.padStart(7)} • ${`${message} ${advice}`.trim().replace(/\.$/, '')} • ${path}:${line}:${column} • ${rule}`);
  const count = lines.length === 0 ? 'No issues found!' : `${lines.length} issue${lines.length === 1 ? '' : 's'} found.`;
  return [...lines, ...(lines.length > 0 ? [''] : []), `${count} (ran in ${seconds.toFixed(1)}s)`];
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = process.argv.slice(2);
  const [folder = '.'] = args.includes('--project') ? args.splice(args.indexOf('--project'), 2).slice(1) : [];
  const root = projectRoot(resolve(folder));
  if (args[0] === '--facts') {
    const facts = root && (await openFacts(root, args.slice(1), { timeout: ANSWERS_WITHIN, within: FACTS_WITHIN, isOpenOnly: true }).catch(() => null));
    process.stdout.write(JSON.stringify(facts || null));
    process.exit(0);
  }
  const begun = Date.now();
  const findings = root && (await openFindings(root, { timeout: LONGEST }).catch(() => null));
  if (findings) {
    process.stdout.write(`${likeFlutter(findings, (Date.now() - begun) / 1000).join('\n')}\n`);
    process.exitCode = findings.length > 0 ? 1 : 0;
  } else {
    const [command, given, options] = flutterCall(root || resolve(folder), ['analyze', '--no-pub', '--fatal-infos', ...args]);
    const { status, error } = spawnSync(command, given, { ...options, stdio: 'inherit' });
    if (error) process.stderr.write(`${error.message}\n`);
    process.exitCode = status ?? 2;
  }
}
