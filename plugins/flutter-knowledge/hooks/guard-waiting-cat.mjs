#!/usr/bin/env node

import { readFileSync } from 'node:fs';
import { projectRoot } from '../mcp/project.mjs';

const HEREDOC = /<<-?[ \t]*(['"]?)([\w.-]+)\1([^\n]*)\n(?:[^]*?\n)??\t*\2(?=\n|$)/g;
const QUOTED = /'[^']*'|"(?:\\[^]|[^"\\])*"/g;
const MERGED = /\d?>&\d/g;
const COMMANDS = /([^;&|\n]*)(&&|\|\||[;&|\n]|$)/g;
const OPENS = /\(|(?:^|\s)\{(?=\s|$)|^\s*(?:while|until|for|if|select)\b/g;
const CLOSES = /\)|(?:^|\s)\}(?=\s|$)|^\s*(?:done|fi)\b/g;
const CASE = /^\s*case\b/;
const WAITS = /^\s*cat(?:\s*\d?>>?\s*[^\s<>]+)+\s*$/;

function readInput() {
  try {
    return JSON.parse(readFileSync(0, 'utf8') || '{}') ?? {};
  } catch {
    return {};
  }
}

function withoutBody(heredoc, quote, end, rest) {
  const line = heredoc.indexOf('\n');
  return `<<${'_'.repeat(line - rest.length - 2)}${rest}\n${' '.repeat(heredoc.length - line - 1)}`;
}

function depthOf(part) {
  return (part.match(OPENS)?.length ?? 0) - (part.match(CLOSES)?.length ?? 0);
}

function waitingCat(command) {
  const open = command.replace(HEREDOC, withoutBody);
  if (open === command) return '';
  const plain = open.replace(QUOTED, (text) => '_'.repeat(text.length)).replace(MERGED, (text) => ' '.repeat(text.length));
  let piped = false;
  let depth = 0;
  for (const { 1: part, 2: next, index } of plain.matchAll(COMMANDS)) {
    if (depth === 0 && !piped && next !== '&' && WAITS.test(part)) return command.slice(index, index + part.length).trim();
    piped = next === '|';
    depth += depthOf(part);
    if (depth < 0 || CASE.test(part)) return '';
  }
  return '';
}

function main() {
  if (process.env.FLUTTER_KNOWLEDGE_INPUT_GUARD === '0') return;
  const { cwd, tool_input: input } = readInput();
  const waiting = typeof input?.command === 'string' && waitingCat(input.command);
  if (!waiting || !projectRoot(process.env.CLAUDE_PROJECT_DIR || cwd || process.cwd())) return;
  const permissionDecisionReason = `\`${waiting}\` has no input here, so it would wait until the command runs out of time, and nothing after it would run. Send the command again without it.`;
  process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: 'PreToolUse', permissionDecision: 'deny', permissionDecisionReason } }));
}

try {
  main();
} catch {
  process.exitCode = 0;
}
