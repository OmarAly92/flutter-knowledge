import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { packageConfig, pathInside } from './project.mjs';

const BUDGETS = { 'core/widgets': 1000, core: 1200, feature: 1500 };
const OTHER_BUDGET = 500;
const MAX_EXTRA = 220;
const MAX_PACKAGES = 900;
const SKIPPED = new Set(['build', 'node_modules', 'Pods', 'goldens', 'failures']);
const EXTRAS = ['test', 'integration_test', 'assets', 'docs', 'design'];
const BUILT_IN = new Set(['navigator', 'manual', 'none', 'null', 'flutter_test']);
const GENERATED = /\.\w+\.dart$/;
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
  const sdk = packageConfig(root)?.flutterRoot;
  const { frameworkVersion, dartSdkVersion } = sdk ? JSON.parse(read(fileURLToPath(sdk), 'bin/cache/flutter.version.json') || '{}') : {};
  return frameworkVersion ? `Flutter ${frameworkVersion}, Dart ${dartSdkVersion.split(' ')[0]}` : '';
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
  const chosen = block(read(root, 'flutter-knowledge.yaml'), 'packages');
  const stack = chosen.map(([kind, name]) => `${kind}: ${declared.includes(name) ? named(name) : BUILT_IN.has(name) ? name : `${name} (not in pubspec.yaml)`}`);
  const others = declared.filter((name) => !chosen.some(([, item]) => item === name)).map(named);
  return [
    stack.length > 0 ? `flutter-knowledge.yaml: ${stack.join(', ')}` : 'flutter-knowledge.yaml does not exist yet.',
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
    `The project${place ? ` in \`${place}/\`` : ''} when this session started, so there is no need to list its files or to read \`pubspec.yaml\` and \`flutter-knowledge.yaml\`. ${place ? 'Its paths, also those the tools give, start in that folder. ' : ''}\`{a,b}\` are Dart files side by side:`,
    ...lines.map((line) => `- ${line}`),
  ].join('\n');
}
