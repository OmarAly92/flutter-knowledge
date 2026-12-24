#!/usr/bin/env node

import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { packageConfig, pathInside, projectRoot, readRecord, runningServers, writeRecord } from '../mcp/project.mjs';

const END = `[^\\s"'\`;|&)]`;
const CACHE = /(?:[\\/]\.pub-cache|\$\{?PUB_CACHE\}?|[\\/]Pub[\\/]+Cache)(?=[\\/\s"')]|$)/;
const CACHED = new RegExp(`(?:hosted[\\\\/]+[^\\\\/\\s"']+|[\\\\/]git)[\\\\/]+([a-z_]\\w*)-([^\\\\/\\s"'\`;|&)]+)((?:[\\\\/]+${END}*)?)`);
const SDK = new RegExp(`[\\\\/]packages[\\\\/]+(flutter(?:_test|_localizations|_driver|_web_plugins)?|integration_test)[\\\\/]+(lib(?:[\\\\/]+${END}*)?)(?=[\\s"'\`;|&)]|$)`);
const NATIVE = /^[\\/]+(?:android|ios|macos|darwin|linux|windows|web|test|integration_test|tool|bin|hook|assets|fonts)\b/;
const PARTS = /&&|\|\||\$\(|[;|\n&()`]/;
const FIRST_WORD = /^\s*(?:(?:do|then|else|time|sudo|command)\s+|\w+=\S*\s+)*([\w./-]+)/;
const NO_READING = new Set(['rm', 'cp', 'mv', 'mkdir', 'du', 'touch', 'ln', 'chmod', 'echo', 'printf', 'export', 'open', 'code', 'dart', 'flutter', 'fvm', 'git', 'pub']);
const REMEMBERED = 200;

function readInput() {
  try {
    return JSON.parse(readFileSync(0, 'utf8') || '{}') ?? {};
  } catch {
    return {};
  }
}

function packageFile(text, inSdk) {
  const [, sdk, library] = (!inSdk && SDK.exec(text)) || [];
  if (sdk) return { name: sdk, file: library };
  if (!CACHE.test(text)) return null;
  const [, name, , rest = ''] = CACHED.exec(text) ?? [];
  return NATIVE.test(rest) ? null : { name, file: rest.replace(/^[\\/]+/, '') };
}

function readInShell(command, inSdk) {
  const reading = command.split(PARTS).filter((part) => !NO_READING.has(FIRST_WORD.exec(part)?.[1]));
  const found = reading.map((part) => packageFile(part, inSdk)).filter(Boolean);
  return found.find(({ name }) => name) ?? found[0];
}

function askedAgain(session, call) {
  const id = createHash('sha256').update(call).digest('hex');
  const { calls = [] } = readRecord(session, 'guard');
  if (calls.includes(id)) return true;
  writeRecord(session, { calls: [...calls.slice(-REMEMBERED), id] }, 'guard');
  return false;
}

function reason({ name, file }, lines, shell) {
  const known = /\.\w+$/.test(file) && !/[*$?{]/.test(file) ? file : '';
  const exact = name && known && `\`package: ${name}\`, \`find: ${known}${lines}\``;
  const call = exact
    ? `Call it with ${exact}, or name the classes, functions or text you want in \`find\`.`
    : `Call it with ${name ? `\`package: ${name}\`` : 'the name in `package`'} and the classes, functions, text or file you want in \`find\`. Without \`find\` it gives the versions, requirements and contents.`;
  return [
    `\`package_source\` reads packages for you, at the version this project uses. ${call}`,
    ...(shell ? ['Run the rest of the command, if you need it, without the package files.'] : []),
    'If the tool cannot give you what you need, send the same call again and it runs.',
  ].join(' ');
}

function main() {
  if (process.env.FLUTTER_KNOWLEDGE_PACKAGE_GUARD === '0') return;
  const { cwd, session_id: session = '', tool_input: input } = readInput();
  const { command, file_path: path, offset = 1, limit } = input ?? {};
  const shell = typeof command === 'string';
  if (!shell && typeof path !== 'string') return;
  const root = projectRoot(process.env.CLAUDE_PROJECT_DIR || cwd || process.cwd());
  if (!root || runningServers(root).length === 0) return;
  const sdk = packageConfig(root)?.flutterRoot;
  const inSdk = Boolean(sdk && pathInside(fileURLToPath(sdk), root));
  const found = shell ? readInShell(command, inSdk) : packageFile(path, inSdk);
  if (!found || askedAgain(session, command ?? path)) return;
  const lines = limit ? `:${offset}-${offset + limit - 1}` : '';
  const output = { hookEventName: 'PreToolUse', permissionDecision: 'deny', permissionDecisionReason: reason(found, lines, shell) };
  process.stdout.write(JSON.stringify({ hookSpecificOutput: output }));
}

try {
  main();
} catch {
  process.exitCode = 0;
}
