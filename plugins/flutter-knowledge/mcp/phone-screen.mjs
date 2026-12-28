import { execFile } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const PLACE = { from: 'dart:io', source: '() => Platform.resolvedExecutable' };
const SIMULATOR = /\/CoreSimulator\/Devices\/([\w-]+)\//;
const COLUMNS = 40;
const FINE = 5;
const DIFFERENT = 24;
const COVERED = 0.05;
const MOVES = 4;
const ENOUGH = 0.25;
const STILL_WITHIN = 8000;

function done(command, args) {
  return new Promise((ready, refuse) => {
    execFile(command, args, { timeout: 20000 }, (error, stdout) => (error ? refuse(error) : ready(stdout)));
  });
}

function light(red, green, blue) {
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

function cells(width, height, at) {
  const lines = Math.floor(height / FINE);
  const average = (column, row) => {
    let sum = 0;
    for (let place = 0; place < FINE * FINE; place += 1) sum += at(column * FINE + (place % FINE), row * FINE + Math.floor(place / FINE));
    return sum / (FINE * FINE);
  };
  return Array.from({ length: lines }, (_, row) => Array.from({ length: COLUMNS }, (__, column) => average(column, row)));
}

function readBitmap(file) {
  const data = readFileSync(file);
  const [start, width, lines, size] = [data.readUInt32LE(10), data.readInt32LE(18), data.readInt32LE(22), data.readUInt16LE(28) / 8];
  const height = Math.abs(lines);
  const line = Math.ceil((width * size) / 4) * 4;
  return cells(width, height, (x, y) => {
    const place = start + (lines < 0 ? y : height - 1 - y) * line + x * size;
    return light(data[place + 2], data[place + 1], data[place]);
  });
}

function readRaw(bytes) {
  const data = Buffer.from(bytes, 'base64');
  const width = COLUMNS * FINE;
  return cells(width, data.length / 4 / width, (x, y) => light(data[(y * width + x) * 4], data[(y * width + x) * 4 + 1], data[(y * width + x) * 4 + 2]));
}

function placesOf(cells, { width, height, top, keyboard = 0, natives = [] }) {
  const isOurs = (x, y) => y > top && y < height - keyboard && !natives.some(([left, above, wide, high]) => x >= left && x <= left + wide && y >= above && y <= above + high);
  return cells.flatMap((line, row) => line.flatMap((_, column) => (isOurs(((column + 0.5) * width) / COLUMNS, ((row + 0.5) * height) / cells.length) ? [[row, column]] : [])));
}

function changed(one, other, places, most) {
  return places.filter(([row, column]) => Math.abs(one[row][column] - (other[row]?.[column] ?? one[row][column])) > most);
}

function isCovered(own, phone, places) {
  return changed(own, phone, places, DIFFERENT).length > COVERED * places.length;
}

export class PhoneScreen {
  #live;
  #app;

  constructor(live, app) {
    this.#live = live;
    this.#app = app;
  }

  async id() {
    this.#app.place ??= this.#live.using(this.#app, { place: PLACE }, 'place()').catch(() => '');
    return SIMULATOR.exec(await this.#app.place)?.[1];
  }

  async picture({ width }) {
    const device = await this.id();
    return device && this.#shot(device, width).then(({ picture }) => picture, () => undefined);
  }

  async window(screen) {
    const device = await this.id();
    if (!device) return undefined;
    try {
      return await this.#compare(device, screen);
    } catch {
      return undefined;
    }
  }

  async #compare(device, screen) {
    const both = () => Promise.all([this.#shot(device, screen.width), this.#own(screen)]);
    let [shot, own] = await both();
    if (Math.abs(own.length - shot.cells.length) > 1) return undefined;
    const ours = placesOf(own, screen);
    let still = ours;
    for (const start = Date.now(); isCovered(own, shot.cells, still); ) {
      const [nextShot, nextOwn] = await both();
      const moving = new Set(changed(own, nextOwn, still, MOVES));
      const isAtRest = changed(shot.cells, nextShot.cells, still.filter((place) => !moving.has(place)), MOVES).length === 0;
      still = still.filter((place) => !moving.has(place));
      [shot, own] = [nextShot, nextOwn];
      if (still.length < ENOUGH * ours.length) return undefined;
      if ((isAtRest || Date.now() - start > STILL_WITHIN) && isCovered(own, shot.cells, still)) return { device, ...shot };
    }
    return null;
  }

  isSame({ cells }, shown, { width, height, top }) {
    return shown !== undefined && changed(cells, shown, placesOf(cells, { width, height, top }), MOVES).length === 0;
  }

  async #own({ width }) {
    return readRaw(await this.#live.picture(this.#app, (COLUMNS * FINE - 0.01) / width, 'rawRgba'));
  }

  async #shot(device, width) {
    const folder = mkdtempSync(join(tmpdir(), 'flutter-knowledge-screen-'));
    const [full, shown, small] = ['full.png', 'shown.jpg', 'small.bmp'].map((name) => join(folder, name));
    try {
      await done('xcrun', ['simctl', 'io', device, 'screenshot', '--type=png', full]);
      await Promise.all([
        done('sips', ['--resampleWidth', `${Math.round(width)}`, '-s', 'format', 'jpeg', '-s', 'formatOptions', '80', full, '--out', shown]),
        done('sips', ['--resampleWidth', `${COLUMNS * FINE}`, '-s', 'format', 'bmp', full, '--out', small]),
      ]);
      return { picture: { type: 'image', data: readFileSync(shown).toString('base64'), mimeType: 'image/jpeg' }, cells: readBitmap(small) };
    } finally {
      rmSync(folder, { recursive: true, force: true });
    }
  }
}
