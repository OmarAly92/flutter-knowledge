import { execFile } from 'node:child_process';
import { createHash, randomUUID } from 'node:crypto';
import { constants, copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, renameSync, rmSync, statSync, utimesSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { flutterCall, isRunning, mainCheckout, packageConfig, packageName, packagesOf, readRecord, readText, writeRecord } from './project.mjs';
import { compileAlone } from './test-compiler.mjs';

const STORE = join(tmpdir(), 'flutter-knowledge-builds-2');
const OLD_STORES = ['flutter-knowledge-builds', 'flutter-knowledge-builds-1'];
const MOST_BUILDS = 5;
const LEFT_OVER = 60 * 60000;
const NAMED = 3;
const CODE = 'kernel_blob.bin';
const WAITING = 'waiting';
const KERNEL = 0x90abcdef;
const USED_BY = /^\.using (\d+) (.+)$/;
const OPENS_FOR = 10 * 60000;
const [AS_IT_IS, OF_A_PACKAGE, TRANSFORMS] = [/^[\w./@~-]+$/, /^(?:\.\.|packages)\//, /^\s+(?:-\s+)?transformers\s*:/m];
const ARGUMENTS = 'the arguments';
const PROCESSOR = 'the processor of the device';
const BUILT = {
  ios: { folder: 'build/ios/iphonesimulator', form: /\.app$/, file: 'Runner.app', dated: 'Info.plist', assets: 'Frameworks/App.framework/flutter_assets' },
  android: { folder: 'build/app/outputs/flutter-apk', form: /-debug\.apk$/, file: 'app.apk', dated: '' },
};
const ANDROID_ASSETS = 'build/app/intermediates/flutter';
const ANDROID_OUTPUTS = 'build/app/outputs/apk';
const FOLDERS = { ios: ['ios', 'darwin'], android: ['android'] };
const NOT_SOURCE = /^(?:\..*|Pods|ephemeral|xcuserdata|fastlane|build|node_modules|\w+Tests|Generated\.xcconfig|flutter_export_environment\.sh|GeneratedPluginRegistrant\.\w+|Flutter\.podspec|local\.properties|gradlew(?:\.bat)?|gradle-wrapper\.jar|.*\.(?:md|iml))$/;
const NOT_NATIVE = new Set(['android', 'ios', 'darwin', 'macos', 'linux', 'windows', 'web', 'lib', 'example', 'test', 'integration_test', 'test_driver', 'doc', 'docs']);
const WRITTEN = /\.(?:xcworkspace|xcodeproj)\/|(?:^|\/)(?:Podfile(?:\.lock)?|Package\.resolved|AppFrameworkInfo\.plist|[\w-]+\.(?:xcconfig|gradle(?:\.kts)?)|gradle(?:-wrapper)?\.properties)$/;
const NATIVE_CODE = /\.(?:c|cc|cpp|cxx|h|hh|hpp|m|mm|swift|rs|podspec)$|(?:^|[\\/])(?:Cargo\.(?:toml|lock)|CMakeLists\.txt)$/;
const ONLY_BUILT_IN = /\.(?:ttf|otf|ttc|frag)$/i;
const RESOLVED = /(?:^|\/)(?:Podfile\.lock|Package\.resolved)$/;
const STAMPED = /\.(?:plist|xcconfig|pbxproj|properties|json)$/;
const ARCHITECTURES = ['ios/Flutter/Generated.xcconfig', 'ios/Runner.xcodeproj/project.pbxproj', 'ios/Podfile'];
const WITHOUT_ARM = /EXCLUDED_ARCHS[^\n]*?(?:\([^)]*)?\barm64\b/;
const ONLY_FOR_RELEASE = /(?:^|\/)key\.properties$|\.(?:jks|keystore)$/;
const hashes = new Map();
const bundling = new Map();

const timeOf = (...path) => statSync(join(...path), { throwIfNoEntry: false })?.mtimeMs ?? 0;
export const digest = (content) => createHash('sha256').update(content).digest('base64url').slice(0, 22);
const slashed = (path) => path.split(sep).join('/');

function filesIn(folder, options) {
  try {
    return readdirSync(folder, options);
  } catch {
    return [];
  }
}

function sources(folder, isWanted = () => true) {
  return filesIn(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    if (NOT_SOURCE.test(entry.name) || existsSync(join(path, 'pubspec.yaml'))) return [];
    return entry.isDirectory() ? sources(path, isWanted) : entry.isFile() && isWanted(path) ? [path] : [];
  });
}

export function filesUnder(folder) {
  return filesIn(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    if (entry.name.startsWith('.')) return [];
    return entry.isDirectory() ? filesUnder(path) : entry.isFile() ? [path] : [];
  });
}

