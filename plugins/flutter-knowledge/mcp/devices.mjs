import { execFile, spawn } from 'node:child_process';
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { claim, flutterCall, readRecord, release, writeRecord } from './project.mjs';
import { Refusal } from './refusal.mjs';

const TEST_DEVICE = { id: 'flutter-tester', name: 'Flutter test device' };
const INSTALLED = 'Containers/Bundle/Application';
const OWNER = '.com.apple.mobile_container_manager.metadata.plist';
const OPEN_LIMIT = 180000;
const STAYS_OPEN = 30 * 60000;
const SELF = fileURLToPath(import.meta.url);

function output(command, args, options) {
  return new Promise((done) => {
    execFile(command, args, { timeout: 60000, maxBuffer: 64 * 1024 * 1024, ...options }, (_, stdout) => done(stdout ?? ''));
  });
}

function bundleIds(root) {
  const file = join(root, 'ios/Runner.xcodeproj/project.pbxproj');
  const project = existsSync(file) ? readFileSync(file, 'utf8') : '';
  return new Set([...project.matchAll(/PRODUCT_BUNDLE_IDENTIFIER = "?([\w.-]+)"?;/g)].map(([, id]) => id));
}

function installedAt(folder, ids) {
  try {
    const owners = readdirSync(join(folder, INSTALLED)).map((name) => join(folder, INSTALLED, name, OWNER)).filter((file) => existsSync(file));
    const ours = owners.filter((file) => readFileSync(file, 'latin1').match(/[\w-]+(?:\.[\w-]+)+/g)?.some((id) => ids.has(id)));
    return Math.max(0, ...ours.map((file) => statSync(file).mtimeMs));
  } catch {
    return 0;
  }
}

async function simulators(ids) {
  const listed = await output('xcrun', ['simctl', 'list', 'devices', 'available', '--json']);
  if (!listed) return [];
  return Object.values(JSON.parse(listed).devices)
    .flat()
    .map(({ udid, name, state, dataPath, deviceTypeIdentifier }) => ({
      id: udid,
      name,
      platform: 'ios',
      simulator: true,
      phone: /iPhone/.test(deviceTypeIdentifier),
      open: state === 'Booted',
      installed: installedAt(dataPath, ids),
    }))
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
  const listed = await output('xcrun', ['simctl', 'spawn', id, 'launchctl', 'list']);
  return [...listed.matchAll(/UIKitApplication:([\w.-]+)\[/g)].map(([, app]) => app).filter((app) => !app.startsWith('com.apple.'));
}

async function someoneRunsFlutter() {
  return /flutter_tools\.snapshot\b.* (?:run|drive|attach)\b/.test(await output('ps', ['-Ao', 'command']));
}

async function isInUse({ id, open }, ids) {
  const apps = open ? await appsOn(id) : [];
  return apps.some((app) => !ids.has(app)) || (apps.length > 0 && (await someoneRunsFlutter()));
}

async function flutterDevices(root, ...flags) {
  const listed = await output(...flutterCall(root, ['devices', '--machine', ...flags]));
  try {
    return JSON.parse(listed.slice(listed.indexOf('['))).map(({ id, name, targetPlatform, emulator }) => ({ id, name, platform: targetPlatform.split('-')[0], emulator }));
  } catch {
    return [];
  }
}

function claimed({ id, simulator, emulator }) {
  return !(simulator || emulator) || claim(id, 'device');
}

export function isCalled({ id = '', name }, wanted) {
  return id === wanted || name.toLowerCase().includes(wanted.toLowerCase());
}

async function named(root, wanted, known) {
  if (wanted === TEST_DEVICE.id) return TEST_DEVICE;
  const match = (devices) => devices.find(({ id, name }) => [id, name].includes(wanted)) ?? devices.find((device) => isCalled(device, wanted));
  const simulator = match(known);
  if (simulator) return simulator;
  const others = await flutterDevices(root);
  const found = match(others);
  if (found) return found;
  const names = new Set([...others, ...known.filter(({ phone }) => phone)].map(({ name }) => name));
  throw new Refusal(`there is no device named "${wanted}". There are ${[...names].slice(0, 12).join(', ')}.`);
}

function reserved(device) {
  if (claimed(device)) return device;
  throw new Refusal(`another session runs its app on ${device.name}. Without \`-d\` the app opens on a free simulator.`);
}

export async function pickDevice(root, wanted, last) {
  const ids = bundleIds(root);
  const known = await simulators(ids);
  if (wanted) return reserved(await named(root, wanted, known));
  const again = last && (await named(root, last, known).catch(() => null));
  if (again && claimed(again)) return again;
  const phones = existsSync(join(root, 'ios')) ? known.filter(({ phone, name, installed }) => phone && (installed > 0 || name.startsWith('iPhone'))) : [];
  for (const phone of phones.filter(({ installed, open }) => installed > 0 || open)) {
    if (!(await isInUse(phone, ids)) && claimed(phone)) return phone;
  }
  const attached = existsSync(join(root, 'android')) ? await flutterDevices(root, '--device-connection', 'attached') : [];
  const emulators = attached.filter(({ emulator, platform }) => emulator && platform === 'android');
  const found = [...emulators, ...phones.filter(({ open }) => !open)].find(claimed);
  if (found) return found;
  if (!['ios', 'android'].some((folder) => existsSync(join(root, folder)))) throw new Refusal('this project has no `ios` or `android` folder, so there is no app to run on a phone.');
  throw new Refusal('no simulator or emulator is free here. `flutter emulators` lists them, and `flutter emulators --launch <id>` opens one; then send the same steps again.');
}

export async function openDevice({ id, open }) {
  if (open !== false) return;
  await output('xcrun', ['simctl', 'boot', id]);
  await output('xcrun', ['simctl', 'bootstatus', id], { timeout: OPEN_LIMIT });
  const boot = await bootOf(id);
  if (boot) writeRecord(id, { boot }, 'opened');
}

export function leaveDevice(id) {
  release(id, 'device');
  const { boot } = readRecord(id, 'opened');
  if (!boot) return;
  writeRecord(id, { boot, left: Date.now() }, 'opened');
  spawn(process.execPath, [SELF, id], { cwd: tmpdir(), detached: true, stdio: 'ignore' }).unref();
}

async function closeUnused(id) {
  const rest = () => (readRecord(id, 'opened').left ?? 0) + STAYS_OPEN - Date.now();
  while (rest() > 0) await sleep(rest());
  if ((await isOpenedHere(id)) && (await appsOn(id)).length === 0 && claim(id, 'device')) {
    await output('xcrun', ['simctl', 'shutdown', id]);
    release(id, 'device');
  }
}

if (process.argv[1] === SELF && claim(process.argv[2], 'closing')) {
  await closeUnused(process.argv[2]);
  release(process.argv[2], 'closing');
}
