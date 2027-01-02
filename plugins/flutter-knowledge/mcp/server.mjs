#!/usr/bin/env node

import { existsSync } from 'node:fs';
import { basename, dirname, join, resolve } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { AppErrors } from './app-errors.mjs';
import { AppFakes } from './app-fakes.mjs';
import { AppFilm, RECORD } from './app-film.mjs';
import { closed, stored } from './app-launch.mjs';
import { AppRebuilds } from './app-rebuilds.mjs';
import { AppRequests, address } from './app-requests.mjs';
import { AppRest } from './app-rest.mjs';
import { lookChanges } from './app-looks.mjs';
import { brief, briefLines, faultLines, namedAlone, nameOf as itemName, screenLines, screenOf } from './app-screen.mjs';
import { AT_START, AppSteps, LOOKS } from './app-steps.mjs';
import { AppTruth } from './app-truth.mjs';
import { KINDS, WEIGHTS, feedbackLevel, logFailure, worthATicket } from './feedback.mjs';
import { filmOffer } from './film-offer.mjs';
import { errorLines, markTold } from './live-app.mjs';
import { OpenProject } from './open-project.mjs';
import { packageList, packageSource } from './packages.mjs';
import { PhoneScreen } from './phone-screen.mjs';
import { lighter } from './pictures.mjs';
import { eachLine, hasWorktrees, offers, pathInside, projectRoot, readRecord, recordServer, writeRecord } from './project.mjs';
import { Refusal } from './refusal.mjs';
import { ScreenTries } from './screen-tries.mjs';
import { reasonOf } from './shell.mjs';
import { PERSON } from './step-text.mjs';
import { isNear } from './vm-line.mjs';

