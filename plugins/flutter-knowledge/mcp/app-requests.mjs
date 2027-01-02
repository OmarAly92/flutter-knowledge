import { gunzipSync } from 'node:zlib';
import { sendGet } from './app-dio.mjs';
import { isSecret, withoutKeys } from './secrets.mjs';

const ONLY_COUNTS = /(?:^|\/)(?:analytics|events?|stat(?:istic)?s|track(?:ing)?|telemetry|metrics|logs?|beacons?|heartbeats?|ping|presence|devices?|(?:push|fcm|device)[-_]?tokens?)(?:\/|$)/i;
const NOT_RECORDED = 'The requests of this app cannot be recorded. That works for apps with dart:io, so not on the web.';
const MAX_KEPT = 200;
const MAX_LISTED = 30;
const MAX_BODIES = 3;
const MAX_BODY = 6000;
const MAX_TEXT = 200;
const MAX_FAILURE = 300;
const LATER = Number.MAX_SAFE_INTEGER;
const SWITCHED = 101;
const READS = ['GET', 'HEAD', 'OPTIONS'];
const NO_BODY = [204, 304];
const UNREAD = 500000;
const EVENTS = /^text\/event-stream/i;
const OF_THE_SYSTEM = /\s*\(OS Error: .*?, errno = \d+\)|, address = \S+, port = \d+/g;

function hidden(value) {
  return `(hidden, ${`${value}`.length} characters)`;
}

function gaps(items) {
  const keys = new Set(items.flatMap((item) => Object.keys(item)));
  return [...keys].filter((key) => items.some((item) => item[key] === null || item[key] === undefined));
}

function shorten(value, key = '') {
  if (Array.isArray(value)) {
    const items = value.slice(0, 2).map((item) => shorten(item, key));
    if (value.length <= 2) return items;
    const objects = value.every((item) => item && typeof item === 'object' && !Array.isArray(item));
    const empty = objects ? gaps(value) : [];
    return [...items, `…${value.length - 2} more${empty.length > 0 ? `. Null or missing in some of the ${value.length}: ${empty.join(', ')}` : ''}`];
  }
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([name, item]) => [name, shorten(item, name)]));
  if (value !== null && typeof value !== 'boolean' && isSecret(key)) return hidden(value);
  if (typeof value !== 'string') return value;
  const shown = withoutKeys(value.slice(0, 4 * MAX_TEXT));
  return shown.length > MAX_TEXT ? `${shown.slice(0, MAX_TEXT)}…` : shown;
}

export function urlOf(uri) {
  if (URL.canParse(uri)) return new URL(uri);
  const [pathname, query] = uri.split('?');
  return { host: '', pathname, searchParams: new URLSearchParams(query) };
}

export function address(uri) {
  const url = urlOf(uri);
  const query = [...url.searchParams].map(([key, value]) => `${key}=${isSecret(key) ? '(hidden)' : value.slice(0, 60)}`).join('&');
  return withoutKeys(`${url.host}${url.pathname}${query ? `?${query}` : ''}`);
}

export function typeOf(headers = {}) {
  return Object.entries(headers).find(([name]) => name.toLowerCase() === 'content-type')?.[1]?.join(';') ?? '';
}

function isAnswered({ method, response: { startTime, endTime, statusCode, headers, contentLength } = {} }, now) {
  if (endTime || statusCode === SWITCHED || EVENTS.test(typeOf(headers))) return true;
  const isEmpty = method === 'HEAD' || contentLength === 0 || NO_BODY.includes(statusCode);
  return Boolean(statusCode) && (isEmpty || (statusCode >= 400 && now - startTime > UNREAD));
}

function isJson(text) {
  try {
    JSON.parse(text);
    return true;
  } catch {
    return false;
  }
}

export function onlyCounts(path) {
  return ONLY_COUNTS.test(path);
}

export function isChange({ method }) {
  return !['GET', 'HEAD', 'OPTIONS'].includes(method);
}

function isCheck({ method, response = {} }) {
  return method === 'HEAD' && response.statusCode < 400;
}

function failureOf({ request = {}, response = {} }) {
  const failure = response.statusCode === SWITCHED ? undefined : (request.error ?? response.error);
  return failure && `${failure}`.replace(OF_THE_SYSTEM, '');
}

