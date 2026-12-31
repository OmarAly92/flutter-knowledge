import { bodyOf, address, isChange, onlyCounts, typeOf, urlOf } from './app-requests.mjs';
import { screenLines } from './app-screen.mjs';
import { isSecret } from './secrets.mjs';
import { typedBy, typedIn } from './step-text.mjs';

const MOST_READ = 12;
const MOST_ASKED = 3;
const MOST_NOTES = 3;
const MOST_LOOKS = 12;
const ASKS_FOR = 2500;
const NAMED = 40;
const STATUS_WORDS = 3;
const WITH_DOTS = /^\d{1,3}(?:\.\d{3})+$/;
const MOST_BESIDE = 6;
const LARGEST = 2_000_000;
const STATUS = /(?:^|_|[a-z])(?:status|state|stage|phase|step)$/i;
const ONE_WORD = /^[a-z][a-z_ -]{2,30}$/i;
const UNIT = /^\s*(?:km|cm|mm|m|min(?:ute)?s?|h(?:(?:ou)?rs?)?|days?|weeks?|kg|g|%|stars?|كم|م|سم|د|دقيق\S*|ساع\S*|يوم\S*|أيام|كجم|جم)(?!\p{L})/iu;
const PAGED = /[?&](?:page|limit|offset|cursor|per_?page|page_?size|size|skip|take)=/i;
const HAS_PAGES = /"(?:next_page\w*|next_cursor|last_page|total_pages|has_?more|current_page|next)"\s*:/i;
const COUNTS_ITSELF = /(?:^|_|[a-z])(?:view|visit|read|click|hit|impression|seen)s?(?:_?count)?$/i;
const FREE_TEXT = /^(?:name|title|notes?|description|message|comment|text|body|about|bio|address|subject|reason)$/i;
const METRIC = { 100: /height|length|width|depth/i, 1000: /weight|mass|distance|volume/i };
const SMALLER_UNIT = /cents?|minor|piast|halal|fils|pence|gram|_(?:g|m|mm|ms)$|met(?:er|re)|milli|seconds?/i;
const MORE_ELSEWHERE = /\b(?:see|view|show|browse)\s+(?:all|more)\b|(?:عرض|شاهد|رؤية)\s+(?:الكل|المزيد|الجميع)/i;
const NO_ITEM = /^(?:Hidden behind something else|It scrolls further|A sheet, dialog|Not all of it)/;
const ID = ['id', '_id', 'uuid', 'code', 'slug'];
const NOT_SENT = /^(?:host|connection|content-length|accept-encoding|transfer-encoding|if-none-match|if-modified-since)$/i;

const latin = (text) => `${text}`.replace(/[٠-٩]/g, (digit) => '٠١٢٣٤٥٦٧٨٩'.indexOf(digit)).replace(/٫/g, '.').replace(/٬/g, ',');
const plainNumber = (text) => (/^-?\d{1,3}(?:,\d{3})+(?:\.\d+)?$/.test(text) ? text.replaceAll(',', '') : text.replace(/^(-?\d+),(\d{1,2})$/, '$1.$2'));
const plainLine = (line) => latin(line).replace(/(\d),(?=\d{3}(?!\d))/g, '$1');
const isNumber = (text) => /^-?\d+(?:\.\d+)?$/.test(text);
const digitsOf = (text) => text.replace(/\D/g, '');
const quoted = (value) => (typeof value === 'string' ? `"${value.length > NAMED ? `${value.slice(0, NAMED - 1)}…` : value}"` : `${value}`);

function textsOn(screen) {
  return screenLines(screen).filter((line) => line.includes('"') && !NO_ITEM.test(line));
}

function leavesOf(value, path = '', found = {}) {
  if (value && typeof value === 'object') {
    if (Array.isArray(value) && value.some((item) => item && typeof item === 'object')) return found;
    for (const [key, item] of Object.entries(value)) leavesOf(item, path ? `${path}.${key}` : key, found);
  } else if (path) found[path] = value;
  return found;
}

