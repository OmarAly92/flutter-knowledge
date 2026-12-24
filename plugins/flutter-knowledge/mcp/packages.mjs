import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { homedir } from 'node:os';
import { join, relative, sep } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { WINDOWS, folderAbove, packageConfig } from './project.mjs';

const TYPE = '(?:(?:abstract|base|final|interface|sealed|mixin)\\s+)*(?:class|mixin|enum|extension\\s+type(?:\\s+const)?|extension|typedef)\\s+';
const NOT_A_FUNCTION = new RegExp(`^(?:@\\S+ )*(?:${TYPE}|(?:import|export|part|library)\\b)`);
const SEVERAL = /^\s*[\w$.]+(?:\s*,\s*[\w$.]+)+\s*$/;
const LIMIT = 6000;
const TOTAL = 12000;
const SHORT = 4000;

function blank(text) {
  return text.replace(/[^\n]/g, ' ');
}

function readString(source, start) {
  const raw = source[start - 1] === 'r' && !/\w/.test(source[start - 2] ?? '');
  const quote = source.startsWith(source[start].repeat(3), start) ? source[start].repeat(3) : source[start];
  let at = start + quote.length;
  while (at < source.length && !source.startsWith(quote, at)) {
    if (!raw && source[at] === '\\') at += 2;
    else if (!raw && source.startsWith('${', at)) at = closing(source, at + 1);
    else if (quote.length === 1 && source[at] === '\n') return at;
    else at += 1;
  }
  return at + quote.length;
}

function readComment(source, start) {
  if (source[start + 1] === '/') {
    const end = source.indexOf('\n', start);
    return end < 0 ? source.length : end;
  }
  let depth = 0;
  for (let at = start; at < source.length; at++) {
    if (source.startsWith('/*', at)) depth += 1;
    else if (source.startsWith('*/', at) && --depth === 0) return at + 2;
  }
  return source.length;
}

function skipToken(source, at) {
  if (source[at] === "'" || source[at] === '"') return { end: readString(source, at), string: true };
  if (source[at] === '/' && (source[at + 1] === '/' || source[at + 1] === '*')) return { end: readComment(source, at) };
  return null;
}

function closing(source, open) {
  let depth = 0;
  for (let at = open; at < source.length; ) {
    const token = skipToken(source, at);
    if (token) {
      at = token.end;
      continue;
    }
    if ('([{'.includes(source[at])) depth += 1;
    else if (')]}'.includes(source[at]) && --depth === 0) return at + 1;
    at += 1;
  }
  return source.length;
}

function mask(source) {
  let code = '';
  let plain = '';
  for (let at = 0; at < source.length; ) {
    const token = skipToken(source, at);
    const end = token?.end ?? at + 1;
    const text = source.slice(at, end);
    code += token && !token.string ? blank(text) : text;
    plain += token ? blank(text) : text;
    at = end;
  }
  return { code, plain };
}

function membersOf(plain, start, end) {
  const members = [];
  let from = start;
  let cut = 0;
  let assigned = false;
  const finish = (at) => {
    members.push({ from, cut: cut || at, end: at });
    from = at + 1;
    cut = 0;
    assigned = false;
  };
  for (let at = start; at < end; at++) {
    const char = plain[at];
    if ('([{'.includes(char)) {
      const body = char === '{' && !assigned;
      if (body) cut ||= at;
      at = closing(plain, at) - 1;
      if (body) finish(at);
    } else if (char === ';') {
      finish(at);
    } else if ((char === '=' && !/operator\s*[^\s\w]*$/.test(plain.slice(from, at))) || (char === ':' && plain.slice(from, at).includes('('))) {
      cut ||= at;
      assigned ||= char === '=';
    }
  }
  return members;
}

function oneLine(text) {
  return text.replace(/\s+/g, ' ').replace(/([([{]) /g, '$1').replace(/,? ([)\]}])/g, '$1').trim();
}

function nameOf(signature) {
  const head = signature.replace(/@\w+(?:\([^)]*\))?/g, '').trim().replace(/^\([^)]*\)\??/, '').split('(')[0];
  return /(operator\s*\S+|[\w$.]+)\s*(?:<.*>)?\s*$/.exec(head.trim())?.[1] ?? '';
}

function docsAbove(source, at) {
  const lines = source.slice(0, at).split('\n').slice(0, -1);
  const docs = [];
  while (/^\s*(?:\/\/\/|@)/.test(lines.at(-1) ?? '')) docs.unshift(lines.pop().trim());
  return docs.filter((line) => line.startsWith('///')).map((line) => line.slice(3).trim());
}