export function shownBody(text, isBrief) {
  try {
    const value = shorten(JSON.parse(text));
    const line = JSON.stringify(value);
    if (isBrief) return line.length > MAX_FAILURE ? `${line.slice(0, MAX_FAILURE)}…` : line;
    const shown = line.length > 300 ? JSON.stringify(value, null, 1) : line;
    return shown.length > MAX_BODY ? `${shown.slice(0, MAX_BODY)}\n…cut here.` : shown;
  } catch {
    const line = withoutKeys(text.slice(0, 4 * MAX_FAILURE).replace(/\s+/g, ' '));
    return line.length > MAX_FAILURE ? `${line.slice(0, MAX_FAILURE)}…` : line;
  }
}

function unzipped(bytes) {
  const raw = Buffer.from(bytes ?? []);
  return raw[0] === 0x1f && raw[1] === 0x8b ? gunzipSync(raw) : raw;
}

export function bodyOf(bytes) {
  return unzipped(bytes).toString();
}

function bodyText(bytes, headers) {
  const type = typeOf(headers);
  const body = unzipped(bytes);
  if (body.length === 0) return 'empty';
  const text = body.toString();
  if (isJson(text)) return shownBody(text);
  if (type.includes('urlencoded')) return JSON.stringify(shorten(Object.fromEntries(new URLSearchParams(text))));
  if (type.includes('multipart')) {
    const parts = [...text.matchAll(/name="([^"]+)"(?:; filename="([^"]+)")?/g)].map(([, name, file]) => (file ? `${name} (file ${file})` : name));
    return `a form with ${parts.join(', ')}`;
  }
  if (/text|xml|html/.test(type)) return `${withoutKeys(text.slice(0, 1200).replace(/\s+/g, ' ')).slice(0, 300)}…`;
  return `${type || 'unknown type'}, ${Math.ceil(body.length / 1024)} KB`;
}

export class AppRequests {
  #live;
  #app;
  #since;
  #hadMany = false;

  constructor(live, app) {
    this.#live = live;
    this.#app = app;
  }

  get possible() {
    return this.#app.http;
  }

  async now() {
    return this.possible ? (await this.#ask('getHttpProfile', { updatedSince: `${LATER}` })).timestamp : undefined;
  }

  async follow(since) {
    if (!this.possible) return;
    await this.#record();
    this.#since = since ?? (await this.#startAfresh());
  }

  async #record() {
    const { enabled } = await this.#ask('httpEnableTimelineLogging');
    if (!enabled) await this.#ask('httpEnableTimelineLogging', { enabled: 'true' });
    return !enabled;
  }

  async #startAfresh() {
    const { timestamp, requests } = await this.#ask('getHttpProfile');
    this.#hadMany = requests.length > MAX_KEPT;
    if (this.#hadMany) await this.#ask('clearHttpProfile');
    return timestamp;
  }

  async #all() {
    return (await this.#ask('getHttpProfile')).requests;
  }

  async recorded() {
    return this.possible ? this.#all() : [];
  }

  whole({ id }) {
    return this.#ask('getHttpProfileRequest', { id });
  }

