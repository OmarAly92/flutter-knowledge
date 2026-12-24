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

function recordFile(key, kind) {
  return join(tmpdir(), `flutter-knowledge-${kind}-${createHash('sha256').update(key).digest('hex')}.json`);
}

export function readRecord(key, kind = 'app') {
  try {
    return JSON.parse(readFileSync(recordFile(key, kind), 'utf8'));
  } catch {
    return {};
  }
}

export function writeRecord(key, record, kind = 'app') {
  try {
    writeFileSync(recordFile(key, kind), JSON.stringify(record), { mode: 0o600 });
  } catch {}
}

function isRunning(pid) {
  try {
    return process.kill(pid, 0);
  } catch {
    return false;
  }
}

export function runningServers(root) {
  return (readRecord(root, 'servers').pids ?? []).filter(isRunning);
}

export function recordServer(root, running) {
  const others = runningServers(root).filter((pid) => pid !== process.pid);
  writeRecord(root, { pids: running ? [...others, process.pid] : others }, 'servers');
}

export function eachLine(stream, receive) {
  const parts = [];
  return stream.setEncoding('utf8').on('data', (chunk) => {
    const [first, ...others] = chunk.split('\n');
    parts.push(first);
    for (const start of others) {
      receive(parts.splice(0).join(''));
      parts.push(start);
    }
  });
}
