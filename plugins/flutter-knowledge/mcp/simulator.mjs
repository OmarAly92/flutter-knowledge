import { spawn } from 'node:child_process';
import { copyFileSync, mkdtempSync, readFileSync, readdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, join } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { IosScreen } from './ios-screen.mjs';
import { AS_JPEG, pictureWidth } from './pictures.mjs';
import { done, filmed, recorder } from './shell.mjs';

const PLACE = /^.*\/CoreSimulator\/Devices\/([\w-]+)\/.*?\.app(?=\/)/;

const FILMS = recorder('xcrun simctl io "$0" recordVideo --codec=h264 --mask=ignored --force "$1"', '"$1"');
const SEEN_LATE = 40;
const BAR_WAIT = 300;
const CLEAN_BAR = ['--time', '9:41', '--dataNetwork', 'wifi', '--wifiMode', 'active', '--wifiBars', '3', '--cellularMode', 'active', '--cellularBars', '4', '--operatorName', '', '--batteryState', 'charged', '--batteryLevel', '100'];
const OPAQUE = 255;
const OWNER = '.com.apple.mobile_container_manager.metadata.plist';
const FILES = 'group.com.apple.FileProvider.LocalStorage';
const all = new Map();

function filesOf(app) {
  const groups = join(app.split('/Containers/')[0], 'Containers/Shared/AppGroup');
  const owns = (group) => readFileSync(join(groups, group, OWNER), 'latin1').includes(FILES);
  return join(groups, readdirSync(groups).find(owns), 'File Provider Storage');
}

function readBitmap(file) {
  const data = readFileSync(file);
  const [start, width, lines, size] = [data.readUInt32LE(10), data.readInt32LE(18), data.readInt32LE(22), data.readUInt16LE(28) / 8];
  const height = Math.abs(lines);
  const line = Math.ceil((width * size) / 4) * 4;
  const at = (x, y) => {
    const place = start + (lines < 0 ? y : height - 1 - y) * line + x * size;
    return size === 4 && data[place + 3] < OPAQUE ? undefined : [data[place + 2], data[place + 1], data[place]];
  };
  return { width, height, at };
}

export class Simulator extends IosScreen {
  #folder;
  #bundle;
  system = 'iOS';

  constructor(id, pid, folder) {
    super(id, pid);
    this.#folder = folder;
  }

  static at(file, pid) {
    const [folder, id] = PLACE.exec(file) ?? [];
    if (id && !all.has(`${id} ${pid}`)) all.set(`${id} ${pid}`, new Simulator(id, pid, folder));
    return id && all.get(`${id} ${pid}`);
  }

  async front() {
    await done('xcrun', ['simctl', 'launch', this.id, await this.#bundleId()]);
  }

  async allow(service, isAllowed) {
    await done('xcrun', ['simctl', 'privacy', this.id, isAllowed ? 'grant' : 'revoke', service, await this.#bundleId()]);
  }

  async moveTo({ latitude, longitude }) {
    await done('xcrun', ['simctl', 'location', this.id, 'set', `${latitude},${longitude}`]);
  }

  async place(file) {
    copyFileSync(file, join(filesOf(this.#folder), basename(file)));
    return '`Browse`, `On My iPhone`';
  }

  async film(file) {
    const child = spawn('/bin/sh', ['-c', FILMS, this.id, file], { stdio: 'pipe' });
    const { at, stop } = await filmed(child, (line) => line.includes('Recording started'));
    return { stop: async () => ({ began: at - SEEN_LATE, ...(await stop()) }) };
  }

  async still() {
    const folder = mkdtempSync(join(tmpdir(), 'flutter-knowledge-screen-'));
    const file = join(folder, 'still.png');
    const bar = (...args) => done('xcrun', ['simctl', 'status_bar', this.id, ...args]);
    const isOwn = /^\s*[\w ]+:\s*\S/m.test((await bar('list').catch(() => '')).replace(/^.*Overrides:?\s*$/m, ''));
    try {
      if (!isOwn) await bar('override', ...CLEAN_BAR).then(() => sleep(BAR_WAIT), () => {});
      await done('xcrun', ['simctl', 'io', this.id, 'screenshot', '--type=png', '--mask=ignored', file]);
      return readFileSync(file);
    } finally {
      if (!isOwn) await bar('clear').catch(() => {});
      rmSync(folder, { recursive: true, force: true });
    }
  }

  async shot(width, columns = width) {
    const folder = mkdtempSync(join(tmpdir(), 'flutter-knowledge-screen-'));
    const [full, shown, small] = ['full.png', 'shown.jpg', 'small.bmp'].map((name) => join(folder, name));
    try {
      await done('xcrun', ['simctl', 'io', this.id, 'screenshot', '--type=png', '--mask=alpha', full]);
      await Promise.all([
        done('sips', ['--resampleWidth', `${pictureWidth(width)}`, ...AS_JPEG, full, '--out', shown]),
        done('sips', ['--resampleWidth', `${columns}`, '-s', 'format', 'bmp', full, '--out', small]),
      ]);
      return { picture: { type: 'image', data: readFileSync(shown).toString('base64'), mimeType: 'image/jpeg' }, pixels: readBitmap(small) };
    } finally {
      rmSync(folder, { recursive: true, force: true });
    }
  }

  async #bundleId() {
    this.#bundle ??= (await done('plutil', ['-extract', 'CFBundleIdentifier', 'raw', '-o', '-', join(this.#folder, 'Info.plist')])).trim();
    return this.#bundle;
  }
}
