#!/usr/bin/env node

import { readFileSync, statSync } from 'node:fs';
import { basename, dirname, resolve } from 'node:path';
import { pathInside, projectFolder, readRecord, writeRecord } from '../mcp/project.mjs';

const TEST = /(?:[\w./~-]+\/)?\w+_test\.dart\b/g;
const LOADED = /"skill":\s*"(?:[\w-]+:)?flutter-testing"/;
const NOT_THIS_SKILL = /matchesGoldenFile|expectScreenGolden/;
const STARTED = Date.now() - process.uptime() * 1000;
const SLACK = 1500;

function readInput() {
  try {
    return JSON.parse(readFileSync(0, 'utf8') || '{}') ?? {};
  } catch {
    return {};
  }
}

function textOf(file) {
  try {
    return readFileSync(file, 'utf8');
  } catch {
    return '';
  }
}

function isNew(file, duration) {
  const { birthtimeMs, ctimeMs = 0 } = statSync(file, { throwIfNoEntry: false }) ?? {};
  return (birthtimeMs || ctimeMs) > STARTED - duration - SLACK;
}

function hint() {
  if (process.env.FLUTTER_KNOWLEDGE_TESTING_HINT === '0') return '';
  const { cwd = process.cwd(), session_id: session = '', agent_id: agent = '', transcript_path: transcript, tool_input: input = {}, tool_response: response = {}, duration_ms: duration = 0 } = readInput();
  const root = projectFolder(cwd);
  const key = `${session}\n${agent}`;
  if (!session || !root || readRecord(key, 'testing').told) return '';
  const named = input.file_path ? [input.file_path] : (input.command?.match(TEST) ?? []);
  const files = [...new Set([...(response?.bashEditDiff?.createdFiles ?? []), ...named].map((file) => resolve(cwd, file)))];
  const made = files.find((file) => /_test\.dart$/.test(file) && pathInside(projectFolder(dirname(file)) ?? root, file)?.startsWith('test/') && isNew(file, duration) && !NOT_THIS_SKILL.test(textOf(file)));
  if (!made) return '';
  writeRecord(key, { told: true }, 'testing');
  if (LOADED.test(textOf(transcript))) return '';
  return `\`${basename(made)}\` is a new test, and the skill \`flutter-testing\` is not loaded yet. Load it before you write more: it has what makes a test worth keeping here. A flow is told as a story through the real app, a calculation gets one table, and a test per class with mocks around it is left out.`;
}

try {
  const additionalContext = hint();
  if (additionalContext) process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: 'PostToolUse', additionalContext } }));
} catch {
  process.exitCode = 0;
}