  async failed(since, most) {
    if (!this.possible || (await this.#record())) return [];
    const failed = (await this.#all()).filter((sent) => sent.startTime > since && (failureOf(sent) || sent.response?.statusCode >= 400));
    return Promise.all(failed.slice(-most).map(async (request) => (await this.bodies(request)).replace(/\s+/g, ' ').slice(0, MAX_FAILURE)));
  }

  async #recent() {
    if (!this.possible) return { sent: [] };
    const { requests, timestamp } = await this.#ask('getHttpProfile', { updatedSince: `${this.#since}` });
    return { sent: requests.filter(({ startTime }) => startTime > this.#since), now: timestamp };
  }

  async any() {
    return this.#hadMany || !this.possible || (await this.#all()).some(({ method }) => method !== 'HEAD');
  }

  async since() {
    return (await this.#recent()).sent;
  }

  async pending(since = Infinity) {
    const { sent, now } = await this.#recent();
    const endOf = ({ response }) => response?.endTime ?? response?.startTime ?? Infinity;
    const isOpen = (one) => !failureOf(one) && !isAnswered(one, now);
    const changed = Math.max(0, ...sent.filter(({ method }) => !READS.includes(method)).map((one) => (isOpen(one) ? Infinity : failureOf(one) ? 0 : endOf(one))));
    const isNews = (one) => !isOpen(one) && !failureOf(one) && one.response?.statusCode < 400 && endOf(one) > Math.max(since, changed);
    const isRepeat = ({ id, method, uri, startTime }) => method === 'GET' && sent.some((other) => other.id !== id && other.method === method && other.uri === uri && isNews(other) && endOf(other) <= startTime);
    return { now, open: sent.filter(isOpen).map((one) => ({ id: one.id, name: `${one.method} ${one.uri}`, age: (now - one.startTime) / 1000, isRepeat: isRepeat(one) })) };
  }

  line(sent) {
    const { startTime, response: { endTime } = {} } = sent;
    return `${this.#outcome(sent)}${endTime && !failureOf(sent) ? `, ${Math.round((endTime - startTime) / 1000)} ms` : ''}`;
  }

  lines(requests) {
    const alike = new Map();
    for (const sent of requests.filter((one) => !isCheck(one))) alike.set(this.#outcome(sent), [...(alike.get(this.#outcome(sent)) ?? []), sent]);
    return [...alike].map(([outcome, sent]) => (sent.length > 1 ? `${outcome}, ${sent.length} times` : this.line(sent[0])));
  }

  #outcome(sent) {
    const failure = failureOf(sent);
    return `${sent.method} ${address(sent.uri)} ${failure ? `failed: ${withoutKeys(failure)}` : sent.response?.statusCode || 'no answer yet'}`;
  }

  async bodies(request) {
    const { requestBody, responseBody, request: sent, response: received, ...rest } = await this.#ask('getHttpProfileRequest', { id: request.id });
    return [
      this.line({ ...rest, request: sent, response: received }),
      ...(requestBody?.length > 0 ? [`Sent: ${bodyText(requestBody, sent?.headers)}`] : []),
      ...(received?.statusCode ? [`Received: ${bodyText(responseBody, received.headers)}`] : []),
    ].join('\n');
  }

  async send(path) {
    if (!this.possible) return NOT_RECORDED;
    await this.follow(await this.now());
    const note = await sendGet(this.#live, this.#app, path);
    const wanted = path.split('?')[0].replace(/\/$/, '');
    const sent = (await this.since()).findLast(({ method, uri }) => method === 'GET' && urlOf(uri).pathname.replace(/\/$/, '').endsWith(wanted));
    return sent ? `${note}${await this.bodies(sent)}` : `The app answered \`${path}\` without a request that could be recorded, from a cache or a native client.`;
  }

  async report(find) {
    const madeUp = (this.#app.known?.madeUp ?? []).filter((line) => !find || line.split('\n')[0].toLowerCase().includes(find.toLowerCase()));
    const sent = await this.#sent(find, madeUp.length > 0);
    if (madeUp.length === 0) return sent;
    const lines = find ? madeUp.slice(-MAX_BODIES) : madeUp.map((line) => `- ${line.split('\n')[0]}`);
    return [sent, `Answered with made-up replies, so the server never saw them:\n${lines.join(find ? '\n\n' : '\n')}`].filter(Boolean).join('\n\n');
  }

  async #sent(find, isOptional) {
    if (!this.possible) return NOT_RECORDED;
    if (await this.#record()) return 'Recording the requests of the app from now on. Repeat what sends the request, with `drive_app` or by asking the user, and call this again.';
    const recorded = await this.#all();
    const all = find ? recorded : recorded.filter((sent) => !isCheck(sent));
    if (all.length === 0 && recorded.length > 0) return 'The app has only checked its connection (`HEAD`) since the recording started.';
    if (all.length === 0) return 'The app has sent no request since the recording started, or it uses a native client, which cannot be recorded.';
    if (!find) return [...all.slice(-MAX_LISTED).map((request) => `- ${this.line(request)}`), `Pass \`find\` for the bodies${all.length < recorded.length ? ', or `HEAD` for the checks that are left out here' : ''}.`].join('\n');
    const matches = all.filter((request) => this.line(request).toLowerCase().includes(find.toLowerCase()));
    if (matches.length === 0 && isOptional) return '';
    if (matches.length === 0) return `No recorded request matches "${find}". The recorded ones are:\n${all.slice(-MAX_LISTED).map((request) => `- ${this.line(request)}`).join('\n')}`;
    const latest = new Map();
    for (const request of matches) {
      const key = `${request.method} ${address(request.uri)} ${request.response?.statusCode}`;
      latest.delete(key);
      latest.set(key, request);
    }
    const shown = await Promise.all([...latest.values()].slice(-MAX_BODIES).map((request) => this.bodies(request)));
    const older = latest.size > MAX_BODIES ? [`${latest.size - MAX_BODIES} older ones match too.`] : [];
    return [...older, ...shown].join('\n\n');
  }

  #ask(method, args) {
    return this.#live.ask(this.#app, `ext.dart.io.${method}`, args);
  }
}
