#!/usr/bin/env node

import { existsSync } from 'node:fs';
import { basename, dirname, join, resolve } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { AppErrors } from './app-errors.mjs';
import { AppFakes } from './app-fakes.mjs';
import { closed } from './app-launch.mjs';
import { AppRebuilds } from './app-rebuilds.mjs';
import { AppRequests } from './app-requests.mjs';
import { AppRest } from './app-rest.mjs';
import { lookChanges } from './app-looks.mjs';
import { brief, briefLines, faultLines, namedAlone, nameOf as itemName, screenLines, screenOf } from './app-screen.mjs';
import { AT_START, AppSteps, LOOKS } from './app-steps.mjs';
import { KINDS, WEIGHTS, feedbackLevel, logFailure, worthATicket } from './feedback.mjs';
import { errorLines, markTold } from './live-app.mjs';
import { OpenProject } from './open-project.mjs';
import { packageList, packageSource } from './packages.mjs';
import { PhoneScreen } from './phone-screen.mjs';
import { eachLine, hasWorktrees, pathInside, projectRoot, readRecord, recordServer, writeRecord } from './project.mjs';
import { Refusal } from './refusal.mjs';
import { isNear } from './vm-line.mjs';

const PLUGIN = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const START = resolve(process.env.CLAUDE_PROJECT_DIR || process.cwd());
const SESSION = process.env.CLAUDE_CODE_SESSION_ID;
const ROOM_AFTER = 3 * 60000;
const SHARED = 10 * 60000;
const AGENTS_WITHIN = 60 * 60000;
const MAX_SCREEN = 8000;
const NO_APP = 'No debug build of this project is running, so there is nothing to look at or reload. `drive_app` starts one.';
const CONSOLE_ONLY = ' An uncaught error in async code shows only in the console of `flutter run`.';
const OPENING = /^(?:run|fresh)(?:\s+|$)/i;
const STOPPED = /^Step \d+, `.*$/m;
const LOGGED = ' The plugin has written this down for its authors, so just go on another way.';

const text = (description) => ({ type: 'string', description });
const flag = (description) => ({ type: 'boolean', description });
const PICTURE = { picture: flag('Also return a picture of the screen.') };

const TOOLS = [
  {
    name: 'hot_reload',
    description:
      'Load your code changes into the running app, as `drive_app` does by itself, restarting it where needed. ' +
      'Returns the new runtime errors and what analysis and the conventions find in the changed files, each with its line, or the compile errors.',
    loads: true,
    ofApp: true,
    call: (_, project) => reload(project, false),
  },
  {
    name: 'hot_restart',
    description:
      'Restart the app from main(), for a change to initState, static or global state. For the first screen, `reopen` in `drive_app` is faster.',
    loads: true,
    ofApp: true,
    call: (_, project) => reload(project, true),
  },
  {
    name: 'drive_app',
    description:
      'Use the app yourself: tap, type and scroll by the text on the screen. Starts it on a simulator when none runs, loads and analyzes your code changes first and waits after each step, so one call walks a whole flow. ' +
      '`look` returns the screen, `fit` the screen on a small phone, with large text and in other languages, `states` loading, empty, failed and offline, `match` against its design. ' +
      'Returns texts, fields, button states, what is cut off or hidden, new errors and requests sent. ' +
      'Take only steps the task needs, with invented data or a test account. Real passwords, paying, writing to real people and deleting what you did not create are for the user.',
    destructive: true,
    properties: {
      steps: {
        type: 'array',
        items: { type: 'string' },
        description:
          'In order, such as ["reopen", "tap Join", "look", "enter Name: Mona", "enter Phone: 0100", "tap Save", "look", "fit"], or none to read the screen. `reopen` is the first screen; `fresh`, only as first step, also removes its data. ' +
          '`enter` needs no tap: fill a whole form, then submit it once. Also `scroll down`, `swipe left <text>`, `hold <text>`, `drag <text> to <text>`, `submit`, `back`, `tap Save #2`, `tap 120,300` in the picture. ' +
          'For the phone: `photo`, `file <path>`, `face ok`, `location 30.04, 31.23`, `open <route|link>`, `push <json>`. ' +
          '`states /trips: tap Trips` answers that request with made-up replies that only show the UI: name the step that sends it, several with `then`, or `reopen` for the first screen. ' +
          '`fake /trips: 422 {"message":"Full"}` gives it your own reply until the call ends. ' +
          '`run` alone starts the app while you go on; add a run configuration, `--flavor`, `-t` or `-d` if needed. ' +
          '`match design/reference/trips.png` names each text that is off.',
      },
      picture: flag('Also return a picture of each screen.'),
      rebuilds: flag('Also count the widgets rebuilt, with file and line.'),
      device: text('Part of its name, to run the app there.'),
      project: text('Folder of the code to run, if not the session\'s own: a worktree or another app. The tools stay with it.'),
    },
    loads: true,
    ofApp: true,
    call: driveApp,
  },
  {
    name: 'get_runtime_errors',
    description:
      'Exceptions, overflows and layout errors in the running app since the last reload, each with its file and line, and the errors the app logged itself, such as a failed request. ' +
      'Start here when something on screen is wrong.',
    readOnly: true,
    properties: { details: flag('Add the full message, constraints, hints and project stack frames.') },
    ofApp: true,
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
    ofApp: true,
    call: httpRequests,
  },
  {
    name: 'widget_inspector',
    description:
      'The code behind anything on the screen: its widgets, each with its text and the file and line that creates it, and the one the user selected in the inspector.',
    readOnly: true,
    properties: { find: text('Only widgets whose name, text or file contains this.'), ...PICTURE },
    ofApp: true,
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
      find: text('Class, Class.member or file, such as lib/src/dio.dart:40-90, several with commas, or any text.'),
    },
    required: ['package'],
    call: ({ package: name, find }, { root }) => packageSource(root, name, find),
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
      `Write a ticket about this plugin itself (its tools, skills and scripts) the moment you notice something, then go on. Worth one here: ${worthATicket(home)}. ` +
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
    call: (ticket, { journal }) => journal.ticket(ticket),
  },
];

