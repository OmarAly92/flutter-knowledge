#!/usr/bin/env node

import { existsSync, readFileSync, statSync } from 'node:fs';
import { join, relative, resolve, sep } from 'node:path';
import { openFindings } from '../mcp/analysis.mjs';
import { likeFlutter } from '../mcp/analyze.mjs';
import { packageConfig, projectRoot } from '../mcp/project.mjs';

const CALL = /^\s*(?:cd\s+("[^"]*"|'[^']*'|[^\s;&|]+)\s*&&\s*)?(?:fvm\s+)?(?:flutter|dart)\s+analyze\b([^|;&<>()`$\n]*?)(?:\s*2>&1)?(?:\s*\|\s*(tail|head)\s+(?:-n\s*)?-?(\d+))?\s*$/;
const KNOWN = /^--(?:no-)?(?:pub|fatal-infos|fatal-warnings|preamble|congratulate)$/;
const LONGEST = 100000;
const MOST = 9000;

const bare = (word = '') => word.replace(/^(["'])(.*)\1$/, '$2');

function readInput() {
  try {
    return JSON.parse(readFileSync(0, 'utf8') || '{}') ?? {};
  } catch {
    return {};
  }
}

function isResolved(root) {
  const timeOf = (file) => statSync(file, { throwIfNoEntry: false })?.mtimeMs ?? 0;
  return ['pubspec.yaml', 'pubspec.lock'].every((name) => timeOf(join(root, name)) <= timeOf(packageConfig(root).file));
}

async function main() {
  const { cwd = process.cwd(), tool_input: input } = readInput();
  const [, folder, args, end, count] = CALL.exec(input?.command ?? '') ?? [];
  if (args === undefined) return;
  const words = args.split(/\s+/).map(bare).filter(Boolean);
  if (words.some((word) => word.startsWith('-') && !KNOWN.test(word))) return;
  const place = resolve(cwd, bare(folder));
  const root = projectRoot(place);
  if (root !== place || !packageConfig(root) || !(words.includes('--no-pub') || isResolved(root))) return;
  const wanted = words.filter((word) => !word.startsWith('-')).map((path) => ({ path, own: relative(root, resolve(place, path)).split(sep).join('/') }));
  if (wanted.some(({ path, own }) => /[*?[{~]/.test(path) || own.startsWith('..') || !existsSync(resolve(place, path)))) return;
  const begun = Date.now();
  const all = await openFindings(root, { timeout: LONGEST });
  if (!all) return;
  const findings = all.filter(({ path }) => wanted.length === 0 || wanted.some(({ own }) => own === '' || path === own || path.startsWith(`${own}/`)));
  const lines = likeFlutter(findings, (Date.now() - begun) / 1000);
  const cut = end === 'tail' ? lines.slice(-Number(count)) : end === 'head' ? lines.slice(0, Number(count)) : lines;
  const said = cut.join('\n');
  const permissionDecisionReason = `The analyzer that this plugin keeps open has the answer already, so the command itself did not run:\n${said.length > MOST ? `${said.slice(0, MOST)}\n… cut here. \`| tail -20\` or a path narrows it.` : said}`;
  process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: 'PreToolUse', permissionDecision: 'deny', permissionDecisionReason } }));
}

main().catch(() => {});
