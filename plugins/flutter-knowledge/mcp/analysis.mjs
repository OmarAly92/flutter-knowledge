import { spawn } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { connect } from 'node:net';
import { join, resolve } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { digest } from './app-build.mjs';
import { ENGINES, hasRoom, isShortOfMemory } from './engines.mjs';
import { WINDOWS, readRecord, writeRecord } from './project.mjs';

const KEEPER = fileURLToPath(new URL('./analysis-keeper.mjs', import.meta.url));
const SHAPE = 3;
const LONGEST_PLACE = 100;
const SOON_AGAIN = 5 * 60000;
const LISTENS_WITHIN = 5000;
const RECORD = 'analysis';

function placeOf(root) {
  const name = digest(`${SHAPE} ${resolve(root)}`).slice(0, 10);
  return WINDOWS ? `\\\\.\\pipe\\fk-${name}` : join(ENGINES, `${name}.s`);
}

function asked(place, { timeout = 60000, signal, wish = {} } = {}) {
  return new Promise((done, refuse) => {
    const socket = connect(place);
    const parts = [];
    const stop = () => socket.destroy(new Error('stopped'));
    const limit = setTimeout(stop, timeout);
    signal?.addEventListener('abort', stop, { once: true });
    socket.on('connect', () => socket.write(`${JSON.stringify(wish)}\n`));
    socket.on('data', (chunk) => parts.push(chunk));
    socket.on('error', refuse);
    socket.on('close', () => {
      clearTimeout(limit);
      signal?.removeEventListener('abort', stop);
      try {
        done(JSON.parse(Buffer.concat(parts).toString()).answer);
      } catch (error) {
        refuse(error);
      }
    });
  });
}

async function open(root, place, options) {
  mkdirSync(ENGINES, { recursive: true, mode: 0o700 });
  spawn(process.execPath, ['--max-old-space-size=96', KEEPER, resolve(root), place], { cwd: root, detached: true, stdio: 'ignore', windowsHide: true }).unref();
  for (const until = Date.now() + LISTENS_WITHIN; Date.now() < until; await sleep(50)) {
    const found = await asked(place, options).catch(({ code }) => (code === 'ENOENT' || code === 'ECONNREFUSED' ? undefined : null));
    if (found !== undefined) return found;
  }
  return null;
}

export function openFindings(root, options = {}) {
  return answerOf(root, options);
}

export function openEdits(root, wish, options = {}) {
  return answerOf(root, { ...options, wish });
}

export function openFacts(root, files, { within, ...options } = {}) {
  return answerOf(root, { ...options, wish: { facts: files, within } });
}

async function answerOf(root, options) {
  const place = placeOf(root);
  if (process.env.FLUTTER_KNOWLEDGE_OPEN_ANALYSIS === '0' || (!WINDOWS && place.length > LONGEST_PLACE)) return null;
  const found = await asked(place, options).catch(({ code }) => (code === 'ENOENT' || code === 'ECONNREFUSED' ? undefined : null));
  if (found !== undefined || options.signal?.aborted || options.isOpenOnly) return found ?? null;
  const { at = 0 } = readRecord(root, RECORD);
  writeRecord(root, { at: Date.now() }, RECORD);
  if ((!options.wish && !options.opens && Date.now() - at > SOON_AGAIN) || !hasRoom('analysis') || (await isShortOfMemory())) return null;
  return open(root, place, options);
}
