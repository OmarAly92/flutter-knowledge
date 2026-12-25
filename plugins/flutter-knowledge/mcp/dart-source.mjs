export const TYPE = '(?:(?:abstract|base|final|interface|sealed|mixin)\\s+)*(?:(?:class|enum)(?:\\s+const)?|mixin|extension\\s+type(?:\\s+const)?|extension|typedef)\\s+';
const NOT_A_FUNCTION = new RegExp(`^(?:@\\S+ )*(?:${TYPE}|(?:import|export|part|library)\\b)`);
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

export function outline(source, start) {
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

export function headerOf(source, start) {
  const { code, plain } = mask(source);
  return oneLine(code.slice(start, start + plain.slice(start).search(/[{;]/)));
}

export function memberSource(source, start, member) {
  const { code, plain } = mask(source);
  const brace = plain.indexOf('{', start);
  if (brace < 0) return [];
  return membersOf(plain, brace + 1, closing(plain, brace) - 1)
    .filter(({ from, cut }) => nameOf(oneLine(code.slice(from, cut))).split('.').at(-1) === member)
    .map(({ from, end }) => piece(source, from, end));
}

function piece(source, from, end) {
  const text = source.slice(from, end + 1);
  const skipped = /^(?:[ \t]*(?:\/\/(?!\/).*)?\n)*/.exec(text)[0];
  const line = source.slice(0, from + skipped.length).split('\n').length;
  return { line, text: text.slice(skipped.length).trim() };
}

export function functionSource(source, name) {
  const { code, plain } = mask(source);
  return membersOf(plain, 0, plain.length)
    .filter(({ from, cut }) => {
      const signature = oneLine(code.slice(from, cut));
      return nameOf(signature) === name && !NOT_A_FUNCTION.test(signature);
    })
    .map(({ from, end }) => piece(source, from, end));
}

export function declaredNames(source) {
  const { plain } = mask(source);
  const types = [...plain.matchAll(new RegExp(`^${TYPE}([\\w$]+)`, 'gm'))];
  const functions = [...plain.matchAll(/^(?!import|export|part|library)[A-Za-z$][\w$<>,?[\]. ]*?([\w$]+)[ \t]*(?:<[^>(]*>)?\(/gm)];
  return [...types, ...functions].map(([, name]) => name).filter((name) => !/^(?:_|on$|void$)/.test(name));
}