function recordsOf(value, path = '', found = new Map()) {
  if (Array.isArray(value)) {
    value.forEach((item, index) => {
      if (!item || typeof item !== 'object') return;
      const id = ID.map((key) => item[key]).find((one) => one !== undefined && one !== null);
      recordsOf(item, `${path}[${id ?? `#${index}`}]`, found);
    });
  } else if (value && typeof value === 'object') {
    if (path.endsWith(']') || !path) found.set(path, { path, list: path.replace(/\[[^\]]*\]$/, ''), leaves: leavesOf(value) });
    const lists = (inner, at) => {
      for (const [key, item] of Object.entries(inner)) {
        if (Array.isArray(item)) recordsOf(item, `${at}.${key}`, found);
        else if (item && typeof item === 'object') lists(item, `${at}.${key}`);
      }
    };
    lists(value, path);
  }
  return found;
}

function says(text, value) {
  if (typeof value === 'number') return new RegExp(`(?<![\\d.,])${`${value}`.replace('.', '\\.')}(?:\\.0+)?(?![\\d]|[.,]\\d)`).test(plainLine(text));
  if (typeof value !== 'string' || value.trim().length < 2) return false;
  if (isNumber(value)) return says(text, Number(value));
  const at = text.indexOf(value.trim());
  const isLetter = (character) => /[\p{L}\p{N}]/u.test(character ?? '');
  return at >= 0 && !isLetter(text[at - 1]) && !isLetter(text[at + value.trim().length]);
}

const names = ({ leaves }) => Object.entries(leaves).filter(([key, value]) => typeof value === 'string' && value.trim().length >= 3 && /\p{L}{2}/u.test(value) && !isSecret(key.split('.').at(-1)) && !/^(?:https?:|\d{4}-\d\d-\d\d)/.test(value)).map(([, value]) => value);

function jsonOf(text) {
  try {
    const value = JSON.parse(text);
    return value && typeof value === 'object' ? value : undefined;
  } catch {
    return undefined;
  }
}

function sentLeaves({ body, headers }) {
  const type = typeOf(headers);
  const json = jsonOf(body);
  if (json) {
    const all = (value, key) => (value && typeof value === 'object' ? Object.entries(value).flatMap(([name, item]) => all(item, Array.isArray(value) ? key : name)) : [[key, value]]);
    return all(json, '');
  }
  if (type.includes('multipart')) return [...body.matchAll(/name="([^"]+)"(?!; filename)[^\r\n]*\r?\n(?:[^\r\n]+\r?\n)*\r?\n([^\r\n]*)/g)].map(([, key, value]) => [key, value]);
  return type.includes('urlencoded') ? [...new URLSearchParams(body)] : [];
}

function isSentInParts(text, part, values) {
  const rest = text.slice(part.length).trim();
  const digits = digitsOf(rest);
  return values.some(([, , value]) => value === rest || (digits.length > 4 && digitsOf(value).endsWith(digits)) || (rest.includes(' ') && rest.split(/\s+/).every((word) => values.some(([, , one]) => one.split(/\s+/).includes(word)))));
}

const wordsOf = (text) => text.replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase().split(/[^\p{L}]+/u).filter((word) => word.length > 2);
const isRelated = (field, key) => wordsOf(key).some((word) => wordsOf(field).some((other) => word.startsWith(other) || other.startsWith(word)));

