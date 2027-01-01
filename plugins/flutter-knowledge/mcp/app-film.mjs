import { createHash } from 'node:crypto';
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { brief } from './app-screen.mjs';
import { LOOKS } from './app-steps.mjs';
import { filmPlan, sizeOf } from './film-cut.mjs';
import { filmSeen } from './film-offer.mjs';
import { macProgram } from './mac-program.mjs';
import { mainCheckout } from './project.mjs';
import { Refusal } from './refusal.mjs';
import { withoutKeys } from './secrets.mjs';
import { done, reasonOf } from './shell.mjs';
import { typedIn } from './step-text.mjs';

export const RECORD = /^(?:record|film)(?:\s+(.+))?$/is;
const REOPENS = /^reopen$/i;
const HOLDS_DATA = /^(?:fake|(?:open\s+)?push|emit|open)\b/i;
const PAIR = /^(?:(.*?)[\s_-]+)?(before|after)$/is;
const OTHER = { before: 'after', after: 'before' };
const TITLES = { before: 'Before', after: 'After' };
const SOURCE = fileURLToPath(new URL('./film.m', import.meta.url));
const FRAMEWORKS = ['AppKit', 'AVFoundation', 'CoreImage', 'CoreMedia', 'CoreVideo'];
const FOLDER = join(tmpdir(), 'flutter-knowledge-films');
const CUTS_WITHIN = 120000;
const KEPT_FOR = 24 * 3600000;
const SAME_SPOT = 0.012;
const DRAWS_WITHIN = 300;

export const TOUCHES = {
  from: 'package:flutter/src/gestures/binding.dart',
  source: `() {
  final seen = <String>[];
  var isOn = false;
  void see(PointerEvent event) {
    final kind = event is PointerDownEvent ? 'down' : event is PointerMoveEvent ? 'move' : event is PointerUpEvent ? 'up' : '';
    if (kind == '') return;
    final view = GestureBinding.instance.platformDispatcher.views.first;
    final isWide = view.physicalSize.width > view.physicalSize.height;
    final whole = view.display.size;
    final screen = (whole.width > whole.height == isWide ? whole : whole.flipped) / view.devicePixelRatio;
    seen.add('\$kind \${event.pointer} \${event.position.dx / screen.width} \${event.position.dy / screen.height} \$isWide \${DateTime.now().millisecondsSinceEpoch}');
  }
  return (String what) {
    final router = GestureBinding.instance.pointerRouter;
    if (isOn && what == 'end') router.removeGlobalRoute(see);
    if (!isOn && what != 'end') router.addGlobalRoute(see);
    isOn = what != 'end';
    if (what == 'begin') seen.clear();
    final all = seen.join('\\n');
    seen.clear();
    return '\${DateTime.now().millisecondsSinceEpoch}\\n\$all';
  };
}()`,
};

const slugOf = (name) => name.trim().toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '_').replace(/^_|_$/g, '').slice(0, 60);
const lasts = (time) => (time < 100000 ? `${Math.round(time / 1000)} seconds` : `${Math.round(time / 60000)} minutes`);

