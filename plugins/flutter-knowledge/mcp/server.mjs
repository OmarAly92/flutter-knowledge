#!/usr/bin/env node

import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { AppFakes } from './app-fakes.mjs';
import { AppRebuilds } from './app-rebuilds.mjs';
import { AppRequests } from './app-requests.mjs';
import { screenLines } from './app-screen.mjs';
import { AppSteps } from './app-steps.mjs';
import { DartServer } from './dart-server.mjs';
import { LiveApp, errorLines, markTold } from './live-app.mjs';
import { packageList, packageSource } from './packages.mjs';
import { eachLine, projectRoot, recordServer } from './project.mjs';

const PLUGIN = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const START = resolve(process.env.CLAUDE_PROJECT_DIR || process.cwd());
const MAX_SCREEN = 8000;
const NO_APP =
  'No debug build of this project is running, so there is nothing to look at or reload. ' +
  'Do not start one yourself: the user runs it with `flutter run` or from the IDE.';

const CONSOLE_ONLY = 'An uncaught error in async code shows only in the console of `flutter run`.';

const text = (description) => ({ type: 'string', description });
const flag = (description) => ({ type: 'boolean', description });
const PICTURE = { picture: flag('Also return a picture of the screen.') };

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
    name: 'drive_app',
    description:
      'Use the running Flutter app yourself: tap, type and scroll by the text on the screen, and see a screen in every state, loading, empty, failed and offline, with one step. ' +
      'Takes several steps in one call, or none to only read the screen, and waits after each until the screen settles. Returns its texts, fields and button states, the new runtime errors and the requests sent. ' +
      'Take only steps the task needs, with data you invent, and leave paying, sending anything to real people, or deleting what you did not create to the user.',
    destructive: true,
    properties: {
      steps: {
        type: 'array',
        items: { type: 'string' },
        description:
          'In order, such as ["tap Trips", "enter Phone: 0100", "tap Save"]. Also `scroll to <text>`, `scroll down`, `swipe left <text>`, `hold <text>`, `submit`, `back`, `tap Save #2` for the second match, and `tap 120,300` in pixels of the picture. ' +
          '`states /trips: tap Trips` returns every state that request brings up, with made-up replies that only show the UI: name the step that sends it, several joined with `then`, or `reopen` for the first screen. ' +
          '`fake /trips: 422 {"message":"Full"}` answers a request with one reply of your own until the call ends.',
      },
      ...PICTURE,
      rebuilds: flag('Also count the widgets rebuilt meanwhile, each with its file and line.'),
      device: text('Part of the device name, when the app runs on several.'),
    },
    call: driveApp,
  },
  {
    name: 'get_runtime_errors',
    description:
      'Exceptions, overflows and layout errors in the running Flutter app since the last reload, each with the project file and line, and the errors the app logged itself, such as a failed request. ' +
      'Start here when something on screen is wrong.',
    readOnly: true,
    properties: { details: flag('Add the full message, constraints, hints and project stack frames.') },
    call: runtimeErrors,
  },
  {
    name: 'http_requests',
    description:
      'The requests the running app sent, with status and time. With `find`, also what was sent and received, with secrets hidden and long lists cut: see the real response before you write its model, or why a request failed.',
    readOnly: true,
    properties: { find: text('Part of the path, or a method or status, such as 422.') },
    call: httpRequests,
  },
  {
    name: 'widget_inspector',
    description:
      'The widgets on the screen the running app shows now, each with its visible text and the file and line that creates it, and the widget the user selected in the inspector. ' +
      'Finds the code behind something visible in one step.',
    readOnly: true,
    properties: { find: text('Only widgets whose name, visible text or file contains this.'), ...PICTURE },
    call: screenWidgets,
  },
  {
    name: 'package_source',
    description:
      'Everything about a package, or Flutter itself, at the version this project uses, so its files never need searching or opening by hand. ' +
      'With `find`: the code of a class, function or member, any file of the package, or the lines that contain a text. ' +
      'Without `find`: what it does, the Dart and Flutter it needs, the other versions in the pub cache, what it declares and its newest changes.',
    readOnly: true,
    properties: {
      package: text('Package name, such as dio or flutter.'),
      find: text('Class, function, Class.member or file, such as README.md or lib/src/dio.dart:40-90, more than one separated by commas, or any text.'),
    },
    required: ['package'],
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

let root = null;
let live = null;
let dart = null;

function useProject(found) {
  live?.close();
  dart?.close();
  live = dart = null;
  if (root) recordServer(root, false);
  root = found;
  if (root) recordServer(root, true);
}

function openProject(meta) {
  const folders = Object.keys(meta?.['x-codex-turn-metadata']?.workspaces ?? {});
  const found = START === PLUGIN ? folders.map(projectRoot).find(Boolean) : projectRoot(START);
  if (!found) throw new Error('No pubspec.yaml was found for this session.');
  if (found !== root) useProject(found);
  live ??= new LiveApp(root);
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

async function screenWidgets({ find, picture }) {
  const answers = [];
  const pictures = [];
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
    if (picture) pictures.push(await screenPicture(app));
  }
  return [answers.join('\n') || NO_APP, ...pictures];
}

async function screenPicture(app) {
  return { type: 'image', data: await live.picture(app), mimeType: 'image/png' };
}

async function driveApp({ steps = [], picture, rebuilds, device }) {
  const apps = await live.find();
  if (apps.length === 0) return NO_APP;
  const app = device ? apps.find((item) => item.device.toLowerCase().includes(device.toLowerCase())) : apps[0];
  const devices = apps.map((item) => item.device).join(', ');
  if (!app) return `The app does not run on "${device}". It runs on ${devices}.`;
  const requests = new AppRequests(live, app);
  const counter = rebuilds && new AppRebuilds(live, app);
  await requests.record();
  if (counter) await counter.start();
  const { last } = await live.history(app);
  const fakes = new AppFakes(live, app);
  const driver = new AppSteps(live, app, requests, fakes);
  const parts = [];
  const given = steps.map((step) => step.trim());
  const start = await driver.start();
  let drawn;
  let faked;
  try {
    for await (const part of driver.run(given)) {
      const news = await live.history(app, parts.at(-1)?.last ?? last);
      const shown = picture && (await screenPicture(app));
      parts.push({ ...part, ...news, before: parts.at(-1)?.screen ?? start, picture: shown?.data !== drawn && shown });
      drawn = shown?.data;
    }
    faked = await fakes.report(await requests.since());
  } finally {
    await fakes.stop();
  }
  const logged = await live.loggedErrors(app, last);
  const sent = await requests.since();
  const errors = parts.flatMap((part) => part.errors);
  const several = parts.length > 1;
  markTold(root, errors);
  const answer = [
    apps.length > 1 && !device && `This is ${app.device}. The app runs on ${devices}: pass \`device\` for another.`,
    parts.at(-1).problem,
    ...new Set(driver.notes),
    ...(parts.at(-1).problem ? [] : faked.unused.filter(({ step }) => given.includes(step))).map(({ step, reason }) => `\`${step}\` answered nothing: ${reason}`),
    ...parts.flatMap((part, index) => [several ? partReport(part, index === 0) : screenReport(part, given.length > 0), ...newErrors(part), several && part.picture]),
    faked.answered.length > 0 && list('Answered with made-up replies, which show the UI and not what the server sends:', faked.answered),
    sent.length > 0 && list('Requests sent meanwhile:', sent.map((request) => requests.line(request))),
    errors.length === 0 && 'No new runtime errors.',
    logged.length > 0 && list('The app logged:', logged),
    counter && (await counter.stop()),
    !several && parts[0].picture,
  ];
  return answer.filter(Boolean);
}

function looksSame({ before, screen }) {
  return JSON.stringify(before.items) === JSON.stringify(screen.items);
}

function screenReport(part, driven) {
  return list(driven && !part.problem && looksSame(part) ? 'The screen looks the same as before the steps:' : 'On the screen now:', screenLines(part.screen));
}

function partReport(part, first) {
  const { title, problem, before, screen } = part;
  const lines = screenLines(screen);
  if (problem) return list('On the screen now:', lines);
  if (first) return list(looksSame(part) ? `${title}, the screen looks the same as before:` : `${title}:`, lines);
  if (looksSame(part)) return `${title}: the screen looks the same as before.`;
  const changes = changesOf(lines, screenLines(before));
  return changes.length > 0 && changes.length <= lines.length / 3 ? list(`${title}, as before except:`, changes) : list(`${title}:`, lines);
}

function changesOf(lines, before) {
  const gone = [...before];
  const added = lines.filter((line) => {
    const at = gone.indexOf(line);
    if (at >= 0) gone.splice(at, 1);
    return at < 0;
  });
  return [...added.map((line) => `new: ${line}`), ...gone.map((line) => `gone: ${line}`)];
}

function newErrors({ errors }) {
  return errors.length > 0 ? [list('It now reports:', errorLines(errors))] : [];
}

async function httpRequests({ find }) {
  const answers = [];
  for (const { app, on } of await runningApps()) {
    if (on) answers.push(`Requests${on}:`);
    answers.push(await new AppRequests(live, app).report(find));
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
  return TOOLS.map(({ name, description, readOnly = false, destructive, properties = {}, required = [] }) => ({
    name,
    description,
    inputSchema: { type: 'object', properties, required },
    annotations: { readOnlyHint: readOnly, ...(destructive && { destructiveHint: true }) },
    _meta: { 'anthropic/alwaysLoad': true },
  }));
}

function contentOf(answer) {
  const content = [];
  for (const part of answer) {
    if (typeof part !== 'string') content.push(part);
    else if (content.at(-1)?.type === 'text') content.at(-1).text += `\n${part}`;
    else content.push({ type: 'text', text: part });
  }
  return content;
}

async function callTool({ name, arguments: args, _meta: meta }) {
  const tool = TOOLS.find((item) => item.name === name);
  try {
    if (!tool) throw new Error(`There is no tool named ${name}.`);
    openProject(meta);
    return { content: contentOf([await tool.call(args ?? {})].flat()) };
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
  useProject(null);
  process.exit(0);
}

useProject(projectRoot(START));
process.on('SIGINT', stop);
process.on('SIGTERM', stop);
eachLine(process.stdin, receive).on('close', stop);
