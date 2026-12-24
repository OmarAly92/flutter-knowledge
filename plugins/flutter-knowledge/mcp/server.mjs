#!/usr/bin/env node

import { dirname, resolve } from 'node:path';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';
import { DartServer } from './dart-server.mjs';
import { LiveApp, errorLines, markTold } from './live-app.mjs';
import { packageList, packageSource } from './packages.mjs';
import { projectRoot } from './project.mjs';

const PLUGIN = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const START = resolve(process.env.CLAUDE_PROJECT_DIR || process.cwd());
const MAX_SCREEN = 8000;
const NO_APP =
  'No debug build of this project is running, so there is nothing to look at or reload. ' +
  'Do not start one yourself: the user runs it with `flutter run` or from the IDE.';

const CONSOLE_ONLY = 'An uncaught error in async code shows only in the console of `flutter run`.';

const text = (description) => ({ type: 'string', description });

const TOOLS = [
  {
    name: 'hot_reload',
    description:
      'Load your code changes into the Flutter app the user is running and get the runtime errors that follow, one line each with file and line. ' +
      'Restarts the app when a reload cannot apply the change, and names the compile errors when the code does not build.',
    call: () => reload(false),
  },
  {
    name: 'hot_restart',
    description:
      'Restart the running app from main(): for a change to main(), initState, static or global state, or dependency registrations. The app loses its current state.',
    call: () => reload(true),
  },
  {
    name: 'get_runtime_errors',
    description:
      'Exceptions, overflows and layout errors in the running Flutter app since the last reload, each with the project file and line, and the errors the app logged itself, such as a failed request. ' +
      'Start here when something on screen is wrong.',
    readOnly: true,
    properties: { details: { type: 'boolean', description: 'Add the full message, constraints, hints and project stack frames.' } },
    call: runtimeErrors,
  },
  {
    name: 'widget_inspector',
    description:
      'The widgets on the screen the running app shows now, each with its visible text and the file and line that creates it, and the widget the user selected in the inspector. ' +
      'Finds the code behind something visible in one step.',
    readOnly: true,
    properties: { find: text('Only widgets whose name, visible text or file contains this.') },
    call: screenWidgets,
  },
  {
    name: 'package_source',
    description:
      'Read the source of a package, or of Flutter, at the version this project resolves, without looking for its files: the code of a class, a function or a member, several in one call, or the lines that contain a text. A long class comes as its constructors and members.',
    readOnly: true,
    properties: { package: text('Package name, such as dio or flutter.'), find: text('Class, function or Class.member, more than one separated by commas, or any text.') },
    required: ['package', 'find'],
    call: ({ package: name, find }) => packageSource(root, name, find),
  },
  {
    name: 'pub_dev_search',
    description: 'Search pub.dev for packages: latest version, likes, downloads, points and what each one does.',
    readOnly: true,
    properties: { query: text('What to search for.') },
    required: ['query'],
    call: searchPubDev,
  },
];

let root = projectRoot(START);
let live = null;
let dart = null;

function openProject(meta) {
  const folders = Object.keys(meta?.['x-codex-turn-metadata']?.workspaces ?? {});
  const found = START === PLUGIN ? folders.map(projectRoot).find(Boolean) : projectRoot(START);
  if (!found) throw new Error('No pubspec.yaml was found for this session.');
  if (found !== root || !live) {
    live?.close();
    dart?.close();
    root = found;
    dart = null;
    live = new LiveApp(root);
  }
}

async function runningApps() {
  const apps = await live.find();
  return apps.map((app) => ({ app, on: apps.length > 1 ? ` on ${app.device}` : '' }));
}

function list(title, lines) {
  return [title, ...lines.map((line) => `- ${line}`)].join('\n');
}

async function reload(restart) {
  const answers = [];
  for (const { app, on } of await runningApps()) {
    const { broken, restarted, errors } = await live.reload(app, { restart });
    if (broken?.length > 0) {
      answers.push(list(`The app${on} still runs the old code, because the project does not compile:`, broken.slice(0, 20)));
    } else if (broken) {
      answers.push(`The app${on} refused a hot reload and a hot restart. The user's \`flutter run\` console has the reason.`);
    } else {
      const done = !restarted ? 'Hot reloaded' : restart ? 'Hot restarted' : 'A hot reload could not apply this change, so this restarted';
      markTold(root, errors);
      answers.push(errors.length > 0 ? list(`${done} the app${on}. It now reports:`, errorLines(errors)) : `${done} the app${on}. No runtime errors.`);
    }
  }
  return answers.join('\n\n') || NO_APP;
}

