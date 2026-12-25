import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { homedir } from 'node:os';
import { join, posix, relative, resolve, sep } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { TYPE, declaredNames, functionSource, headerOf, memberSource, outline } from './dart-source.mjs';
import { WINDOWS, dartCommand, folderAbove, packageConfig, pathInside } from './project.mjs';
import { run } from './source-check.mjs';

const SEVERAL = /^\s*[\w$./:@-]+(?:\s*,\s*[\w$./:@-]+)+\s*$/;
const FILE = /^(.+\.(\w+)|LICENSE)(?::(\d+)(?:-(\d+))?)?$/;
const FILE_TYPES = /^(?:dart|md|ya?ml|json|txt|xml|gradle|kts?|java|swift|mm?|h|podspec|plist|html)$/;
const LIMIT = 6000;
const TOTAL = 12000;
const MANY_FILES = 400;
const PUB_DEV = (process.env.PUB_HOSTED_URL || 'https://pub.dev').replace(/\/$/, '');
const MAX_FOUND = 8;
const fetched = new Set();

function filesIn(folder, part, extension) {
  const start = join(folder, part);
  if (!existsSync(start)) return [];
  return readdirSync(start, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile() && entry.name.endsWith(extension))
    .map((entry) => relative(folder, join(entry.parentPath ?? entry.path, entry.name)).split(sep).join('/'))
    .sort((a, b) => a.length - b.length);
}

function load(folder, paths) {
  return paths.filter((path) => existsSync(join(folder, path))).map((path) => ({ path, source: readFileSync(join(folder, path), 'utf8') }));
}

function compareVersions(a, b) {
  const [left, right] = [a, b].map((version) => /^([\d.]+)(-[^+]*)?(.*)$/.exec(version));
  const order = (x = '', y = '') => x.localeCompare(y, 'en', { numeric: true });
  return order(left[1], right[1]) || Boolean(right[2]) - Boolean(left[2]) || order(left[2], right[2]) || order(left[3], right[3]);
}

function allows(asked, version) {
  const below = (bound) => compareVersions(version, bound.includes('-') ? bound : `${bound}-0`) < 0;
  return [...asked.matchAll(/(\^|[<>]=?)?\s*(\d+\.\d+\.\d+[\w.+-]*)/g)].every(([, sign, bound]) => {
    const order = compareVersions(version, bound);
    const [major, minor] = bound.split('.').map(Number);
    if (sign === '^') return order >= 0 && below(major > 0 ? `${major + 1}.0.0` : `0.${minor + 1}.0`);
    if (sign === '<') return below(bound);
    return (order > 0 && sign?.startsWith('>')) || (order < 0 && sign === '<=') || (order === 0 && sign !== '>');
  });
}

function versionIn(folder, file, name) {
  if (!folder || !existsSync(join(folder, file))) return undefined;
  const entry = new RegExp(`^  ${name}:[ \\t]*(?:\\r?\\n(?:    .*\\r?\\n)*?    version:[ \\t]*)?["']?([^"'\\s#][^"'#\\r\\n]*)`, 'gm');
  return [...readFileSync(join(folder, file), 'utf8').matchAll(entry)].at(-1)?.[1].trim();
}

function cachedVersions(name) {
  const cache = process.env.PUB_CACHE || (WINDOWS ? join(process.env.LOCALAPPDATA ?? homedir(), 'Pub', 'Cache') : join(homedir(), '.pub-cache'));
  const hosted = join(cache, 'hosted', 'pub.dev');
  const versions = (existsSync(hosted) ? readdirSync(hosted) : [])
    .filter((copy) => copy.slice(0, copy.search(/-\d/)) === name)
    .map((copy) => copy.slice(name.length + 1))
    .sort((a, b) => b.includes('-') - a.includes('-') || compareVersions(a, b));
  return { versions, folderOf: (version) => join(hosted, `${name}-${version}`) };
}

async function pubDevPage(name) {
  try {
    return await (await fetch(`${PUB_DEV}/api/packages/${name}`, { signal: AbortSignal.timeout(5000) })).json();
  } catch {
    return {};
  }
}

async function fetchNewest(root, config, name) {
  const known = config?.packages.some((item) => item.name === name) || new RegExp(`^  ${name}:`, 'm').test(readFileSync(join(root, 'pubspec.yaml'), 'utf8'));
  if (known || fetched.has(name) || !/^[a-z_]\w*$/.test(name)) return;
  const { latest } = await pubDevPage(name);
  if (!latest) return;
  fetched.add(name);
  if (cachedVersions(name).versions.includes(latest.version)) return;
  await run(dartCommand(root), ['pub', 'cache', 'add', name, '--version', latest.version], root, { timeout: 40000 });
}

