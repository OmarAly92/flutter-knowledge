import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, renameSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { eachLine } from './project.mjs';
import { done } from './shell.mjs';

const SOURCE = fileURLToPath(new URL('./ios-hands.m', import.meta.url));
const FOLDER = join(tmpdir(), 'flutter-knowledge-ios-hands');
const LIMIT = 8000;
const MOST_ENDS = 2;
const ENOUGH = 20;
const all = new Map();

async function program() {
  const developer = (await done('xcode-select', ['-p'])).trim();
  const name = createHash('sha256').update(readFileSync(SOURCE)).update(developer).digest('hex').slice(0, 16);
  const file = join(FOLDER, name);
  if (!existsSync(file)) {
    mkdirSync(FOLDER, { recursive: true, mode: 0o700 });
    const made = `${file}-${process.pid}`;
    await done('xcrun', ['clang', '-fobjc-arc', '-w', '-O1', '-framework', 'AppKit', SOURCE, '-o', made]);
    renameSync(made, file);
  }
  return { developer, file };
}

export class IosHands {
  #id;
  #child;
  #facts;
  #waiting = new Map();
  #count = 0;
  #ends = 0;
  #answers = 0;
  isUp = false;

  constructor(id) {
    this.#id = id;
  }

  static of(id) {
    if (!all.has(id)) all.set(id, new IosHands(id));
    return all.get(id);
  }

  ready() {
    this.#facts ??= this.#open().catch(() => undefined);
    return this.#facts;
  }

  async ask(what, more = {}) {
    return (await this.ready()) && this.#send(what, more);
  }

  #send(what, more) {
    this.#count += 1;
    const id = this.#count;
    const reply = new Promise((ready) => this.#waiting.set(id, ready));
    this.#child.stdin.write(`${JSON.stringify({ ...more, id, do: what })}\n`);
    const lasts = (more.shares ?? []).reduce((sum, [, , pause]) => sum + pause, 0);
    return this.#within(id, reply, LIMIT + lasts);
  }

  async #open() {
    const { developer, file } = await program();
    const child = spawn(file, [developer, this.#id], { stdio: ['pipe', 'pipe', 'ignore'] });
    this.#child = child;
    const first = new Promise((ready) => this.#waiting.set('ready', ready));
    child.on('error', () => this.#end(child));
    child.on('exit', () => this.#end(child));
    child.stdin.on('error', () => {});
    eachLine(child.stdout, (line) => this.#hear(line));
    [child, child.stdin, child.stdout].forEach((one) => one.unref?.());
    const facts = await this.#within('ready', first);
    this.isUp = facts !== undefined;
    if (this.isUp) this.#send('front', { app: 0 });
    return facts;
  }

  #hear(line) {
    let said;
    try {
      said = JSON.parse(line);
    } catch {
      return;
    }
    const { id, ready, ...told } = said;
    if (told.error) this.#child.kill();
    else this.#answers += 1;
    const key = ready ? 'ready' : id;
    this.#waiting.get(key)?.(told);
    this.#waiting.delete(key);
  }

  async #within(key, reply, most = LIMIT) {
    let limit;
    const late = new Promise((ready) => {
      limit = setTimeout(ready, most);
    });
    const told = await Promise.race([reply, late]);
    clearTimeout(limit);
    if (!told && this.#waiting.delete(key)) this.#child.kill();
    return told;
  }

  #end(child) {
    if (child !== this.#child) return;
    this.isUp = false;
    this.#ends = this.#answers > ENOUGH ? 1 : this.#ends + 1;
    this.#answers = 0;
    this.#facts = this.#ends < MOST_ENDS ? undefined : Promise.resolve();
    const left = [...this.#waiting.values()];
    this.#waiting.clear();
    left.forEach((ready) => ready());
  }
}
