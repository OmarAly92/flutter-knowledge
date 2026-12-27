#!/usr/bin/env node

import { dirname, resolve } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { AppErrors } from './app-errors.mjs';
import { AppFakes } from './app-fakes.mjs';
import { AppLaunch } from './app-launch.mjs';
import { AppRebuilds } from './app-rebuilds.mjs';
import { AppRequests } from './app-requests.mjs';
import { faultLines, screenLines, screenOf } from './app-screen.mjs';
import { AT_START, AppSteps } from './app-steps.mjs';
import { DartServer } from './dart-server.mjs';
import { Journal, KINDS, WEIGHTS, feedbackLevel, worthATicket } from './feedback.mjs';
import { LiveApp, errorLines, markTold } from './live-app.mjs';
import { packageList, packageSource } from './packages.mjs';
import { eachLine, projectRoot, recordServer } from './project.mjs';
import { Refusal } from './refusal.mjs';
import { SourceCheck } from './source-check.mjs';

const PLUGIN = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const START = resolve(process.env.CLAUDE_PROJECT_DIR || process.cwd());
const MAX_SCREEN = 8000;
const CHECK_PATIENCE = 8000;
const NO_APP = 'No debug build of this project is running, so there is nothing to look at or reload. `drive_app` starts one.';
const CONSOLE_ONLY = ' An uncaught error in async code shows only in the console of `flutter run`.';
const RUN = /^run\b\s*/i;
const STOPPED = /^Step \d+, `.*$/m;
const LOGGED = ' The plugin has written this down for its authors, so just go on another way.';

const text = (description) => ({ type: 'string', description });
const flag = (description) => ({ type: 'boolean', description });
const PICTURE = { picture: flag('Also return a picture of the screen.') };

const TOOLS = [
  {
    name: 'hot_reload',
    description:
      'Load your code changes into the running Flutter app, as `drive_app` does by itself. Restarts the app when a reload cannot apply the change. ' +
      'Returns the new runtime errors and what analysis and the conventions find in the changed files, each with its line, or the compile errors.',
    loads: true,
    call: () => reload(false),
  },
  {
    name: 'hot_restart',
    description:
      'Restart the app from main(), for a change to initState, static or global state. For the first screen, `reopen` in `drive_app` is faster.',
    loads: true,
    call: () => reload(true),
  },
  {
    name: 'drive_app',
    description:
      'Use the app yourself: tap, type and scroll by the text on the screen. Starts it on a simulator when it is not running, loads and analyzes your code changes first and waits after each step, so one call walks a whole flow. ' +
      '`look` returns the screen, `fit` returns it on a small phone with large text and in the other languages, `states` loading, empty, failed and offline, `match` against its design. ' +
      'Returns texts, fields, button states, what is cut off or hidden, new runtime errors and the requests sent. ' +
      'Take only steps the task needs, with invented data. Paying, writing to real people and deleting what you did not create are for the user.',
    destructive: true,
    properties: {
      steps: {
        type: 'array',
        items: { type: 'string' },
        description:
          'In order, such as ["reopen", "tap Trips", "look", "enter Phone: 0100", "tap Save", "look", "fit"] (`reopen` is the first screen), or none to only read the screen. Also `scroll down`, `swipe left <text>`, `hold <text>`, `submit`, `back`, `tap Save #2`, `tap 120,300` in the picture. ' +
          '`states /trips: tap Trips` answers that request with made-up replies that only show the UI: name the step that sends it, several joined with `then`, or `reopen` for the first screen. ' +
          '`fake /trips: 422 {"message":"Full"}` answers it with your own reply until the call ends. ' +
          '`run` alone builds and starts the app in the background, while you go on; add the name of a run configuration, `--flavor`, `-t` or `-d <simulator>` when it needs one. ' +
          '`match design/reference/trips.png` gives the pixels that differ and each text that is off; add `47/34` for other top and bottom insets.',
      },
      picture: flag('Also return a picture of each screen.'),
      rebuilds: flag('Also count the widgets rebuilt, with file and line.'),
      device: text('Part of its name, when the app runs on several.'),
    },
    loads: true,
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
      'The requests the running app sent, with status and time. With `find`, also what was sent and received, secrets hidden and long lists cut: see the real response before you write its model, or why a request failed. `send` gets a reply no screen asks for yet.',
    readOnly: true,
    properties: {
      find: text('Part of the path, or a method or status, such as 422.'),
      send: text('A path to GET now with the app\'s own client and sign-in, such as /trips/7.'),
    },
    call: httpRequests,
  },
  {
    name: 'widget_inspector',
    description:
      'The widgets on the screen of the running app, each with its visible text and the file and line that creates it, and the one the user selected in the inspector: the code behind anything visible, in one step.',
    readOnly: true,
    properties: { find: text('Only widgets whose name, visible text or file contains this.'), ...PICTURE },
    call: screenWidgets,
  },
  {
    name: 'package_source',
    description:
      'Everything about a package, or Flutter itself, at the version this project uses, or the newest of one it does not have yet, so its files never need opening by hand. ' +
      'With `find`, the code, file or lines you name. Without it, what the package does, needs and declares, its cached versions and newest changes.',
    readOnly: true,
    properties: {
      package: text('Package name, such as dio or flutter.'),
      find: text('Class, function, Class.member or file, such as README.md or lib/src/dio.dart:40-90, several separated by commas, or any text.'),
    },
    required: ['package'],
    call: ({ package: name, find }) => packageSource(root, name, find),
  },
  {
    name: 'pub_dev_search',
    description: 'Search pub.dev for packages: newest version, its date and what it needs, likes, downloads, points and what each one does.',
    readOnly: true,
    properties: { query: text('What to search for.') },
    required: ['query'],
    call: searchPubDev,
  },
  {
    name: 'plugin_feedback',
    description: () =>
      `Write a ticket about this plugin itself (its tools, skills, checks and scripts) the moment you notice something, then go on. Worth one here: ${worthATicket(root)}. ` +
      'The plugin is improved from these; no later session sees them. Not for the app or your own code.',
    destructive: false,
    aside: true,
    properties: {
      kind: {
        ...text('`bug`: broken, wrong or misleading, also a false alarm. `improvement`: works, but could be better. `idea`: a missing case, tool or rule. `correction`: the user wanted it another way than a skill had you do it.'),
        enum: KINDS,
      },
      part: text('The tool, skill, script or rule.'),
      weight: { ...text('`high` stopped you or gave a wrong result, `medium` cost you steps, `low` is small.'), enum: WEIGHTS },
      title: text('One line that says it all.'),
      happened: text('What it does now, with the words, file or call that show it, and what it cost you.'),
      better: text('What would have been right or better, and why.'),
    },
    required: ['kind', 'part', 'weight', 'title', 'happened', 'better'],
    call: (ticket) => journal.ticket(ticket),
  },
];