function enumValues(plain, open, end) {
  const names = [];
  let at = open;
  for (; at < end && plain[at] !== ';'; at++) {
    const value = /^[\w$]+/.exec(plain.slice(at, at + 200));
    if (value) {
      names.push(value[0]);
      at += value[0].length;
      while (at < end && !',;'.includes(plain[at])) at = '([{<'.includes(plain[at]) && plain[at] !== '<' ? closing(plain, at) : at + 1;
      if (plain[at] === ';') break;
    }
  }
  return { names, rest: Math.min(at + 1, end) };
}

function outline(source, start) {
  const { code, plain } = mask(source);
  const brace = plain.indexOf('{', start);
  const semicolon = plain.indexOf(';', start);
  const docs = docsAbove(source, start);
  const about = docs.slice(0, docs.includes('') ? docs.indexOf('') : docs.length).join(' ').replace(/\{@[^}]*\}\s*/g, '').slice(0, 300);
  if (brace < 0 || (semicolon >= 0 && semicolon < brace)) return [about, oneLine(code.slice(start, semicolon + 1))];
  const end = closing(plain, brace) - 1;
  const whole = code.slice(start, end + 1).split('\n').filter((line) => line.trim()).map((line) => line.trimEnd()).join('\n');
  if (whole.length <= SHORT) return [about, whole];
  const header = oneLine(code.slice(start, brace));
  const values = /^enum\b/.test(header) ? enumValues(plain, brace + 1, end) : { names: [], rest: brace + 1 };
  const members = membersOf(plain, values.rest, end)
    .map(({ from, cut }) => oneLine(code.slice(from, cut)).replace(/ (?:async|sync)\*?$/, ''))
    .filter((signature) => signature && !/(?:^| )@override\b/.test(signature) && !/(?:^|\.)_/.test(nameOf(signature)));
  return [about, header, ...(values.names.length ? [`  ${values.names.join(', ')}`] : []), ...members.map((member) => `  ${member}`)];
}

