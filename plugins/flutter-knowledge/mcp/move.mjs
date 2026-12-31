#!/usr/bin/env node

import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, readdirSync, renameSync, rmdirSync, statSync, writeFileSync } from 'node:fs';
import { basename, dirname, extname, join, relative, resolve } from 'node:path';
import { openEdits, openFindings } from './analysis.mjs';
import { changedLinks, dartFiles, usersOf } from './links.mjs';
import { packageName, pathInside, projectRoot } from './project.mjs';
import { Refusal } from './refusal.mjs';

const LONGEST = 500000;
const MOST_NAMED = 6;
const MOST_ERRORS = 15;
const ONLY_THIS = 'The check below is only for this one.';
const MADE = /\.(?:g|freezed|gr|gen|mocks|config)\.dart$/;
const USE = `Use it as
  move.mjs <from> <to> [<from> <to> ...]     files or folders, with every import of them
  move.mjs --name <Old> <New>                a class, enum, mixin, extension or typedef, everywhere
  move.mjs --name <file>:<line>:<column> <new>   any other name, by the place where it stands`;

function applied(text, edits) {
  const starts = [0];
  for (let at = text.indexOf('\n'); at >= 0; at = text.indexOf('\n', at + 1)) starts.push(at + 1);
  const placeOf = ({ line, character }) => starts[line] + character;
  return [...edits]
    .map(({ range, newText }) => [placeOf(range.start), placeOf(range.end), newText])
    .sort((one, two) => two[0] - one[0] || two[1] - one[1])
    .reduce((now, [start, end, fresh]) => now.slice(0, start) + fresh + now.slice(end), text);
}

function filesIn(folder) {
  return readdirSync(folder, { withFileTypes: true }).flatMap((item) => (item.isDirectory() ? filesIn(join(folder, item.name)) : [join(folder, item.name)]));
}

function madeFrom(file) {
  const stem = `${basename(file, '.dart')}.`;
  return readdirSync(dirname(file)).filter((name) => name.startsWith(stem) && MADE.test(name) && name.slice(stem.length - 1).replace(MADE, '') === '').map((name) => join(dirname(file), name));
}

function pairsOf(root, args) {
  if (args.length === 0 || args.length % 2 > 0) throw new Refusal(USE);
  const pairs = [];
  const targets = args.filter((_, index) => index % 2 > 0);
  for (let at = 0; at < args.length; at += 2) {
    const [from, to] = [args[at], args[at + 1]].map((path) => resolve(path));
    if (!existsSync(from)) throw new Refusal(`there is no ${args[at]}.`);
    if (!pathInside(root, from) || !pathInside(root, to)) throw new Refusal(`both places have to lie in ${root}.`);
    const isFolder = statSync(from).isDirectory();
    const isPlace = /[/\\]$/.test(args[at + 1]) || (existsSync(to) ? statSync(to).isDirectory() : extname(from) !== '' && extname(to) === '') || targets.filter((one) => one === args[at + 1]).length > 1;
    const into = !isFolder && isPlace ? join(to, basename(from)) : to;
    if (existsSync(into)) throw new Refusal(`${relative(root, into)} is there already.`);
    const files = isFolder ? filesIn(from) : [from];
    const made = files.find((file) => MADE.test(file));
    if (made && !isFolder) throw new Refusal(`${relative(root, made)} is generated. Move the file that it is made from, then run the generator.`);
    pairs.push(...files.map((file) => [file, isFolder ? join(into, relative(from, file)) : into]));
    if (!isFolder && from.endsWith('.dart')) pairs.push(...madeFrom(from).map((file) => [file, join(dirname(into), basename(file).replace(basename(from, '.dart'), () => basename(into, '.dart')))]));
  }
  const twice = pairs.find(([from], index) => pairs.findIndex(([other]) => other === from) !== index);
  if (twice) throw new Refusal(`${relative(root, twice[0])} would go to two places. Nothing was changed.`);
  const same = pairs.find(([, to], index) => pairs.findIndex(([, other]) => other === to) !== index);
  if (same) throw new Refusal(`two files would become ${relative(root, same[1])}. Nothing was changed.`);
  return pairs;
}

function placeOf(root, name) {
  const [, file, line, column] = /^(.+\.dart):(\d+):(\d+)$/.exec(name) ?? [];
  if (file) return { file: resolve(file), line: Number(line), column: Number(column) };
  const form = new RegExp(`^(?:(?:abstract|final|sealed|base|interface|mixin) )*(?:class|enum|mixin|extension type|extension|typedef)\\s+${name}\\b`, 'm');
  const found = dartFiles(root).map((path) => ({ path, match: form.exec(readFileSync(path, 'utf8')) })).filter(({ match }) => match);
  if (found.length === 0) throw new Refusal(`no class, enum, mixin, extension or typedef is called ${name}. Give the place of any other name: <file>:<line>:<column>.`);
  if (found.length > 1) throw new Refusal(`${name} is declared in ${found.map(({ path }) => relative(root, path)).join(' and ')}. Give the place of the one you mean: <file>:<line>:<column>.`);
  const [{ path, match }] = found;
  const before = readFileSync(path, 'utf8').slice(0, match.index + match[0].length - name.length).split('\n');
  return { file: path, line: before.length, column: before.at(-1).length + 1 };
}

