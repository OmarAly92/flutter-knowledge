import { execFile, spawn } from 'node:child_process';
import { existsSync, readFileSync, readdirSync, statSync, statfsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { androidDevices, androidNames, clearApp, closeTasks, installedOn, isOneOf, putCode } from './android-phone.mjs';
import { putInto } from './app-build.mjs';
import { isShortOfMemory } from './engines.mjs';
import { claim, flutterCall, readRecord, readText, release, writeRecord } from './project.mjs';
import { Refusal } from './refusal.mjs';

export const TEST_DEVICE = { id: 'flutter-tester', name: 'Flutter test device' };
const INSTALLED = 'Containers/Bundle/Application';
const OWNER = '.com.apple.mobile_container_manager.metadata.plist';
const OPEN_LIMIT = 180000;
const STAYS_OPEN = 30 * 60000;
const MADE_STAYS = 60000;
const LOOKS_EVERY = 60000;
const NEW = /^new(?:\s+(\S.*?))?\s*$/i;
const OF_OURS = ' (flutter-knowledge)';
const GIGABYTE = 1024 ** 3;
const ROOM = Number(process.env.FLUTTER_KNOWLEDGE_ROOM ?? 5) * GIGABYTE;
const SELF = fileURLToPath(import.meta.url);
const PERMISSIONS = [
  ['microphone', /Microphone/, 'the microphone'],
  ['photos', /PhotoLibrary(?!Add)/, 'the photos'],
  ['photos-add', /PhotoLibraryAdd/],
  ['contacts', /Contacts/, 'the contacts'],
  ['calendar', /Calendars/, 'the calendar'],
  ['reminders', /Reminders/, 'the reminders'],
  ['motion', /Motion/, 'the motion'],
  ['media-library', /AppleMusic/, 'the music'],
  ['siri', /Siri/, 'Siri'],
  ['location', /Location/, 'the location'],
];

function output(command, args, options) {
  return new Promise((done) => {
    execFile(command, args, { timeout: 60000, maxBuffer: 64 * 1024 * 1024, ...options }, (_, stdout) => done(stdout ?? ''));
  });
}

function succeeds(command, args) {
  return new Promise((done) => {
    execFile(command, args, { timeout: 20000 }, (error) => done(!error));
  });
}

export function bundleIds(root) {
  const project = readText(root, 'ios/Runner.xcodeproj/project.pbxproj');
  return new Set([...project.matchAll(/PRODUCT_BUNDLE_IDENTIFIER = "?([\w.-]+)"?;/g)].map(([, id]) => id));
}

const appIds = (root) => [...bundleIds(root)].filter((name) => !/Tests$/.test(name));

function namesAll(root, ids) {
  const isOpen = /PRODUCT_BUNDLE_IDENTIFIER = "?[^;]*\$/.test(readText(root, 'ios/Runner.xcodeproj/project.pbxproj'));
  return !isOpen && [...ids].some((id) => !/Tests$/.test(id));
}

export const canRenew = (root) => namesAll(root, bundleIds(root));

function isOurs(folder, ids) {
  try {
    return readFileSync(join(folder, OWNER), 'latin1').match(/[\w-]+(?:\.[\w-]+)+/g)?.some((id) => ids.has(id)) === true;
  } catch {
    return false;
  }
}

const timeOf = (app) => statSync(join(app, OWNER)).mtimeMs;

function appsIn(folder, ids) {
  try {
    const ours = readdirSync(join(folder, INSTALLED)).map((name) => join(folder, INSTALLED, name)).filter((app) => isOurs(app, ids));
    return ours.sort((one, other) => timeOf(other) - timeOf(one));
  } catch {
    return [];
  }
}

function installedAt(folder, ids) {
  const [newest] = appsIn(folder, ids);
  return newest ? timeOf(newest) : 0;
}

export async function renewInstalled(root, { id, simulator, dataPath, emulator }, { code, assets, name }) {
  if (emulator) return assets.length === 0 && Boolean(name) && putCode(root, id, name, code);
  const [newest] = simulator ? appsIn(dataPath, bundleIds(root)) : [];
  const app = newest && readdirSync(newest).find((one) => one.endsWith('.app'));
  return Boolean(app) && putInto(join(newest, app), root, code, assets);
}

const installKey = (id, ids) => [id, ...ids].join(' ');

function isInstalledHere(id, ids, installed) {
  return Boolean(installed) && readRecord(installKey(id, ids), 'installed').at === installed;
}

export async function noteInstalled(root, { id, dataPath, platform, emulator, ours }) {
  const isAndroid = platform === 'android' && emulator;
  if (!ours || !(dataPath || isAndroid)) return;
  const ids = isAndroid ? androidNames(root) : bundleIds(root);
  writeRecord(installKey(id, ids), { at: isAndroid ? await installedOn(root, id) : installedAt(dataPath, ids) }, 'installed');
}

export async function installMark(root, { id, dataPath, platform, emulator }) {
  if (platform === 'android') return emulator ? installedOn(root, id, 'lastUpdateTime') : undefined;
  return dataPath && installedAt(dataPath, bundleIds(root));
}

async function simulators(root, ids) {
  const listed = await output('xcrun', ['simctl', 'list', 'devices', 'available', '--json']);
  if (!listed) return [];
  const isSure = namesAll(root, ids);
  return Object.values(JSON.parse(listed).devices)
    .flat()
    .map(({ udid, name, state, dataPath, deviceTypeIdentifier }) => {
      const installed = installedAt(dataPath, ids);
      return {
        id: udid,
        name,
        platform: 'ios',
        simulator: true,
        phone: /iPhone/.test(deviceTypeIdentifier),
        open: state === 'Booted',
        dataPath,
        installed,
        ours: isInstalledHere(udid, ids, installed) || (isSure && installed === 0),
      };
    })
    .sort((one, other) => (other.installed > 0) - (one.installed > 0) || other.open - one.open || other.installed - one.installed);
}

async function bootOf(id) {
  const lines = (await output('ps', ['-Ao', 'pid=,command='])).split('\n');
  return Number.parseInt(lines.find((line) => line.includes('launchd_sim') && line.includes(`/${id}/`)), 10) || null;
}

export async function isOpenedHere(id) {
  const { boot } = readRecord(id, 'opened');
  return boot !== undefined && boot === (await bootOf(id));
}

async function appsOn(id) {
  const running = await output('ps', ['-Ao', 'command=']);
  return [...running.matchAll(new RegExp(`(/\\S.*/Devices/${id}/data/${INSTALLED}/[^/\\n]+)/[^/\\n]+\\.app/[^/\\s]+(?=\\s|$)`, 'g'))].map(([, app]) => app);
}

async function someoneRunsFlutter() {
  return /flutter_tools\.snapshot\b.* (?:run|drive|attach)\b/.test(await output('ps', ['-Ao', 'command']));
}

async function isInUse({ id, open }, ids) {
  const apps = open ? await appsOn(id) : [];
  return apps.some((app) => !isOurs(app, ids)) || (apps.length > 0 && (await someoneRunsFlutter()));
}

async function flutterDevices(root) {
  const listed = await output(...flutterCall(root, ['devices', '--machine']));
  try {
    return JSON.parse(listed.slice(listed.indexOf('['))).map(({ id, name, targetPlatform, emulator }) => {
      const [platform, processor] = targetPlatform.split('-');
      return { id, name, platform, processor, emulator };
    });
  } catch {
    return [];
  }
}

async function androidsOf(root) {
  if (!existsSync(join(root, 'android'))) return [];
  const names = androidNames(root);
  const devices = await androidDevices(root).catch(async () => (await flutterDevices(root)).filter(({ platform }) => platform === 'android'));
  return devices.map((device) => ({
    ...device,
    ours: isInstalledHere(device.id, names, device.installed) || (names.length > 0 && device.installed === ''),
    isOther: device.front !== undefined && !isOneOf(names, device.front),
  }));
}

function claimed({ id, simulator, emulator }) {
  return !(simulator || emulator) || claim(id, 'device');
}

const spoken = (name) => name.toLowerCase().replaceAll('_', ' ');

const isMade = ({ asked = '' }, wanted) => NEW.test(wanted) && spoken(asked) === spoken(wanted);
const isNamed = (device, wanted) => device.id === wanted || isMade(device, wanted) || [device.name, device.alias ?? ''].some((one) => spoken(one) === spoken(wanted));
const isCalled = ({ name, alias = '' }, wanted) => [name, alias].some((one) => spoken(one).includes(spoken(wanted)));

async function isAnother(root, wanted) {
  return [...(await simulators(root, bundleIds(root))), ...(await androidsOf(root))].some((device) => isNamed(device, wanted));
}

export async function isMeant(root, device, wanted) {
  return isNamed(device, wanted) || (isCalled(device, wanted) && !(await isAnother(root, wanted).catch(() => false)));
}

export async function onDevice(root, apps, wanted, placeOf) {
  const named = apps.filter((app) => isNamed(placeOf(app), wanted));
  if (named.length > 0 || apps.length === 0 || NEW.test(wanted)) return named;
  const near = apps.filter((app) => isCalled(placeOf(app), wanted));
  if (near.length > 0 && (await isMeant(root, placeOf(near[0]), wanted))) return near;
  const called = await deviceOf(root, wanted, await simulators(root, bundleIds(root))).catch(() => undefined);
  return apps.filter((app) => {
    const { id, name } = placeOf(app);
    return id ? id === called?.id : name === called?.name;
  });
}

const madeFor = (root, wanted) => `${process.pid} ${root} ${spoken(wanted)}`;
const isUnused = ({ name, open }) => name.endsWith(OF_OURS) && !open;

async function removeUnused(known) {
  for (const { id } of known.filter(isUnused)) {
    if (readRecord(id, 'device').pid === process.pid || !claim(id, 'device')) continue;
    await output('xcrun', ['simctl', 'delete', id]);
    release(id, 'device');
  }
}

async function newSimulator(root, wanted, known) {
  const kind = NEW.exec(wanted)[1] ?? 'iPhone';
  const { bavail, bsize } = statfsSync(tmpdir());
  if (bavail * bsize < ROOM) throw new Refusal(`there are only ${(bavail * bsize / GIGABYTE).toFixed(1)} GB free on this computer, and a new simulator takes two or more. Name one that is there, or make room first.`);
  await removeUnused(known);
  const { runtimes = [] } = JSON.parse((await output('xcrun', ['simctl', 'list', 'runtimes', '--json'])) || '{}');
  const [runtime] = runtimes.filter(({ isAvailable, identifier }) => isAvailable && identifier.includes('.iOS-')).sort((one, other) => other.version.localeCompare(one.version, 'en', { numeric: true }));
  const types = runtime?.supportedDeviceTypes ?? [];
  const type = types.find(({ name }) => spoken(name) === spoken(kind)) ?? types.filter(({ name }) => spoken(name).includes(spoken(kind)))[0];
  if (!type) throw new Refusal(`no new simulator can be a "${kind}". There are ${types.map(({ name }) => name).slice(-12).join(', ') || 'none for iOS on this computer'}.`);
  const id = (await output('xcrun', ['simctl', 'create', `${type.name}${OF_OURS}`, type.identifier, runtime.identifier])).trim();
  if (!id) throw new Refusal(`a new "${type.name}" could not be made. \`xcrun simctl create\` tells why.`);
  writeRecord(madeFor(root, wanted), { id }, 'made');
  return id;
}

async function deviceOf(root, wanted, known) {
  if (wanted === TEST_DEVICE.id) return TEST_DEVICE;
  if (NEW.test(wanted)) {
    const made = readRecord(madeFor(root, wanted), 'made').id;
    const id = known.some((device) => device.id === made) ? made : await newSimulator(root, wanted, known);
    const all = known.some((device) => device.id === id) ? known : await simulators(root, bundleIds(root));
    return { ...all.find((device) => device.id === id), ours: true, asked: wanted };
  }
  const match = (devices) => devices.find((device) => isNamed(device, wanted)) ?? devices.find((device) => isCalled(device, wanted));
  const others = [];
  for (const more of [() => known, () => androidsOf(root), () => flutterDevices(root)]) {
    const devices = await more();
    const found = match(devices);
    if (found) return found;
    others.push(...devices.filter((device) => !known.includes(device)));
  }
  const names = new Set([...others, ...known.filter(({ phone }) => phone)].map(({ name }) => name));
  throw new Refusal(`there is no device named "${wanted}". There are ${[...names].slice(0, 12).join(', ')}.`);
}

function reserved(device) {
  if (claimed(device)) return device;
  throw new Refusal(`another session runs its app on ${device.name}. Without \`-d\` the app opens on a free simulator.`);
}

export async function runsHere(root, { id, simulator }) {
  const ids = bundleIds(root);
  return simulator === true && (await appsOn(id)).some((app) => isOurs(app, ids));
}

export async function pickDevice(root, wanted, { last, isHeld, fresh }) {
  const ids = bundleIds(root);
  const known = await simulators(root, ids);
  if (wanted) return reserved(await deviceOf(root, wanted, known));
  const isFree = (device) => !(fresh && !device.ours) && !isHeld(device.id) && claimed(device);
  const again = last && (await deviceOf(root, last, known).catch(() => null));
  if (again && isFree(again)) return again;
  const isWanted = (platform) => existsSync(join(root, platform)) && (!again || again.platform === platform);
  const phones = isWanted('ios') ? known.filter(({ phone, name, installed }) => phone && (installed > 0 || name.startsWith('iPhone'))) : [];
  for (const phone of phones.filter(({ installed, open }) => installed > 0 || open)) {
    if (!(await isInUse(phone, ids)) && isFree(phone)) return phone;
  }
  const emulators = [];
  for (const { front, isOther, ...device } of isWanted('android') ? await androidsOf(root) : []) {
    if (device.emulator && !isOther && !(front && (await someoneRunsFlutter()))) emulators.push(device);
  }
  const found = [...emulators, ...phones.filter(({ open }) => !open)].find(isFree);
  if (found) return found;
  if (!['ios', 'android'].some((folder) => existsSync(join(root, folder)))) throw new Refusal('this project has no `ios` or `android` folder, so there is no app to run on a phone.');
  if (fresh) throw new Refusal('`fresh` deletes what the app keeps, and on each free device the app may be the user\'s, with their data. `run -d <device>` as the step before `fresh` says that it may go there.');
  throw new Refusal('no simulator or emulator is free here. `flutter emulators` lists them, and `flutter emulators --launch <id>` opens one; then send the same steps again.');
}

export async function openDevice(root, { id, open, platform }) {
  if (platform === 'android') await closeTasks(root, id).catch(() => {});
  if (open !== false) return;
  await output('xcrun', ['simctl', 'boot', id]);
  await output('xcrun', ['simctl', 'bootstatus', id], { timeout: OPEN_LIMIT });
  const boot = await bootOf(id);
  if (boot) writeRecord(id, { boot }, 'opened');
}

function permissionsOf(root) {
  const texts = [...readText(root, 'ios/Runner/Info.plist').matchAll(/<key>NS(\w+)UsageDescription<\/key>/g)].map(([, name]) => name);
  return PERMISSIONS.filter(([, form]) => texts.some((name) => form.test(name)));
}

export async function allowAhead(root, id, isOpen) {
  const wanted = permissionsOf(root).filter(([service]) => (service === 'location') === isOpen);
  const apps = appIds(root);
  const given = await Promise.all(wanted.map(async ([service, , name]) => {
    const told = await Promise.all(apps.map((app) => succeeds('xcrun', ['simctl', 'privacy', id, 'grant', service, app])));
    return told.some(Boolean) && name;
  }));
  return given.filter(Boolean);
}

export async function removeApp(root, { id, platform }, args, build) {
  if (platform === 'android' && build?.id && /Success/.test(await clearApp(root, id, build.id).catch(() => ''))) return undefined;
  const app = platform === 'ios' && build?.app;
  const bundle = app && (await output('plutil', ['-extract', 'CFBundleIdentifier', 'raw', '-o', '-', join(app, 'Info.plist')])).trim();
  const flavor = args.join(' ').match(/--flavor[= ](\S+)/)?.[1];
  if (platform === 'ios') await Promise.all((bundle ? [bundle] : appIds(root)).map((name) => succeeds('xcrun', ['simctl', 'privacy', id, 'reset', 'all', name])));
  const uninstall = bundle ? ['xcrun', ['simctl', 'uninstall', id, bundle]] : flutterCall(root, ['install', '--uninstall-only', '--debug', ...(flavor ? ['--flavor', flavor] : []), '-d', id]);
  return new Promise((done, refuse) => {
    execFile(uninstall[0], uninstall[1], { timeout: 120000, ...uninstall[2] }, (error, _, said) => {
      if (error || /uninstall.* (?:failed|error)/i.test(said)) refuse(new Error(`The app could not be taken off the phone, so \`fresh\` has not run:\n  ${(said || error.message).trim().split('\n').slice(-3).join('\n  ')}`));
      else done();
    });
  });
}

export function leaveDevice(id) {
  release(id, 'device');
  const { boot } = readRecord(id, 'opened');
  if (!boot) return;
  writeRecord(id, { boot, left: Date.now() }, 'opened');
  spawn(process.execPath, [SELF, id], { cwd: tmpdir(), detached: true, stdio: 'ignore' }).unref();
}

async function closeUnused(id) {
  const isOfOurs = (await simulators(tmpdir(), [])).some((device) => device.id === id && device.name.endsWith(OF_OURS));
  const rest = () => (readRecord(id, 'opened').left ?? 0) + (isOfOurs ? MADE_STAYS : STAYS_OPEN) - Date.now();
  while (rest() > 0) {
    await sleep(Math.min(rest(), LOOKS_EVERY));
    if (await isShortOfMemory()) break;
  }
  if ((await isOpenedHere(id)) && (isOfOurs || (await appsOn(id)).length === 0) && claim(id, 'device')) {
    await output('xcrun', ['simctl', 'shutdown', id]);
    if (isOfOurs) await output('xcrun', ['simctl', 'delete', id]);
    release(id, 'device');
  }
}

if (process.argv[1] === SELF && claim(process.argv[2], 'closing')) {
  await closeUnused(process.argv[2]);
  release(process.argv[2], 'closing');
}