function strayed(typed, leaves, field) {
  const text = latin(typed).trim();
  const number = plainNumber(text);
  const values = leaves.map(([key, value]) => [key, value, latin(value ?? '').trim()]);
  if (values.some(([, , value]) => value === text || (isNumber(number) && isNumber(plainNumber(value)) && Number(plainNumber(value)) === Number(number)))) return undefined;
  if (isNumber(number) && /[.,]/.test(text)) {
    const [key, value, plain] = values.find(([, , one]) => isNumber(one) && digitsOf(one).replace(/^0+|0+$/g, '') === digitsOf(number).replace(/^0+|0+$/g, '')) ?? [];
    const times = Math.round((Number(plain) / Number(number)) * 1000) / 1000;
    if (key === undefined || (WITH_DOTS.test(text) && digitsOf(text) === plain) || (times >= 100 && SMALLER_UNIT.test(key)) || METRIC[times]?.test(key) || (digitsOf(number).length <= 2 && !isRelated(field, key))) return undefined;
    return [key, value, [100, 1000].includes(times) ? `, which is right only where the server counts in ${times === 100 ? 'hundredths' : 'thousandths'}` : ''];
  }
  const isMeant = (key) => isRelated(field, key) || (FREE_TEXT.test(key) && !text.includes('@'));
  const cut = text.length >= 8 && !isNumber(number) && values.find(([key, , value]) => value.length >= 4 && value.length < text.length && text.startsWith(value) && isMeant(key));
  return cut && !isSentInParts(text, cut[2], values) ? [cut[0], cut[1], ''] : undefined;
}

function typedAndSent(steps, changes) {
  const typed = steps.flatMap((step) => typedIn(step).map((one) => ({ field: one[1].replace(/^\s*(?:enter|type)\s+|\s*:\s*$/gi, ''), text: typedBy(one) })));
  const found = new Set();
  for (const change of changes) {
    const all = sentLeaves(change).filter(([, value]) => value !== null);
    const wasSent = (text) => all.some(([, value]) => `${value}`.trim() === text);
    const leaves = all.filter(([key, value]) => !isSecret(key) && !typed.some(({ text }) => text === `${value}`.trim()));
    for (const { field, text } of typed.filter(({ text }) => !wasSent(text))) {
      const [key, value, but] = strayed(text, leaves, field) ?? [];
      if (key !== undefined && !isSecret(field)) found.add(`Typed ${quoted(text)} into ${field ? `"${field}"` : 'the only field'}, and ${change.method} ${address(change.uri)} sent \`${key}: ${typeof value === 'string' ? quoted(value) : value}\`${but}.`);
    }
  }
  return [...found].slice(0, MOST_NOTES);
}

function others(old, record) {
  const own = names(record);
  return [...old.values()].filter((other) => other !== record && other.list === record.list).flatMap(names).filter((name) => !own.includes(name));
}

function around(lines, own, foreign) {
  const isForeign = (line) => !own.includes(line) && foreign.some((name) => says(line, name));
  const [after, all] = [new Set(own), new Set(own)];
  for (const line of own) {
    const at = lines.indexOf(line);
    for (let next = at + 1; next < lines.length && next <= at + MOST_BESIDE && !isForeign(lines[next]); next += 1) [after, all].forEach((some) => some.add(lines[next]));
    for (let before = at - 1; before >= 0 && before >= at - MOST_BESIDE && !isForeign(lines[before]); before -= 1) all.add(lines[before]);
  }
  return { after: [...after], all: [...all] };
}

function isAbout(line, value, key, leaves) {
  const number = typeof value === 'string' && isNumber(value) ? Number(value) : value;
  if (typeof number !== 'number') return true;
  const [text, plain] = [line.toLowerCase(), plainLine(line)];
  if (key.split(/[._]|(?=[A-Z])/).some((word) => word.length > 2 && text.includes(word.toLowerCase().replace(/s$/, '')))) return true;
  if (UNIT.test(plain.slice(plain.indexOf(`${number}`) + `${number}`.length))) return false;
  if (!Number.isInteger(number) || Math.abs(number) >= 100) return true;
  return Math.abs(number) > 1 && Object.values(leaves).filter((one) => one !== null && one !== '' && Number(one) === number).length === 1;
}

function saysMore(line, record) {
  const own = names(record);
  const afterItsName = (text) => own.filter((name) => says(text, name)).reduce((rest, name) => rest.split(name).at(-1), text);
  const unknown = (text) => Object.values(record.leaves).filter((value) => `${value ?? ''}`.length > 1).reduce((rest, value) => rest.replaceAll(`${value}`, ' '), afterItsName(text));
  const isWord = (part) => /\p{L}{3}/u.test(part) && !/\p{N}/u.test(part) && part.trim().split(/\s+/).length <= STATUS_WORDS;
  return !/, button\b/.test(line) && [...line.matchAll(/"([^"]*)"/g)].some(([, text]) => unknown(text).split(/[,·•|\n]/).some(isWord));
}

