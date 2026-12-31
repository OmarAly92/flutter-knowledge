export const LITERAL = /'([^'\n]*)'|"([^"\n]*)"/g;
const TOKEN = /('(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*")|\/\/[^\n]*|\/\*[\s\S]*?\*\//g;
const HOLE = /\$(?:\w+|\{[^}]*\}?)/g;
const CONSTANT = /^[ \t]*static\s+const\s+(?:[\w<>?, ]+\s)?(\w+)\s*=\s*([^;]*);/gm;
const ENUM = /^enum\s+(\w+)[^{;]*\{([^;}]*);/gm;
const ENTRY = /(\w+)\(([^()]*(?:\([^()]*\)[^()]*)*)\)/g;
const GETTER = /^[ \t]*(?:static\s+)?[\w<>?]+\s+get\s+(\w+)\s*=>\s*([^;]*);/gm;
const WORD = /\b(?:const|final)\s+(?:String\s+)?(\w+)\s*=\s*(['"])([^'"\n]*)\2\s*;/g;
const PLACE = /§\w+§/g;
const TEMPLATE = /(\btr\(\s*|\bplural\(\s*)?(['"])([^'"\n]*\$[^'"\n]*)\2(\s*\.\s*(?:tr|plural)\()?/g;
const KEY_START = /(['"])([\w.]{2,}[._])\1/g;
const KEY_END = /(['"])([._][\w.]{2,})\1/g;
const BY_NAME = /\.name\s*\.\s*(?:tr|plural)\(|\b(?:tr|plural)\(\s*[\w.]+\.name\b/;
const FORM = /^(?:zero|one|two|few|many|other|male|female)$/;
const LINKED = /@(?:\.\w+)?:\(?([\w.]*\w)/g;
const LISTED = /^\s+-\s+(?:(?:asset|path):\s*)?(["']?)([^"'#\n:]+?(?:\/|\.\w+))\1\s*(?:#.*)?$/gm;
const DEEPEST = 3;

export const wordly = (words) => [...words].map((word) => word.replace(/[^\w]/g, '\\$&')).join('|');
export const codeOf = (text) => text.replace(TOKEN, (_, literal) => ` ${(literal?.match(HOLE) ?? []).join(' ')} `);
const inOneLine = (text) => text.replace(/[\s,]+/g, ' ');

export function bundledIn(pubspec) {
  return [...pubspec.matchAll(LISTED)].map(([, , path]) => path.trim());
}

export function constantsIn(text, takesGetters = false) {
  const [known, entries] = [new Map(), new Map()];
  const keep = (name, value) => known.set(name, known.has(name) ? `${known.get(name)}\n${value}` : value);
  const outside = text.replace(CONSTANT, (_, name, value) => {
    keep(name, value);
    return '';
  });
  const rest = outside.replace(ENUM, (_, name, listed) => `enum ${name} ${listed.replace(ENTRY, (whole, entry, value) => {
    entries.set(entry, `${name}.values`);
    keep(entry, value);
    return `§${entry}§`;
  })};`);
  const getters = new Map(takesGetters ? [...rest.matchAll(GETTER)].map(([, name, value]) => [name, value]) : []);
  const words = new Map([...text.matchAll(WORD)].map(([, name, , value]) => [name, value]));
  const isList = known.size > 0 && inOneLine(rest.replace(PLACE, ' ')).length * 3 < text.length;
  return { known, words, entries, getters, isList, code: codeOf(rest.replace(PLACE, ' ')), rest: inOneLine(rest), body: takesGetters ? inOneLine(rest.replace(GETTER, '')) : inOneLine(rest) };
}

export function changedConstants(before, after) {
  const [old, now] = [before, after].map((text) => constantsIn(text));
  if (now.known.size === 0 || old.rest !== now.rest) return undefined;
  const changed = new Set([...old.known.keys(), ...now.known.keys()].filter((name) => old.known.get(name) !== now.known.get(name)));
  for (let size = 0; size < changed.size; ) {
    const lists = [...changed].map((name) => now.entries.get(name)).filter(Boolean);
    lists.forEach((name) => changed.add(name));
    size = changed.size;
    const uses = new RegExp(`\\b(?:${wordly(changed)})\\b${lists.length > 0 ? '|(?<![.\\w])values\\b' : ''}`);
    for (const [name, value] of now.known) if (uses.test(codeOf(value))) changed.add(name);
    if (uses.test(now.code)) return undefined;
  }
  return changed;
}

export function formsOfKeys(text) {
  const [starts, ends] = [KEY_START, KEY_END].map((form) => [...text.matchAll(form)].map(([, , part]) => wordly([part])));
  const filled = [...text.matchAll(TEMPLATE)].map(([, before, , literal, after]) => ({ parts: literal.split(HOLE), isKey: before !== undefined || after !== undefined }));
  const meant = filled.filter(({ parts, isKey }) => parts.every((part) => /^[\w.]*$/.test(part)) && (isKey ? parts.length > 2 || parts.join('') !== '' : parts[0].length > 2));
  const forms = [...starts.map((part) => `^${part}`), ...ends.map((part) => `${part}$`), ...meant.map(({ parts }) => `^${parts.map((part) => wordly([part])).join('.+')}$`), ...(BY_NAME.test(text) ? ['^\\w+$'] : [])];
  return forms.map((form) => new RegExp(form));
}

function textsIn(json) {
  const texts = new Map();
  const walk = (value, path) => {
    if (value && typeof value === 'object') Object.entries(value).forEach(([key, inner]) => walk(inner, path ? `${path}.${key}` : key));
    else texts.set(path, value);
  };
  walk(JSON.parse(json), '');
  return texts;
}

export function changedTexts(before, after) {
  try {
    const [old, now] = [textsIn(before || '{}'), textsIn(after || '{}')];
    if ([...now.values(), ...old.values()].some((value) => typeof value !== 'string')) return undefined;
    const changed = new Set([...old.keys(), ...now.keys()].filter((path) => old.get(path) !== now.get(path)).map((path) => path.replace(/^@+/, '')));
    for (let size = 0; size < changed.size; ) {
      size = changed.size;
      for (const [key, value] of now) if ([...value.matchAll(LINKED)].some(([, linked]) => changed.has(linked))) changed.add(key);
    }
    return [...changed].flatMap((path) => (FORM.test(path.split('.').at(-1)) && path.includes('.') ? [path, path.slice(0, path.lastIndexOf('.'))] : [path]));
  } catch {
    return undefined;
  }
}

const literalIn = (value) => /^\s*(?:const\s+)?(['"])([^'"\n]*)\1\s*$/.exec(value ?? '')?.[2];

function filledIn(literal, words, depth = DEEPEST) {
  if (depth === 0) return literal;
  return literal.replace(/\$(?:(\w+)|\{(\w+)\})/g, (whole, one, other) => (words.has(one ?? other) ? filledIn(words.get(one ?? other), words, depth - 1) : whole));
}

export function namesAsset(text, words, asset) {
  const [, extension = asset] = /(\.\w+)$/.exec(asset) ?? [];
  const isPlace = (part) => part.endsWith(extension) || asset.split('/').slice(0, -1).some((folder) => part.split('/').includes(folder));
  return [...text.matchAll(LITERAL)].some(([, one, other]) => {
    const parts = filledIn(one ?? other, words).replace(/^packages\/\w+\//, '').split(HOLE);
    const [start, ...others] = parts;
    if (asset.endsWith('/')) return start !== '' && (start.startsWith(asset) || (others.length > 0 && asset.startsWith(start)));
    if (others.length === 0) return start === asset;
    if (!parts.some(isPlace)) return false;
    const form = parts.map((part) => wordly([part])).reduce((all, part, index) => `${all}${index === 1 && start === '' ? '.*' : '[^/]*'}${part}`);
    return new RegExp(`^${form}$`).test(asset);
  });
}

export function isFolderOf(value, words, asset) {
  const folder = filledIn(literalIn(value) ?? '', words).replace(/\/$/, '');
  return folder !== '' && asset.startsWith(`${folder}/`);
}
