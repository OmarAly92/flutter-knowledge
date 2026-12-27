#!/usr/bin/env node

import { existsSync, readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { logFailure, logRefused } from '../mcp/feedback.mjs';
import { projectRoot } from '../mcp/project.mjs';
import { withoutSecrets } from '../mcp/secrets.mjs';

const SKILLS = resolve(dirname(fileURLToPath(import.meta.url)), '..', 'skills');
const SCRIPT = /[/\\]skills[/\\]([\w-]+)[/\\]scripts[/\\]([\w.-]+\.(?:py|js|cjs|mjs))/;
const PYTHON_FRAME = /^\s+File "(.+?)", line (\d+)(?:, in (.+))?$/;
const PYTHON_END = /^([A-Za-z_][\w.]*)(?:: (.*))?$/;
const NODE_START = /^(?:file:\/\/)?(\S.*\.[cm]?js):(\d+)$/;
const NODE_FRAME = /^\s+at (?:(.+?) \()?(?:file:\/\/)?(.+?):(\d+):\d+\)?$/;
const ERROR = /^(?:Uncaught )?([\w.]*(?:Error|Exception|Expired))(?: \[\w+\])?(?:: (.*))?$/;
const MISSING = /(?:can't open file|Cannot find module) '([^']+)'/;
const WRONG_USE = /^([\w.-]+\.py): error: (.+)$/m;
const MOST_COMMAND = 600;

function readInput() {
  try {
    return JSON.parse(readFileSync(0, 'utf8') || '{}');
  } catch {
    return {};
  }
}

function ours(path = '') {
  const [, skill, file] = SCRIPT.exec(path) ?? [];
  return skill && existsSync(join(SKILLS, skill)) ? `${skill}/${file}` : null;
}

function crashIn(text) {
  const crashes = [];
  let python = [];
  let node = null;
  let start = null;
  for (const line of text.split(/\r?\n/)) {
    const [, path, number, place] = PYTHON_FRAME.exec(line) ?? [];
    const [, at, file, row] = NODE_FRAME.exec(line) ?? [];
    const [, script, first] = NODE_START.exec(line) ?? [];
    const [, name, message = ''] = (python.length > 0 ? PYTHON_END : ERROR).exec(line) ?? [];
    if (path) python.unshift({ path, line: number, place });
    else if (file) node?.frames.push({ path: file, line: row, place: at });
    else if (script) start = { path: script, line: first };
    else if (name && python.length > 0) crashes.push({ name, message, frames: python });
    else if (name) crashes.push((node = { name, message, frames: [], start }));
    if (!/^\s/.test(line) && line !== '') python = [];
  }
  const own = (frames) => frames.filter((frame) => frame && ours(frame.path));
  return crashes.map((crash) => ({ ...crash, frames: own(crash.frames).length > 0 ? own(crash.frames) : own([crash.start]) })).findLast(({ frames }) => frames.length > 0);
}

function noteFor({ cwd, tool_input: { command = '' } = {}, tool_response: response = {}, error, duration_ms: took = 0 }) {
  const root = projectRoot(cwd || process.cwd());
  const text = typeof error === 'string' ? error : [response.stdout, response.stderr].filter(Boolean).join('\n');
  if (!root || !text) return '';
  const crash = crashIn(text);
  if (crash) {
    const [first, last] = [command, crash.frames.at(-1).path].map(ours);
    const part = first && !command.includes(last.split('/')[1]) ? first : last;
    const calls = [{ tool: '', input: withoutSecrets(command.slice(0, MOST_COMMAND), root), answer: '', seconds: Math.round(took / 100) / 10 }];
    const stack = crash.frames.map(({ path, line, place }) => `${ours(path)}:${line}${place ? ` in ${place}` : ''}`);
    return logFailure(root, part, crash, { calls, stack }) ? `This crash of \`${part}\` is a problem of the plugin, and it is in its log already. Go on another way.` : '';
  }
  const missing = ours(MISSING.exec(text)?.[1]);
  const [, script, message] = WRONG_USE.exec(text) ?? [];
  const called = ours(command);
  if (missing) logRefused(root, missing, 'There is no such script.');
  else if (script && called?.endsWith(`/${script}`)) logRefused(root, called, message);
  return '';
}

try {
  const input = readInput();
  const additionalContext = noteFor(input);
  if (additionalContext) process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: input.hook_event_name, additionalContext } }));
} catch {
  process.exitCode = 0;
}