function packageFolder(root, config, name) {
  const entry = config?.packages.find((item) => item.name === name);
  if (entry) return { folder: resolve(fileURLToPath(new URL(entry.rootUri, pathToFileURL(config.file)))), note: '' };
  const { versions, folderOf } = cachedVersions(name);
  if (versions.length === 0) return null;
  const asked = versionIn(root, 'pubspec.yaml', name);
  const locked = versionIn(folderAbove(root, 'pubspec.lock'), 'pubspec.lock', name);
  const allowed = versions.filter((version) => !asked || allows(asked, version));
  const version = allowed.find((item) => item === locked) ?? allowed.at(-1) ?? versions.at(-1);
  const limit = !asked ? '' : allowed.length > 0 ? ` that ${asked} allows` : `, which ${asked} in pubspec.yaml does not allow`;
  const choice = version === locked ? 'the version in pubspec.lock' : `the newest in the pub cache${limit}`;
  const missing = asked || locked ? '`flutter pub get` has not fetched it yet' : 'not a dependency of this project yet';
  return { folder: folderOf(version), note: ` (${choice}; ${config ? missing : 'this project has not run `flutter pub get`'})` };
}

function needsOf(environment = {}) {
  return [['sdk', 'Dart'], ['flutter', 'Flutter']].flatMap(([key, label]) => (environment[key] ? [`${label} ${environment[key]}`] : [])).join(', ');
}

