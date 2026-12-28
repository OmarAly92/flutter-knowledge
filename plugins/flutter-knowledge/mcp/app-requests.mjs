import { gunzipSync } from 'node:zlib';
import { sendGet } from './app-dio.mjs';
import { isSecret, withoutKeys } from './secrets.mjs';

const NOT_RECORDED = 'The requests of this app cannot be recorded. That works for apps with dart:io, so not on the web.';
const MAX_KEPT = 200;
const MAX_LISTED = 30;
const MAX_BODIES = 3;
const MAX_BODY = 6000;
const MAX_TEXT = 200;
const MAX_FAILURE = 300;
const LATER = Number.MAX_SAFE_INTEGER;
const SWITCHED = 101;
const EVENTS = /^text\/event-stream/i;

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

export function address(uri) {
  const url = new URL(uri);
  const query = [...url.searchParams].map(([key, value]) => `${key}=${isSecret(key) ? '(hidden)' : value.slice(0, 60)}`).join('&');
  return withoutKeys(`${url.host}${url.pathname}${query ? `?${query}` : ''}`);
}

function typeOf(headers = {}) {
  return Object.entries(headers).find(([name]) => name.toLowerCase() === 'content-type')?.[1]?.join(';') ?? '';
}

function isAnswered({ endTime, statusCode, headers } = {}) {
  return Boolean(endTime) || statusCode === SWITCHED || EVENTS.test(typeOf(headers));
}

function failureOf({ request = {}, response = {} }) {
  return response.statusCode === SWITCHED ? undefined : (request.error ?? response.error);
}

function bodyText(bytes, headers) {
  const type = typeOf(headers);
  const raw = Buffer.from(bytes ?? []);
  if (raw.length === 0) return 'empty';
  const body = raw[0] === 0x1f && raw[1] === 0x8b ? gunzipSync(raw) : raw;
  const text = body.toString();
  try {
    const value = shorten(JSON.parse(text));
    const line = JSON.stringify(value);
    const shown = line.length > 300 ? JSON.stringify(value, null, 1) : line;
    return shown.length > MAX_BODY ? `${shown.slice(0, MAX_BODY)}\n…cut here.` : shown;
  } catch {}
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
    if (requests.length > MAX_KEPT) await this.#ask('clearHttpProfile');
    return timestamp;
  }

  async #all() {
    return (await this.#ask('getHttpProfile')).requests;
  }

  async failed(since, most) {
    if (!this.possible || (await this.#record())) return [];
    const failed = (await this.#all()).filter((sent) => sent.startTime > since && (failureOf(sent) || sent.response?.statusCode >= 400));
    return Promise.all(failed.slice(-most).map(async (request) => (await this.bodies(request)).replace(/\s+/g, ' ').slice(0, MAX_FAILURE)));
  }

  async since() {
    if (!this.possible) return [];
    const { requests } = await this.#ask('getHttpProfile', { updatedSince: `${this.#since}` });
    return requests.filter(({ startTime }) => startTime > this.#since);
  }

  async pending() {
    return (await this.since()).filter((sent) => !failureOf(sent) && !isAnswered(sent.response)).map(({ id }) => id);
  }

  line(sent) {
    const { startTime, response: { endTime } = {} } = sent;
    return `${this.#outcome(sent)}${endTime && !failureOf(sent) ? `, ${Math.round((endTime - startTime) / 1000)} ms` : ''}`;
  }

  lines(requests) {
    const alike = new Map();
    for (const sent of requests) alike.set(this.#outcome(sent), [...(alike.get(this.#outcome(sent)) ?? []), sent]);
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
    const sent = (await this.since()).findLast(({ method, uri }) => method === 'GET' && new URL(uri).pathname.replace(/\/$/, '').endsWith(wanted));
    return sent ? `${note}${await this.bodies(sent)}` : `The app answered \`${path}\` without a request that could be recorded, from a cache or a native client.`;
  }

  async report(find) {
    if (!this.possible) return NOT_RECORDED;
    if (await this.#record()) return 'Recording the requests of the app from now on. Repeat what sends the request, with `drive_app` or by asking the user, and call this again.';
    const all = await this.#all();
    if (all.length === 0) return 'The app has sent no request since the recording started, or it uses a native client, which cannot be recorded.';
    if (!find) return [...all.slice(-MAX_LISTED).map((request) => `- ${this.line(request)}`), 'Pass `find` for the bodies.'].join('\n');
    const matches = all.filter((request) => this.line(request).toLowerCase().includes(find.toLowerCase()));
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
