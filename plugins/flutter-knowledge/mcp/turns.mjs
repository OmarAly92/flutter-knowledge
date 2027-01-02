import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync, readdirSync, renameSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { cpus, loadavg, tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { isRunning } from './project.mjs';

const MINUTE = 60000;
export const LONGEST_WAIT = 5 * MINUTE;
const SEEN_WITHIN = 2.5 * MINUTE;
const LOOKS_AGAIN = 500;
const KEEPS_ITS_PLACE = 3 * LONGEST_WAIT;
const COUNTS_FOR = { tests: 20 * MINUTE, build: 30 * MINUTE, command: 15 * MINUTE };
const WEIGHTS = { tests: 0.45, build: 0.7 };
const ROOM = 1.2;
const CROWDED = 1.6;
const SHORT = MINUTE;
const MOST_BESIDE = 3;
const LIGHT = 0.2;
const STARTS_WITHIN = 10000;
const LOCKED_FOR = 1500;
const LOCK_PACE = 5;

const folder = () => join(tmpdir(), 'fk-turns');
const isOff = () => process.env.FLUTTER_KNOWLEDGE_QUEUE === '0';
const placeOf = (key) => join(folder(), `${createHash('sha256').update(key).digest('hex').slice(0, 24)}.json`);

function write(turn) {
  const place = placeOf(turn.key);
  const making = `${place}.${process.pid}`;
  mkdirSync(folder(), { recursive: true, mode: 0o700 });
  writeFileSync(making, JSON.stringify(turn), { mode: 0o600 });
  renameSync(making, place);
}

function read(place) {
  try {
    return JSON.parse(readFileSync(place, 'utf8'));
  } catch {
    return undefined;
  }
}

function isAlive({ pid, kind, begun, seen, match }, now, commands) {
  if (!isRunning(pid)) return false;
  if (!begun) return now - seen < SEEN_WITHIN;
  if (now - begun > (COUNTS_FOR[kind] ?? COUNTS_FOR.command)) return false;
  if (match === undefined || now - begun < STARTS_WITHIN) return true;
  const all = commands();
  return all === null || new RegExp(match, 'm').test(all);
}

function runningCommands() {
  let found;
  const read = () => {
    const { status, stdout } = spawnSync('ps', ['-Ao', 'command='], { encoding: 'utf8', timeout: 2000, maxBuffer: 32 * 1024 * 1024 });
    return status === 0 ? stdout : null;
  };
  return () => (found === undefined ? (found = read()) : found);
}

function others(key) {
  const commands = runningCommands();
  let names = [];
  try {
    names = readdirSync(folder()).filter((name) => name.endsWith('.json'));
  } catch {}
  const now = Date.now();
  return names.map((name) => join(folder(), name)).flatMap((place) => {
    const turn = read(place);
    if (!turn || turn.key === key) return [];
    if (isAlive(turn, now, commands)) return [turn];
    if (turn.begun || now - turn.seen > KEEPS_ITS_PLACE) rmSync(place, { force: true });
    return [];
  });
}

function alone(task) {
  const lock = join(folder(), 'lock');
  const pause = new Int32Array(new SharedArrayBuffer(4));
  mkdirSync(folder(), { recursive: true, mode: 0o700 });
  let isOurs = false;
  for (const end = Date.now() + 2 * LOCKED_FOR; !isOurs && Date.now() < end; ) {
    try {
      writeFileSync(lock, `${process.pid}`, { flag: 'wx' });
      isOurs = true;
    } catch {
      if (Date.now() - (statSync(lock, { throwIfNoEntry: false })?.mtimeMs ?? Date.now()) > LOCKED_FOR) rmSync(lock, { force: true });
      else Atomics.wait(pause, 0, 0, LOCK_PACE);
    }
  }
  try {
    return task();
  } finally {
    if (isOurs) rmSync(lock, { force: true });
  }
}

const weightOf = ({ kind, weight }) => weight ?? WEIGHTS[kind] ?? WEIGHTS.tests;

export function askTurn(wanted, load = loadavg()[0] / cpus().length) {
  try {
    return alone(() => decided(wanted, load));
  } catch {
    return { may: true, running: [], before: [], until: Date.now() };
  }
}

function decided(wanted, load) {
  const now = Date.now();
  const known = read(placeOf(wanted.key));
  const at = known && !known.begun && now - known.seen < KEEPS_ITS_PLACE ? known.at : now;
  const isOurs = wanted.isHeld === true && known?.begun !== undefined;
  const turn = { pid: process.pid, ...wanted, at, seen: now };
  const all = others(turn.key);
  const running = all.filter(({ begun }) => begun);
  const before = all.filter((one) => !one.begun && !isSmall(one) && (one.at < at || (one.at === at && one.key < turn.key)));
  const taken = running.reduce((sum, one) => sum + weightOf(one), 0);
  const hasRoom = running.length === 0 ? !before.some(({ isHeld }) => isHeld) : before.length === 0 && taken + weightOf(turn) <= ROOM && load < CROWDED;
  const isBeside = isLight(turn) ? taken + weightOf(turn) <= CROWDED : isSmall(turn) && running.filter((one) => !isLight(one)).length < MOST_BESIDE;
  const may = isOff() || isOurs || turn.isUrgent === true || now - at >= LONGEST_WAIT || hasRoom || isBeside;
  write(may ? { ...turn, begun: now } : turn);
  return { may, running, before, until: at + LONGEST_WAIT };
}

function isLight(turn) {
  return weightOf(turn) <= LIGHT;
}

function isSmall(turn) {
  return isLight(turn) || (turn.lasts !== undefined && turn.lasts <= SHORT);
}

export function endTurn(key) {
  try {
    rmSync(placeOf(key), { force: true });
  } catch {}
}

const since = (time) => {
  const seconds = Math.round((Date.now() - time) / 1000);
  return seconds < 90 ? `${seconds} s` : `${Math.round(seconds / 60)} min`;
};

export function told({ running, before, until }) {
  const shown = [...running.map(({ what, begun }) => `${what} (for ${since(begun)})`), ...before.map(({ what }) => `${what}, which came first`)];
  const names = shown.length > 1 ? `${shown.slice(0, -1).join(', ')} and ${shown.at(-1)}` : (shown[0] ?? 'other work');
  return `This computer is busy with ${names}, so this waits its turn. It begins at ${new Date(until).toTimeString().slice(0, 5)} at the latest, whatever still runs then.`;
}

export async function inTurn(wanted, { isUrgent = () => false, isOver = () => false, isHandedOn = () => false, onWait = () => {} } = {}) {
  let waited = false;
  while (!isOver()) {
    const answer = askTurn({ ...wanted, isHeld: true, isUrgent: isUrgent() });
    if (answer.may) break;
    waited = true;
    onWait(told(answer));
    await sleep(LOOKS_AGAIN);
  }
  const end = () => endTurn(wanted.key);
  if (isOver() && !isHandedOn()) end();
  return { waited, end };
}