export function ownFolders(root) {
  return [resolve(root), ...packagesOf(root).filter(({ isOwn }) => isOwn).map(({ folder }) => folder)];
}

export function hashOf(file) {
  const { mtimeMs, ctimeMs, size } = statSync(file, { throwIfNoEntry: false }) ?? {};
  if (size === undefined) return undefined;
  const stamp = `${mtimeMs} ${ctimeMs} ${size}`;
  if (hashes.get(file)?.stamp !== stamp) hashes.set(file, { stamp, hash: contentOf(file) ?? stamp });
  return hashes.get(file).hash;
}

function contentOf(file) {
  try {
    return digest(readFileSync(file));
  } catch {
    return undefined;
  }
}

function hashed(root, files) {
  return Object.fromEntries(files.map((file) => [slashed(relative(root, file)), hashOf(file)]));
}

function pluginsOf(root, platform) {
  try {
    const listed = JSON.parse(readFileSync(join(root, '.flutter-plugins-dependencies'), 'utf8')).plugins[platform];
    return listed.filter(({ native_build: built }) => built !== false);
  } catch {
    return [];
  }
}

function described(folder, keys) {
  const text = readText(folder, 'pubspec.yaml').replace(/^\s*(?:#.*)?\r?\n/gm, '');
  return text.split(/^(?=\S)/m).filter((block) => keys.test(block)).join('');
}

function listedAssets(folder) {
  return [...described(folder, /^flutter:/).matchAll(/^\s*-\s+(?:path:\s*)?["']?([^"'\s]+)["']?\s*$/gm)].map(([, path]) => path);
}

function isBundled(folder) {
  if (!bundling.has(folder)) bundling.set(folder, /^\s+(?:assets|fonts|shaders):/m.test(described(folder, /^flutter:/)) || existsSync(join(folder, 'hook')));
  return bundling.get(folder);
}

function usedIn(files) {
  const settings = files.filter((file) => /\.(?:xcconfig|pbxproj)$/.test(file)).map((file) => ({ file, text: readText(file) }));
  const isNamed = (file) => settings.some((other) => other.file !== file && other.text.includes(basename(file)));
  return files.filter((file) => !file.endsWith('.xcconfig') || isNamed(file));
}

function builtIn(folder, platform) {
  const native = usedIn(FOLDERS[platform].flatMap((name) => sources(join(folder, name))));
  const isHooked = existsSync(join(folder, 'hook'));
  const assets = listedAssets(folder).map((path) => resolve(folder, path));
  const isAsset = (file) => assets.some((asset) => file === asset || file.startsWith(`${asset}${sep}`));
  const others = filesIn(folder, { withFileTypes: true }).filter((entry) => entry.isDirectory() && !NOT_NATIVE.has(entry.name) && !NOT_SOURCE.test(entry.name));
  return [...native, ...others.flatMap(({ name }) => sources(join(folder, name), (file) => NATIVE_CODE.test(file) || (isHooked && !isAsset(file))))];
}

export function nativeInputs(root, platform) {
  if (!FOLDERS[platform]) return {};
  const packages = packagesOf(root);
  const plugins = pluginsOf(root, platform).map(({ name }) => [`package ${name}`, packages.find((item) => item.name === name)?.version ?? '']);
  return Object.assign(Object.fromEntries(plugins), ...ownFolders(root).map((folder) => hashed(root, builtIn(folder, platform))));
}

export function engineOf(root) {
  try {
    return readFileSync(join(fileURLToPath(packageConfig(root).flutterRoot), 'bin/cache/engine.stamp'), 'utf8').trim();
  } catch {
    return '';
  }
}

function isFile(file) {
  return statSync(file, { throwIfNoEntry: false })?.isFile() === true;
}

function filesNamedIn(root, args) {
  return args.map((arg) => resolve(root, arg.replace(/^--[\w-]+=/, ''))).filter((file) => !file.endsWith('.dart') && isFile(file));
}

export const isStored = ({ simulator, platform }) => simulator === true || platform === 'android';

export function bundleInputs(root, args, { processor } = {}) {
  const packages = packagesOf(root);
  return {
    ...(processor && { [PROCESSOR]: processor }),
    'the version of Flutter': engineOf(root),
    [ARGUMENTS]: digest(args.join('\n')),
    'pubspec.yaml': digest(ownFolders(root).map((folder) => described(folder, /^(?:name|version|flutter|hooks):/)).join('\n')),
    ...hashed(root, filesNamedIn(root, args)),
    ...Object.fromEntries(packages.filter(({ isOwn, folder }) => !isOwn && folder !== resolve(root) && isBundled(folder)).map(({ name, version }) => [`package ${name}`, version])),
  };
}

export function codeOf(root) {
  const files = ownFolders(root).flatMap((folder) => [join(folder, 'l10n.yaml'), ...filesUnder(join(folder, 'lib')).filter((file) => /\.(?:dart|arb)$/.test(file))]);
  const flutter = packageConfig(root)?.flutterRoot;
  const framework = flutter && hashOf(join(fileURLToPath(flutter), 'bin/cache/flutter.version.json'));
  return digest(JSON.stringify([framework, packagesOf(root).map(({ version }) => version), hashed(root, files)]));
}

export function stampsOf(root) {
  const isWanted = ({ name }) => name === 'lib' || !(NOT_NATIVE.has(name) || NOT_SOURCE.test(name));
  const files = ownFolders(root).flatMap((folder) =>
    filesIn(folder, { withFileTypes: true }).flatMap((entry) => {
      const path = join(folder, entry.name);
      return entry.isDirectory() ? (isWanted(entry) ? filesUnder(path).filter((file) => !file.endsWith('.dart')) : []) : [path];
    }),
  );
  return Object.fromEntries(files.map((file) => [slashed(relative(root, file)), stampOf(file)]));
}

function stampOf(file) {
  const { ino, mtimeMs, size } = statSync(file, { throwIfNoEntry: false }) ?? {};
  return `${ino} ${mtimeMs} ${size}`;
}

function decoded(place) {
  try {
    return decodeURIComponent(place);
  } catch {
    return place;
  }
}

function bundledIn(root, folder) {
  const packages = new Map(packagesOf(root).filter(({ isOwn }) => isOwn).map(({ name, folder: own }) => [name, own]));
  const places = filesIn(folder, { recursive: true }).flatMap((path) => {
    const place = decoded(slashed(path));
    const [, name, inside] = /^packages\/([^/]+)\/(.+)$/.exec(place) ?? [];
    if (!name) return [join(root, place)];
    return packages.has(name) ? [join(packages.get(name), inside), join(packages.get(name), 'lib', inside)] : [];
  });
  return places.filter(isFile);
}

function assetFolders(root, files) {
  const listed = ownFolders(root).flatMap((folder) => [
    join(folder, 'assets'),
    ...listedAssets(folder).filter((path) => path.endsWith('/')).map((path) => join(folder, path)),
  ]);
  const found = [...new Set([...listed, ...files.map((file) => dirname(file))])].map((folder) => slashed(relative(root, folder)));
  return found.filter((folder) => folder !== '');
}

function filesInFolders(root, folders) {
  return [...new Set(folders.flatMap((folder) => filesUnder(join(root, folder))))].map((file) => slashed(relative(root, file)));
}

export function filesOfBuild(root) {
  return new Promise((done) => {
    execFile('git', ['ls-files', '--modified', '--others', '--exclude-standard', '--', 'ios', 'android', 'macos'], { cwd: root, timeout: 10000 }, (_, listed) =>
      done((listed ?? '').split('\n').filter((file) => WRITTEN.test(file))),
    );
  });
}

export async function leftOut(root, args, platform) {
  const main = mainCheckout(root);
  if (main === root) return null;
  const given = filesNamedIn(main, args).map((file) => slashed(relative(main, file)));
  const native = Object.keys(nativeInputs(main, platform)).filter((file) => !RESOLVED.test(file) && !ONLY_FOR_RELEASE.test(file));
  const missing = [...given, ...listedAssets(main), ...native].filter((file) => isFile(join(main, file)) && !existsSync(join(root, file)));
  if (missing.length === 0) return null;
  const files = await new Promise((done) => {
    execFile('git', ['-c', 'core.quotePath=false', 'check-ignore', '--', ...missing], { cwd: root, timeout: 10000 }, (_, ignored) => done((ignored ?? '').split('\n').filter(Boolean)));
  });
  return files.length > 0 ? { main, files } : null;
}

export function differences(now, before, after = before) {
  const names = new Set([now, before, after].flatMap((inputs) => Object.keys(inputs)));
  const isUnresolved = (name) => now[name] === undefined && RESOLVED.test(name);
  return [...names].filter((name) => now[name] !== before[name] && now[name] !== after[name] && !isUnresolved(name));
}

const only = (inputs, isWanted) => Object.fromEntries(Object.entries(inputs).filter(([name]) => isWanted(name)));

export function preparedInputs(before, now) {
  return { ...only(now, (name) => !WRITTEN.test(name)), ...only(before, (name) => WRITTEN.test(name)) };
}

export function afterBuild(root, { native, after, prepared }, now) {
  const resolved = { ...after, ...only(now, (name) => RESOLVED.test(name)) };
  if (!prepared) return resolved;
  const { names: before = [] } = readRecord(root, 'stamped');
  const names = differences(now, native, resolved).filter((name) => STAMPED.test(name));
  writeRecord(root, { names }, 'stamped');
  return { ...resolved, ...only(now, (name) => names.includes(name) && before.includes(name)) };
}

export function changedByBuild(before, prepared, after) {
  return after.filter((file) => !before.includes(file) && (prepared.includes(file) || RESOLVED.test(file)));
}

export function named(inputs) {
  const more = inputs.length > NAMED ? ` and ${inputs.length - NAMED} more` : '';
  return `${inputs.slice(0, NAMED).map((name) => (/^(?:the|package) /.test(name) ? name : `\`${name}\``)).join(', ')}${more}`;
}

function isResolved(root) {
  const config = timeOf(root, '.dart_tool/package_config.json') || timeOf(root, '.dart_tool/pub/workspace_ref.json');
  return config > 0 && ['pubspec.yaml', 'pubspec.lock'].every((file) => timeOf(root, file) <= config);
}

export function onlyForThisMac(root) {
  const needsBoth = readRecord(root, 'architectures').both || ARCHITECTURES.some((file) => WITHOUT_ARM.test(readText(root, file)));
  return process.arch === 'arm64' && !needsBoth ? { FLUTTER_XCODE_ONLY_ACTIVE_ARCH: 'YES' } : null;
}

export function needsBothArchitectures(root) {
  writeRecord(root, { both: true }, 'architectures');
}

export function resolvePackages(root) {
  if (isResolved(root)) return undefined;
  const [command, args, options] = flutterCall(root, ['pub', 'get']);
  return new Promise((done) => {
    execFile(command, args, { ...options, timeout: 180000 }, done);
  });
}

function copied(from, to) {
  return new Promise((done) => {
    execFile('cp', ['-cR', from, to], (error) => (error ? execFile('cp', ['-R', from, to], (failed) => done(!failed)) : done(true)));
  });
}

function storedBuilds() {
  const builds = filesIn(STORE).flatMap((id) => {
    try {
      const folder = join(STORE, id);
      const build = JSON.parse(readFileSync(join(folder, 'build.json'), 'utf8'));
      return [{ ...build, folder, app: join(folder, BUILT[build.platform].file), used: timeOf(folder, 'build.json') }];
    } catch {
      return [];
    }
  });
  return builds.sort((one, other) => other.used - one.used);
}

function newest(folder, isWanted, dated = '') {
  const paths = filesIn(folder, { recursive: !dated }).filter(isWanted).map((name) => join(folder, name));
  return paths.sort((one, other) => timeOf(other, dated) - timeOf(one, dated))[0];
}

function idOf(root) {
  try {
    return JSON.parse(readFileSync(newest(join(root, ANDROID_OUTPUTS), (path) => path.endsWith('output-metadata.json')), 'utf8')).applicationId;
  } catch {
    return undefined;
  }
}

export async function storeBuild(root, { native, after, bundle, code, stamps, device: { platform } }) {
  const { folder: built, form, dated, file: kept, assets: inside } = BUILT[platform];
  const app = newest(join(root, built), (name) => form.test(name), dated);
  if (!app || differences(nativeInputs(root, platform), native, after).length > 0) return;
  const bundled = bundledIn(root, inside ? join(app, inside) : newest(join(root, ANDROID_ASSETS), (path) => basename(path) === 'flutter_assets'));
  const folders = assetFolders(root, bundled);
  const assets = Object.fromEntries(Object.entries(hashed(root, bundled)).map(([file, hash]) => [file, stamps[file] === stampOf(join(root, file)) ? hash : '']));
  const others = filesInFolders(root, folders).filter((file) => !(file in assets) && file in stamps);
  const build = { platform, name: packageName(root), id: platform === 'android' ? idOf(root) : undefined, root: digest(resolve(root)), place: resolve(root), native, after, bundle, code: code === codeOf(root) ? code : '', assets, folders, others };
  const [making, folder] = [join(STORE, `.${randomUUID()}`), join(STORE, digest(JSON.stringify([native, bundle])))];
  mkdirSync(making, { recursive: true, mode: 0o700 });
  if (existsSync(`${app}.sha1`)) await copied(`${app}.sha1`, join(making, `${kept}.sha1`));
  if ((await copied(app, join(making, kept))) && !isInUse(folder)) {
    writeFileSync(join(making, 'build.json'), JSON.stringify(build), { mode: 0o600 });
    rmSync(folder, { recursive: true, force: true });
    renameSync(making, folder);
  }
  rmSync(making, { recursive: true, force: true });
  const unfinished = filesIn(STORE).filter((id) => id.startsWith('.') && Date.now() - timeOf(STORE, id) > LEFT_OVER);
  for (const old of [...unfinished.map((id) => join(STORE, id)), ...storedBuilds().slice(MOST_BUILDS).map(({ folder: last }) => last), ...OLD_STORES.map((name) => join(tmpdir(), name))]) rmSync(old, { recursive: true, force: true });
}

const isInUse = (folder) => filesIn(folder).some((name) => {
  const [, pid, device] = USED_BY.exec(name) ?? [];
  return device && isRunning(Number(pid)) && Date.now() - timeOf(folder, name) < OPENS_FOR;
});

export function openFrom({ folder }, device) {
  const mark = join(folder, `.using ${process.pid} ${device}`);
  try {
    writeFileSync(mark, '');
  } catch {}
  return () => rmSync(mark, { force: true });
}

export const codeIn = (app) => join(app, BUILT.ios.assets, CODE);

export function putInto(app, root, code, assets) {
  const inside = dirname(codeIn(app));
  const isPlain = (file) => AS_IT_IS.test(file) && !OF_A_PACKAGE.test(file);
  if (!existsSync(codeIn(app)) || !assets.every(isPlain) || (assets.length > 0 && TRANSFORMS.test(readText(root, 'pubspec.yaml')))) return false;
  for (const [from, to] of [...assets.map((file) => [join(root, file), file]), [code, CODE]]) {
    const place = join(inside, to);
    mkdirSync(dirname(place), { recursive: true });
    copyFileSync(from, `${place}.new`, constants.COPYFILE_FICLONE);
    renameSync(`${place}.new`, place);
  }
  return true;
}

async function codeOfNothing(root) {
  const ready = join(STORE, `nothing-${digest(engineOf(root))}.dill`);
  if (existsSync(ready)) return ready;
  const making = join(STORE, `.${randomUUID()}`);
  mkdirSync(making, { recursive: true, mode: 0o700 });
  const [source, output] = [join(making, 'nothing.dart'), join(making, 'nothing.dill')];
  writeFileSync(source, 'void main() {}\n');
  const isMade = await compileAlone(join(fileURLToPath(packageConfig(root).flutterRoot), 'bin/cache'), source, output);
  if (isMade) renameSync(output, ready);
  rmSync(making, { recursive: true, force: true });
  return isMade ? ready : undefined;
}

export async function waitingApp(root, { platform, folder, app }) {
  const waiting = join(folder, WAITING);
  if (platform !== 'ios') return undefined;
  if (existsSync(waiting)) return join(waiting, BUILT.ios.file);
  const code = await codeOfNothing(root);
  const making = join(STORE, `.${randomUUID()}`);
  mkdirSync(making, { recursive: true, mode: 0o700 });
  const copy = join(making, BUILT.ios.file);
  const isMade = code && (await copied(app, copy)) && putInto(copy, root, code, []);
  if (isMade && !existsSync(waiting)) renameSync(making, waiting);
  rmSync(making, { recursive: true, force: true });
  return isMade ? join(waiting, BUILT.ios.file) : undefined;
}

export async function renewBuild(root, { folder, app, platform, changed, isCurrent, used, ...build }, code, current) {
  const isAnothers = build.root !== digest(resolve(root)) && existsSync(build.place ?? '');
  const isNewAsset = changed.some((file) => !(file in build.assets));
  if (platform !== 'ios' || isAnothers || isNewAsset) return;
  const making = join(STORE, `.${randomUUID()}`);
  mkdirSync(making, { recursive: true, mode: 0o700 });
  const copy = join(making, BUILT.ios.file);
  const hashesNow = hashed(root, changed.map((file) => join(root, file)));
  if ((await copied(app, copy)) && putInto(copy, root, code, changed) && current === codeOf(root) && JSON.stringify(hashesNow) === JSON.stringify(hashed(root, changed.map((file) => join(root, file)))) && !isInUse(folder)) {
    const others = build.others.filter((file) => !changed.includes(file));
    writeFileSync(join(making, 'build.json'), JSON.stringify({ ...build, platform, root: digest(resolve(root)), place: resolve(root), code: current, assets: { ...build.assets, ...hashesNow }, others }), { mode: 0o600 });
    rmSync(folder, { recursive: true, force: true });
    renameSync(making, folder);
  }
  rmSync(making, { recursive: true, force: true });
}

export function findBuild(root, args, device) {
  const { platform } = device;
  const [native, bundle, name] = [nativeInputs(root, platform), bundleInputs(root, args, device), packageName(root)];
  const reasons = [];
  for (const build of storedBuilds().filter((item) => item.name === name && item.platform === platform)) {
    const known = new Set([...Object.keys(build.assets), ...build.others]);
    const changed = [
      ...Object.keys(build.assets).filter((file) => hashOf(join(root, file)) !== build.assets[file]),
      ...filesInFolders(root, build.folders).filter((file) => !known.has(file)),
    ];
    const builtOnly = changed.filter((file) => ONLY_BUILT_IN.test(file) || !existsSync(join(root, file)));
    const given = differences(bundle, build.bundle);
    const others = [...differences(native, build.native, build.after), ...(given.includes(ARGUMENTS) ? [ARGUMENTS] : given), ...builtOnly];
    if (others.length === 0) return { build: { ...build, changed, isCurrent: changed.length === 0 && build.root === digest(resolve(root)) && build.code === codeOf(root) } };
    reasons.push(others);
  }
  return { reasons: reasons.sort((one, other) => one.length - other.length)[0] ?? [] };
}

function isOf(file, target) {
  const kernel = readFileSync(file);
  return kernel.length < 4 || kernel.readUInt32BE(0) !== KERNEL || kernel.includes(`/${basename(target)}`);
}

export function compiledSince(root, start, target) {
  const fresh = filesIn(join(root, 'build')).filter((name) => /cache\.dill(?:\.track\.dill)?$/.test(name) && timeOf(join(root, 'build', name)) >= start);
  const isOne = new Set(fresh.map((name) => name.replace(/\.track\.dill$/, ''))).size === 1;
  const [newest] = isOne ? fresh.map((name) => join(root, 'build', name)).sort((one, other) => timeOf(other) - timeOf(one)) : [];
  return newest && isOf(newest, target) ? newest : undefined;
}

export function useBuild({ folder }) {
  const now = new Date();
  utimesSync(join(folder, 'build.json'), now, now);
}

export function dropBuild({ folder }) {
  rmSync(folder, { recursive: true, force: true });
}

export function dateAnew(root, files) {
  const now = new Date();
  for (const file of new Set(files.flatMap((name) => [name, dirname(name)]))) if (existsSync(join(root, file))) utimesSync(join(root, file), now, now);
}
