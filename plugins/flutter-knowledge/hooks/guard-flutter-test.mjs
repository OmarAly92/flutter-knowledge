#!/usr/bin/env node

import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { isOffered, projectRoot, readRecord, sessionProject, writeRecord } from '../mcp/project.mjs';
import { commandTurn } from '../mcp/command-turns.mjs';
import { commandsIn } from '../mcp/shell.mjs';

const CALL = /^(?:(?:\w+=\S*|time|nice(?:\s+-n\s*\S+)?|caffeinate|fvm)\s+)*(?:\S*\/)?flutter\s+test\b(.*)$/s;
const ONLY_FLUTTER = /--(?:coverage|merge-coverage|machine|dart-define|platform|tags|exclude-tags|start-paused|wasm|run-skipped|total-shards|shard-index|enable-vmservice|file-reporter|test-randomize|flavor|enable-experiment|web-renderer|help)\b|(?:^|\s)-[dtxDhv]\b|integration_test/;
const NAME = /--(plain-)?name[= ]("[^"]*"|'[^']*'|\S+)/;
const PATTERN = /[\\^$.|?*+()[\]{}]/;
const FOLDER = /^cd\s+("[^"]*"|'[^']*'|\S+)/;
const DOES_NOTHING_ELSE = /^(?:cd|echo|export|grep|head|set|source|tail|tee)\b/;
const MOST_HINTS = 2;

const bare = (word = '') => word.replace(/^(["'])(.*)\1$/, '$2');

function readInput() {
  try {
    return JSON.parse(readFileSync(0, 'utf8') || '{}') ?? {};
  } catch {
    return {};
  }
}

function sameCall(args) {
  const name = bare(NAME.exec(args)?.[2]);
  const tests = args.replace(NAME, '').split(/\s+/).map(bare).filter((word) => /^(?:\.\/)?test\/|_test\.dart$/.test(word) && !/[*$?{]/.test(word));
  const call = { ...(tests.length > 0 && { tests }), ...(name && { name }), ...(/--update-goldens/.test(args) && { pictures: 'take' }) };
  return Object.keys(call).length > 0 ? `\`${JSON.stringify(call)}\`` : 'nothing for what your changes can touch, or with `{"all": true}` for every one';
}

function betterCall({ cwd = process.cwd(), session_id: session = '', agent_id: agent = '', tool_input: input }) {
  if (process.env.FLUTTER_KNOWLEDGE_TEST_GUARD === '0') return undefined;
  const commands = commandsIn(input?.command ?? '');
  const [, args] = commands.map((command) => CALL.exec(command)).find(Boolean) ?? [];
  if (!session || args === undefined || ONLY_FLUTTER.test(args)) return undefined;
  const [, isPlain, name] = NAME.exec(args) ?? [];
  if (name && !isPlain && PATTERN.test(bare(name))) return undefined;
  const root = sessionProject(session) ?? projectRoot(process.env.CLAUDE_PROJECT_DIR || cwd);
  if (!root || !isOffered(root, 'run_tests', session)) return undefined;
  const folder = commands.map((command) => FOLDER.exec(command)?.[1]).filter(Boolean).reduce((place, next) => resolve(place, bare(next)), cwd);
  if (projectRoot(folder) !== root) return undefined;
  const key = `${session}\n${agent}`;
  const { calls = [] } = readRecord(key, 'tests');
  if (calls.length >= MOST_HINTS || calls.includes(input.command)) return undefined;
  writeRecord(key, { calls: [...calls, input.command] }, 'tests');
  return [
    ...(commands.some((command) => !CALL.test(command) && !DOES_NOTHING_ELSE.test(command)) ? ['Nothing of this command has run, also not what it does besides the tests.'] : []),
    `\`run_tests\` does this in a fraction of the time, and says in words what changed in a golden picture. Call it with ${sameCall(args)}.`,
    'If it cannot give you what you need, send the same command again and it runs.',
  ].join(' ');
}

function main() {
  const input = readInput();
  const permissionDecisionReason = betterCall(input) ?? commandTurn({ command: input.tool_input?.command, session: input.session_id, cwd: input.cwd });
  if (permissionDecisionReason) process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: 'PreToolUse', permissionDecision: 'deny', permissionDecisionReason } }));
}

try {
  main();
} catch {
  process.exitCode = 0;
}