const projects = new Map();
let home = null;
let current = null;
let harness = '';

function moveTo(root) {
  for (const project of projects.values()) project.close();
  projects.clear();
  if (home) recordServer(home, false);
  [home, current] = [root, null];
  if (home) recordServer(home, true);
}

function checkout(folder) {
  const place = resolve(home, folder);
  const root = existsSync(place) && projectRoot(place);
  if (!root) throw new Refusal(`\`project\` is the folder of a Flutter project, and \`${folder}\` has no pubspec.yaml.`);
  return root;
}

function nameOf(root) {
  if (root === home) return hasWorktrees(home) ? basename(home) : '';
  return pathInside(home, root) ?? root;
}

function isShared() {
  const agents = SESSION ? readRecord(SESSION, 'subagent').at : undefined;
  return Date.now() - agents < AGENTS_WITHIN && [...projects.values()].some((other) => other !== current && other.launch.isUsedWithin(SHARED));
}

function aboutLine({ name }) {
  return `This is about ${name ? `\`${name}\`` : 'the project of this session'}.${isShared() ? ' `drive_app` with your `project` turns the tools to yours.' : ''}`;
}

function openProject(meta, folder, tool) {
  const folders = Object.keys(meta?.['x-codex-turn-metadata']?.workspaces ?? {});
  const own = START === PLUGIN ? folders.map(projectRoot).find(Boolean) : projectRoot(START);
  if (!own) throw new Refusal('No pubspec.yaml was found for this session.');
  if (own !== home) moveTo(own);
  closeRemoved();
  if (!folder && tool?.call === driveApp && isShared()) {
    throw new Refusal(`the agents of this session use the apps of ${[...projects.keys()].map((root) => `\`${pathInside(home, root) ?? root}\``).join(' and ')}. Give yours as \`project\` with each call.`);
  }
  const root = folder ? checkout(folder) : (current?.root ?? home);
  if (!projects.has(root)) projects.set(root, new OpenProject(root, nameOf(root), harness));
  if (SESSION && current?.root !== root) writeRecord(SESSION, { root }, 'session');
  current = projects.get(root);
  return current;
}

