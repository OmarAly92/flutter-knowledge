import { spawnSync } from 'node:child_process';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { configFile, pathInside, readRecord, sdkVersions } from './project.mjs';

const BUDGETS = { 'core/widgets': 1000, core: 1200, feature: 1500 };
const OTHER_BUDGET = 500;
const MAX_EXTRA = 220;
const MAX_PACKAGES = 900;
const MOST_CHANGED = 14;
const RECENT = 6 * 60 * 60000;
const SKIPPED = new Set(['build', 'node_modules', 'Pods', 'goldens', 'failures']);
const EXTRAS = ['test', 'integration_test', 'assets', 'docs', 'design'];
const BUILT_IN = new Set(['navigator', 'manual', 'none', 'null', 'flutter_test']);
const GENERATED = /\.\w+\.dart$/;
const MOVE = fileURLToPath(new URL('../skills/flutter-init/scripts/project_folder.py', import.meta.url));
const OLDER = ['flutter-knowledge.yaml', ...['verification.md', 'verification', 'theme-mapping.md', 'evidence', 'source-cache'].map((name) => `docs/design/${name}`)];
const HTML = 'One command of `html-to-widget` reads the HTML in design/ and prints its layout, so run it before you open a page.';

function read(...path) {
  try {
    return readFileSync(join(...path), 'utf8');
  } catch {
    return '';
  }
}