function differences(old, now, lines, { hasSeen, isCut, isPaged, isElsewhere, change }) {
  const text = lines.join('\n');
  const shown = (record) => names(record).filter((name) => says(text, name));
  const found = [];
  const lists = new Set([...old.values()].filter((record) => shown(record).length > 0).map(({ list }) => list));
  const isPart = (list) => MORE_ELSEWHERE.test(text) || [...old.values()].some((record) => record.list === list && now.has(record.path) && names(record).length > 0 && shown(record).length === 0);
  const isChanged = ({ leaves }) => ID.some((key) => urlOf(change.uri).pathname.split('/').includes(`${leaves[key]}`));
  for (const [path, record] of old) {
    const known = shown(record);
    if (known.length === 0) continue;
    const next = now.get(path);
    if (!next) {
      const others = [...now.values()].flatMap(names);
      const gone = known.filter((name) => !others.includes(name) && !isElsewhere(name) && lines.some((line) => says(line, name) && hasSeen([line])));
      if (path.endsWith(']') && !path.endsWith('#0]') && gone.length > 0 && (!isPaged || isChanged(record))) found.push(`no longer has ${quoted(gone[0])}`);
      continue;
    }
    const own = lines.filter((line) => known.some((name) => says(line, name)));
    const { after, all } = around(lines, own, others(old, record));
    const beside = path.endsWith(']') ? all : lines;
    for (const [key, value] of Object.entries(record.leaves)) {
      const fresh = next.leaves[key];
      const name = key.split('.').at(-1);
      if (fresh === value || fresh === undefined || isSecret(name) || COUNTS_ITSELF.test(name) || (value !== null && typeof value === 'object')) continue;
      const isNew = (path ? all : lines).some((line) => says(line, fresh));
      const isOld = !isNew && (path ? after : lines).some((line) => says(line, value) && isAbout(line, value, name, record.leaves));
      const isStill = !isOld && !isNew && STATUS.test(name) && ONE_WORD.test(fresh) && ONE_WORD.test(value) && own.length > 0 && hasSeen(beside) && beside.some((line) => (line !== lines[0] || own.includes(line)) && saysMore(line, record));
      const about = known.find((one) => one !== value);
      if (isOld || isStill) found.push(`has \`${name}\` ${quoted(fresh)} instead of ${quoted(value)}${about ? ` for ${quoted(about)}` : ''}`);
    }
  }
  for (const [path, record] of isCut || (isPaged && change.method !== 'POST') ? [] : now) {
    if (isPart(record.list)) continue;
    const [name] = names(record);
    if (!old.has(path) && path.endsWith(']') && lists.has(record.list) && name && !names(record).some((one) => says(text, one))) found.push(`also has ${quoted(name)}`);
  }
  return found;
}

export class AppTruth {
  #live;
  #app;
  #requests;

  constructor(live, app, requests) {
    this.#live = live;
    this.#app = app;
    this.#requests = requests;
  }

  remember(screens) {
    const { known } = this.#app;
    known.looks = [...(known.looks ?? []), ...screens.map((screen) => ({ at: screen.at * 1000, lines: new Set(textsOn(screen)) }))].slice(-MOST_LOOKS);
  }

