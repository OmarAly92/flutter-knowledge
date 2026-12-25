import { execFile } from 'node:child_process';
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { packageConfig, pathInside, readRecord } from './project.mjs';

const BUILT = 'build/ios/iphonesimulator';
const BUNDLED = 'Frameworks/App.framework/flutter_assets';
const NATIVE = {
  ios: { ios: /^Podfile$/, 'ios/Runner': /^(?!Generated).*\.(?:plist|entitlements|swift|m|h)$/ },
  android: { 'android/app': /^build\.gradle/, 'android/app/src/main': /^AndroidManifest\.xml$/ },
};
const NOT_SOURCE = /^(?:\..*|Pods|ephemeral|xcuserdata|build|Generated\.xcconfig|flutter_export_environment\.sh|GeneratedPluginRegistrant\.[hm])$/;
const WRITTEN = /(?:^|\/)(?:project\.pbxproj|contents\.xcworkspacedata|Podfile(?:\.lock)?|AppFrameworkInfo\.plist|[\w-]+\.(?:xcconfig|xcscheme|gradle(?:\.kts)?)|gradle(?:-wrapper)?\.properties)$/;

const dated = (...path) => statSync(join(...path), { throwIfNoEntry: false })?.mtimeMs ?? 0;

function filesIn(folder, options) {
  try {
    return readdirSync(folder, options);
  } catch {
    return [];
  }
}

export function plugins(root, platform) {
  try {
    const listed = JSON.parse(readFileSync(join(root, '.flutter-plugins-dependencies'), 'utf8')).plugins[platform];
    return listed.filter(({ native_build: built }) => built !== false).map(({ path }) => path);
  } catch {
    return [];
  }
}

export function nativeChange(root, platform) {
  const times = Object.entries(NATIVE[platform] ?? {}).flatMap(([folder, files]) => filesIn(join(root, folder)).filter((file) => files.test(file)).map((file) => dated(root, folder, file)));
  return Math.floor(Math.max(0, ...times));
}

export function lockedAt(root) {
  return dated(root, 'pubspec.lock');
}

export function filesOfBuild(root) {
  return new Promise((done) => {
    execFile('git', ['ls-files', '--modified', '--others', '--exclude-standard', '--', 'ios', 'android', 'macos'], { cwd: root, timeout: 10000 }, (_, listed) =>
      done((listed ?? '').split('\n').filter((file) => WRITTEN.test(file))),
    );
  });
}

function newest(folder) {
  const times = filesIn(folder, { withFileTypes: true }).map((entry) => {
    if (NOT_SOURCE.test(entry.name)) return 0;
    return entry.isDirectory() ? newest(join(folder, entry.name)) : dated(folder, entry.name);
  });
  return Math.max(0, ...times);
}

function engineOf(root) {
  try {
    return readFileSync(join(fileURLToPath(packageConfig(root).flutterRoot), 'bin/cache/engine.stamp'), 'utf8').trim();
  } catch {
    return '';
  }
}

function ownCodeAlone(root) {
  const { file, packages = [], flutterRoot, pubCache } = packageConfig(root) ?? {};
  if (!flutterRoot || !pubCache) return false;
  const fetched = [flutterRoot, pubCache].map((place) => fileURLToPath(place));
  return packages.every(({ rootUri }) => {
    const folder = resolve(fileURLToPath(new URL(rootUri, pathToFileURL(file))));
    return folder === resolve(root) || fetched.some((place) => pathInside(place, folder));
  });
}

function decoded(place) {
  try {
    return decodeURIComponent(place);
  } catch {
    return place;
  }
}

function bundled(root, app) {
  const places = filesIn(join(root, app, BUNDLED), { recursive: true }).filter((place) => /\.\w+$/.test(place) && !place.startsWith('packages/'));
  return places.map(decoded).filter((place) => existsSync(join(root, place)));
}

export function builtNow(root) {
  const apps = filesIn(join(root, BUILT)).filter((name) => name.endsWith('.app')).map((name) => `${BUILT}/${name}`);
  const app = apps.sort((one, other) => dated(root, other, 'Info.plist') - dated(root, one, 'Info.plist'))[0];
  if (!app) return null;
  return {
    app,
    at: [dated(root, app, 'Info.plist'), dated(root, app, BUNDLED, 'kernel_blob.bin')],
    engine: engineOf(root),
    plugins: plugins(root, 'ios'),
    bundled: bundled(root, app).length,
  };
}

export function lastBuild(root, args) {
  const { build, begun, builtAt, locked = 0, args: taken } = readRecord(root, 'launch');
  if (!build?.engine || `${taken}` !== `${args}` || JSON.stringify(build) !== JSON.stringify(builtNow(root))) return null;
  const assets = bundled(root, build.app);
  const folders = assets.map((place) => dirname(place)).filter((folder) => folder !== '.');
  const named = args.map((arg) => resolve(root, arg.replace(/^--[\w-]+=/, ''))).filter((file) => existsSync(file) && !file.endsWith('.dart'));
  const others = filesIn(join(root, 'lib'), { recursive: true }).filter((file) => /\.(?!dart$)\w+$/.test(file)).map((file) => join('lib', file));
  const read = [...named, ...['pubspec.yaml', 'l10n.yaml', ...others, ...assets, ...new Set(folders)].map((file) => join(root, file))];
  const old = read.every((file) => dated(file) <= begun) && lockedAt(root) <= Math.max(begun, locked);
  const same = old && nativeChange(root, 'ios') <= begun && ['ios', 'hook'].every((folder) => newest(join(root, folder)) <= builtAt);
  return same && ownCodeAlone(root) ? { ...build, begun, builtAt, locked } : null;
}