let root = null;
let live = null;
let launch = null;
let dart = null;
let source = null;
let journal = null;
let harness = '';

function useProject(found) {
  live?.close();
  launch?.close();
  dart?.close();
  source?.close();
  journal?.close();
  live = launch = dart = null;
  if (root) recordServer(root, false);
  root = found;
  source = root && new SourceCheck(root);
  journal = root && new Journal(root, harness);
  if (root) recordServer(root, true);
}

function openProject(meta) {
  const folders = Object.keys(meta?.['x-codex-turn-metadata']?.workspaces ?? {});
  const found = START === PLUGIN ? folders.map(projectRoot).find(Boolean) : projectRoot(START);
  if (!found) throw new Refusal('No pubspec.yaml was found for this session.');
  if (found !== root) useProject(found);
  live ??= new LiveApp(root, { uncaught: (app) => launch.uncaught(app) });
  launch ??= new AppLaunch(root);
  launch.used();
}

async function runningApps() {
  const apps = await live.find();
  return apps.map((app) => ({ app, on: apps.length > 1 ? ` on ${app.device}` : '' }));
}

function noApp() {
  return launch.news() ?? NO_APP;
}

function list(title, lines) {
  return [title, ...lines.map((line) => `- ${line}`)].join('\n');
}

async function reload(restart) {
  return (await load(restart)).answer || noApp();
}

async function load(restart) {
  const answers = [];
  let refused = false;
  const apps = await runningApps();
  source.start(apps.flatMap(({ app }) => live.changed(app)));
  for (const { app, on } of apps) {
    const { broken, restarted, fellBack, errors } = await live.reload(app, { restart });
    refused ||= broken !== undefined;
    if (broken?.length > 0) {
      answers.push(list(`The app${on} still runs the old code, because the project does not compile:`, broken.slice(0, 20)));
    } else if (broken) {
      answers.push(`The app${on} refused a hot reload and a hot restart. The console of \`flutter run\` has the reason.`);
    } else {
      const done = fellBack ? 'A hot reload could not apply this change, so this restarted' : `Hot ${restarted ? 'restarted' : 'reloaded'}`;
      markTold(root, errors);
      const outdated = launch.isOutdated(app) ? ' Its native code is new, which only a build brings in: `drive_app` does that.' : '';
      answers.push(errors.length > 0 ? list(`${done} the app${on}.${outdated} It now reports:`, errorLines(errors)) : `${done} the app${on}. No runtime errors.${outdated}`);
    }
  }
  return { refused, answer: answers.join('\n\n') };
}

