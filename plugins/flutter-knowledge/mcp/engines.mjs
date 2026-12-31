import { mkdirSync, readdirSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir, totalmem } from 'node:os';
import { join } from 'node:path';
import { isRunning } from './project.mjs';
import { done } from './shell.mjs';

const PER_ENGINE = 10 * 1024 ** 3;
const FORGOTTEN = 10 * 60000;

export const ENGINES = join(tmpdir(), 'fk-engines');

const markOf = (kind) => join(ENGINES, `${kind}-${process.pid}`);

function marks() {
  try {
    return readdirSync(ENGINES).filter((name) => /^[a-z]+-\d+$/.test(name)).map((name) => join(ENGINES, name));
  } catch {
    return [];
  }
}

function isOpen(mark) {
  const { mtimeMs = 0 } = statSync(mark, { throwIfNoEntry: false }) ?? {};
  return Date.now() - mtimeMs < FORGOTTEN && isRunning(Number(mark.split('-').at(-1)));
}

export function hasRoom(kind) {
  const others = marks().filter((mark) => mark !== markOf(kind));
  others.filter((mark) => !isOpen(mark)).forEach((mark) => rmSync(mark, { force: true }));
  return others.filter(isOpen).length < Math.floor(totalmem() / PER_ENGINE);
}

export function noteOpen(kind) {
  mkdirSync(ENGINES, { recursive: true, mode: 0o700 });
  writeFileSync(markOf(kind), '');
}

export function noteClosed(kind) {
  rmSync(markOf(kind), { force: true });
}

export async function isShortOfMemory() {
  if (process.platform !== 'darwin') return false;
  const level = await done('sysctl', ['-n', 'kern.memorystatus_vm_pressure_level']).catch(() => '1');
  return Number(level) > 1;
}
