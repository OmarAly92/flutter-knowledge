import { mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, join, resolve } from 'node:path';
import { HeldCalls } from './held-calls.mjs';
import { dart } from './live-app.mjs';
import { pngOf } from './png.mjs';
import { Refusal } from './refusal.mjs';

export const PHOTO = /^(?:(?:choose|pick|select|take)\s+(?:an?\s+|the\s+)?)?(photo|picture|image|video|camera)s?(?:\s+(.+))?$/is;
const NO_CHOICE = /^(?:none|nothing|cancel(?:led)?)$/i;
const NO_ACCESS = /^(?:denied|refused|not allowed)$/i;
const FORM = '`photo` for a drawn picture, `photo 3` for several, `photo <file>`, `photo none` when the user chooses nothing, or `photo denied`';
const KIND = {
  step: PHOTO,
  channel: 'plugins.flutter.io/image_picker',
  library: 'package:image_picker_platform_interface/src/method_channel/method_channel_image_picker.dart',
  platform: 'ImagePickerPlatform',
  own: 'MethodChannelImagePicker',
  plain: { retrieve: 'null' },
  none: 'the app asks for no picture at this point.',
  missing: 'only a photo that the app asks for with `image_picker` can be given here, and this app does not use it.',
};
const LISTS = new Set(['pickMultiImage', 'pickMedia']);
const MOST_PICTURES = 20;
const MOST_BYTES = 30 * 1024 * 1024;
const PART = 256 * 1024;
const [WIDTH, HEIGHT] = [1200, 900];
const DENIED = {
  camera: ['camera_access_denied', 'The user did not allow camera access.'],
  photo: ['photo_access_denied', 'The user did not allow photo access.'],
};

const COPIED = {
  from: 'dart:io',
  source: `(String path, String name) {
  if (!File(path).existsSync()) return '';
  return File(path).copySync('\${Directory.systemTemp.createTempSync('photo').path}/$name').path;
}`,
};

const ADDED = {
  from: 'dart:io',
  source: `(String path, String name, String part) {
  final file = File(path.isEmpty ? '\${Directory.systemTemp.createTempSync('photo').path}/$name' : path);
  file.writeAsBytesSync(base64.decode(part), mode: FileMode.append);
  return file.path;
}`,
};

function drawing(number) {
  const colors = Buffer.alloc(WIDTH * HEIGHT * 3);
  const turn = (number * 137) % 360;
  const tone = (shift, light) => Math.round(255 * light * (0.6 + 0.4 * Math.cos(((turn + shift) * Math.PI) / 180)));
  const centers = Array.from({ length: Math.min(number, 9) }, (_, index) => [WIDTH / 2 + ((index % 3) - 1) * 240, HEIGHT / 2 + (Math.floor(index / 3) - 1) * 220]);
  for (let y = 0; y < HEIGHT; y += 1) {
    for (let x = 0; x < WIDTH; x += 1) {
      const isDot = centers.some(([left, top]) => (x - left) ** 2 + (y - top) ** 2 < 80 ** 2);
      const light = 0.45 + (0.5 * Math.floor(y / 30) * 30) / HEIGHT;
      [0, 120, 240].forEach((shift, color) => (colors[(y * WIDTH + x) * 3 + color] = isDot ? 255 : tone(shift, light)));
    }
  }
  return pngOf({ width: WIDTH, height: HEIGHT, colors });
}

export function fileIn(root, name, form) {
  const file = resolve(root, name.replace(/^["'`]|["'`]$/g, ''));
  const found = statSync(file, { throwIfNoEntry: false });
  if (!found?.isFile()) throw new Refusal(`there is no file \`${name}\` in the project. Write ${form}.`);
  if (found.size > MOST_BYTES) throw new Refusal(`\`${name}\` is larger than ${MOST_BYTES / 1024 / 1024} MB.`);
  return file;
}

export class AppPhotos extends HeldCalls {
  #live;
  #app;
  #root;

  constructor(live, app, root) {
    super(live, app, KIND);
    this.#live = live;
    this.#app = app;
    this.#root = root;
  }

  async give(step, calls) {
    const [, kind, choice = ''] = PHOTO.exec(step);
    const asks = calls.filter((call) => this.isAsked(call));
    const isList = asks.some((method) => LISTS.has(method));
    if (NO_ACCESS.test(choice)) return this.deny(...DENIED[/camera/i.test(kind) ? 'camera' : 'photo']);
    const paths = NO_CHOICE.test(choice) ? [] : await this.#files(choice, asks, isList);
    return this.reply(calls, isList ? `<String>[${paths.map(dart).join(', ')}]` : paths.length > 0 ? dart(paths[0]) : 'null');
  }

  async #files(choice, asks, isList) {
    const number = choice === '' ? 1 : /^\d+$/.test(choice) ? Number(choice) : 0;
    const wantsVideo = asks.includes('pickVideo');
    if (number > 0 && wantsVideo) throw new Refusal('the app asks for a video, and none can be made up. Name one: `photo <file.mp4>`.');
    if (number > MOST_PICTURES) throw new Refusal(`it gives ${MOST_PICTURES} pictures at most.`);
    const files = number > 0 ? [] : choice.split(/\s*,\s*/).filter(Boolean).map((file) => fileIn(this.#root, file, FORM));
    if (!isList && Math.max(number, files.length) > 1) throw new Refusal('the app asks for one picture.');
    if (files.length > 0) return Promise.all(files.map((file) => this.#bring(file)));
    const folder = mkdtempSync(join(tmpdir(), 'flutter-knowledge-photo-'));
    try {
      const drawn = Array.from({ length: number }, (_, index) => join(folder, `photo-${index + 1}.png`));
      drawn.forEach((file, index) => writeFileSync(file, drawing(index + 1)));
      return await Promise.all(drawn.map((file) => this.#bring(file)));
    } finally {
      rmSync(folder, { recursive: true, force: true });
    }
  }

  async #bring(file) {
    const name = dart(basename(file));
    const near = await this.#live.using(this.#app, { copied: COPIED }, `copied(${dart(file)}, ${name})`);
    if (near) return near;
    const bytes = readFileSync(file);
    let path = '';
    for (let at = 0; at < bytes.length; at += PART) {
      path = await this.#live.using(this.#app, { added: ADDED }, `added(${dart(path)}, ${name}, '${bytes.subarray(at, at + PART).toString('base64')}')`);
    }
    return path;
  }
}
