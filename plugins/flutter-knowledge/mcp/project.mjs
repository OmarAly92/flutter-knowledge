import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, readdirSync, realpathSync, renameSync, rmSync, rmdirSync, statSync, writeFileSync } from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import { basename, dirname, isAbsolute, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

export const WINDOWS = process.platform === 'win32';
const NOT_SEARCHED = new Set(['node_modules', 'build', 'Pods']);
const MOST_FOLDERS = 500;
const CONFIGS = ['.flutter-knowledge/config.yaml', 'flutter-knowledge.yaml'];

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

function foldersIn(folder) {
  try {
    return readdirSync(folder, { withFileTypes: true })
      .filter((entry) => entry.isDirectory() && !entry.name.startsWith('.') && !NOT_SEARCHED.has(entry.name))
      .map(({ name }) => join(folder, name));
  } catch {
    return [];
  }
}

function isApp(folder) {
  try {
    const flutter = /^\s+sdk:\s*["']?flutter\b/m.test(readFileSync(join(folder, 'pubspec.yaml'), 'utf8'));
    return flutter && readdirSync(join(folder, 'lib')).some((file) => /^main\w*\.dart$/.test(file));
  } catch {
    return false;
  }
}

function onlyAppBelow(top) {
  if (top === homedir() || !existsSync(join(top, '.git'))) return null;
  const near = foldersIn(top);
  const apps = near.filter(isApp);
  const found = apps.length > 0 ? apps : near.flatMap(foldersIn).slice(0, MOST_FOLDERS).filter(isApp);
  return found.length === 1 ? found[0] : null;
}

export function projectFolder(start) {
  return folderAbove(start, 'pubspec.yaml') ?? onlyAppBelow(resolve(start));
}

export function projectRoot(start) {
  const root = projectFolder(start);
  return root && realpathSync(root);
}

export function readText(...path) {
  try {
    return readFileSync(join(...path), 'utf8');
  } catch {
    return '';
  }
}

export function mainCheckout(root) {
  const top = folderAbove(root, '.git');
  const [, link] = (top && /^gitdir: (.+)$/m.exec(readText(top, '.git'))) || [];
  const common = link && readText(resolve(top, link), 'commondir').trim();
  if (!common) return root;
  const repository = resolve(top, link, common);
  const same = join(dirname(repository), relative(top, root));
  return basename(repository) === '.git' && existsSync(join(same, 'pubspec.yaml')) ? same : root;
}

export function hasWorktrees(root) {
  const main = folderAbove(mainCheckout(root), '.git');
  return main !== null && existsSync(join(main, '.git', 'worktrees'));
}

export function packageName(root) {
  return /^name:\s*["']?(\w+)/m.exec(readFileSync(join(root, 'pubspec.yaml'), 'utf8'))?.[1] ?? '';
}

export function configFile(root) {
  const found = CONFIGS.find((name) => existsSync(join(root, name)));
  return { name: found ?? CONFIGS[0], exists: found !== undefined };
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

function inFlutter(root, ...path) {
  const flutter = packageConfig(root)?.flutterRoot;
  const file = flutter && join(fileURLToPath(flutter), 'bin', ...path);
  return file && existsSync(file) ? file : null;
}

export function sdkVersions(root) {
  try {
    const { frameworkVersion, dartSdkVersion } = JSON.parse(readFileSync(inFlutter(root, 'cache', 'flutter.version.json'), 'utf8'));
    return { flutter: frameworkVersion, dart: dartSdkVersion.split(' ')[0] };
  } catch {
    return {};
  }
}

export function dartCommand(root) {
  return inFlutter(root, 'cache', 'dart-sdk', 'bin', WINDOWS ? 'dart.exe' : 'dart') ?? 'dart';
}

export function flutterCall(root, args) {
  const call = [inFlutter(root, WINDOWS ? 'flutter.bat' : 'flutter') ?? 'flutter', ...args];
  const [command, ...rest] = WINDOWS ? call.map((part) => (/\s/.test(part) ? `"${part}"` : part)) : call;
  return [command, rest, { cwd: root, shell: WINDOWS }];
}

export function pathInside(root, file) {
  const path = relative(root, file);
  return path && !path.startsWith('..') && !isAbsolute(path) ? path.split(sep).join('/') : null;
}

function usedPackages(file, name) {
  try {
    const { packages } = JSON.parse(readFileSync(join(dirname(file), 'package_graph.json'), 'utf8'));
    const needs = new Map(packages.map((item) => [item.name, item]));
    const used = new Set([name, ...(needs.get(name).devDependencies ?? [])]);
    for (const one of used) for (const next of needs.get(one)?.dependencies ?? []) used.add(next);
    return used;
  } catch {
    return null;
  }
}

export function packagesOf(root) {
  const { file, packages = [], flutterRoot, pubCache } = packageConfig(root) ?? {};
  const used = file && usedPackages(file, packageName(root));
  const [flutter, cache] = [flutterRoot, pubCache].map((place) => place && fileURLToPath(place));
  return packages.filter(({ name }) => !used || used.has(name)).map(({ name, rootUri }) => {
    const folder = resolve(fileURLToPath(new URL(rootUri, pathToFileURL(file))));
    const fetched = cache && pathInside(cache, folder);
    const isOwn = Boolean(flutter && cache) && !fetched && !pathInside(flutter, folder) && folder !== resolve(root);
    return { name, folder, isOwn, version: fetched || name };
  });
}

export function sourcesNow(root) {
  const packages = packagesOf(root).filter(({ isOwn }) => isOwn).map(({ folder }) => relative(root, folder));
  const files = ['', ...packages].flatMap((place) => [join(place, 'lib'), join(place, 'assets')]).flatMap((folder) => {
    if (!existsSync(join(root, folder))) return [];
    return readdirSync(join(root, folder), { recursive: true })
      .filter((file) => basename(folder) === 'assets' || /\.(?:dart|arb)$/.test(file))
      .map((file) => join(folder, file).split(sep).join('/'));
  });
  return ['pubspec.yaml', ...files].flatMap((file) => {
    const { ino, mtimeMs, size } = statSync(join(root, file), { throwIfNoEntry: false }) ?? {};
    return mtimeMs === undefined ? [] : [{ file, mtimeMs, stamp: `${ino} ${mtimeMs} ${size}` }];
  });
}

export function changedAfter(root, time) {
  return sourcesNow(root).filter(({ mtimeMs }) => mtimeMs > time).map(({ file }) => file);
}

export function standIns(root, files) {
  const made = files.flatMap((file) => {
    const path = join(root, file);
    try {
      const folder = mkdirSync(dirname(path), { recursive: true });
      writeFileSync(path, '', { flag: 'wx' });
      return [{ path, folder }];
    } catch {
      return [];
    }
  });
  return () => {
    for (const { path } of made) if (statSync(path, { throwIfNoEntry: false })?.size === 0) rmSync(path);
    for (const { path, folder } of made) {
      for (let dir = dirname(path); folder && dir.startsWith(folder); dir = dirname(dir)) removeIfEmpty(dir);
    }
  };
}

function removeIfEmpty(folder) {
  try {
    rmdirSync(folder);
  } catch {
    return;
  }
}

function recordFile(key, kind) {
  return join(tmpdir(), `flutter-knowledge-${kind}-${createHash('sha256').update(key).digest('hex')}.json`);
}

export function sessionProject(session) {
  const { root } = session ? readRecord(session, 'session') : {};
  return root && existsSync(join(root, 'pubspec.yaml')) ? root : null;
}

export function elsewhere(cwd, session) {
  const start = process.env.CLAUDE_PROJECT_DIR;
  const tools = sessionProject(session) ?? (start ? projectRoot(start) : null);
  const here = projectRoot(cwd);
  if (!here || !tools || here === tools || !isApp(here)) return '';
  return `This folder is another project or checkout than the one the tools of this plugin work on, \`${tools}\`. For the code here, give \`drive_app\` \`"project": "${here}"\`. The other tools then stay with it.`;
}

export function readRecord(key, kind = 'app') {
  try {
    return JSON.parse(readFileSync(recordFile(key, kind), 'utf8'));
  } catch {
    return {};
  }
}

export function writeRecord(key, record, kind = 'app') {
  const file = recordFile(key, kind);
  const making = `${file}.${process.pid}`;
  try {
    writeFileSync(making, JSON.stringify(record), { mode: 0o600 });
    renameSync(making, file);
  } catch {}
}

export function clearRecord(key, kind) {
  rmSync(recordFile(key, kind), { force: true });
}

const MOST_DATED = 6;

export function datedApps(by = {}, uri, at) {
  return Object.fromEntries([...Object.entries(by).filter(([one]) => one !== uri), [uri, at]].slice(-MOST_DATED));
}

export const LAUNCHES = ['launch', 'launch 2', 'launch 3'];

export function launchOf(root, uri) {
  return LAUNCHES.map((kind) => readRecord(root, kind)).find((launch) => launch.uri === uri) ?? {};
}

export function claim(key, kind) {
  const file = recordFile(key, kind);
  const { pid } = readRecord(key, kind);
  if (pid === process.pid) return true;
  if (pid !== undefined && isRunning(pid)) return false;
  try {
    rmSync(file, { force: true });
    writeFileSync(file, JSON.stringify({ pid: process.pid }), { mode: 0o600, flag: 'wx' });
    return true;
  } catch {
    return false;
  }
}

export function release(key, kind) {
  if (readRecord(key, kind).pid === process.pid) rmSync(recordFile(key, kind), { force: true });
}

export function isRunning(pid) {
  try {
    return process.kill(pid, 0);
  } catch {
    return false;
  }
}

export function runningServers(root) {
  return (readRecord(root, 'servers').pids ?? []).filter(isRunning);
}

const offer = { session: process.env.CLAUDE_CODE_SESSION_ID, since: Date.now(), names: [] };

export function offers(names) {
  offer.names = names;
}

export function recordServer(root, running) {
  const { offered = {} } = readRecord(root, 'servers');
  const others = runningServers(root).filter((pid) => pid !== process.pid);
  const pids = running ? [...others, process.pid] : others;
  const all = { ...offered, [process.pid]: offer };
  writeRecord(root, { pids, offered: Object.fromEntries(pids.filter((pid) => all[pid]).map((pid) => [pid, all[pid]])) }, 'servers');
}

function offersTo(root, session) {
  const { offered = {} } = readRecord(root, 'servers');
  return runningServers(root).map((pid) => offered[pid]).filter((one) => one && (!session || !one.session || one.session === session));
}

export function isOffered(root, name, session) {
  return offersTo(root, session).some(({ names }) => names.includes(name));
}

export function servedSince(root, session) {
  return Math.min(...offersTo(root, session).map(({ since }) => since));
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
