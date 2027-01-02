import { spawn } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { basename, join } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { gunzipSync } from 'node:zlib';
import { windowOf } from './android-window.mjs';
import { pictureWidth } from './pictures.mjs';
import { pngOf } from './png.mjs';
import { WINDOWS, readText } from './project.mjs';
import { Refusal } from './refusal.mjs';
import { done, filmed, recorder } from './shell.mjs';

const NO_ANSWER = 'Application Not Responding';
const BOOT = '/proc/sys/kernel/random/boot_id';
const KIND = 'getprop ro.product.cpu.abi; getprop ro.hardware; dumpsys activity activities | grep -m1 topResumedActivity; pm list packages -3';
const OWN = `cat ${BOOT}; getprop ro.hardware`;
const TASKS = "dumpsys activity activities | grep '\\* Task{'";
const ACTIVITIES = "dumpsys activity activities | grep -E 'Hist|topResumedActivity'";
const RECORD = /(?:(topResumedActivity)|Hist)\b.*?ActivityRecord\{(\w+) \S+ ([\w.]+)\/\S+ t(\d+)/g;
const EMULATED = /^(?:ranchu|goldfish|qemu|android_x86|vbox86)/m;
const LAUNCHED = '-a android.intent.action.MAIN -c android.intent.category.LAUNCHER';
const TO_FRONT = (name) => `am start ${LAUNCHED} -f 0x10200000 -n $(cmd package resolve-activity --brief ${LAUNCHED} ${name} | tail -1)`;
const [BACK, ENTER, TO_END, DELETE] = [4, 66, 123, 67];
const [HELD, PULLED] = [900, 600];
const TYPED = /^[ -~]*$/;
const LAST_PLACES = "dumpsys location | grep 'last location=Location'; cat /proc/uptime";
const LAST_PLACE = /Location\[\w+ (-?[\d.]+),(-?[\d.]+) .*? et=\+(\S+)/g;
const CLOSES_IN = 0.3;
const DOWNLOADS = '/sdcard/Download';
const PUTS_WITHIN = 15000;
const KEPT_FOR = 5000;
const PACE = 200;
const READ_WITHIN = 45000;
const FILLS_WITHIN = 3000;
const LEAST_TRY = 5000;
const IS_GONE = /device\b.*\b(?:not found|offline)|no devices/i;
const [FILMS_LONG, LONGEST_FILM, SHORT_FILM, BIT_RATE] = [34, 900, 180, 8000000];
const PULLS_WITHIN = 60000;
const MARKS = 12;
const CONTENT = /^Content area is (\d+)x(\d+) at offset x=(\d+) y=(\d+)/;
const FRAME_TIMES = '#VV1NSC0PET1ME2#';
const UNITS = { d: 86400000, h: 3600000, m: 60000, s: 1000, ms: 1 };
const PLACES = ['FINE', 'COARSE'].map((kind) => `android.permission.ACCESS_${kind}_LOCATION`);

function adbOf(root) {
  const written = /^sdk\.dir=(.+)$/m.exec(readText(root, 'android/local.properties'))?.[1].trim().replace(/\\(.)/g, '$1');
  const { ANDROID_HOME, ANDROID_SDK_ROOT, LOCALAPPDATA = '' } = process.env;
  const sdks = [written, ANDROID_HOME, ANDROID_SDK_ROOT, join(homedir(), 'Library/Android/sdk'), join(homedir(), 'Android/Sdk'), join(LOCALAPPDATA, 'Android/Sdk')];
  return sdks.filter(Boolean).map((sdk) => join(sdk, 'platform-tools', WINDOWS ? 'adb.exe' : 'adb')).find(existsSync) ?? 'adb';
}

async function attached(root) {
  const adb = adbOf(root);
  const listed = await done(adb, ['devices', '-l']);
  return { adb, devices: [...listed.matchAll(/^(\S+)\s+device\b(?:.*\bmodel:(\S+))?/gm)].map(([, id, model = id]) => ({ id, model })) };
}

export function androidNames(root) {
  const gradle = ['build.gradle', 'build.gradle.kts'].map((file) => readText(root, `android/app/${file}`)).join('\n');
  return [...new Set([...gradle.matchAll(/^\s*applicationId\s*=?\s*["']([\w.]+)["']/gm)].map(([, name]) => name))];
}

export function isOneOf(names, name) {
  return names.some((own) => name === own || name.startsWith(`${own}.`));
}

export async function installedOn(root, id, time = 'firstInstallTime') {
  const adb = adbOf(root);
  const listed = await done(adb, ['-s', id, 'shell', 'pm list packages -3']);
  const ours = [...listed.matchAll(/^package:(\S+)/gm)].map(([, name]) => name).filter((name) => androidNames(root).some((own) => name.startsWith(own)));
  const times = await Promise.all(ours.map((name) => done(adb, ['-s', id, 'shell', `dumpsys package ${name} | grep -m1 ${time}`])));
  return times.map((line) => line.trim()).join(' ');
}

export async function androidDevices(root) {
  const { adb, devices } = await attached(root);
  return Promise.all(
    devices.map(async ({ id, model }) => {
      const told = await done(adb, ['-s', id, 'shell', KIND]).catch(() => '');
      const [processor, hardware = ''] = told.split(/\r?\n/);
      const device = { id, name: model.replaceAll('_', ' '), platform: 'android', processor };
      if (!EMULATED.test(hardware)) return { ...device, emulator: false };
      const [, front] = /topResumedActivity=\S+ \S+ ([\w.]+)\//.exec(told) ?? [];
      const [avd] = (await done(adb, ['-s', id, 'emu', 'avd', 'name']).catch(() => '')).split(/\r?\n/);
      const installed = await installedOn(root, id).catch(() => undefined);
      return { ...device, emulator: true, alias: avd || undefined, front: told.includes(`\npackage:${front}\n`) ? front : undefined, installed };
    }),
  );
}

export async function isLocked(root, id) {
  return /\(current\).*\bdeviceLocked=1/.test(await done(adbOf(root), ['-s', id, 'shell', 'dumpsys trust']).catch(() => ''));
}

export async function closeTasks(root, id) {
  const shell = (command) => done(adbOf(root), ['-s', id, 'shell', command]);
  const tasks = [...(await shell(TASKS)).matchAll(/\* Task\{\w+ #(\d+) .*? [AI]=(?:\d+:)?([\w.]+)/g)];
  const ours = tasks.filter(([, , name]) => isOneOf(androidNames(root), name)).map(([, task]) => task);
  if (ours.length > 0) await shell([...new Set(ours)].map((task) => `am stack remove ${task}`).join('; '));
}

export async function putCode(root, id, name, code) {
  const [adb, there, own] = [adbOf(root), `/data/local/tmp/${name}.dill`, 'app_flutter/flutter_assets/kernel_blob.bin'];
  await done(adb, ['-s', id, 'push', code, there], { timeout: PUTS_WITHIN });
  const told = await done(adb, ['-s', id, 'shell', `run-as ${name} sh -c 'cp ${there} ${own}.new && mv ${own}.new ${own} && echo renewed'; rm -f ${there}`]);
  return told.includes('renewed');
}

export function beganAt(film) {
  const at = film.indexOf(FRAME_TIMES);
  if (at < 0) return undefined;
  const facts = at + FRAME_TIMES.length;
  const [version, sinceBoot, count] = [film.readUInt32LE(facts), film.readBigInt64LE(facts + 4), film.readUInt32LE(facts + 12)];
  return version === 2 && count > 0 ? Number((sinceBoot + film.readBigInt64LE(facts + 16)) / 1000000n) : undefined;
}

export function clearApp(root, device, name) {
  return done(adbOf(root), ['-s', device, 'shell', 'pm', 'clear', name]);
}

function timeOf(text) {
  return [...text.matchAll(/(\d+)(ms|[dhms])/g)].reduce((sum, [, count, unit]) => sum + count * UNITS[unit], 0);
}

function pixelsOf(place, side) {
  const first = Math.floor(place * side);
  return [first, Math.max(first + 1, Math.floor((place + 1) * side))];
}

function scaled(data, width) {
  const [full, lines] = [data.readUInt32LE(0), data.readUInt32LE(4)];
  const start = data.length - full * lines * 4;
  const side = full / width;
  const height = Math.floor(lines / side);
  const colors = Buffer.alloc(width * height * 3);
  for (let row = 0; row < height; row += 1) {
    const [top, bottom] = pixelsOf(row, side);
    for (let column = 0; column < width; column += 1) {
      const [left, right] = pixelsOf(column, side);
      let [red, green, blue] = [0, 0, 0];
      for (let y = top; y < bottom; y += 1) {
        for (let place = start + (y * full + left) * 4; place < start + (y * full + right) * 4; place += 4) {
          red += data[place];
          green += data[place + 1];
          blue += data[place + 2];
        }
      }
      const count = (bottom - top) * (right - left);
      colors.set([red / count, green / count, blue / count], (row * width + column) * 3);
    }
  }
  return { width, height, colors, at: (x, y) => colors.subarray((y * width + x) * 3, (y * width + x) * 3 + 3) };
}

const inShell = (text) => `'${text.replaceAll("'", "'\\''")}'`;

export class AndroidPhone {
  #adb;
  #name;
  onTouch;
  system = 'Android';
  waited = false;

  constructor(adb, id, name, isReal) {
    this.#adb = adb;
    this.id = id;
    this.#name = name;
    this.isReal = isReal;
  }

  static async find(root, boot, name) {
    const { adb, devices } = await attached(root);
    const told = await Promise.all(devices.map(({ id }) => done(adb, ['-s', id, 'shell', OWN]).catch(() => '')));
    const at = told.findIndex((text) => text.split(/\r?\n/)[0].trim() === boot);
    return devices[at] && new AndroidPhone(adb, devices[at].id, name, !EMULATED.test(told[at]));
  }

  async #top() {
    const records = [...(await this.#shell(ACTIVITIES)).matchAll(RECORD)].map(([, isTop, id, owner, task]) => ({ isTop, id, owner, task }));
    const top = records.find(({ isTop }) => isTop) ?? {};
    const isOver = records.some(({ isTop, id, owner, task }) => !isTop && owner === this.#name && task === top.task && id !== top.id);
    return { isOver, isOurs: top.owner === this.#name && !isOver };
  }

  async isInFront() {
    return (await this.#top()).isOurs;
  }

  async front() {
    const { isOver } = await this.#top();
    await (isOver ? this.back() : this.#shell(TO_FRONT(this.#name)));
  }

  async allow(service, isAllowed) {
    if (!isAllowed) {
      const granted = await this.#shell(`dumpsys package ${this.#name} | grep -E 'ACCESS_(FINE|COARSE)_LOCATION: granted=true'`).catch(() => '');
      if (granted.trim()) throw new Refusal('Android ends an app when it takes a permission away. `fresh` as the first step starts it without any, and its question can then be answered with `tap`.');
      await Promise.all(PLACES.map((permission) => this.#shell(`pm set-permission-flags ${this.#name} ${permission} user-fixed`)));
      return;
    }
    await Promise.all(PLACES.map((permission) => this.#shell(`pm grant ${this.#name} ${permission}`)));
  }

  async moveTo({ latitude, longitude }) {
    await done(this.#adb, ['-s', this.id, 'emu', 'geo', 'fix', `${longitude}`, `${latitude}`]);
    const isOther = ([, north, east]) => Math.abs(north - latitude) > 0.0001 || Math.abs(east - longitude) > 0.0001;
    for (const start = Date.now(); Date.now() - start < KEPT_FOR; await sleep(PACE)) {
      const told = await this.#shell(LAST_PLACES);
      const now = Number(/^([\d.]+) [\d.]+$/m.exec(told)?.[1]) * 1000;
      if (![...told.matchAll(LAST_PLACE)].some((place) => isOther(place) && now - timeOf(place[3]) < KEPT_FOR)) return;
    }
  }

  async place(file) {
    const there = `${DOWNLOADS}/${basename(file)}`;
    await done(this.#adb, ['-s', this.id, 'push', file, there]);
    await this.#shell(`touch ${inShell(there)}; content call --uri content://media --method scan_file --arg ${inShell(there)} || am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d ${inShell(`file://${there}`)}`);
    return '`Downloads`';
  }

  async cover() {
    const [, id, name] = /mCurrentFocus=Window\{(\w+) \S+ ([^}\n]+)/.exec(await this.#shell('dumpsys window | grep mCurrentFocus')) ?? [];
    if (!id) return null;
    if (!name.startsWith(NO_ANSWER)) return name.startsWith(`${this.#name}/`) ? '' : id;
    const { items, scale } = await this.window({ within: 0 }).catch(() => ({ items: [] }));
    const wait = items.find(({ role }) => role === 'wait');
    if (wait) await this.tap(wait, scale);
    this.waited ||= Boolean(wait);
    return null;
  }

  async window({ width, within = READ_WITHIN } = {}) {
    for (const start = Date.now(); ; await sleep(PACE)) {
      const left = within - (Date.now() - start);
      if (left < 0) throw Object.assign(new Error(`did not say within ${READ_WITHIN / 1000} seconds what is in it`), { isUnread: true });
      const told = await done(this.#adb, ['-s', this.id, 'exec-out', 'uiautomator', 'dump', '/dev/tty'], { timeout: Math.max(left, LEAST_TRY) }).catch((error) => (IS_GONE.test(error.message) ? Promise.reject(error) : ''));
      const window = told.includes('<hierarchy') && windowOf(told, width);
      if (window && (window.items.length > 0 || Date.now() - start > FILLS_WITHIN)) return window;
    }
  }

  async tap({ x, y }, scale) {
    await this.#tell({ x, y }, undefined, scale);
    await this.#shell(`input tap ${Math.round(x * scale)} ${Math.round(y * scale)}`);
  }

  async #tell(from, to, scale, time = 0) {
    if (!this.onTouch) return;
    const [wide, high] = /cur=(\d+)x(\d+)/.exec(await this.#shell('dumpsys window displays | grep cur='))?.slice(1).map(Number) ?? [];
    for (let part = 0; wide && part <= (to ? MARKS : 0); part += 1) {
      const share = part / MARKS;
      const [x, y] = ['x', 'y'].map((axis) => (from[axis] + ((to ?? from)[axis] - from[axis]) * share) * scale);
      this.onTouch({ x: x / wide, y: y / high, isPull: part > 0, isWide: wide > high, after: time * share });
    }
  }

  hold(place, scale) {
    return this.#drag(place, place, scale, HELD);
  }

  swipe(from, to, scale) {
    return this.#drag(from, to, scale, PULLED);
  }

  async #drag(from, to, scale, time) {
    await this.#tell(from, from === to ? undefined : to, scale, time);
    await this.#shell(`input swipe ${[from.x, from.y, to.x, to.y].map((place) => Math.round(place * scale)).join(' ')} ${time}`);
  }

  async submit() {
    await this.#shell(`input keyevent ${ENTER}`);
  }

  async type(text, length) {
    if (!TYPED.test(text)) throw new Refusal('only Latin letters, numbers and signs can be typed into a window of Android.');
    if (length > 0) await this.#shell(`input keyevent ${[TO_END, ...Array(length).fill(DELETE)].join(' ')}`);
    for (const part of text.split(/(?<=%)(?=s)/).filter(Boolean)) {
      await this.#shell(`input text ${inShell(part.replaceAll(' ', '%s'))}`).catch(() => {
        throw new Error('Android did not take the typed text.');
      });
    }
  }

  async back() {
    await this.#shell(`if dumpsys input_method | grep -q mInputShown=true; then input keyevent ${BACK}; sleep ${CLOSES_IN}; fi; input keyevent ${BACK}`);
  }

  async film(file) {
    const there = `/data/local/tmp/${this.#name}.mp4`;
    const most = Number(await this.#shell('getprop ro.build.version.sdk')) >= FILMS_LONG ? LONGEST_FILM : SHORT_FILM;
    const records = recorder(`screenrecord --verbose --time-limit ${most} --bit-rate ${BIT_RATE} ${there}`, there);
    const child = spawn(this.#adb, ['-s', this.id, 'shell', `rm -f ${there}; ${records}`], { stdio: 'pipe' });
    const { at, line, stop } = await filmed(child, (told) => CONTENT.test(told));
    return {
      stop: async () => {
        const how = await stop();
        try {
          await done(this.#adb, ['-s', this.id, 'pull', there, file], { timeout: PULLS_WITHIN });
        } finally {
          await this.#shell(`rm -f ${there}`).catch(() => {});
        }
        const [wide, high, left, top] = CONTENT.exec(line).slice(1).map(Number);
        return { began: at, onPhone: beganAt(readFileSync(file)), ...how, crop: left || top ? [left, top, wide, high] : undefined };
      },
    };
  }

  still() {
    return done(this.#adb, ['-s', this.id, 'exec-out', 'screencap', '-p'], { encoding: 'buffer' });
  }

  async shot(width, columns = width) {
    const data = gunzipSync(await done(this.#adb, ['-s', this.id, 'exec-out', 'screencap | gzip -1'], { encoding: 'buffer' }));
    return { picture: { type: 'image', data: pngOf(scaled(data, pictureWidth(width))).toString('base64'), mimeType: 'image/png' }, pixels: scaled(data, columns) };
  }

  #shell(command) {
    return done(this.#adb, ['-s', this.id, 'shell', command]);
  }
}