const PLUGIN = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const START = resolve(process.env.CLAUDE_PROJECT_DIR || process.cwd());
const SESSION = process.env.CLAUDE_CODE_SESSION_ID;
const TEST_WAITS = [120000, 240000];
const ROOM_AFTER = 3 * 60000;
const SHARED = 10 * 60000;
const AGENTS_WITHIN = 60 * 60000;
const MAX_SCREEN = 8000;
const STORES_WITHIN = 3000;
const NO_APP = 'No debug build of this project is running, so there is nothing to look at or reload. `drive_app` starts one.';
const CONSOLE_ONLY = ' An uncaught error in async code shows only in the console of `flutter run`.';
const OPENING = /^(?:run|fresh)(?:\s+|$)/i;
const APPEARS_WITHIN = 3000;
const APPEARS_PACE = 80;
const COMES_WITHIN = 4000;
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
      'Returns new runtime errors, compile errors and what analysis and the conventions find in the changed files, with the line.',
    properties: { restart: flag('Restart it, for a change to static or global state.') },
    loads: true,
    ofApp: true,
    call: ({ restart = false }, project) => reload(project, restart),
  },
  {
    name: 'drive_app',
    description:
      'Use the app yourself: tap, type and scroll by the text on the screen. Starts it on a simulator when none runs, loads your code changes first and waits after each step, so one call walks a whole flow. ' +
      '`look` returns the screen, `states` it loading, empty, failed and offline, `fit` small, with large text and in other languages, `match` against its design: the last two come by themselves after a change. `explore` goes round alone. ' +
      'Returns texts, fields, button states, what is cut off, hidden or out of date, new errors and requests. ' +
      'Take only steps the task needs, with invented data or a test account. Real passwords, paying, writing to real people and deleting what you did not create are for the user.',
    destructive: true,
    properties: {
      steps: {
        type: 'array',
        items: { type: 'string' },
        description:
          'Such as ["reopen", "tap Join", "look", "enter Name: Mona", "enter Phone: 0100", "tap Save", "look"], or none to read the screen. `reopen` is the first screen; `fresh`, as first step, also removes its data. ' +
          '`enter` needs no tap: fill a whole form, then submit it once. Also `scroll down`, `swipe left <text>`, `hold <text>`, `drag <text> to <text>`, `submit`, `back`, `tap Save #2`, `tap 120,300` in the picture. ' +
          'For the phone: `photo`, `file <path>`, `face ok`, `location 30.04, 31.23`, `open <route|link>`, `push <json>`. ' +
          '`states /trips: tap Trips` makes its replies up: name the step that sends that request, several with `then`, or `reopen` for the first screen. ' +
          '`fake /trips: 422 {"message":"Full"}` gives it your own reply until the call ends. ' +
          '`run` alone starts the app while you go on; add a run configuration, `--flavor` or `-d`. ' +
          '`match design/reference/trips.png` names what is off. ' +
          '`as seller: tap Pack`, `as buyer: look`: two phones at once. ' +
          'For a user who asks: `record login` films the steps after it, `save login.png` is a picture. `dark` and `language ar` end with the call.',
      },
      picture: flag('Also a picture of each screen.'),
      rebuilds: flag('Also count rebuilt widgets, with file and line.'),
      device: text('Part of the phone\'s name.'),
      project: text('Folder of the code to run, if not the session\'s own, such as a worktree. The tools stay with it.'),
    },
    loads: true,
    ofApp: true,
    call: driveApp,
  },
  {
    name: 'run_tests',
    description:
      'Run tests, by default those that your changes since the last commit can touch, far faster than `flutter test`. ' +
      'Returns what failed, with its line, what changed in a golden picture, with its widget, and analyzes your changed files.',
    destructive: false,
    properties: {
      tests: { type: 'array', items: { type: 'string' }, description: 'Files or folders under test/, or a file of lib/ for what reaches it.' },
      name: text('Only tests with this in their name.'),
      all: flag('Every test, once before you are done.'),
      pictures: { ...text('`take` writes the golden pictures anew: for new ones, or a change that is meant.'), enum: ['check', 'take'] },
      now: flag('Out of turn, when the user says so.'),
      stop: flag('End the run.'),
      project: text('As in `drive_app`.'),
    },
    loads: true,
    call: runTests,
  },
  {
    name: 'get_runtime_errors',
    description:
      'Exceptions, overflows and layout errors in the running app since the last reload, with file and line, and the errors the app logged itself, such as a failed request. ' +
      'Start here when something on screen is wrong.',
    readOnly: true,
    properties: { details: flag('Add the whole message, constraints, hints and project stack.') },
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
      'Everything about a package, or Flutter itself, at the version this project uses, or the newest of one it does not have yet, instead of opening its files by hand. ' +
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
    description: 'Search pub.dev: newest version, its date and needs, likes, downloads, points and what each package does.',
    readOnly: true,
    properties: { query: { type: 'string' } },
    required: ['query'],
    call: searchPubDev,
  },
  {
    name: 'plugin_feedback',
    description: () =>
      `Write a ticket about this plugin itself (its tools, skills and scripts) the moment you notice something, then go on. Worth one here: ${worthATicket(home)}. ` +
      'Not for the app or your own code.',
    destructive: false,
    aside: true,
    properties: {
      kind: {
        ...text('`bug`: broken, wrong or a false alarm. `improvement`: could be better. `idea`: what is missing. `correction`: the user wanted it another way than a skill says.'),
        enum: KINDS,
      },
      part: text('The tool, skill, script or rule.'),
      weight: { ...text('`high` stopped you or was wrong, `medium` cost steps, `low` is small.'), enum: WEIGHTS },
      title: text('One line that says it all.'),
      happened: text('What it does now, with the words or call that show it, and its cost to you.'),
      better: text('What would be right or better, and why.'),
    },
    required: ['kind', 'part', 'weight', 'title', 'happened', 'better'],
    call: (ticket, { journal }) => journal.ticket(ticket),
  },
];

const projects = new Map();
const cancelled = new Set();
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

async function runningApps(project, which) {
  const found = new Map();
  for (const phone of project.phones) {
    const isMain = phone === project.phones[0];
    for (const app of await phone.live.find(isMain ? which : undefined)) {
      const isOwn = phone.launch.owns(app) || phone.uses === app.uri;
      if (isOwn || (isMain && !project.phones.slice(1).some((other) => other.uses === app.uri || other.launch.owns(app)))) found.set(app.uri, { app, phone, live: phone.live, launch: phone.launch, person: phone.person });
    }
  }
  return [...found.values()].map((one) => ({ ...one, on: found.size > 1 ? ` on ${placeOf(one)}` : '' }));
}