function isTracked(root, file) {
  return spawnSync('git', ['-C', root, 'ls-files', '--error-unmatch', file], { stdio: 'ignore' }).status === 0;
}

function carry(root, [from, to]) {
  mkdirSync(dirname(to), { recursive: true });
  const isDone = isTracked(root, from) && spawnSync('git', ['-C', root, 'mv', from, to], { stdio: 'ignore' }).status === 0;
  if (!isDone) renameSync(from, to);
  for (let folder = dirname(from); folder !== root && existsSync(folder) && readdirSync(folder).length === 0; folder = dirname(folder)) rmdirSync(folder);
}

function named(root, files) {
  const shown = files.slice(0, MOST_NAMED).map((file) => relative(root, file)).join(', ');
  return `${shown}${files.length > MOST_NAMED ? ` and ${files.length - MOST_NAMED} more` : ''}`;
}

async function errorsOf(root) {
  return (await openFindings(root, { timeout: LONGEST, opens: true }))?.filter(({ severity }) => severity === 'error');
}

async function rename(project, [, old, name], others) {
  const { root } = project;
  const found = await openEdits(root, { rename: { ...placeOf(root, old), name } }, { timeout: LONGEST });
  if (!found) throw new Refusal('the analyzer could not be opened, so nothing was changed. The computer may be short of memory: try again later.');
  if (found.problem) throw new Refusal(`${found.problem} Nothing was changed.`);
  const before = await errorsOf(root);
  const changed = Object.entries(found.edits);
  for (const [file, edits] of changed) writeFileSync(file, applied(readFileSync(file, 'utf8'), edits));
  const left = others.flatMap(dartFiles).filter((file) => new RegExp(`\\b${old}\\b`).test(readFileSync(file, 'utf8')));
  return { before, lines: [`${old} is ${name} now, in ${named(root, changed.map(([file]) => file).sort())}.`, left.length > 0 && `Another package still uses the old name, in ${named(root, left)}. ${ONLY_THIS}`] };
}

async function move(project, args, others) {
  const { root } = project;
  const pairs = pairsOf(root, args);
  const before = await errorsOf(root);
  const links = changedLinks(pairs, project, others);
  for (const { file, text } of links) writeFileSync(file, text);
  for (const pair of pairs) carry(root, pair);
  const moved = new Set(pairs.map(([from]) => from));
  const [own, elsewhere] = [false, true].map((isOther) => links.filter((one) => one.isOther === isOther && !moved.has(one.file)).map(({ file }) => file).sort());
  const [count, them] = pairs.length === 1 ? ['1 file', 'it'] : [`${pairs.length} files`, 'them'];
  return { before, lines: [
    `Moved ${count}${own.length > 0 ? ` and changed what imports ${them} in ${named(root, own)}` : ''}.`,
    pairs.some(([from]) => MADE.test(from)) && 'Generated files went along: run the generator once.',
    elsewhere.length > 0 && `Another package imports ${them} too and was changed, in ${named(root, elsewhere)}. ${ONLY_THIS}`,
  ] };
}

async function run(args) {
  const isName = args[0] === '--name';
  const root = projectRoot(process.cwd());
  if (!root) throw new Refusal('run it in the folder of a Flutter project.');
  if (isName && args.length !== 3) throw new Refusal(USE);
  const project = { root, name: packageName(root) };
  const { before, lines } = await (isName ? rename : move)(project, args, usersOf(project));
  const now = await errorsOf(root);
  const known = new Set(before?.map(({ message }) => message));
  const fresh = now?.filter(({ message }) => !known.has(message)) ?? [];
  if (!before || !now) lines.push('The analyzer could not stay open to check this, for lack of memory: run `flutter analyze`.');
  else if (fresh.length === 0) lines.push('Dart finds no new error.');
  else lines.push('These errors are new:', ...fresh.slice(0, MOST_ERRORS).map(({ path, line, column, message }) => `- ${path}:${line}:${column} ${message}`));
  return lines.filter(Boolean).join('\n');
}

run(process.argv.slice(2)).then(
  (told) => process.stdout.write(`${told}\n`),
  (error) => {
    process.stderr.write(`${error instanceof Refusal ? error.message : error.stack}\n`);
    process.exitCode = 1;
  },
);
