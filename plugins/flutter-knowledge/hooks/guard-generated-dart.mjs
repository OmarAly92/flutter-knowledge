#!/usr/bin/env node

import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { basename, dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { elsewhere, isOffered, projectFolder, readRecord, sessionProject, writeRecord } from '../mcp/project.mjs';

const GENERATED = ['.g.dart', '.freezed.dart', '.mocks.dart', '.gr.dart', '.gen.dart'];
const GENERATOR = /\b(?:dart|pub)['", ]+run\b|\b(?:build_runner|gen-l10n|fluttergen|slang|make|melos|just|task|git)\b|\.sh\b/;
const KEYS = 'locale_keys.g.dart';
const TEXTS = ['assets/translations', 'assets/lang', 'assets/langs', 'assets/l10n', 'assets/locales', 'assets/i18n'];
const FORMS = new Set(['few', 'many', 'one', 'other', 'two', 'zero', 'male', 'female']);
const STARTED = Date.now() - process.uptime() * 1000;
const PLUGIN = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const SHEET = join(PLUGIN, 'skills/visual-verification/scripts/sheet.py');
const MOVE = join(PLUGIN, 'mcp/move.mjs');
const MOVED = /\b(?:git\s+)?mv\s[^\n;|&]*\blib\/[^\n;|&]*/;
const REWRITES = /\bsed\s+-\S*i|\.(?:replace|write_text|sub)\(|perl\s+-\S*i/;
const FILMS = /\bsimctl\b[^\n;|&]*\brecordVideo\b|\bscreenrecord\b/;
const BY_HAND = /\bsimctl\s+(?:terminate|launch)\b|\bam\s+(?:force-stop|start)\b|\bmonkey\s+-p\b|\bpm\s+clear\b/;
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
      .filter((file) => statSync(file).mtimeMs > STARTED - duration - 1000)
      .filter((file) => !(basename(file) === KEYS && holdsTheKeys(root, file)));
  });
}

function pathsIn(texts, path = '') {
  return Object.entries(texts).flatMap(([key, value]) => {
    const inside = value && typeof value === 'object' ? pathsIn(value, `${path}${key}.`) : [];
    return FORMS.has(key) ? inside : [{ path: path + key, isText: inside.length === 0 }, ...inside];
  });
}

function holdsTheKeys(root, file) {
  try {
    const folder = TEXTS.map((place) => join(root, place)).find((place) => existsSync(place));
    const texts = readdirSync(folder).filter((name) => name.endsWith('.json')).flatMap((name) => pathsIn(JSON.parse(readFileSync(join(folder, name), 'utf8'))));
    const keys = new Set([...readFileSync(file, 'utf8').matchAll(/^\s*static const (\w+)\s*=\s*(['"])(.+?)\2;$/gm)].filter(([, name, , path]) => name === path.replaceAll('.', '_')).map(([, , , path]) => path));
    const known = new Set(texts.map(({ path }) => path));
    return keys.size > 0 && [...keys].every((path) => known.has(path)) && texts.every(({ path, isText }) => !isText || keys.has(path));
  } catch {
    return false;
  }
}

function regenerate(root, file) {
  const path = relative(root, file).split(sep).join('/');
  const locale = basename(file) === KEYS;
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

function picturesByHand(cwd, { session_id: session, agent_id: agent = '', tool_input: { command = '' } = {} }) {
  const key = `${session}\n${agent}`;
  if (!session || !/\bImage\.new\(/.test(command) || !/\.paste\(/.test(command) || !projectFolder(cwd) || readRecord(key, 'sheet').told) return null;
  writeRecord(key, { told: true }, 'sheet');
  const additionalContext = `A script for this is there already: \`python3 "${SHEET}" <pictures or folders>\` puts pictures side by side with their names, small enough to read at once. \`--changed\` shows each picture that git calls changed before and now, with the places marked, \`--beside design/reference\` the design beside the app, and \`--crop x,y,width,height\` one part enlarged.`;
  return { hookSpecificOutput: { hookEventName: 'PostToolUse', additionalContext } };
}

function filmedByHand(cwd, { session_id: session, agent_id: agent = '', tool_input: { command = '' } = {} }) {
  const key = `${session}\n${agent}`;
  const root = session && FILMS.test(command) && (sessionProject(session) ?? projectFolder(cwd));
  if (!root || !isOffered(root, 'record', session) || readRecord(key, 'film').told) return null;
  writeRecord(key, { told: true }, 'film');
  const cut = process.platform === 'darwin' ? ', each touch marked, the pauses cut and two phones beside each other. `record <name> before` ahead of a change and `record <name> after` it put both into one video.' : '.';
  const additionalContext = `\`drive_app\` films a walk itself: with \`record <name>\` as its first step it writes \`build/videos/<name>.mp4\`${cut}`;
  return { hookSpecificOutput: { hookEventName: 'PostToolUse', additionalContext } };
}

function movedByHand(cwd, { session_id: session, agent_id: agent = '', tool_input: { command = '' } = {} }) {
  const key = `${session}\n${agent}`;
  if (!session || !MOVED.test(command) || !REWRITES.test(command) || !projectFolder(cwd) || readRecord(key, 'move').told) return null;
  writeRecord(key, { told: true }, 'move');
  const additionalContext = `A script for this is there already: \`node "${MOVE}" <from> <to>\` moves Dart files or whole folders and lets Dart itself bring every import along, also in the tests, and \`--name <Old> <New>\` renames a class everywhere. Both name the errors that are new.`;
  return { hookSpecificOutput: { hookEventName: 'PostToolUse', additionalContext } };
}

async function openedByHand(cwd, { session_id: session, agent_id: agent = '', tool_input: { command = '' } = {} }) {
  const root = session && BY_HAND.test(command) && (sessionProject(session) ?? projectFolder(cwd));
  if (!root) return null;
  const { olderCode } = await import('../mcp/by-hand.mjs');
  const older = await olderCode(root, command);
  const key = `${session}\n${agent}`;
  if (!older || readRecord(key, 'by hand').code === older.code) return null;
  writeRecord(key, { code: older.code }, 'by hand');
  return { hookSpecificOutput: { hookEventName: 'PostToolUse', additionalContext: older.text } };
}

async function main() {
  if (process.env.FLUTTER_KNOWLEDGE_GENERATED_GUARD === '0') return;
  const input = readInput();
  const cwd = typeof input.cwd === 'string' ? input.cwd : process.cwd();
  const answer = input.hook_event_name === 'PostToolUse' ? (afterCommand(cwd, input) ?? inAnotherCheckout(cwd, input.session_id) ?? picturesByHand(cwd, input) ?? filmedByHand(cwd, input) ?? movedByHand(cwd, input) ?? (await openedByHand(cwd, input))) : beforeEdit(cwd, input);
  if (answer) process.stdout.write(JSON.stringify(answer));
}

main().catch(() => {
  process.exitCode = 0;
});
