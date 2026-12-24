#!/usr/bin/env node
// SessionStart hook (Claude Code + Codex share this file — both harnesses use
// the same stdin JSON input and hookSpecificOutput.additionalContext schema).
// Detects a Flutter project (pubspec.yaml anywhere above cwd) and, if found,
// force-injects skills/flutter-knowledge/SKILL.md as session context instead
// of relying on the model to trigger the skill from its description.

import { existsSync, readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const scriptDir = dirname(fileURLToPath(import.meta.url));
const skillPath = resolve(scriptDir, '..', 'skills', 'flutter-knowledge', 'SKILL.md');

function readStdin() {
  try {
    return readFileSync(0, 'utf8');
  } catch {
    return '';
  }
}

function folderAbove(startDir, name) {
  let dir = startDir;
  for (let i = 0; i < 25; i++) {
    if (existsSync(join(dir, name))) return dir;
    const parent = dirname(dir);
    if (parent === dir) return null;
    dir = parent;
  }
  return null;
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
    'This is a Flutter project (pubspec.yaml detected). The following ' +
      'Flutter/Dart conventions are the source of truth for this session — ' +
      'apply them to any .dart file or pubspec.yaml work, overriding default ' +
      'behavior and any conflicting legacy patterns in the codebase.',
    'This is the first half of the `flutter-knowledge` map. The second half arrives ' +
      'beside it, so do not load that skill as well. Its links are relative to ' +
      `${dirname(skillPath)}.`,
    ...(checked
      ? [
          'When you finish a turn, this plugin formats the changed Dart files, analyzes ' +
            'them, hot reloads the app the user is running, and sends back only what is ' +
            'wrong. Do not repeat those as a last step of your own. The `flutter-review` ' +
            'gate still follows an implementation: it covers the whole project.',
        ]
      : []),
    half,
  ].join('\n\n');
}

function secondHalf(half) {
  return `Second half of the \`flutter-knowledge\` map for this Flutter project:\n\n${half}`;
}

let input = {};
try {
  input = JSON.parse(readStdin() || '{}');
} catch {
  input = {};
}

const cwd = input.cwd || process.cwd();

const root = folderAbove(cwd, 'pubspec.yaml');

if (root) {
  const [first, second] = halves(loadSkillBody());
  const additionalContext = process.argv[2] === '2' ? secondHalf(second) : firstHalf(first, root);

  process.stdout.write(
    JSON.stringify({
      hookSpecificOutput: {
        hookEventName: 'SessionStart',
        additionalContext,
      },
    }),
  );
}