function pubspecIn(folder) {
  const [{ source: pubspec = '' } = {}] = load(folder, ['pubspec.yaml']);
  const field = (name) => {
    const [, value = ''] = new RegExp(`^${name}:[ \\t]*(?:[>|][+-]?(?=[ \\t]*\\r?\\n))?(.*(?:\\r?\\n[ \\t]+\\S.*)*)`, 'm').exec(pubspec) ?? [];
    return value.replace(/\s+/g, ' ').trim().replace(/^(["'])(.*?)\1.*$/, '$2');
  };
  const block = (name) => new RegExp(`^${name}:[ \\t]*\\r?\\n((?:(?:[ \\t]+.*)?\\r?\\n?)+?)(?=\\S|$(?![\\s\\S]))`, 'm').exec(pubspec)?.[1] ?? '';
  const environment = Object.fromEntries([...block('environment').matchAll(/^[ \t]+(\w+):[ \t]*["']?([^"'#\r\n]+)/gm)].map(([, key, version]) => [key, version.trim()]));
  const others = [...block('dependencies').matchAll(/^ {2}(\w+):[ \t]*["']?([^"'#\r\n]*)/gm)].filter(([, item]) => item !== 'flutter').map(([, item, version]) => `${item} ${version}`.trim());
  return { version: field('version').split(' ')[0], description: field('description'), needs: needsOf(environment), others };
}

function publicNames(name, library) {
  const files = new Map(library.map((file) => [file.path, file.source]));
  const scopes = new Map();
  const scopeOf = (path) => {
    if (scopes.has(path)) return scopes.get(path);
    const source = files.get(path) ?? '';
    const names = new Set(declaredNames(source));
    scopes.set(path, names);
    for (const [, uri, combinators] of source.matchAll(/^(?:export|part)\s+['"]([^'"]+)['"]([^;]*);/gm)) {
      const target = uri.startsWith(`package:${name}/`) ? `lib/${uri.slice(name.length + 9)}` : posix.join(posix.dirname(path), uri);
      const limits = [...combinators.matchAll(/\b(show|hide)\s+([\w$]+(?:\s*,\s*[\w$]+)*)/g)].map(([, kind, list]) => ({ show: kind === 'show', list: list.split(/\s*,\s*/) }));
      [...scopeOf(target)].filter((item) => limits.every(({ show, list }) => list.includes(item) === show)).forEach((item) => names.add(item));
    }
    return names;
  };
  return [...new Set(library.filter(({ path }) => /^lib\/[^/]+$/.test(path)).flatMap(({ path }) => [...scopeOf(path)]))];
}

function newestChange(folder) {
  const [{ source = '' } = {}] = load(folder, ['CHANGELOG.md']);
  const [, level, title, rest] = /^(#+)[ \t]*(.*\d+\.\d+.*)\n([\s\S]*)/m.exec(source) ?? [];
  if (!title) return '';
  const next = rest.search(new RegExp(`^#{1,${level.length}}[ \\t]`, 'm'));
  const body = (next < 0 ? rest : rest.slice(0, next)).replace(/\]\([^)]*\)/g, ']').replace(/\s+/g, ' ').trim();
  return `${title.replace(/[[\]]/g, '').trim()} ${body.length > 700 ? `${body.slice(0, 700)}…` : body}`;
}

function listed(names, length) {
  const shown = [];
  while (shown.length < names.length && shown.join(', ').length < length) shown.push(names[shown.length]);
  return `${shown.join(', ')}${shown.length < names.length ? ` and ${names.length - shown.length} more` : ''}`;
}

function otherVersions(name, { version, needs }) {
  const { versions, folderOf } = cachedVersions(name);
  const groups = [];
  for (const item of versions.filter((other) => other !== version).sort((a, b) => compareVersions(b, a)).slice(0, 6)) {
    const asked = pubspecIn(folderOf(item)).needs;
    if (groups.at(-1)?.needs === asked) groups.at(-1).items.push(item);
    else groups.push({ needs: asked, items: [item] });
  }
  return groups.map((group) => `${group.items.join(', ')} (${group.needs === needs ? 'same needs' : `needs ${group.needs}`})`).join('; ');
}

function overview(name, folder, config, library, added) {
  const pubspec = pubspecIn(folder);
  const others = otherVersions(name, pubspec);
  const project = [['Dart', config?.generatorVersion], ['Flutter', config?.flutterVersion]].flatMap(([label, own]) => (own ? [`${label} ${own}`] : []));
  const names = library.length > MANY_FILES ? [] : publicNames(name, library);
  const change = newestChange(folder);
  const example = filesIn(folder, 'example', '.dart').find((path) => path.endsWith('main.dart')) ?? filesIn(folder, 'example', '.dart')[0];
  const files = ['README.md', 'MIGRATION.md', 'CHANGELOG.md', example, `lib/${name}.dart`].filter((path) => path && existsSync(join(folder, path)));
  return [
    pubspec.description.slice(0, 300),
    [pubspec.needs && `Needs ${pubspec.needs}.`, project.length > 0 && `This project has ${project.join(', ')}.`].filter(Boolean).join(' '),
    !added && pubspec.others.length > 0 && `Brings ${pubspec.others.join(', ')}.`,
    others && `Also in the pub cache: ${others}.`,
    names.length > 0 ? `Declares ${listed(names, 1500)}.` : library.length > 0 && 'It declares too much to list: `find` a class or function by its name.',
    change && `Newest changes: ${change}`,
    files.length > 0 && `\`find\` also reads a file, such as ${files.join(', ').replace(/, ([^,]*)$/, ' or $1')}.`,
  ].filter(Boolean).join('\n');
}

function cut(text, rest) {
  if (text.length <= LIMIT) return text;
  const shown = text.slice(0, Math.max(text.lastIndexOf('\n', LIMIT), 0) || LIMIT);
  return `${shown}\n…cut here. ${rest(shown.split('\n').length)}`;
}

function pieceAt(path, { line, text }) {
  return cut(`${path}:${line}\n${text}`, (shown) => `Go on with ${path}:${line + shown - 1}.`);
}

function filePart(folder, library, find) {
  const [, path, type, from, to] = FILE.exec(find) ?? [];
  if (!path) return null;
  const inside = pathInside(folder, join(folder, path));
  const exists = inside && statSync(join(folder, inside), { throwIfNoEntry: false })?.isFile();
  const [match, another] = exists ? [inside] : library.map((file) => file.path).filter((file) => file.endsWith(`/${path}`));
  if (!match || another) {
    return FILE_TYPES.test(type) ? `It has no file ${path}. Its files under lib/ are ${listed(library.map((file) => file.path), 1500)}.` : null;
  }
  const lines = readFileSync(join(folder, match), 'utf8').trimEnd().split('\n');
  const start = Number(from ?? 1);
  const end = Math.min(Number(to ?? lines.length), lines.length);
  const range = from ? `:${start}-${end}` : '';
  return cut(`${match}${range}\n${lines.slice(start - 1, end).join('\n')}`, (shown) => `Go on with ${match}:${start + shown - 1}.`);
}

function linesWith(files, find) {
  return files.flatMap(({ path, source }) =>
    source.includes(find) ? source.split('\n').flatMap((text, index) => (text.includes(find) ? [`${path}:${index + 1} ${text.trim().slice(0, 160)}`] : [])) : [],
  );
}

function lookUp(folder, library, find) {
  const [name, member] = find.split('.');
  const word = /^[\w$]+$/.test(name) && `${name.replaceAll('$', '\\$')}(?![\\w$])`;
  const type = word && new RegExp(`^${TYPE}${word}`, 'm');
  const start = word && !member && new RegExp(`^[\\w@(].*(?<![\\w$])${word}`, 'm');
  let parent = '';
  let declared = '';
  for (const { path, source } of library) {
    if (!source.includes(name)) continue;
    const match = type && type.exec(source);
    if (match && member) {
      const pieces = memberSource(source, match.index, member);
      if (pieces.length > 0) return pieces.map((found) => pieceAt(path, found)).join('\n');
    } else if (match) {
      const line = source.slice(0, match.index).split('\n').length;
      return cut(`${path}:${line}\n${outline(source, match.index).filter(Boolean).join('\n')}`, () => `Ask for one member as ${name}.<member>.`);
    }
    if (match) {
      const line = source.slice(0, match.index).split('\n').length;
      parent ||= `${name} declares no ${member} itself. It may come from a supertype: ${path}:${line} ${headerOf(source, match.index)}`;
    }
    if (!declared && start && start.test(source)) {
      const [found] = functionSource(source, name);
      if (found) declared = pieceAt(path, found);
    }
  }
  if (parent || declared) return parent || declared;
  const guides = () => load(folder, ['README.md', 'MIGRATION.md', 'CHANGELOG.md', ...filesIn(folder, 'example', '.dart')]);
  const found = linesWith(library, find);
  const lines = found.length > 0 ? found : linesWith(guides(), find);
  if (lines.length === 0) return `Nothing in it contains "${find}".`;
  const more = lines.length > 30 ? [`…and ${lines.length - 30} more lines.`] : [];
  return [...lines.slice(0, 30), ...more].join('\n');
}

function titleOf(root, name, config, { folder, note }) {
  const sdk = config?.flutterRoot && pathInside(fileURLToPath(config.flutterRoot), folder);
  const version = sdk ? config.flutterVersion : pubspecIn(folder).version;
  const fetched = sdk || /[\\/](?:hosted|git)[\\/]/.test(folder);
  return `${name}${version ? ` ${version}` : ''}${note}${fetched ? '' : `, in ${folder}`}`;
}

export async function packageSource(root, name, find) {
  const config = packageConfig(root);
  await fetchNewest(root, config, name);
  const found = packageFolder(root, config, name);
  if (!found) return `Neither this project nor the pub cache has a package named ${name}, and pub.dev did not give one. One of your own can be read once \`flutter pub get\` has fetched it.`;
  const { folder } = found;
  const library = load(folder, filesIn(folder, 'lib', '.dart'));
  const title = titleOf(root, name, config, found);
  if (!find?.trim()) return `${title}\n${overview(name, folder, config, library, !found.note)}`;
  const wanted = SEVERAL.test(find) ? [...new Set(find.split(',').map((item) => item.trim()))] : [find.trim()];
  const answers = [];
  const left = [];
  for (const item of wanted) {
    const answer = filePart(folder, library, item) ?? lookUp(folder, library, item);
    if (answers.length > 0 && answers.join('').length + answer.length > TOTAL) left.push(item);
    else answers.push(answer);
  }
  if (left.length > 0) answers.push(`Too long to add here, so ask for these next: ${left.join(', ')}.`);
  return `${title}\n${answers.join('\n\n')}`;
}

async function releases(name) {
  const { latest, versions, isDiscontinued, replacedBy } = await pubDevPage(name);
  if (!latest) return [];
  const day = ({ published }) => published.slice(0, 10);
  const before = versions.filter(({ version }) => version !== latest.version && !version.includes('-')).at(-1);
  const needs = needsOf(latest.pubspec.environment);
  return [
    `released ${day(latest)}`,
    before && `before it ${before.version} on ${day(before)}`,
    needs && `needs ${needs}`,
    isDiscontinued && `discontinued${replacedBy ? `, replaced by ${replacedBy}` : ''}`,
  ];
}

export async function packageList(answer) {
  const found = answer.split('\n').flatMap((line) => {
    try {
      return [JSON.parse(line)];
    } catch {
      return [];
    }
  });
  return Promise.all(
    found.slice(0, MAX_FOUND).map(async ({ packageName, latestVersion, description, scores, publisher }) => {
      const known = scores ? [`${scores.likes} likes`, `${scores.downloadCount} downloads`, `${scores.pubPoints}/${scores.maxPubPoints} points`] : [];
      const facts = [...known, publisher?.replace('publisher:', ''), ...(await releases(packageName))].filter(Boolean);
      return `${packageName} ${latestVersion} (${facts.join(', ')}): ${(description ?? '').slice(0, 160)}`;
    }),
  );
}
