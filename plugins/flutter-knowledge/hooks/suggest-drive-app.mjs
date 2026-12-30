#!/usr/bin/env node

import { readFileSync } from 'node:fs';
import { projectRoot, readRecord, runningServers, sessionProject, writeRecord } from '../mcp/project.mjs';

const TOUCHES = new Set(['tap', 'swipe', 'touch_path', 'touch2_path', 'text', 'press_key', 'inspect', 'screenshot']);
const MOST_HINTS = 2;
const MANY = 6;
const FIRST = [
  '`drive_app` uses this app by the texts on its screen: it taps, types, scrolls and reads, many steps in one call and without a screenshot in between.',
  'It starts the app when it is not running, loads your changes, and names the errors and requests of each step.',
  'It also answers what iOS itself opens, such as a permission question, a share sheet or a sign-in page. Keep this control for other apps, and to show the user the phone.',
].join(' ');
const AGAIN = [
  `These were ${MANY} touches and looks without \`drive_app\`, which takes them in one call: \`{"steps": ["tap Trips", "enter Name: Mona", "swipe left Cairo", "look"]}\`.`,
  'If it cannot do what you need here, say what with `plugin_feedback`, so that it learns it.',
].join(' ');

function readInput() {
  try {
    return JSON.parse(readFileSync(0, 'utf8') || '{}') ?? {};
  } catch {
    return {};
  }
}

function hint() {
  if (process.env.FLUTTER_KNOWLEDGE_DRIVE_HINT === '0') return '';
  const { cwd, session_id: session = '', agent_id: agent = '', tool_input: input } = readInput();
  const root = sessionProject(session) ?? projectRoot(process.env.CLAUDE_PROJECT_DIR || cwd || process.cwd());
  if (!session || !root || runningServers(root).length === 0) return '';
  const key = `${session}\n${agent}`;
  const { hints = 0, touches = 0, driven } = readRecord(key, 'simulator');
  const { at } = readRecord(session, 'driven');
  const count = (at === driven ? touches : 0) + (TOUCHES.has(input?.action) ? 1 : 0);
  const isDue = hints < MOST_HINTS && (count >= MANY || (hints === 0 && at === undefined));
  writeRecord(key, { hints: hints + (isDue ? 1 : 0), touches: isDue ? 0 : count, driven: at }, 'simulator');
  if (!isDue) return '';
  return count >= MANY ? AGAIN : FIRST;
}

try {
  const additionalContext = hint();
  if (additionalContext) process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: 'PostToolUse', additionalContext } }));
} catch {
  process.exitCode = 0;
}