function block(yaml, name) {
  const [, body = ''] = new RegExp(`^${name}:[ \\t]*\\r?\\n((?:[ \\t#].*(?:\\r?\\n|$)|\\r?\\n)*)`, 'm').exec(yaml) ?? [];
  return [...body.matchAll(/^ {2}([\w.-]+):[ \t]*([^\s#]*)/gm)].map(([, key, value]) => [key, value]);
}

function versions(root) {
  const { flutter, dart } = sdkVersions(root);
  return flutter ? `Flutter ${flutter}, Dart ${dart}` : '';
}

function entries(...folder) {
  try {
    return readdirSync(join(...folder), { withFileTypes: true }).filter(({ name }) => !name.startsWith('.') && !SKIPPED.has(name));
  } catch {
    return [];
  }
}

function joined(parts) {
  return parts.length === 1 ? parts[0] : `{${parts.join(',')}}`;
}

function inside(folder, depth, left = '') {
  return entries(folder)
    .flatMap((entry) => {
      if (!entry.isDirectory()) return entry.name.endsWith('.dart') && !GENERATED.test(entry.name) ? [entry.name.slice(0, -5)] : [];
      if (entry.name === left) return [];
      const parts = depth > 0 ? inside(join(folder, entry.name), depth - 1) : [];
      return [`${entry.name}/${parts.length > 0 ? joined(parts) : ''}`];
    })
    .sort();
}

function cut(line, most) {
  return line.length <= most ? line : `${line.slice(0, line.lastIndexOf(',', most))}, …`;
}

function folderLine(root, path, left) {
  const budget = BUDGETS[path] ?? OTHER_BUDGET;
  let line = '';
  for (let depth = 8; depth >= 0; depth -= 1) {
    const parts = inside(join(root, 'lib', path), depth, left);
    line = parts.length > 0 ? `lib/${path}/${joined(parts)}` : '';
    if (line.length <= budget) return line;
  }
  return cut(line, budget);
}

function sourceLines(root) {
  const folders = entries(root, 'lib').filter((entry) => entry.isDirectory()).map(({ name }) => name);
  const files = entries(root, 'lib').filter(({ name }) => name.endsWith('.dart') && !GENERATED.test(name)).map(({ name }) => name.slice(0, -5));
  const core = folders.includes('core') ? [folderLine(root, 'core', 'widgets'), folderLine(root, 'core/widgets')] : [];
  return [...(files.length > 0 ? [`lib/${joined(files)}`] : []), ...core, ...folders.filter((name) => name !== 'core').map((name) => folderLine(root, name))].filter(Boolean);
}

function extraLine(root, folder) {
  const found = entries(root, folder).map(({ name }) => {
    const files = entries(root, folder, name).map((entry) => entry.name);
    if (name === 'translations') return `translations/${joined(files)}`;
    return files.length > 0 ? `${name}/ (${files.length})` : name;
  });
  return found.length > 0 ? [cut(`${folder}/: ${found.join(', ')}`, MAX_EXTRA)] : [];
}

function packageLines(root, pubspec) {
  const locked = read(root, 'pubspec.lock');
  const known = new Map([...locked.matchAll(/^ {2}([\w.-]+):\r?\n(?: {4}.*\r?\n)*? {4}version: "([^"]+)"/gm)].map(([, name, version]) => [name, version]));
  const declared = ['dependencies', 'dev_dependencies'].flatMap((name) => block(pubspec, name).map(([item]) => item)).filter((name) => name !== 'flutter' && name !== 'flutter_test');
  const named = (name) => (known.has(name) ? `${name} ${known.get(name)}` : name);
  const config = configFile(root);
  const chosen = block(read(root, config.name), 'packages');
  const stack = chosen.map(([kind, name]) => `${kind}: ${declared.includes(name) ? named(name) : BUILT_IN.has(name) ? name : `${name} (not in pubspec.yaml)`}`);
  const others = declared.filter((name) => !chosen.some(([, item]) => item === name)).map(named);
  return [
    stack.length > 0 ? `${config.name}: ${stack.join(', ')}` : `${config.name} ${config.exists ? 'names no packages' : 'does not exist'} yet.`,
    ...(others.length > 0 ? [cut(`${stack.length > 0 ? 'Other packages' : 'Packages'}: ${others.join(', ')}`, MAX_PACKAGES)] : []),
  ];
}

export function projectSnapshot(root, from = root) {
  const place = pathInside(from, root);
  const pubspec = read(root, 'pubspec.yaml');
  const field = (name) => new RegExp(`^${name}:\\s*["']?([^"'\\s]+)`, 'm').exec(pubspec)?.[1] ?? '';
  const lines = [
    [`${field('name')} ${field('version')}`.trim(), versions(root)].filter(Boolean).join(', '),
    ...packageLines(root, pubspec),
    ...sourceLines(root),
    ...EXTRAS.flatMap((folder) => extraLine(root, folder)),
    ...(entries(root, 'design').some(({ name }) => /\.html?$/i.test(name)) ? [HTML] : []),
  ];
  return [
    `The project${place ? ` in \`${place}/\`` : ''} when this session started, so there is no need to list its files or to read \`pubspec.yaml\` and \`${configFile(root).name}\`. ${place ? 'Its paths, also those the tools give, start in that folder. ' : ''}\`{a,b}\` are Dart files side by side:`,
    ...lines.map((line) => `- ${line}`),
  ].join('\n');
}

function git(root, ...args) {
  const { status, stdout } = spawnSync('git', ['-c', 'core.quotePath=false', '-C', root, ...args], { encoding: 'utf8', timeout: 3000 });
  return status === 0 ? stdout : '';
}

export function ago(at) {
  const minutes = Math.round((Date.now() - at) / 60000);
  if (minutes < 1) return 'a moment ago';
  return minutes < 60 ? `${minutes} min ago` : `${Math.round(minutes / 60)} h ago`;
}

export function whereItStands(root) {
  const sizes = git(root, 'diff', '--numstat', '--relative', 'HEAD').split('\n').filter(Boolean).map((line) => line.split('\t')).map(([more, less, name]) => ({ name, more: Number(more) || 0, less: Number(less) || 0 }));
  const fresh = git(root, 'ls-files', '--others', '--exclude-standard').split('\n').filter(Boolean).map((name) => ({ name, isNew: true, more: Infinity }));
  const files = [...fresh, ...sizes].filter(({ name }) => !GENERATED.test(name) && /\.(?:dart|yaml|json|arb)$/.test(name)).sort((one, two) => two.more - one.more);
  const shown = files.slice(0, MOST_CHANGED).map(({ name, isNew, more, less }) => `${name} (${isNew ? 'new' : `+${more} -${less}`})`);
  const { at, isGood, said } = readRecord(root, 'tests');
  const { apps = [] } = readRecord(root, 'found');
  const lines = [
    files.length > 0 && `Changed since the last commit, ${files.length} files: ${shown.join(', ')}${files.length > shown.length ? ', …' : ''}`,
    at && Date.now() - at < RECENT && `The last \`run_tests\`, ${ago(at)}, ${isGood ? 'passed' : 'failed'}: ${said}`,
    apps.length > 0 && `The app was last seen on ${apps.map(({ device }) => device).join(' and ')}: \`drive_app\` goes on there.`,
  ].filter(Boolean);
  return lines.length > 0 ? ['Where the work stands now, from the files and the tools and not from the summary:', ...lines.map((line) => `- ${line}`)].join('\n') : '';
}

export function olderLayout(root) {
  const found = OLDER.filter((name) => existsSync(join(root, name))).map((name) => `\`${name}\``);
  if (found.length === 0) return '';
  const one = found.length === 1;
  return (
    `This project still has ${one ? 'a file' : 'files'} of the plugin in ${one ? 'its older place' : 'their older places'}, ${found.join(', ')}, which now ${one ? 'belongs' : 'belong'} in \`.flutter-knowledge/\`. ` +
    `When the task changes the app, begin with \`python3 "${MOVE}" --project "${root}"\`. It moves ${one ? 'it' : 'them'} and corrects the paths to ${one ? 'it' : 'them'}; name the move in one line of your answer. For a question, a plan or a review leave everything where it is.`
  );
}