  async strayed(steps, madeUp) {
    if (!steps.some((step) => typedIn(step).length > 0)) return [];
    const changes = (await this.#requests.since()).filter(isChange).slice(-MOST_ASKED);
    const sent = await Promise.all(changes.map(async (one) => {
      const { requestBody, request } = await this.#requests.whole(one);
      return { method: one.method, uri: one.uri, body: bodyOf(requestBody), headers: request?.headers };
    }));
    return typedAndSent(steps, [...madeUp, ...sent]);
  }

  async changed() {
    return (await this.#requests.recorded()).findLast(isSaved);
  }

  async old(screen, changedElsewhere) {
    const { known } = this.#app;
    const all = await this.#requests.recorded();
    const own = all.findLast(isSaved);
    const isElsewhere = changedElsewhere !== undefined && !(own?.startTime > changedElsewhere.startTime);
    const last = isElsewhere ? changedElsewhere : own;
    const lines = textsOn(screen);
    const key = JSON.stringify([last?.id, all.length, lines]);
    if (!last || lines.length === 0 || known.truth === key) return [];
    known.truth = key;
    const since = last.response?.endTime ?? last.startTime;
    const asked = groups(all.filter(isRead));
    const before = [...asked.values()].map((some) => ({ old: some.findLast((one) => one.startTime < last.startTime), now: some.findLast((one) => one.startTime > since) })).filter(({ old }) => old);
    const latest = before.sort((one, two) => two.old.startTime - one.old.startTime).slice(0, MOST_READ);
    const text = lines.join('\n');
    const read = await Promise.all(latest.map(async (pair) => {
      const whole = await this.#requests.whole(pair.old);
      const records = recordsOf(jsonOf(bodyOf(whole.responseBody)));
      return { ...pair, whole, records, share: [...records.values()].flatMap(names).filter((name) => says(text, name)).length };
    }));
    const near = read.filter(({ share }) => share > 0).sort((one, two) => two.share - one.share).slice(0, MOST_ASKED);
    const hasSeen = (own) => (known.looks ?? []).some(({ at, lines: seen }) => at < last.startTime && own.every((line) => seen.has(line)));
    const later = await Promise.all(all.filter((one) => isRead(one) && one.startTime > since).slice(-MOST_READ).map(async (one) => ({ uri: one.uri, body: await this.#body(one) })));
    const elsewhere = later.map(({ uri, body }) => ({ uri, names: new Set([...recordsOf(jsonOf(body)).values()].flatMap(names)) }));
    const found = await Promise.all(near.map(async ({ old, now, whole, records }) => {
      const body = now ? await this.#body(now) : await this.#again(whole);
      const fresh = body && jsonOf(body);
      const isElsewhere = (name) => elsewhere.some((one) => one.uri !== old.uri && one.names.has(name));
      const place = { hasSeen, isElsewhere, isCut: /down/.test(screen.further ?? ''), isPaged: PAGED.test(old.uri) || HAS_PAGES.test(body ?? ''), change: last };
      const wrong = fresh ? differences(records, recordsOf(fresh), lines, place) : [];
      return wrong.length > 0 && `\`${old.method} ${address(old.uri)}\` ${[...new Set(wrong)].slice(0, MOST_NOTES).join(', ')}, ${now ? 'which the app has received already' : 'and the app has not asked again'}`;
    }));
    const wrong = found.filter(Boolean);
    return wrong.length === 0 ? [] : [`This screen is older than \`${last.method} ${address(last.uri)}\`${isElsewhere ? ` by ${last.by}` : ''}: ${wrong.join('; ')}.`];
  }

  async #body(one) {
    return bodyOf((await this.#requests.whole(one)).responseBody);
  }

  async #again({ uri, request = {} }) {
    const headers = Object.fromEntries(Object.entries(request.headers ?? {}).filter(([name]) => !NOT_SENT.test(name)).map(([name, values]) => [name, [values].flat().join(', ')]));
    const reply = await fetch(uri.replace('//10.0.2.2', '//127.0.0.1'), { headers, redirect: 'error', signal: AbortSignal.timeout(ASKS_FOR) }).catch(() => null);
    if (!reply?.ok || Number(reply.headers.get('content-length') ?? 0) > LARGEST) return undefined;
    return reply.text().catch(() => undefined);
  }
}

function isSaved(one) {
  return isChange(one) && one.response?.statusCode < 300 && !onlyCounts(urlOf(one.uri).pathname);
}

function isRead({ method, response: { statusCode, headers } = {} }) {
  return method === 'GET' && statusCode === 200 && /json/i.test(typeOf(headers));
}

function groups(requests) {
  const found = new Map();
  for (const one of requests) found.set(one.uri, [...(found.get(one.uri) ?? []), one]);
  return found;
}