async function appsAgain() {
  for (let count = 0; count < 20; count += 1) {
    const apps = await live.find();
    if (apps.length > 0) return apps;
    await sleep(500);
  }
  return [];
}

async function runtimeErrors({ details }) {
  const answers = [];
  for (const { app, on } of await runningApps()) {
    const errors = await live.errors(app);
    const logged = await live.loggedErrors(app);
    markTold(root, errors);
    answers.push(errors.length > 0 ? list(`Runtime errors${on} since the last reload:`, errorLines(errors, details)) : `No runtime errors${on} since the last reload.${launch.owns(app) ? '' : CONSOLE_ONLY}`);
    if (logged.length > 0) answers.push(list(`The app${on} logged:`, logged));
  }
  return answers.join('\n') || noApp();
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
    const { widgets, selected } = await screenOf(live, app);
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
  return [answers.join('\n') || noApp(), ...pictures];
}

async function screenPicture(app) {
  return { type: 'image', data: await live.picture(app), mimeType: 'image/png' };
}

async function driveApp({ steps = [], picture, rebuilds, device: named }) {
  const given = steps.map((step) => step.trim());
  const run = RUN.test(given[0] ?? '') ? given.shift().replace(RUN, '') : undefined;
  const opened = await launch.open(() => live.find(), { step: run, walks: given.length > 0 || run === undefined, device: named });
  if (opened.answer) return opened.answer;
  const device = named ?? opened.device;
  let apps = await (opened.started ? appsAgain() : live.find());
  const loaded = apps.some((app) => live.changed(app).length > 0) && (await load(false));
  if (loaded?.refused) return [opened.started, loaded.answer].filter(Boolean).join('\n');
  if (loaded) apps = await appsAgain();
  if (apps.length === 0) return `${opened.started ?? 'The app was running, but'} It does not answer.`;
  const isWanted = ({ device: name }) => !device || name.toLowerCase().includes(device.toLowerCase());
  const app = apps.find((item) => opened.started && launch.owns(item)) ?? apps.find(isWanted);
  const devices = apps.map((item) => item.device).join(', ');
  if (!app) return `The app does not run on "${device}". It runs on ${devices}.`;
  const shown = !opened.started || (await live.showsScreen(app));
  const early = opened.started && !loaded ? await live.errors(app) : [];
  if (!shown) return [opened.started, 'It shows no screen, so none of the steps was taken: `main()` stopped before `runApp`, or a splash still waits.', ...errorLines(early)].join('\n');
  const requests = new AppRequests(live, app);
  const counter = rebuilds && new AppRebuilds(live, app);
  await requests.record();
  if (counter) await counter.start();
  const fakes = new AppFakes(live, app);
  const driver = new AppSteps(live, app, requests, fakes, root);
  const parts = [];
  const start = await driver.start(given.length > 0 && !rebuilds);
  const reported = new AppErrors(live, app, start.at);
  let drawn;
  let faked;
  try {
    for await (const part of driver.run(given)) {
      await reported.mark(part.screen.at);
      const shown = picture && !part.compared && (await screenPicture(app));
      const faults = part.faultsOnly && faultLines(part.screen.items, screenLines(parts.at(-1).screen, true));
      parts.push({ ...part, faults, before: parts.findLast(({ aside }) => !aside)?.screen ?? start, picture: shown?.data !== drawn && shown });
      drawn = shown?.data ?? drawn;
    }
    faked = await fakes.report(await requests.since());
  } finally {
    await fakes.stop();
    await driver.stop();
  }
  for (const part of parts.filter(({ compared }) => compared)) {
    const { picture: diff, ...result } = await part.compared;
    Object.assign(part, result, { picture: picture && diff.data && diff });
  }
  const found = await reported.found();
  parts.forEach((part, index) => Object.assign(part, { errors: found[index] }));
  for (const part of parts.filter(({ faults, errors }) => faults?.length === 0 && errors.length === 0)) part.picture = undefined;
  const logged = await live.loggedErrors(app, opened.started ? undefined : start.at);
  const sent = await requests.since();
  const errors = [...early, ...found.flat()];
  const several = parts.length > 1;
  markTold(root, errors);
  const answer = [
    opened.started,
    early.length > 0 && list('Since its start it reports:', errorLines(early)),
    loaded?.answer,
    apps.length > 1 && !device && `This is ${app.device}. The app runs on ${devices}: pass \`device\` for another.`,
    parts.at(-1).problem,
    ...new Set(driver.notes),
    ...(parts.at(-1).problem ? [] : faked.unused.filter(({ step }) => given.includes(step))).map(({ step, reason }) => `\`${step}\` answered nothing: ${reason}`),
    ...parts.flatMap((part, index) => [several ? partReport(part, index === 0) : screenReport(part, given.length > 0), ...newErrors(part), several && part.picture]),
    faked.answered.length > 0 && list('Answered with made-up replies, which show the UI and not what the server sends:', faked.answered),
    sent.length > 0 && list('Requests sent meanwhile:', requests.lines(sent)),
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
  if (part.verdict) return partReport(part);
  return list(driven && !part.problem && looksSame(part) ? 'The screen looks the same as before the steps:' : 'On the screen now:', screenLines(part.screen));
}

function partReport(part, first) {
  const { title, problem, before, screen, aside, verdict, faults } = part;
  if (faults) return faults.length > 0 ? list(`${title}, also:`, faults) : `${title}: nothing else is cut off or split.`;
  if (verdict) return part.lines.length > 0 ? list(`${title}: ${verdict}:`, part.lines) : `${title}: ${verdict}.`;
  const lines = screenLines(screen, aside);
  if (problem) return list('On the screen now:', lines);
  if (first) return list(looksSame(part) && title !== AT_START ? `${title}, the screen looks the same as before:` : `${title}:`, lines);
  if (looksSame(part)) return `${title}: the screen looks the same as before.`;
  const changes = changesOf(lines, screenLines(before, aside));
  if (changes.length === 0) return `${title}: the same texts and controls.`;
  return changes.length <= lines.length / 3 ? list(`${title}, as before except:`, changes) : list(`${title}:`, lines);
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

async function httpRequests({ find, send: path }) {
  const answers = [];
  for (const { app, on } of await runningApps()) {
    if (on) answers.push(`Requests${on}:`);
    const requests = new AppRequests(live, app);
    answers.push(await (path ? requests.send(path) : requests.report(find)));
  }
  return answers.join('\n') || noApp();
}

async function searchPubDev({ query }) {
  if (!dart || dart.closed) dart = new DartServer(root);
  const found = await packageList((await dart.call('pub_dev_search', { query })).join('\n'));
  if (found.length === 0) return `pub.dev has no package for "${query}".`;
  return [...found, '`package_source` shows how to use one and what it brings along, also before you add it.'].join('\n');
}

function send(message) {
  process.stdout.write(`${JSON.stringify({ jsonrpc: '2.0', ...message })}\n`);
}

function listTools() {
  if (!root && START !== PLUGIN) return [];
  const listed = root && feedbackLevel(root) === 'off' ? TOOLS.filter(({ name }) => name !== 'plugin_feedback') : TOOLS;
  return listed.map(({ name, description, readOnly = false, destructive, properties = {}, required }) => ({
    name,
    description: typeof description === 'function' ? description() : description,
    inputSchema: { type: 'object', properties, ...(required && { required }) },
    annotations: { readOnlyHint: readOnly, ...(destructive !== undefined && { destructiveHint: destructive }) },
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
  const input = args ?? {};
  const started = Date.now();
  const note = (content, outcome) => journal?.add(name, input, content, Date.now() - started, outcome);
  try {
    if (!tool) throw new Refusal(`There is no tool named ${name}.`);
    openProject(meta);
    const answer = [await tool.call(input)].flat();
    const said = answer.filter((part) => typeof part === 'string').join('\n');
    const checked = await source.report(tool.loads ? CHECK_PATIENCE : 0, said);
    const content = contentOf(checked ? [...answer, checked] : answer);
    const [stopped] = STOPPED.exec(said) ?? [];
    const call = !tool.aside && note(content, stopped && 'refused');
    if (stopped) journal.refused(name, stopped, call);
    return { content };
  } catch (error) {
    const lost = await launch?.lost();
    const content = [{ type: 'text', text: lost ?? `${name} failed: ${error.message}` }];
    const refused = error instanceof Refusal;
    const call = note(content, lost ? 'lost' : refused ? 'refused' : 'failed');
    if (refused) journal?.refused(name, error.message, call);
    else if (!lost && journal?.failed(name, error, call)) content[0].text += LOGGED;
    return { content, isError: true };
  }
}

const METHODS = {
  initialize: ({ protocolVersion, clientInfo }) => {
    harness = [clientInfo?.name, clientInfo?.version].filter(Boolean).join(' ');
    if (root) journal = new Journal(root, harness);
    return { protocolVersion, capabilities: { tools: {} }, serverInfo: { name: 'flutter-knowledge', version: '1.0.0' } };
  },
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