async function runtimeErrors({ details }) {
  const answers = [];
  for (const { app, on } of await runningApps()) {
    const errors = await live.errors(app);
    const logged = await live.loggedErrors(app);
    markTold(root, errors);
    answers.push(errors.length > 0 ? list(`Runtime errors${on} since the last reload:`, errorLines(errors, details)) : `No runtime errors${on} since the last reload. ${CONSOLE_ONLY}`);
    if (logged.length > 0) answers.push(list(`The app${on} logged:`, logged));
  }
  return answers.join('\n') || NO_APP;
}

function widgetLines(widgets) {
  let file = '';
  return widgets.map(({ name, text: shown, path, line, depth }) => {
    const place = path === file ? `:${line}` : `${path}:${line}`;
    file = path;
    return `${' '.repeat(depth ?? 0)}${name}${shown ? ` "${shown.replace(/\s+/g, ' ').slice(0, 60)}"` : ''} ${place}`;
  });
}

async function screenWidgets({ find }) {
  const answers = [];
  for (const { app, on } of await runningApps()) {
    const { widgets, selected } = await live.screen(app);
    const wanted = find?.toLowerCase();
    const matches = wanted
      ? widgets.filter(({ name, text: shown = '', path }) => [name, shown, path].some((part) => part.toLowerCase().includes(wanted))).map((widget) => ({ ...widget, depth: 0 }))
      : widgets;
    const lines = widgetLines(matches);
    const report = lines.join('\n');
    const cut = report.length > MAX_SCREEN ? `${report.slice(0, report.lastIndexOf('\n', MAX_SCREEN))}\n…cut here. Pass \`find\` to narrow it.` : report;
    if (on) answers.push(`Screen${on}:`);
    answers.push(lines.length > 0 ? cut : `Nothing on the current screen matches "${find}".`);
    if (selected) answers.push(`Selected in the inspector: ${widgetLines([selected])[0]}`);
  }
  return answers.join('\n') || NO_APP;
}

async function searchPubDev({ query }) {
  if (!dart || dart.closed) dart = new DartServer(root);
  const found = packageList((await dart.call('pub_dev_search', { query })).join('\n'));
  if (found.length === 0) return `pub.dev has no package for "${query}".`;
  return [...found.slice(0, 8), 'Once `flutter pub add` has fetched one, `package_source` shows how to use it.'].join('\n');
}

function send(message) {
  process.stdout.write(`${JSON.stringify({ jsonrpc: '2.0', ...message })}\n`);
}

function listTools() {
  if (!root && START !== PLUGIN) return [];
  return TOOLS.map(({ name, description, readOnly = false, properties = {}, required = [] }) => ({
    name,
    description,
    inputSchema: { type: 'object', properties, required },
    annotations: { readOnlyHint: readOnly },
    _meta: { 'anthropic/alwaysLoad': true },
  }));
}

async function callTool({ name, arguments: args, _meta: meta }) {
  const tool = TOOLS.find((item) => item.name === name);
  try {
    if (!tool) throw new Error(`There is no tool named ${name}.`);
    openProject(meta);
    return { content: [{ type: 'text', text: await tool.call(args ?? {}) }] };
  } catch (error) {
    return { content: [{ type: 'text', text: `${name} failed: ${error.message}` }], isError: true };
  }
}

const METHODS = {
  initialize: ({ protocolVersion }) => ({
    protocolVersion,
    capabilities: { tools: {} },
    serverInfo: { name: 'flutter-knowledge', version: '1.0.0' },
  }),
  ping: () => ({}),
  'tools/list': () => ({ tools: listTools() }),
  'tools/call': callTool,
};

async function receive(line) {
  let message;
  try {
    message = JSON.parse(line);
  } catch {
    return;
  }
  const { id, method, params = {} } = message;
  if (id === undefined || !method) return;
  if (METHODS[method]) send({ id, result: await METHODS[method](params) });
  else send({ id, error: { code: -32601, message: `Unknown method ${method}` } });
}

function stop() {
  live?.close();
  dart?.close();
  process.exit(0);
}

process.on('SIGINT', stop);
process.on('SIGTERM', stop);
createInterface({ input: process.stdin }).on('line', receive).on('close', stop);