function placeOf({ app, person }) {
  return person ? `the phone of ${person} (${app.device})` : app.device;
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
  const { root, source } = project;
  const answers = [];
  const since = new Map();
  let refused = false;
  const apps = await runningApps(project, { all: true });
  await Promise.all(apps.map(({ app, live }) => live.meet(app)));
  source.start(apps.flatMap(({ app, live }) => live.changed(app)));
  for (const { app, phone, live, launch, on } of apps) {
    since.set(app.uri, await new AppRequests(live, app).now());
    const { broken, restarted, fellBack, old = [], isUnproven, errors } = await live.reload(app, { restart, settles: ({ uri }) => settles(live, uri, since.get(uri)) });
    refused ||= broken !== undefined || old.length > 0;
    if (broken?.length > 0) {
      answers.push(list(`The app${on} still runs the old code, because the project does not compile:`, broken.slice(0, 20)));
    } else if (old.length > 0) {
      const files = old.map((file) => `\`${file}\``).join(', ');
      answers.push((await launch.endIt(app))
        ? `The app${on} still ran the old code of ${files}, also after a restart, so it is closed now. Send the same call again: \`drive_app\` starts it anew.`
        : `The app${on} still runs the old code of ${files}, also after a restart, so nothing that it shows now proves anything. It was not started here: ask the user to end it, or start another one with \`run\`.`);
    } else if (broken) {
      answers.push(`The app${on} refused a hot reload and a hot restart. The console of \`flutter run\` has the reason.`);
    } else {
      const done = fellBack ? 'A hot reload could not apply this change, so this restarted' : `Hot ${restarted ? 'restarted' : 'reloaded'}`;
      markTold(root, errors);
      const unproven = isUnproven ? ' Its running code could not be read, so nothing proves that it is the new one.' : '';
      const outdated = `${launch.isOutdated(app) ? ' Its native code is new, which only a build brings in: `drive_app` does that.' : ''}${unproven}`;
      answers.push(errors.length > 0 ? list(`${done} the app${on}.${outdated} It now reports:`, errorLines(errors)) : `${done} the app${on}. No runtime errors.${outdated}`);
      if (phone.known?.last) phone.known = { last: await lookOf(live, app.uri), at: Date.now() };
    }
  }
  return { refused, since, answer: answers.join('\n\n') };
}

