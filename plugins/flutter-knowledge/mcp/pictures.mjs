import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { done } from './shell.mjs';

export const [SHARP, TABLET] = [1.5, 600];
const SIDEWAYS = [840, 1000];
export const AS_JPEG = ['-s', 'format', 'jpeg', '-s', 'formatOptions', '80'];
const LARGE = 200 * 1024;
const [PNG, JPEG] = ['image/png', 'image/jpeg'];

export function pictureWidth(width) {
  const isPhone = width < TABLET || (width > SIDEWAYS[0] && width < SIDEWAYS[1]);
  return Math.round(width * (isPhone ? SHARP : 1));
}

export async function lighter(part) {
  if (part.type !== 'image' || part.mimeType !== PNG || part.data.length * 0.75 < LARGE || process.platform !== 'darwin') return part;
  const folder = mkdtempSync(join(tmpdir(), 'flutter-knowledge-picture-'));
  const [from, to] = [join(folder, 'large.png'), join(folder, 'light.jpg')];
  try {
    writeFileSync(from, Buffer.from(part.data, 'base64'));
    await done('sips', [...AS_JPEG, from, '--out', to]);
    const data = readFileSync(to).toString('base64');
    return data.length < part.data.length ? { ...part, data, mimeType: JPEG } : part;
  } catch {
    return part;
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
}
