import { existsSync, readdirSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { folderAbove, mainCheckout, pathInside, readRecord, readText } from './project.mjs';
import { Refusal } from './refusal.mjs';

const MAIN = 'lib/main.dart';
const DEVICE = new Set(['-d', '--device-id']);
const TAKEN = new Map([
  ['-t', '--target'],
  ['--target', '--target'],
  ['--flavor', '--flavor'],
  ['--dart-define', '--dart-define'],
  ['--dart-define-from-file', '--dart-define-from-file'],
]);
const NOT_DEBUG = /^(?:release|profile|jit[-_]release)$/i;
const ENTITIES = { '&quot;': '"', '&apos;': "'", '&lt;': '<', '&gt;': '>', '&amp;': '&' };

export function oneForm(args) {
  const words = args.flatMap((arg) => {
    const [, flag, value] = /^(-{1,2}[\w-]+)=(.*)$/s.exec(arg) ?? [];
    return TAKEN.has(flag) ? [flag, value] : [arg];
  });
  const [given, others] = [[], []];
  for (let at = 0; at < words.length; at += 1) {
    const flag = TAKEN.get(words[at]);
    if (!flag) others.push(words[at]);
    else given.push([flag, words[(at += 1)]]);
  }
  const wanted = given.filter(([flag, value]) => value !== undefined && !(flag === '--target' && value === MAIN));
  return [...wanted.sort(([one], [other]) => Number(one > other) - Number(one < other)).flat(), ...others];
}

export function parseRun(text) {
  const [name, ...flags] = ` ${text}`.split(/\s+(?=-)/).map((part) => part.trim());
  const wanted = { name, args: [] };
  for (const part of flags) {
    const [, flag, given = ''] = /^([\w-]+)(?:[=\s]\s*(.*))?$/s.exec(part) ?? [];
    const value = given.replace(/^(["'])(.*)\1$/s, '$2');
    if (!value || !(DEVICE.has(flag) || TAKEN.has(flag))) {
      throw new Refusal(`\`run\` does not take \`${part}\`, only the name of a run configuration, \`-d <simulator>\`, \`-t <file>\`, \`--flavor <name>\`, \`--dart-define <key=value>\` and \`--dart-define-from-file <file>\`.`);
    }
    if (DEVICE.has(flag)) wanted.device = value;
    else wanted.args.push(TAKEN.get(flag), value);
  }
  return wanted;
}

function filesIn(...path) {
  try {
    return readdirSync(join(...path));
  } catch {
    return [];
  }
}

function words(text) {
  return (text.match(/(?:[^\s"']|"[^"]*"|'[^']*')+/g) ?? []).map((word) => word.replace(/"([^"]*)"|'([^']*)'/g, '$1$2'));
}

function targetArgs(root, file) {
  const target = pathInside(root, file);
  if (!target) return null;
  return target === MAIN ? [] : ['--target', target];
}

function ideaConfigs(root, folder) {
  const files = ['.idea/runConfigurations', '.run'].flatMap((place) => filesIn(folder, place).map((file) => join(place, file)));
  return ['.idea/workspace.xml', ...files.filter((file) => file.endsWith('.xml'))].flatMap((file) =>
    [...readText(folder, file).matchAll(/<configuration\b([^>]*\btype="FlutterRunConfigurationType"[^>]*)>([\s\S]*?)<\/configuration>/g)].flatMap(([, head, body]) => {
      const plain = (text = '') => text.replace(/&\w+;/g, (entity) => ENTITIES[entity] ?? entity);
      const option = (key) => plain(new RegExp(`<option name="${key}" value="([^"]*)"`).exec(body)?.[1]);
      const target = targetArgs(root, resolve(folder, option('filePath').replace('$PROJECT_DIR$', folder)));
      const flavor = option('buildFlavor');
      return target ? [{ name: plain(/\bname="([^"]*)"/.exec(head)?.[1]), args: [...target, ...(flavor ? ['--flavor', flavor] : []), ...words(option('additionalArgs'))] }] : [];
    }),
  );
}

function codeConfigs(root, folder) {
  const text = readText(folder, '.vscode/launch.json').replace(/^\s*\/\/.*$/gm, '').replace(/,(?=\s*[}\]])/g, '');
  let listed = [];
  try {
    listed = JSON.parse(text).configurations ?? [];
  } catch {}
  return listed.flatMap(({ type, request, name, cwd = '', program = MAIN, args = [], toolArgs = [], flutterMode = '' }) => {
    if (type !== 'dart' || request === 'attach' || NOT_DEBUG.test(flutterMode)) return [];
    const target = targetArgs(root, resolve(folder, cwd.replace('${workspaceFolder}', folder), program.replace('${workspaceFolder}', folder)));
    return target ? [{ name, args: [...target, ...toolArgs, ...args] }] : [];
  });
}

export function runConfigs(root) {
  const main = mainCheckout(root);
  const own = configsIn(root);
  return own.length > 0 || main === root ? own : configsIn(main);
}

function configsIn(root) {
  const folders = new Set([root, folderAbove(root, '.git') ?? root]);
  const found = [...folders].flatMap((folder) => [...ideaConfigs(root, folder), ...codeConfigs(root, folder)]);
  const debug = found.filter(({ args }) => !args.some((arg) => NOT_DEBUG.test(arg.replace(/^--/, ''))));
  return [...new Map(debug.map((config) => [JSON.stringify(config.args), config]).reverse()).values()].reverse();
}

function flavorsOf(root) {
  const gradle = ['build.gradle.kts', 'build.gradle'].map((file) => readText(root, 'android/app', file)).join('\n');
  const block = /^[ \t]*productFlavors\s*\{([\s\S]*)/m.exec(gradle)?.[1] ?? '';
  const flavors = [...block.matchAll(/^[ \t]*(?:(?:create|register)\("(\w+)"\)|(\w+))\s*\{/gm)].map(([, made, plain]) => made ?? plain);
  const end = flavors.findIndex((name) => /^(?:buildTypes|signingConfigs|dependencies|flutter)$/.test(name));
  const schemes = filesIn(root, 'ios/Runner.xcodeproj/xcshareddata/xcschemes').map((file) => file.replace(/\.xcscheme$/, ''));
  return [...new Set([...(end < 0 ? flavors : flavors.slice(0, end)), ...schemes.filter((name) => name !== 'Runner')])];
}

function waysToRun(root) {
  const configs = runConfigs(root);
  if (configs.length > 0) return configs.map(({ name, args }) => ({ step: `run ${name}`, args }));
  const mains = filesIn(root, 'lib').filter((file) => /^main\w*\.dart$/.test(file)).map((file) => targetArgs(root, join(root, 'lib', file)));
  const flavors = flavorsOf(root);
  const sets = mains.flatMap((target) => (flavors.length > 0 ? flavors.map((flavor) => ['--flavor', flavor, ...target]) : [target]));
  return sets.map((args) => ({ step: ['run', ...args].join(' '), args }));
}

export function runArgs(root, { name, args }) {
  if (name) {
    const configs = runConfigs(root);
    const same = (config) => config.name.toLowerCase() === name.toLowerCase();
    const found = configs.find(same) ?? configs.find((config) => config.name.toLowerCase().includes(name.toLowerCase()));
    if (!found) throw new Refusal(`there is no run configuration named "${name}"${configs.length > 0 ? `, only ${configs.map((config) => `"${config.name}"`).join(', ')}` : ', so give its flags, such as `run --flavor dev -t lib/main_dev.dart`'}.`);
    return oneForm([...found.args, ...args]);
  }
  if (args.length > 0) return oneForm(args);
  const last = readRecord(root, 'launch').args ?? readRecord(mainCheckout(root), 'launch').args;
  if (last) return oneForm(last);
  const ways = waysToRun(root);
  if (ways.length > 1) {
    throw new Refusal(`this project runs in several ways: ${ways.slice(0, 8).map(({ step }) => `\`${step}\``).join(', ')}. Put one first in the steps: the one for development, and never the one for production unless the user says so. The next start takes the same one by itself.`);
  }
  if (ways.length === 0 && !existsSync(join(root, MAIN))) throw new Refusal('this project has no `lib/main.dart` to run. Name its entry point: `run -t <file>`.');
  return oneForm(ways[0]?.args ?? []);
}