async function restartHere(live, app, requests, counter) {
  const since = await requests.now();
  const { broken, old = [] } = await live.reload(app, { restart: true, settles: ({ uri }) => settles(live, uri, since) });
  if (old.length > 0) throw new Refusal(`the app still runs the old code of ${old.map((file) => `\`${file}\``).join(', ')}, also after a restart, so nothing that it shows proves anything.`);
  if (!broken) await appsAgain(live);
  if (broken || !live.renew(app)) throw new Refusal(`the app has to be restarted to open it again, and it refused that${broken?.length > 0 ? ` because the project does not compile: ${broken.slice(0, 3).join('; ')}` : ''}.`);
  await requests.follow(since);
  if (counter) await counter.start();
}

async function lookOf(live, uri) {
  const app = (await live.find()).find((item) => item.uri === uri);
  return app && new AppRest(live, app, new AppRequests(live, app)).calm().catch(() => undefined);
}

async function settles(live, uri, since) {
  if (!isNear(uri)) return false;
  try {
    let app;
    for (const begun = Date.now(); !app && Date.now() - begun < APPEARS_WITHIN; await sleep(APPEARS_PACE)) app = (await live.find()).find((item) => item.uri === uri);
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
  const { root } = project;
  const answers = [];
  for (const { app, live, launch, on } of await runningApps(project)) {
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
  const answers = [];
  const pictures = [];
  for (const { app, live, on } of await runningApps(project)) {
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

const withoutPerson = (step) => step.trim().replace(PERSON, '');

function byPerson(steps) {
  const groups = [];
  for (const step of steps) {
    const [who, person = groups.at(-1)?.person] = PERSON.exec(step.trim()) ?? [];
    const rest = who ? step.trim().slice(who.length) : step;
    const last = groups.at(-1);
    if (last && !last.person && last.steps.every((taken) => RECORD.test(taken))) last.person = person;
    else if (!last || last.person !== person) groups.push({ person, steps: [] });
    if (rest) groups.at(-1).steps.push(rest);
  }
  return groups.map(({ person, steps }) => ({ person, steps: steps.length > 0 ? steps : ['look'] }));
}

async function phoneWith(device, project) {
  for (const phone of device ? project.phones.slice(1) : []) {
    const own = (await phone.live.find({ all: true })).filter((app) => phone.launch.owns(app) || phone.uses === app.uri);
    if (own.length > 0 && (await phone.launch.on(own, device)).length > 0) return phone;
  }
  return project;
}

async function driveApp(args, project, isCancelled) {
  if (SESSION) writeRecord(SESSION, { at: Date.now() }, 'driven');
  const all = args.steps ?? [];
  const log = (error) => logFailure(project.root, 'drive_app', error, { harness });
  const film = AppFilm.of(all.map(withoutPerson), project.root, log);
  if (!film) {
    const { answer, ...walked } = await driven(args, project, isCancelled);
    return [...answer, ...(await offered(all, walked, project))];
  }
  let walked;
  try {
    walked = await driven({ ...args, film }, project, isCancelled);
  } finally {
    const made = await film.finish(Boolean(walked) && !walked.stopped).catch((error) => {
      log(error);
      return `No video could be made: ${reasonOf(error)}.`;
    });
    walked?.answer.push(made);
  }
  return walked.answer;
}

async function offered(steps, { app, stopped, hasErrors }, { live }) {
  const isAside = SESSION && Date.now() - readRecord(SESSION, 'subagent').at < AGENTS_WITHIN;
  if (!app || stopped || hasErrors || isAside || !(await live.phone(app))?.film) return [];
  return [filmOffer(steps.map(withoutPerson))].filter(Boolean);
}

async function driven(args, project, isCancelled) {
  const groups = byPerson(args.steps ?? []);
  if (!groups.some(({ person }) => person)) {
    const phone = await phoneWith(args.device, project);
    const work = () => walk(args, phone, isCancelled);
    return phone === project ? work() : phone.launch.use(work);
  }
  if (!groups[0].person) throw new Refusal('once a step names a person, the first one has to as well: `as seller: tap Pack`, `as buyer: look`. A step without a name goes on with the person before it.');
  if (args.device) throw new Refusal('several people have a phone each, so name it in a step: `as seller: run -d iPhone 17`.');
  args.film?.withOthers(() => runningOf(groups.map(({ person }) => project.as(person))));
  const answer = [];
  const walks = [];
  for (const [index, { person, steps }] of groups.entries()) {
    const phone = project.as(person);
    phone.person ??= person;
    const work = () => walk({ ...args, steps }, phone, isCancelled);
    try {
      const { answer: told, ...walked } = await (phone === project ? work() : phone.launch.use(work));
      walks.push(walked);
      answer.push(`${index > 0 ? '\n' : ''}As ${person}${walked.app ? `, on ${walked.app.device}` : ''}:`, ...told);
      if (!walked.stopped) continue;
    } catch (error) {
      if (index === 0) throw error;
      answer.push(`\nAs ${person}:`, (await phone.launch.lost(error.during)) ?? `Step \`${brief(steps[0] ?? 'look')}\`: ${error.message}`);
      walks.push({ stopped: true });
    }
    const left = groups.slice(index + 1).flatMap((group) => group.steps).length;
    if (left > 0) answer.push(`The ${left === 1 ? 'step' : `${left} steps`} after that did not run.`);
    break;
  }
  return { answer, app: walks.find(({ app }) => app)?.app, stopped: walks.some(({ stopped }) => stopped), hasErrors: walks.some(({ hasErrors }) => hasErrors) };
}

async function runningOf(phones) {
  const known = [...new Set(phones)].filter(({ uses }) => uses);
  const found = await Promise.all(known.map(async ({ live, uses, person }) => ({ live, person, app: (await live.find()).find(({ uri }) => uri === uses) })));
  return found.filter(({ app }) => app);
}

function newsFor(phone) {
  const { last: seen, at } = phone.known ?? {};
  const changes = phone.phones.filter((other) => other !== phone && other.changed).map(({ changed, person }) => ({ ...changed, by: person }));
  const last = changes.sort((one, other) => one.startTime - other.startTime).at(-1);
  return seen && last?.response.endTime > seen.at * 1000 ? { seen, last, at } : undefined;
}