function captionOf(step) {
  const [typed] = typedIn(step);
  if (typed) return brief(typed[1].replace(/\s*:?\s*$/, ''));
  if (/^scan\b/i.test(step)) return 'scan';
  const plain = HOLDS_DATA.test(step) ? step.replace(/\s*[[({"'].*$/s, '').replace(/[?#]\S*$/, '') : step;
  return brief(withoutKeys(plain));
}

function takeOf({ file, person, began, shownFrom = began, crop, touches }) {
  const [wide, high] = crop ? crop.slice(2) : sizeOf(readFileSync(file));
  const marks = touches.filter(({ isWide }) => isWide === wide > high);
  return { file, title: person, began, shownFrom, crop, size: [wide, high], touches: marks, turned: touches.length - marks.length };
}

export class AppFilm {
  #root;
  #base;
  #side;
  #log;
  #folder;
  #others = () => [];
  #phones = new Map();
  #lost = new Map();
  #steps = [];
  #isOn = false;
  #isDue = false;

  constructor(root, name, log) {
    this.#root = root;
    this.#log = log;
    const [, base = '', side = ''] = PAIR.exec(name) ?? [name, name];
    [this.#base, this.#side] = [base, side.toLowerCase()];
  }

  static of(steps, root, log) {
    const names = steps.map((step) => RECORD.exec(step)).filter(Boolean).map(([, name = '']) => name.trim());
    return names.length > 0 ? new AppFilm(root, names.find(Boolean) ?? '', log) : undefined;
  }

  withOthers(others) {
    this.#others = others;
    return this;
  }

  async on({ from, ...who }) {
    if (this.#isOn) await this.#join(who);
    const first = this.#isDue ? 0 : from;
    this.#isDue ||= from < Infinity;
    const isFilmed = (step, count) => !LOOKS.test(step) && (this.#isOn || count > first);
    return {
      leave: () => {
        const one = this.#phoneOf(who);
        if (!one) return;
        one.isAside = true;
        const last = this.#steps.at(-1);
        if (last) last.until ??= Date.now();
      },
      begin: async (step, count) => {
        if (!isFilmed(step, count)) return;
        if (!this.#isOn) {
          this.#isOn = true;
          for (const one of [...(await this.#others()), who]) await this.#join(one);
        }
        const one = this.#phoneOf(who);
        if (!one) return;
        if (one.isAside) await this.#hear(one, 'go on');
        one.isAside = false;
        one.opens = !one.hasBegun && REOPENS.test(step);
        if (one.opens) return;
        one.hasBegun = true;
        this.#steps.push({ text: `${who.person ? `${who.person}: ` : ''}${captionOf(step)}`, at: Date.now(), touches: [] });
      },
      end: async (step, count) => {
        const one = isFilmed(step, count) && this.#phoneOf(who);
        if (!one) return;
        await this.#hear(one, 'go on');
        if (one.phone.system !== 'iOS') await sleep(DRAWS_WITHIN);
        if (one.opens) one.shownFrom = Date.now();
      },
    };
  }

  #phoneOf({ app }) {
    return [...this.#phones.values()].find((one) => one.app === app);
  }

  async #join({ live, app, person }) {
    const phone = await live.phone(app);
    if (!phone?.film) throw new Refusal('`record` films a simulator, an emulator or an Android phone, and this app runs on none of them.');
    if (this.#lost.has(phone.id)) return;
    const known = this.#phones.get(phone.id);
    if (known) known.phone.onTouch = undefined;
    const one = Object.assign(known ?? { person, touches: [] }, { live, app, phone });
    if (!known && !(await this.#record(one))) return;
    phone.onTouch = ({ after = 0, ...touch }) => this.#add(one, { ...touch, at: Date.now() + after, finger: 'phone' });
    await this.#hear(one, 'begin');
  }

  async #record(one) {
    try {
      this.#folder ??= newFolder(mainCheckout(this.#root) ?? this.#root);
      one.file = join(this.#folder, `${this.#phones.size + 1}.mp4`);
      one.film = await one.phone.film(one.file);
      this.#phones.set(one.phone.id, one);
    } catch (error) {
      this.#lost.set(one.phone.id, error);
    }
    return this.#phones.has(one.phone.id);
  }

  #add(one, touch) {
    if (one.isAside) return;
    const before = one.touches.findLast(({ finger }) => finger === touch.finger);
    if (touch.isPull && before && Math.hypot(touch.x - before.x, touch.y - before.y) < SAME_SPOT) return;
    one.touches.push(touch);
    this.#steps.at(-1)?.touches.push(touch);
  }

  async #hear(one, what) {
    const before = Date.now();
    const told = await one.live.using(one.app, { touches: TOUCHES }, `touches('${what}')`).catch((error) => {
      if (what !== 'end') one.deaf = error;
    });
    if (!told) return;
    one.deaf = undefined;
    const trip = Date.now() - before;
    const [now, ...lines] = told.split('\n');
    if (trip < (one.trip ?? Infinity)) Object.assign(one, { trip, ahead: Number(now) - before - trip / 2 });
    for (const line of lines.filter(Boolean)) {
      const [kind, finger, x, y, isWide, at] = line.split(' ');
      if (kind !== 'up') this.#add(one, { x: Number(x), y: Number(y), isPull: kind === 'move', isWide: isWide === 'true', onPhone: Number(at), finger });
    }
  }

  async #end(one) {
    await this.#hear(one, 'end');
    one.phone.onTouch = undefined;
    const { began, onPhone, ended, reason, crop } = await one.film.stop();
    const ahead = one.phone.system === 'iOS' ? 0 : (one.ahead ?? 0);
    const isTimed = onPhone !== undefined && one.ahead !== undefined;
    Object.assign(one, { began: isTimed ? onPhone - ahead : began, ended, reason, crop });
    for (const touch of one.touches) touch.at ??= touch.onPhone - ahead;
  }

  async finish(isWhole) {
    const now = Date.now();
    let isKept = false;
    try {
      const ends = await Promise.allSettled([...this.#phones.values()].map((one) => this.#end(one).then(() => Object.assign(one, { take: takeOf(one) }))));
      const all = ends.flatMap(({ value }) => value ?? []);
      const lost = ends.find(({ reason }) => reason)?.reason ?? [...this.#lost.values()][0];
      if (lost) this.#log(lost);
      if (lost && (all.length === 0 || this.#steps.length === 0)) return `No video was made: ${reasonOf(lost)}.`;
      if (!isWhole) return 'No video was made, since the walk stopped before its end.';
      if (this.#steps.length === 0) return 'No video was made: `record` films what a person does, such as taps and typing, and no such step came after it in this call.';
      const over = Math.min(now, ...all.map(({ ended }) => ended ?? Infinity));
      const steps = this.#steps.filter(({ at }) => at <= over);
      const early = all.find(({ ended }) => ended === over);
      if (steps.length === 0) return `No video was made: the phone stopped recording before the first step${early?.reason ? `: ${early.reason}` : ''}.`;
      const deaf = all.find((one) => one.deaf)?.deaf;
      if (deaf) this.#log(deaf);
      const told = await this.#cut({ root: this.#root, base: slugOf(this.#base), side: this.#side, at: now, steps, over, isDeaf: Boolean(deaf), takes: all.map(({ take }) => take) });
      isKept = Boolean(this.#side) && !told.isUsed;
      filmSeen();
      const short = early && ` It ends after ${lasts(over - Math.min(...all.map(({ began }) => began)))}, where the phone stopped recording: film the rest in a call of its own.`;
      return [told.text, short, lost && ` One phone is missing in it: ${reasonOf(lost)}.`].filter(Boolean).join('');
    } finally {
      if (!isKept && this.#folder) rmSync(this.#folder, { recursive: true, force: true });
    }
  }

  #fileOf(...parts) {
    const place = join(this.#root, 'build/videos');
    mkdirSync(place, { recursive: true });
    return join(place, `${parts.filter(Boolean).join('_') || 'walk'}.mp4`);
  }

  async #cut(scene) {
    writeFileSync(join(this.#folder, 'scene.json'), JSON.stringify(scene));
    const other = this.#side && this.#otherSide();
    const isUsed = Boolean(other) && this.#side === 'after';
    const { program, reason } = await this.#program();
    if (!program) return { text: this.#asFilmed(scene, reason), isUsed };
    const scenes = other ? [scene, other].sort((one, two) => (one.side < two.side ? 1 : -1)).map(titled) : [scene];
    const out = other ? this.#fileOf(scene.base) : this.#fileOf(scene.base, scene.side);
    const plan = filmPlan(scenes, out);
    const file = join(this.#folder, 'plan.json');
    writeFileSync(file, JSON.stringify(plan));
    try {
      await done(program, [file], { timeout: CUTS_WITHIN });
    } catch (error) {
      this.#log(error);
      return { text: this.#asFilmed(scene, `It could not be cut: ${reasonOf(error)}.`), isUsed };
    }
    if (other?.side === 'after') [other, ...this.#othersOf('after').filter(({ at }) => at < other.at)].forEach(({ folder }) => rmSync(folder, { recursive: true, force: true }));
    const size = statSync(out).size;
    const phones = scene.takes.length > 1 ? `${scene.takes.length} phones beside each other` : '';
    const what = [other ? 'before and after beside each other' : phones, marksOf(scenes), 'pauses cut'].filter(Boolean).join(', ');
    const text = `The video of these steps is \`${out}\`: ${Math.round(plan.length)} s, ${size > 1e6 ? `${(size / 1e6).toFixed(1)} MB` : `${Math.ceil(size / 1000)} KB`}, ${what}. Show it to the user.`;
    const elsewhere = other && other.root !== this.#root ? ` The side \`${other.side}\` was filmed in \`${other.root}\`.` : '';
    return { text: `${text}${this.#side && !other ? this.#missing() : elsewhere}`, isUsed };
  }

  #missing() {
    const name = (side) => `\`record ${`${this.#base} ${side}`.trim()}\``;
    if (this.#side === 'before') return ` After the change, ${name('after')} with the same steps puts both beside each other.`;
    return ` There is no ${name('before')} of the last 24 hours to put beside it.`;
  }

  #othersOf(side) {
    const base = slugOf(this.#base);
    return scenesIn(dirname(this.#folder)).filter((one) => one.side === side && one.base === base && one.root === this.#root);
  }

  #otherSide() {
    const [side, base] = [OTHER[this.#side], slugOf(this.#base)];
    const elsewhere = () => (base ? scenesIn(dirname(this.#folder)).filter((one) => one.side === side && one.base === base) : []);
    const own = this.#othersOf(side);
    return (own.length > 0 ? own : elsewhere()).sort((one, two) => one.at - two.at).at(-1);
  }

  async #program() {
    const isMac = process.platform === 'darwin' && (await done('xcode-select', ['-p']).catch(() => ''));
    if (!isMac) return { reason: 'Touches are marked and pauses cut only on a Mac with Xcode.' };
    try {
      return { program: await macProgram(SOURCE, FRAMEWORKS) };
    } catch (error) {
      this.#log(error);
      return { reason: `The program that cuts it could not be made: ${reasonOf(error)}.` };
    }
  }

  #asFilmed({ base, side, takes }, reason) {
    const files = takes.map(({ file, title }) => {
      const out = this.#fileOf(base, side, takes.length > 1 && slugOf(title ?? ''));
      copyFileSync(file, out);
      return `\`${out}\``;
    });
    return `The steps are filmed in ${files.join(' and ')} as the phone recorded them. Show that to the user. ${reason}`;
  }
}

function marksOf(scenes) {
  if (scenes.some(({ isDeaf }) => isDeaf)) return 'touches not marked, since the app did not tell them';
  const takes = scenes.flatMap((scene) => scene.takes);
  const [hasMarks, isTurned] = [takes.some(({ touches }) => touches.length > 0), takes.some(({ turned }) => turned > 0)];
  if (isTurned) return `${hasMarks ? 'not each' : 'no'} touch marked, since the phone was turned`;
  return hasMarks ? 'each touch marked' : '';
}

function titled(scene) {
  return { ...scene, takes: scene.takes.map((take) => ({ ...take, title: [TITLES[scene.side], take.title].filter(Boolean).join(', ') })) };
}

function scenesIn(place) {
  return readdirSync(place).flatMap((name) => {
    const folder = join(place, name);
    try {
      return { ...JSON.parse(readFileSync(join(folder, 'scene.json'), 'utf8')), folder };
    } catch {
      return [];
    }
  });
}

function newFolder(root) {
  try {
    dropOldFilms();
  } catch {}
  const place = join(FOLDER, createHash('sha256').update(root).digest('hex').slice(0, 12));
  mkdirSync(place, { recursive: true });
  return mkdtempSync(join(place, 'film-'));
}

function dropOldFilms() {
  const inside = (folder) => (existsSync(folder) ? readdirSync(folder, { withFileTypes: true }).filter((one) => one.isDirectory()).map(({ name }) => join(folder, name)) : []);
  for (const film of inside(FOLDER).flatMap(inside)) if (Date.now() - statSync(film).mtimeMs > KEPT_FOR) rmSync(film, { recursive: true, force: true });
}