function headerOf(source, start) {
  const { code, plain } = mask(source);
  return oneLine(code.slice(start, start + plain.slice(start).search(/[{;]/)));
}

function memberSource(source, start, member) {
  const { code, plain } = mask(source);
  const brace = plain.indexOf('{', start);
  if (brace < 0) return [];
  return membersOf(plain, brace + 1, closing(plain, brace) - 1)
    .filter(({ from, cut }) => nameOf(oneLine(code.slice(from, cut))).split('.').at(-1) === member)
    .map(({ from, end }) => source.slice(from, end + 1).trim());
}

function dartFiles(folder) {
  return readdirSync(folder, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile() && entry.name.endsWith('.dart'))
    .map((entry) => join(entry.parentPath ?? entry.path, entry.name))
    .sort((a, b) => a.length - b.length);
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

function packageFolder(root, name) {
  const config = packageConfig(root);
  const entry = config?.packages.find((item) => item.name === name);
  if (entry) return { folder: fileURLToPath(new URL(entry.rootUri.replace(/\/?$/, '/'), pathToFileURL(config.file))), note: '' };
  const cache = process.env.PUB_CACHE || (WINDOWS ? join(process.env.LOCALAPPDATA ?? homedir(), 'Pub', 'Cache') : join(homedir(), '.pub-cache'));
  const hosted = join(cache, 'hosted', 'pub.dev');
  const versions = (existsSync(hosted) ? readdirSync(hosted) : [])
    .filter((copy) => copy.slice(0, copy.search(/-\d/)) === name)
    .map((copy) => copy.slice(name.length + 1))
    .sort((a, b) => b.includes('-') - a.includes('-') || compareVersions(a, b));
  if (versions.length === 0) return null;
  const asked = versionIn(root, 'pubspec.yaml', name);
  const locked = versionIn(folderAbove(root, 'pubspec.lock'), 'pubspec.lock', name);
  const allowed = versions.filter((version) => !asked || allows(asked, version));
  const version = allowed.find((item) => item === locked) ?? allowed.at(-1) ?? versions.at(-1);
  const limit = !asked ? '' : allowed.length > 0 ? ` that ${asked} allows` : `, which ${asked} in pubspec.yaml does not allow`;
  const choice = version === locked ? 'the version in pubspec.lock' : `the newest in the pub cache${limit}`;
  const missing = asked || locked ? '`flutter pub get` has not fetched it yet' : 'not a dependency of this project yet';
  return { folder: join(hosted, `${name}-${version}`), note: ` (${choice}; ${config ? missing : 'this project has not run `flutter pub get`'})` };
}

function functionSource(source, name) {
  const { code, plain } = mask(source);
  return membersOf(plain, 0, plain.length)
    .filter(({ from, cut }) => {
      const signature = oneLine(code.slice(from, cut));
      return nameOf(signature) === name && !NOT_A_FUNCTION.test(signature);
    })
    .map(({ from, end }) => {
      const text = source.slice(from, end + 1);
      const skipped = /^(?:[ \t]*(?:\/\/(?!\/).*)?\n)*/.exec(text)[0];
      const line = source.slice(0, from + skipped.length).split('\n').length;
      return { line, text: text.slice(skipped.length).trim() };
    });
}

function shorten(text, rest) {
  return text.length <= LIMIT ? text : `${text.slice(0, text.lastIndexOf('\n', LIMIT))}\n…cut here. ${rest}`;
}

function lookUp(files, find) {
  const [name, member] = find.split('.');
  const word = /^[\w$]+$/.test(name) && `${name.replaceAll('$', '\\$')}(?![\\w$])`;
  const type = word && new RegExp(`^${TYPE}${word}`, 'm');
  const start = word && !member && new RegExp(`^[\\w@(].*(?<![\\w$])${word}`, 'm');
  const lines = [];
  let parent = '';
  let declared = '';
  for (const { path, source } of files) {
    if (!source.includes(name)) continue;
    const match = type && type.exec(source);
    if (match) {
      const line = source.slice(0, match.index).split('\n').length;
      const text = member ? memberSource(source, match.index, member) : outline(source, match.index);
      const rest = member ? 'The rest is in that file.' : `Ask for one member as ${name}.<member>.`;
      if (text.length > 0) return shorten(`${path}:${line}\n${text.filter(Boolean).join('\n')}`, rest);
      parent ||= `${name} declares no ${member} itself. It may come from a supertype: ${path}:${line} ${headerOf(source, match.index)}`;
    }
    if (!declared && start && start.test(source)) {
      const [found] = functionSource(source, name);
      if (found) declared = shorten(`${path}:${found.line}\n${found.text}`, 'The rest is in that file.');
    }
    source.split('\n').forEach((text, index) => {
      if (text.includes(find)) lines.push(`${path}:${index + 1} ${text.trim().slice(0, 160)}`);
    });
  }
  if (parent || declared) return parent || declared;
  if (lines.length === 0) return `Nothing in it contains "${find}".`;
  const more = lines.length > 30 ? [`…and ${lines.length - 30} more lines.`] : [];
  return [...lines.slice(0, 30), ...more].join('\n');
}

export function packageSource(root, name, find) {
  const found = packageFolder(root, name);
  if (!found) return `Neither this project nor the pub cache has a package named ${name}. It can be read once \`flutter pub get\` has fetched it.`;
  const { folder, note } = found;
  const lib = join(folder, 'lib');
  const pubspec = join(folder, 'pubspec.yaml');
  const version = existsSync(pubspec) ? /^version:\s*["']?([^\s"']+)/m.exec(readFileSync(pubspec, 'utf8'))?.[1] : undefined;
  const files = (existsSync(lib) ? dartFiles(lib) : []).map((file) => ({
    path: relative(folder, file).split(sep).join('/'),
    source: readFileSync(file, 'utf8'),
  }));
  const wanted = SEVERAL.test(find) ? [...new Set(find.split(',').map((item) => item.trim()))] : [find];
  const answers = [];
  const left = [];
  for (const item of wanted) {
    const answer = lookUp(files, item);
    if (answers.length > 0 && answers.join('').length + answer.length > TOTAL) left.push(item);
    else answers.push(answer);
  }
  if (left.length > 0) answers.push(`Too long to add here, so ask for these next: ${left.join(', ')}.`);
  return `${name}${version && version !== '0.0.0' ? ` ${version}` : ''}${note}, in ${folder}\n${answers.join('\n\n')}`;
}

export function packageList(answer) {
  return answer.split('\n').flatMap((line) => {
    try {
      const { packageName, latestVersion, description = '', scores = {}, publisher = '' } = JSON.parse(line);
      const points = `${scores.pubPoints}/${scores.maxPubPoints} points`;
      const facts = [`${scores.likes} likes`, `${scores.downloadCount} downloads`, points, publisher.replace('publisher:', '')];
      return [`${packageName} ${latestVersion} (${facts.filter(Boolean).join(', ')}): ${description.slice(0, 160)}`];
    } catch {
      return [];
    }
  });
}