async function walk({ steps = [], picture, rebuilds, device: named, film }, project, isCancelled) {
  const { root, live, launch } = project;
  const find = async (which) => (await live.find(which)).filter((app) => !project.isTaken(app));
  const again = () => appsAgain({ find });
  const only = (answer, more) => ({ answer: [answer].flat().filter(Boolean), stopped: true, ...more });
  const all = steps.map((step) => step.trim());
  const given = all.filter((step) => !RECORD.test(step));
  const first = given.findIndex((step) => !OPENING.test(step));
  const openings = given.splice(0, first < 0 ? given.length : first);
  const films = all.findIndex((step) => RECORD.test(step));
  const from = films < 0 ? Infinity : films - openings.length;
  const isEarly = openings.some((step) => /^run/i.test(step));
  const asked = openings.map((step) => step.replace(OPENING, '').replace(/(?:^|\s+)now$/i, '')).filter(Boolean).join(' ');
  const opened = await launch.open(find, {
    step: isEarly || asked ? asked : undefined,
    walks: given.length > 0 || !isEarly,
    fresh: openings.some((step) => /^fresh/i.test(step)),
    device: named,
    isUrgent: openings.some((step) => /\snow$/i.test(step)),
    elsewhere: (device) => live.elsewhere(device),
    makeRoom: () => othersMakeRoom(project),
  });
  if (opened.answer) return only(opened.answer, { stopped: given.length > 0 });
  const device = named ?? opened.device;
  let apps = await (opened.started ? again() : find());
  await Promise.all(apps.map((app) => live.meet(app)));
  const loaded = apps.some((app) => live.changed(app).length > 0) && (await load(project, false));
  if (loaded?.refused) return only([opened.started, loaded.answer]);
  if (loaded) apps = await again();
  if (apps.length === 0) return only(`${opened.started ?? 'The app was running, but'} It does not answer.`);
  const wanted = async () => (device ? (await launch.on(apps, device))[0] : apps[0]);
  let app = apps.find((item) => opened.started && launch.owns(item)) ?? (await wanted());
  if (!app) {
    apps = await find({ all: true });
    app = await wanted();
  }
  const devices = apps.map((item) => item.device).join(', ');
  if (!app) return only(`The app does not run on "${device}". It runs on ${devices}.`);
  project.uses = app.uri;
  const shown = !opened.started || (await live.showsScreen(app));
  const early = opened.started && !loaded ? await live.errors(app) : [];
  if (!shown) return only([opened.started, 'It shows no screen, so none of the steps was taken: `main()` stopped before `runApp`, or a splash still waits.', ...errorLines(early), ...loggedLines(await live.loggedErrors(app))], { app });
  const requests = new AppRequests(live, app);
  const counter = rebuilds && new AppRebuilds(live, app);
  await requests.follow(opened.started ? 0 : loaded ? loaded.since.get(app.uri) : undefined);
  if (counter) await counter.start();
  const fakes = new AppFakes(live, app, root);
  const driver = new AppSteps(live, app, requests, fakes, root, () => restartHere(live, app, requests, counter), isCancelled);
  driver.triesAlone = !film && !rebuilds && process.env.FLUTTER_KNOWLEDGE_TRY_SCREENS !== '0';
  const parts = [];
  const told = {};
  let start = await driver.start(given.length > 0 && !rebuilds && !film);
  live.endTry(app, start.at);
  const news = newsFor(project);
  if (news) {
    const isNewCode = live.loadedAt(app) > news.at;
    const seen = isNewCode ? start : news.seen;
    const isNews = (screen) => !listsSame({ before: seen, screen });
    const now = await driver.waitForNews(isNews, news.last.response.endTime / 1000 + COMES_WITHIN - Date.now());
    const cause = `\`${news.last.method} ${address(news.last.uri)}\` by ${news.last.by}`;
    if (isNews(now)) parts.push({ title: `By itself, after ${cause}`, before: seen, screen: now, errors: [], isNews: true });
    else if (isNewCode) driver.notes.push(`This app got new code after it was last looked at, so nothing tells what of this screen came by itself after ${cause}.`);
    else driver.notes.push(`Nothing changed here by itself within ${COMES_WITHIN / 1000} seconds of ${cause}.`);
    start = { ...now, at: start.at };
  }
  const reported = new AppErrors(live, app, start.at);
  const tries = new ScreenTries(driver, { live, app, root, person: project.person }, given);
  const logged = [];
  const gaps = [];
  let logsFrom = opened.started ? undefined : start.at;
  const readLog = async () => logged.push(...(await live.loggedErrors(app, logsFrom)));
  const tried = async (isLast) => {
    if (!driver.triesAlone) return;
    const began = driver.at;
    let due;
    try {
      due = await tries.due(parts.at(-1), isLast);
      if (!due) return;
      const from = isLast ? undefined : await requests.now();
      if (!isLast) await readLog();
      await tries.look(parts.at(-1), due);
      if (isLast) return;
      gaps.push([from, await requests.now()]);
      logsFrom = driver.at;
      await reported.skip(driver.at);
    } catch (error) {
      if (error.gone) throw Object.assign(error, { during: 'the try of this screen on a small phone' });
      logFailure(root, 'drive_app', error, { harness });
    } finally {
      if (driver.at > began) live.noteTry(app, began, driver.at, isLast);
    }
  };
  let drawn;
  let faked;
  try {
    driver.film = await film?.on({ live, app, person: project.person, from });
    for await (const part of driver.run(given)) {
      await reported.mark(part.screen.at);
      const shown = part.window?.picture ?? (picture && !part.compared && (await screenPicture(live, app, part.screen, part.window)));
      const faults = part.faultsOnly && faultLines(part.screen.items, screenLines(parts.at(-1).screen, true));
      const like = part.state && parts.find((other) => other.request === part.request && looksSame({ before: other.screen, screen: part.screen }));
      parts.push({ ...part, faults, like, before: parts.findLast(({ aside }) => !aside)?.screen ?? start, picture: shown?.data !== drawn && shown });
      drawn = shown?.data ?? drawn;
      if (!driver.isDone) await tried(false);
    }
    const sent = (await requests.since()).filter(({ startTime }) => !gaps.some(([from, to]) => startTime > from && startTime <= to));
    faked = await fakes.report(sent);
    await readLog();
    Object.assign(told, { found: await reported.found(), requests: requests.lines(sent) });
    await tried(true);
  } finally {
    await fakes.stop();
    await driver.stop();
  }
  for (const part of parts.filter(({ compared }) => compared)) {
    const { picture: diff, ...result } = await part.compared;
    Object.assign(part, result, { picture: picture && diff.data && diff });
  }
  const { found } = told;
  parts.filter(({ isNews }) => !isNews).forEach((part, index) => Object.assign(part, { errors: found[index] }));
  for (const part of parts.filter(({ faults, errors }) => faults?.length === 0 && errors.length === 0)) part.picture = undefined;
  const requestLines = told.requests;
  const truth = await truthOf(new AppTruth(live, app, requests), given, faked.sent, parts, project, news?.last).catch((error) => {
    if (error.gone) throw Object.assign(error, { during: 'the look after the last step' });
    logFailure(root, 'drive_app', error, { harness });
    return [];
  });
  const keeps = driver.kept && ((await launch.closeWith(app, driver.kept)) ?? 'This app was not started here, so it stays open, cut off from its server. What it kept goes out at its next start, unless its data is taken off the phone first.');
  const errors = [...early, ...found.flat()];
  const isTold = (part, index) => index > 0 && parts[index - 1].isNews && part.title === AT_START && !part.problem && looksSame(part);
  const several = parts.length > 1;
  markTold(root, [...errors, ...tries.errors]);
  logUnread(root, app, parts);
  const answer = [
    opened.started,
    opened.kept,
    early.length > 0 && list('Since its start it reports:', errorLines(early)),
    loaded?.answer,
    apps.length > 1 && !device && !project.person && `This is ${app.device}. The app runs on ${devices}: pass \`device\` for another.`,
    parts.at(-1).problem,
    ...new Set(driver.notes),
    driver.lost(errors),
    ...(parts.at(-1).problem ? [] : faked.unused.filter(({ step }) => given.includes(step))).map(({ step, reason }) => `\`${brief(step)}\` answered nothing: ${reason}`),
    ...parts.flatMap((part, index) => [!part.window?.picture && !isTold(part, index) && (several ? partReport(part, index === 0 && !part.isNews) : screenReport(part, given.some((step) => !LOOKS.test(step)))), ...(part.tellsErrors ? [] : newErrors(part, parts.slice(0, index))), several && part.picture]),
    keeps,
    faked.answered.length > 0 && list('Answered with made-up replies, which show the UI and not what the server sends:', faked.answered),
    requestLines.length > 0 && list('Requests sent meanwhile:', requestLines),
    ...truth,
    errors.length === 0 && `No new runtime errors${parts.some(({ screen }) => screen.items.some(({ kind }) => kind === 'error widget')) ? ': the one on the screen is from before' : ''}.`,
    ...loggedLines([...new Set(logged)]),
    ...tries.texts,
    counter && (await counter.stop()),
    !several && parts[0].picture,
  ];
  return { answer: answer.filter(Boolean), app, stopped: Boolean(parts.at(-1).problem), hasErrors: errors.length > 0 };
}

