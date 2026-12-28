#!/usr/bin/env node

import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { basename, dirname, join, relative, resolve, sep } from 'node:path';
import { elsewhere, projectFolder, readRecord, writeRecord } from '../mcp/project.mjs';

const GENERATED = ['.g.dart', '.freezed.dart', '.mocks.dart', '.gr.dart', '.gen.dart'];
const GENERATOR = /\b(?:dart|pub) run\b|\b(?:build_runner|fluttergen|slang|make|melos|just|task|git)\b|\.sh\b/;
const STARTED = Date.now() - process.uptime() * 1000;
const PATCH_TARGET = /^[ \t]*\*\*\* (?:Add File|Update File|Move to): (.+?)\s*$/gm;

function readInput() {
  try {
    return JSON.parse(readFileSync(0, 'utf8') || '{}') ?? {};
  } catch {
    return {};
  }
}

function editedPaths(toolInput) {
  if (typeof toolInput?.file_path === 'string') return [toolInput.file_path];
  if (typeof toolInput?.command !== 'string') return [];
  return [...toolInput.command.matchAll(PATCH_TARGET)].map((match) => match[1]);
}

function isGenerated(path) {
  return GENERATED.some((suffix) => path.endsWith(suffix));
}

function rewrittenByHand(root, { tool_input: toolInput, duration_ms: duration }) {
  const command = toolInput?.command;
  if (typeof command !== 'string' || duration === undefined || GENERATOR.test(command)) return [];
  if (!GENERATED.some((suffix) => command.includes(suffix))) return [];
  return ['lib', 'test'].flatMap((folder) => {
    if (!existsSync(join(root, folder))) return [];
    return readdirSync(join(root, folder), { recursive: true })
      .filter((path) => isGenerated(path) && command.includes(basename(path)))
      .map((path) => join(root, folder, path))
      .filter((file) => statSync(file).mtimeMs > STARTED - duration - 1000);
  });
}

function regenerate(root, file) {
  const path = relative(root, file).split(sep).join('/');
  const locale = basename(file) === 'locale_keys.g.dart';
  const source = locale
    ? 'Change the keys in both en.json and ar.json'
    : 'Change the source it is generated from';
  const command = locale
    ? `dart run easy_localization:generate -S assets/translations -O ${dirname(path)} -f keys -o locale_keys.g.dart`
    : 'dart run build_runner build';
  return {
    path,
    fix: `${source}, then run \`${command}\` from the project root (or the project's own generator command).`,
  };
}

function beforeEdit(cwd, input) {
  for (const path of editedPaths(input.tool_input)) {
    if (!isGenerated(path)) continue;
    const file = resolve(cwd, path);
    const root = projectFolder(dirname(file));
    if (!root) continue;
    const { path: shown, fix } = regenerate(root, file);
    return {
      hookSpecificOutput: {
        hookEventName: 'PreToolUse',
        permissionDecision: 'deny',
        permissionDecisionReason:
          `${shown} is generated, so the next generator run overwrites a hand edit. ${fix} ` +
          'If you cannot run it, leave the file untouched and give the user the command.',
      },
    };
  }
  return null;
}

function afterCommand(cwd, input) {
  const root = projectFolder(cwd);
  const [file] = root ? rewrittenByHand(root, input) : [];
  if (!file) return null;
  const { path, fix } = regenerate(root, file);
  return {
    decision: 'block',
    reason:
      `This command changed ${path} by hand. That file is generated, so the next generator run overwrites the edit. ${fix} ` +
      'If you cannot run it, undo the edit and give the user the command.',
  };
}

function inAnotherCheckout(cwd, session) {
  const additionalContext = session && elsewhere(cwd, session);
  const { told = [] } = additionalContext ? readRecord(session, 'elsewhere') : {};
  if (!additionalContext || told.includes(additionalContext)) return null;
  writeRecord(session, { told: [...told, additionalContext] }, 'elsewhere');
  return { hookSpecificOutput: { hookEventName: 'PostToolUse', additionalContext } };
}

function main() {
  if (process.env.FLUTTER_KNOWLEDGE_GENERATED_GUARD === '0') return;
  const input = readInput();
  const cwd = typeof input.cwd === 'string' ? input.cwd : process.cwd();
  const answer = input.hook_event_name === 'PostToolUse' ? (afterCommand(cwd, input) ?? inAnotherCheckout(cwd, input.session_id)) : beforeEdit(cwd, input);
  if (answer) process.stdout.write(JSON.stringify(answer));
}

try {
  main();
} catch {
  process.exitCode = 0;
}
