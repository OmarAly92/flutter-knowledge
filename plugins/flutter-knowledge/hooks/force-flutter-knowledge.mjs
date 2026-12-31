#!/usr/bin/env node

import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { elsewhere, folderAbove, pathInside, projectFolder, writeRecord } from '../mcp/project.mjs';

const scriptDir = dirname(fileURLToPath(import.meta.url));
const skillPath = resolve(scriptDir, '..', 'skills', 'flutter-knowledge', 'SKILL.md');
const NEVER_IN_THE_PROJECT = new Set(['claude-code-guide', 'statusline-setup', 'web-fetch']);

function readStdin() {
  try {
    return readFileSync(0, 'utf8');
  } catch {
    return '';
  }
}

function placeOf(root) {
  const place = pathInside(resolve(cwd), root);
  return place ? `The Flutter project of this repository is in \`${place}/\`.` : 'This is a Flutter project (pubspec.yaml detected).';
}

function loadSkillBody() {
  const raw = readFileSync(skillPath, 'utf8');
  return raw.replace(/^---\n[\s\S]*?\n---\n/, '').trim();
}

function halves(body) {
  const sections = body.split(/\n(?=## )/);
  const cuts = sections.map((_, index) =>
    [sections.slice(0, index), sections.slice(index)].map((half) => half.join('\n').trim()),
  );
  const longest = (cut) => Math.max(...cut.map((half) => half.length));
  return cuts.reduce((best, cut) => (longest(cut) < longest(best) ? cut : best));
}

function firstHalf(half, root) {
  const checked = process.env.FLUTTER_KNOWLEDGE_STOP_HOOK !== '0' && folderAbove(root, '.git');
  return [
    `${placeOf(root)} The following ` +
      'Flutter/Dart conventions are the source of truth for this session — ' +
      'apply them to any .dart file or pubspec.yaml work, overriding default ' +
      'behavior and any conflicting legacy patterns in the codebase.',
    'This is the first half of the `flutter-knowledge` map. The second half arrives ' +
      'beside it, so do not load that skill as well. Its links are relative to ' +
      `${dirname(skillPath)}.`,
    ...(checked
      ? [
          'When you finish a turn, this plugin formats the changed Dart files, analyzes ' +
            'them, hot reloads the running app, and sends back only what is ' +
            'wrong, so none of these needs a last step of yours. It runs no tests.',
        ]
      : []),
    half,
  ].join('\n\n');
}

function secondHalf(half) {
  return `Second half of the \`flutter-knowledge\` map for this Flutter project:\n\n${half}`;
}

async function layout(root, first) {
  try {
    const { olderLayout, projectSnapshot, whereItStands } = await import('../mcp/snapshot.mjs');
    return [projectSnapshot(root, resolve(cwd)), first && olderLayout(root), first && input.source === 'compact' && whereItStands(root)].filter(Boolean).join('\n\n');
  } catch (error) {
    const { logBug } = await import('../mcp/feedback.mjs');
    logBug(root, 'project-layout', error);
    return '';
  }
}

function forSubagent(body, project, root) {
  const tools = body.split(/\n(?=## )/).find((section) => section.startsWith('## Tools first'));
  return [
    `${placeOf(root)} Before you write, change or ` +
      'review Dart in it, invoke the `flutter-knowledge` skill, or read ' +
      `${skillPath} without a Skill tool: its conventions override the older code ` +
      'around, and it names the skill for each kind of code. The links below are ' +
      'relative to its folder.',
    tools.trim(),
    ...[elsewhere(cwd, input.session_id), project].filter(Boolean),
  ].join('\n\n');
}

async function textFor(part, root) {
  if (part === 'project') return layout(root, true);
  const body = loadSkillBody();
  if (part === 'subagent') return forSubagent(body, await layout(root), root);
  const [first, second] = halves(body);
  return part === '2' ? secondHalf(second) : firstHalf(first, root);
}

let input = {};
try {
  input = JSON.parse(readStdin() || '{}');
} catch {
  input = {};
}

const cwd = input.cwd || process.cwd();

const root = projectFolder(cwd);
const part = process.argv[2];

if (root && !NEVER_IN_THE_PROJECT.has(input.agent_type)) {
  if (part === 'subagent' && input.session_id) writeRecord(input.session_id, { at: Date.now() }, 'subagent');
  const additionalContext = await textFor(part, root);
  if (additionalContext) {
    process.stdout.write(
      JSON.stringify({
        hookSpecificOutput: {
          hookEventName: part === 'subagent' ? 'SubagentStart' : 'SessionStart',
          additionalContext,
        },
      }),
    );
  }
}
