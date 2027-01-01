import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, renameSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, join } from 'node:path';
import { done } from './shell.mjs';

const MADE_WITHIN = 120000;
const making = new Map();

async function made(file, folder, source, frameworks) {
  mkdirSync(folder, { recursive: true, mode: 0o700 });
  const next = `${file}-${process.pid}`;
  await done('xcrun', ['clang', '-fobjc-arc', '-w', '-O1', ...frameworks.flatMap((name) => ['-framework', name]), source, '-o', next], { timeout: MADE_WITHIN });
  renameSync(next, file);
  return file;
}

export async function macProgram(source, frameworks, salt = '') {
  const folder = join(tmpdir(), `flutter-knowledge-${basename(source, '.m')}`);
  const file = join(folder, createHash('sha256').update(readFileSync(source)).update(salt).digest('hex').slice(0, 16));
  if (existsSync(file)) return file;
  if (!making.has(file)) making.set(file, made(file, folder, source, frameworks).finally(() => making.delete(file)));
  return making.get(file);
}