async function truthOf(truth, steps, madeUp, parts, phone, changedElsewhere) {
  const screens = parts.filter(({ aside, window }) => !aside && !window).map(({ screen }) => screen);
  const lines = [...(await truth.strayed(steps, madeUp)), ...(screens.length > 0 ? await truth.old(screens.at(-1), changedElsewhere) : [])];
  truth.remember(screens);
  phone.known = { last: screens.at(-1) ?? phone.known?.last, at: Date.now() };
  phone.changed = await truth.changed();
  return lines;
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

async function runTests({ stop, ...input }, { tests, journal, source }, isCancelled) {
  if (stop === true) return tests.stop();
  source.startNew(await tests.changed());
  const { text: told, error } = await tests.run(input, { isCancelled, waits: TEST_WAITS });
  if (error) journal.failed('run_tests', error);
  return told;
}

async function httpRequests({ find, send: path }, project) {
  const answers = [];
  for (const { app, live, on } of await runningApps(project)) {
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

async function callTool({ name, arguments: args, _meta: meta }, id) {
  const tool = TOOLS.find((item) => item.name === name);
  const input = args ?? {};
  const started = Date.now();
  let project = current;
  const note = (content, outcome) => project?.journal.add(name, input, content, Date.now() - started, outcome);
  try {
    if (!tool) throw new Refusal(`There is no tool named ${name}.`);
    project = openProject(meta, input.project, tool);
    const { source, journal, launch } = project;
    const work = () => tool.call(input, project, () => cancelled.has(id));
    const answer = [await (tool.ofApp ? launch.use(work) : work())].flat();
    if (tool.ofApp && projects.size > 1 && !input.project) answer.unshift(aboutLine(project));
    const said = answer.filter((part) => typeof part === 'string').join('\n');
    const checked = await source.report(tool.loads, said);
    const content = await Promise.all(contentOf(checked ? [...answer, checked] : answer).map(lighter));
    const [stopped] = STOPPED.exec(said) ?? [];
    const call = !tool.aside && note(content, stopped && 'refused');
    if (stopped) journal.refused(name, stopped, call);
    return { content };
  } catch (error) {
    const lost = (await project?.launch.lost(error.during)) ?? (error.gone && `${closed(error.during)} The console that it was started from has the reason.`);
    const content = [{ type: 'text', text: [lost || `${name} failed: ${error.message}`, ...(error.found ?? [])].join('\n') }];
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
  if (method === 'notifications/cancelled') cancelled.add(params.requestId);
  if (id === undefined || !method) return;
  if (METHODS[method]) send({ id, result: await METHODS[method](params, id) });
  else send({ id, error: { code: -32601, message: `Unknown method ${method}` } });
}

async function stop() {
  moveTo(null);
  await stored(STORES_WITHIN);
  process.exit(0);
}

offers([...TOOLS.map(({ name }) => name), 'record']);
moveTo(projectRoot(START));
process.on('SIGINT', stop);
process.on('SIGTERM', stop);
eachLine(process.stdin, receive).on('close', stop);