function closeRemoved() {
  for (const [root, project] of projects) {
    if (existsSync(join(root, 'pubspec.yaml'))) continue;
    project.close();
    projects.delete(root);
    if (project === current) current = null;
  }
}

function othersMakeRoom(project) {
  return Promise.all([...projects.values()].filter((other) => other !== project).map(({ launch }) => launch.rest(ROOM_AFTER)));
}

async function runningApps({ live }, which) {
  const apps = await live.find(which);
  return apps.map((app) => ({ app, on: apps.length > 1 ? ` on ${app.device}` : '' }));
}

function noApp({ launch }) {
  return launch.news() ?? NO_APP;
}

function list(title, lines) {
  return [title, ...lines.map((line) => `- ${line}`)].join('\n');
}

async function reload(project, restart) {
  return (await load(project, restart)).answer || noApp(project);
}

async function load(project, restart) {
  const { root, live, launch, source } = project;
  const answers = [];
  const since = new Map();
  let refused = false;
  const apps = await runningApps(project, { all: true });
  source.start(apps.flatMap(({ app }) => live.changed(app)));
  for (const { app, on } of apps) {
    since.set(app.uri, await new AppRequests(live, app).now());
    const { broken, restarted, fellBack, errors } = await live.reload(app, { restart, settles: ({ uri }) => settles(live, uri, since.get(uri)) });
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
  return { refused, since, answer: answers.join('\n\n') };
}

async function restartHere(live, app, requests, counter) {
  const since = await requests.now();
  const { broken } = await live.reload(app, { restart: true, settles: ({ uri }) => settles(live, uri, since) });
  if (!broken) await appsAgain(live);
  if (broken || !live.renew(app)) throw new Refusal('the app has to be restarted to open it again, and it refused that.');
  await requests.follow(since);
  if (counter) await counter.start();
}

async function settles(live, uri, since) {
  if (!isNear(uri)) return false;
  try {
    const app = (await live.find()).find((item) => item.uri === uri);
    if (!app || !(await live.showsScreen(app))) return false;
    const requests = new AppRequests(live, app);
    await requests.follow(since);
    await new AppRest(live, app, requests).calm(true);
    return true;
  } catch {
    return false;
  }
}

async function appsAgain(live) {
  for (let count = 0; count < 20; count += 1) {
    const apps = await live.find();
    if (apps.length > 0) return apps;
    await sleep(500);
  }
  return [];
}

async function runtimeErrors({ details }, project) {
  const { root, live, launch } = project;
  const answers = [];
  for (const { app, on } of await runningApps(project)) {
    const errors = await live.errors(app);
    const logged = await live.loggedErrors(app);
    markTold(root, errors);
    answers.push(errors.length > 0 ? list(`Runtime errors${on} since the last reload:`, errorLines(errors, details)) : `No runtime errors${on} since the last reload.${launch.owns(app) ? '' : CONSOLE_ONLY}`);
    if (logged.length > 0) answers.push(list(`The app${on} logged:`, logged));
  }
  return answers.join('\n') || noApp(project);
}

function widgetLines(widgets) {
  let file = '';
  return widgets.map(({ name, text: shown, path, line, depth }) => {
    const place = path === file ? `:${line}` : `${path}:${line}`;
    file = path;
    return `${' '.repeat(depth ?? 0)}${name}${shown ? ` "${shown.replace(/\s+/g, ' ').slice(0, 60)}"` : ''} ${place}`;
  });
}

async function screenWidgets({ find, picture }, project) {
  const { live } = project;
  const answers = [];
  const pictures = [];
  for (const { app, on } of await runningApps(project)) {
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
    if (picture) pictures.push(await screenPicture(live, app));
  }
  return [answers.join('\n') || noApp(project), ...pictures];
}

async function screenPicture(live, app, { natives = [], width } = {}, window) {
  const whole = (window || natives.length > 0) && (await new PhoneScreen(live, app).picture({ width }));
  return whole || { type: 'image', data: await live.picture(app), mimeType: 'image/png' };
}

async function driveApp({ steps = [], picture, rebuilds, device: named }, project) {
  const { root, live, launch } = project;
  if (SESSION) writeRecord(SESSION, { at: Date.now() }, 'driven');
  const given = steps.map((step) => step.trim());
  const first = given.findIndex((step) => !OPENING.test(step));
  const openings = given.splice(0, first < 0 ? given.length : first);
  const isEarly = openings.some((step) => /^run/i.test(step));
  const asked = openings.map((step) => step.replace(OPENING, '')).filter(Boolean).join(' ');
  const opened = await launch.open((which) => live.find(which), {
    step: isEarly || asked ? asked : undefined,
    walks: given.length > 0 || !isEarly,
    fresh: openings.some((step) => /^fresh/i.test(step)),
    device: named,
    elsewhere: (device) => live.elsewhere(device),
    makeRoom: () => othersMakeRoom(project),
  });
  if (opened.answer) return opened.answer;
  const device = named ?? opened.device;
  let apps = await (opened.started ? appsAgain(live) : live.find());
  const loaded = apps.some((app) => live.changed(app).length > 0) && (await load(project, false));
  if (loaded?.refused) return [opened.started, loaded.answer].filter(Boolean).join('\n');
  if (loaded) apps = await appsAgain(live);
  if (apps.length === 0) return `${opened.started ?? 'The app was running, but'} It does not answer.`;
  const wanted = async () => (device ? (await launch.on(apps, device))[0] : apps[0]);
  let app = apps.find((item) => opened.started && launch.owns(item)) ?? (await wanted());
  if (!app) {
    apps = await live.find({ all: true });
    app = await wanted();
  }
  const devices = apps.map((item) => item.device).join(', ');
  if (!app) return `The app does not run on "${device}". It runs on ${devices}.`;
  const shown = !opened.started || (await live.showsScreen(app));
  const early = opened.started && !loaded ? await live.errors(app) : [];
  if (!shown) return [opened.started, 'It shows no screen, so none of the steps was taken: `main()` stopped before `runApp`, or a splash still waits.', ...errorLines(early), ...loggedLines(await live.loggedErrors(app))].join('\n');
  const requests = new AppRequests(live, app);
  const counter = rebuilds && new AppRebuilds(live, app);
  await requests.follow(opened.started ? 0 : loaded ? loaded.since.get(app.uri) : undefined);
  if (counter) await counter.start();
  const fakes = new AppFakes(live, app, root);
  const driver = new AppSteps(live, app, requests, fakes, root, () => restartHere(live, app, requests, counter));
  const parts = [];
  const start = await driver.start(given.length > 0 && !rebuilds);
  const reported = new AppErrors(live, app, start.at);
  let drawn;
  let faked;
  try {
    for await (const part of driver.run(given)) {
      await reported.mark(part.screen.at);
      const shown = part.window?.picture ?? (picture && !part.compared && (await screenPicture(live, app, part.screen, part.window)));
      const faults = part.faultsOnly && faultLines(part.screen.items, screenLines(parts.at(-1).screen, true));
      const like = part.state && parts.find((other) => other.request === part.request && looksSame({ before: other.screen, screen: part.screen }));
      parts.push({ ...part, faults, like, before: parts.findLast(({ aside }) => !aside)?.screen ?? start, picture: shown?.data !== drawn && shown });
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
  const requestLines = requests.lines(await requests.since());
  const errors = [...early, ...found.flat()];
  const several = parts.length > 1;
  markTold(root, errors);
  logUnread(root, app, parts);
  const answer = [
    opened.started,
    opened.kept,
    early.length > 0 && list('Since its start it reports:', errorLines(early)),
    loaded?.answer,
    apps.length > 1 && !device && `This is ${app.device}. The app runs on ${devices}: pass \`device\` for another.`,
    parts.at(-1).problem,
    ...new Set(driver.notes),
    driver.lost(errors),
    ...(parts.at(-1).problem ? [] : faked.unused.filter(({ step }) => given.includes(step))).map(({ step, reason }) => `\`${brief(step)}\` answered nothing: ${reason}`),
    ...parts.flatMap((part, index) => [!part.window?.picture && (several ? partReport(part, index === 0) : screenReport(part, given.some((step) => !LOOKS.test(step)))), ...newErrors(part, parts.slice(0, index)), several && part.picture]),
    faked.answered.length > 0 && list('Answered with made-up replies, which show the UI and not what the server sends:', faked.answered),
    requestLines.length > 0 && list('Requests sent meanwhile:', requestLines),
    errors.length === 0 && `No new runtime errors${parts.some(({ screen }) => screen.items.some(({ kind }) => kind === 'error widget')) ? ': the one on the screen is from before' : ''}.`,
    ...loggedLines(logged),
    counter && (await counter.stop()),
    !several && parts[0].picture,
  ];
  return answer.filter(Boolean);
}

function logUnread(root, { known }, parts) {
  known.unread ??= new Set();
  for (const text of parts.flatMap(({ screen }) => screen.unread ?? [])) {
    if (!known.unread.has(text)) logFailure(root, 'drive_app', new Error(`A widget could not be read. ${text}`), { harness, stack: [] });
    known.unread.add(text);
  }
}

function listsSame({ before, screen }) {
  return !screen.brief && JSON.stringify(before.items) === JSON.stringify(screen.items);
}

function looksSame(part) {
  return listsSame(part) && lookChanges(part.before, part.screen, itemName).length === 0;
}

function screenReport(part, driven) {
  if (part.verdict || part.window) return partReport(part);
  const lines = [...screenLines(part.screen), ...briefLines(part.screen)];
  if (!driven || part.problem || !listsSame(part)) return list('On the screen now:', lines);
  if (looksSame(part)) return list('The screen looks the same as before the steps:', lines);
  return [list('As before the steps, except:', lookChanges(part.before, part.screen, itemName)), list('On the screen now:', lines)].join('\n');
}

function partReport(part, first) {
  const { title, problem, before, screen, aside, verdict, faults, window, like } = part;
  if (window) return list(`${title ? `${title}, ` : ''}${window.about}:`, screenLines(window));
  if (faults) return faults.length > 0 ? list(`${title}, also:`, faults) : `${title}: nothing else is cut off or split.`;
  if (verdict) return part.lines.length > 0 ? list(`${title}: ${verdict}:`, part.lines) : `${title}: ${verdict}.`;
  const lines = [...screenLines(screen, aside), ...briefLines(screen)];
  if (screen.below) return list(`${title}:`, lines);
  if (problem) return list('On the screen now:', lines);
  if (like) return `${title}: the same screen as \`${like.state}\`.`;
  if (first) return list(looksSame(part) && title !== AT_START ? `${title}, the screen looks the same as before:` : `${title}:`, lines);
  if (looksSame(part)) return `${title}: the screen looks the same as before.`;
  const looks = aside ? [] : lookChanges(before, screen, itemName);
  const changes = [...changesOf(screenLines(namedAlone(screen), aside), screenLines(namedAlone(before), aside)), ...looks, ...briefLines(screen)];
  if (changes.length === 0) return `${title}: the same texts and controls.`;
  return changes.length <= lines.length / 3 ? list(`${title}, as before except:`, changes) : list(`${title}:`, lines);
}

function inPlace(lines, before) {
  const most = Array.from({ length: lines.length + 1 }, () => new Array(before.length + 1).fill(0));
  for (let at = lines.length - 1; at >= 0; at -= 1) {
    for (let was = before.length - 1; was >= 0; was -= 1) most[at][was] = lines[at] === before[was] ? most[at + 1][was + 1] + 1 : Math.max(most[at + 1][was], most[at][was + 1]);
  }
  const [stays, stayed] = [new Set(), new Set()];
  for (let [at, was] = [0, 0]; at < lines.length && was < before.length; ) {
    if (lines[at] === before[was]) {
      stays.add(at++);
      stayed.add(was++);
    } else if (most[at + 1][was] >= most[at][was + 1]) at += 1;
    else was += 1;
  }
  return [stays, stayed];
}

function changesOf(lines, before) {
  const [stays, stayed] = inPlace(lines, before);
  const gone = before.filter((line, was) => !stayed.has(was));
  const [fresh, moved] = [[], []];
  lines.forEach((line, at) => {
    if (stays.has(at)) return;
    const was = gone.indexOf(line);
    if (was < 0) return void fresh.push(`new: ${line}`);
    gone.splice(was, 1);
    moved.push(`moved: ${line} (now ${at === 0 ? 'the first' : `after ${brief(lines[at - 1])}`})`);
  });
  return [...fresh, ...gone.map((line) => `gone: ${line}`), ...moved];
}

function newErrors({ errors }, earlier) {
  if (errors.length === 0) return [];
  const known = new Set(earlier.flatMap((part) => part.errors.map(({ key }) => key)));
  return errors.every(({ key }) => known.has(key)) ? ['It reports the same errors again.'] : [list('It now reports:', errorLines(errors))];
}

function loggedLines(logged) {
  return logged.length > 0 ? [list('The app logged:', logged)] : [];
}

async function httpRequests({ find, send: path }, project) {
  const { live } = project;
  const answers = [];
  for (const { app, on } of await runningApps(project)) {
    if (on) answers.push(`Requests${on}:`);
    const requests = new AppRequests(live, app);
    answers.push(await (path ? requests.send(path) : requests.report(find)));
  }
  return answers.join('\n') || noApp(project);
}

async function searchPubDev({ query }, { dart }) {
  const found = await packageList((await dart.call('pub_dev_search', { query })).join('\n'));
  if (found.length === 0) return `pub.dev has no package for "${query}".`;
  return [...found, '`package_source` shows how to use one and what it brings along, also before you add it.'].join('\n');
}

function send(message) {
  process.stdout.write(`${JSON.stringify({ jsonrpc: '2.0', ...message })}\n`);
}

function listTools() {
  if (!home && START !== PLUGIN) return [];
  const listed = home && feedbackLevel(home) === 'off' ? TOOLS.filter(({ name }) => name !== 'plugin_feedback') : TOOLS;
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
  let project = current;
  const note = (content, outcome) => project?.journal.add(name, input, content, Date.now() - started, outcome);
  try {
    if (!tool) throw new Refusal(`There is no tool named ${name}.`);
    project = openProject(meta, input.project, tool);
    const { source, journal, launch } = project;
    const work = () => tool.call(input, project);
    const answer = [await (tool.ofApp ? launch.use(work) : work())].flat();
    if (tool.ofApp && projects.size > 1 && !input.project) answer.unshift(aboutLine(project));
    const said = answer.filter((part) => typeof part === 'string').join('\n');
    const checked = await source.report(tool.loads, said);
    const content = contentOf(checked ? [...answer, checked] : answer);
    const [stopped] = STOPPED.exec(said) ?? [];
    const call = !tool.aside && note(content, stopped && 'refused');
    if (stopped) journal.refused(name, stopped, call);
    return { content };
  } catch (error) {
    const lost = (await project?.launch.lost(error.during)) ?? (error.gone && `${closed(error.during)} The console that it was started from has the reason.`);
    const content = [{ type: 'text', text: lost || `${name} failed: ${error.message}` }];
    const refused = error instanceof Refusal;
    const call = note(content, lost ? 'lost' : refused ? 'refused' : 'failed');
    if (refused && !lost) project?.journal.refused(name, error.message, call);
    else if (!lost && project?.journal.failed(name, error, call)) content[0].text += LOGGED;
    return { content, isError: true };
  }
}

const METHODS = {
  initialize: ({ protocolVersion, clientInfo }) => {
    harness = [clientInfo?.name, clientInfo?.version].filter(Boolean).join(' ');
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
  moveTo(null);
  process.exit(0);
}

moveTo(projectRoot(START));
process.on('SIGINT', stop);
process.on('SIGTERM', stop);
eachLine(process.stdin, receive).on('close', stop);
