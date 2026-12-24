import { createHash } from 'node:crypto';
import { existsSync, readFileSync, readdirSync, realpathSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, isAbsolute, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

export const WINDOWS = process.platform === 'win32';

export function folderAbove(start, name) {
  let dir = resolve(start);
  for (let i = 0; i < 25; i++) {
    if (existsSync(join(dir, name))) return dir;
    const parent = dirname(dir);
    if (parent === dir) return null;
    dir = parent;
  }
  return null;
}

export function projectFolder(start) {
  return folderAbove(start, 'pubspec.yaml');
}

export function projectRoot(start) {
  const root = projectFolder(start);
  return root && realpathSync(root);
}

export function packageName(root) {
  return /^name:\s*["']?(\w+)/m.exec(readFileSync(join(root, 'pubspec.yaml'), 'utf8'))?.[1] ?? '';
}

export function packageConfig(root) {
  const name = join('.dart_tool', 'package_config.json');
  const folder = folderAbove(root, name);
  if (!folder) return null;
  try {
    return { file: join(folder, name), ...JSON.parse(readFileSync(join(folder, name), 'utf8')) };
  } catch {
    return null;
  }
}

export function dartCommand(root) {
  const flutter = packageConfig(root)?.flutterRoot;
  if (!flutter) return 'dart';
  const dart = join(fileURLToPath(flutter), 'bin', 'cache', 'dart-sdk', 'bin', WINDOWS ? 'dart.exe' : 'dart');
  return existsSync(dart) ? dart : 'dart';
}

export function pathInside(root, file) {
  const path = relative(root, file);
  return path && !path.startsWith('..') && !isAbsolute(path) ? path.split(sep).join('/') : null;
}

export function changedAfter(root, time) {
  return ['lib', 'assets'].flatMap((folder) => {
    if (!existsSync(join(root, folder))) return [];
    return readdirSync(join(root, folder), { recursive: true })
      .map((file) => join(folder, file))
      .filter((file) => (folder === 'assets' || file.endsWith('.dart')) && statSync(join(root, file), { throwIfNoEntry: false })?.mtimeMs > time)
      .map((file) => file.split(sep).join('/'));
  });
}

function recordFile(root) {
  return join(tmpdir(), `flutter-knowledge-app-${createHash('sha256').update(root).digest('hex')}.json`);
}

export function readRecord(root) {
  try {
    return JSON.parse(readFileSync(recordFile(root), 'utf8'));
  } catch {
    return {};
  }
}

export function writeRecord(root, record) {
  try {
    writeFileSync(recordFile(root), JSON.stringify(record), { mode: 0o600 });
  } catch {}
}
