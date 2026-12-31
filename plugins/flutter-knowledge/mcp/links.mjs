import { spawnSync } from 'node:child_process';
import { existsSync, readFileSync, realpathSync } from 'node:fs';
import { basename, dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { filesUnder } from './app-build.mjs';
import { packageConfig, pathInside, readText } from './project.mjs';

const DIRECTIVE = /^[ \t]*(?:import|export|part(?:[ \t]+of)?)\b[^;]*;/gm;
const URI = /(['"])([^'"\n]+)\1/g;
const SCHEME = /^[a-z][\w+.-]*:/;
const NO_SOURCES = /^(?:build|ios|android|macos|windows|linux|node_modules|coverage)\//;

const slashed = (path) => path.split(sep).join('/');

export function dartFiles(root) {
  return filesUnder(root).filter((file) => file.endsWith('.dart') && !NO_SOURCES.test(slashed(relative(root, file))));
}

function placeOf(uri, folder, { root, name }) {
  if (uri.startsWith(`package:${name}/`)) return join(root, 'lib', uri.slice(name.length + 9));
  return SCHEME.test(uri) ? undefined : resolve(folder, uri);
}

function linkTo(target, file, was, { root, name }) {
  const inLib = pathInside(join(root, 'lib'), target);
  return was.startsWith('package:') && inLib ? `package:${name}/${inLib}` : slashed(relative(dirname(file), target));
}

function comesAlong(target, file, now) {
  const [stem, next] = [file, now].map((path) => basename(path, '.dart'));
  return !existsSync(target) && dirname(target) === dirname(file) && basename(target).startsWith(`${stem}.`) ? join(dirname(now), `${next}${basename(target).slice(stem.length)}`) : target;
}

function relinked(file, places, project, isOther) {
  const text = readFileSync(file, 'utf8');
  const now = places.get(file) ?? file;
  return text.replace(DIRECTIVE, (directive) => directive.replace(URI, (whole, quote, uri) => {
    const target = isOther && !uri.startsWith('package:') ? undefined : placeOf(uri, dirname(file), project);
    if (!target || (!places.has(target) && (now === file || !uri.endsWith('.dart') || uri.startsWith('package:')))) return whole;
    return `${quote}${linkTo(places.get(target) ?? comesAlong(target, file, now), now, uri, project)}${quote}`;
  }));
}

export function changedLinks(pairs, project, others) {
  const places = new Map(pairs);
  const change = (file, isOther) => ({ file, text: relinked(file, places, project, isOther), isOther });
  const all = [...dartFiles(project.root).map((file) => change(file, false)), ...others.flatMap(dartFiles).map((file) => change(file, true))];
  return all.filter(({ file, text }) => text !== readFileSync(file, 'utf8'));
}

function isSame(one, other) {
  try {
    return realpathSync(one) === realpathSync(other);
  } catch {
    return false;
  }
}

function isUsedBy(folder, { root, name }) {
  const { file, packages = [] } = packageConfig(folder) ?? {};
  const own = packages.find((one) => one.name === name);
  if (own) return isSame(fileURLToPath(new URL(own.rootUri, pathToFileURL(file))), root);
  const [, path] = new RegExp(`^ {2}${name}:\\s*\\n(?: {4}.*\\n)*? {4}path:\\s*["']?([^"'\\n#]+)`, 'm').exec(`${readText(folder, 'pubspec.yaml')}\n`) ?? [];
  return path !== undefined && isSame(resolve(folder, path.trim()), root);
}

export function usersOf(project) {
  const git = (cwd, ...args) => spawnSync('git', ['-C', cwd, ...args], { encoding: 'utf8' }).stdout ?? '';
  const top = git(project.root, 'rev-parse', '--show-toplevel').trim();
  const folders = top ? git(top, 'ls-files', '-zco', '--exclude-standard', '*pubspec.yaml').split('\0').filter(Boolean).map((file) => dirname(join(top, file))) : [];
  return folders.filter((folder) => !isSame(folder, project.root) && !pathInside(realpathSync(project.root), folder) && isUsedBy(folder, project));
}
