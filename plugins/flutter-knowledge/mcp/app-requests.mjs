import { gunzipSync } from 'node:zlib';
import { sendGet } from './app-dio.mjs';

const SECRET = /pass(?:word|code|phrase|wd)|token|secret|api_?key|authorization|session|cookie|card_?number|iban|(?:^|_)(?:otp|pin|cvv|cvc)(?:_|$)/;
const NOT_RECORDED = 'The requests of this app cannot be recorded. That works for apps with dart:io, so not on the web.';
const MAX_KEPT = 200;
const MAX_LISTED = 30;
const MAX_BODIES = 3;
const MAX_BODY = 6000;
const MAX_TEXT = 200;
const MAX_FAILURE = 300;

function isSecret(key) {
  return SECRET.test(key.replace(/([a-z\d])([A-Z])/g, '$1_$2').toLowerCase());
}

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
  return typeof value === 'string' && value.length > MAX_TEXT ? `${value.slice(0, MAX_TEXT)}…` : value;
}

export function address(uri) {
  const url = new URL(uri);
  const query = [...url.searchParams].map(([key, value]) => `${key}=${isSecret(key) ? '(hidden)' : value.slice(0, 60)}`).join('&');
  return `${url.host}${url.pathname}${query ? `?${query}` : ''}`;
}

function bodyText(bytes, headers = {}) {
  const type = Object.entries(headers).find(([name]) => name.toLowerCase() === 'content-type')?.[1]?.join(';') ?? '';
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
  if (/text|xml|html/.test(type)) return `${text.replace(/\s+/g, ' ').slice(0, 300)}…`;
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

  async record() {
    if (!this.possible) return false;
    const { enabled } = await this.#ask('httpEnableTimelineLogging');
    if (!enabled) await this.#ask('httpEnableTimelineLogging', { enabled: 'true' });
    const { timestamp, requests } = await this.#ask('getHttpProfile');
    if (requests.length > MAX_KEPT) await this.#ask('clearHttpProfile');
    this.#since = timestamp;
    return !enabled;
  }

  async all() {
    return this.possible ? (await this.#ask('getHttpProfile')).requests : [];
  }

  async failed(since, most) {
    if (!this.possible || (await this.record())) return [];
    const failed = (await this.all()).filter(({ startTime, request, response }) => startTime > since && (request?.error || response?.error || response?.statusCode >= 400));
    return Promise.all(failed.slice(-most).map(async (request) => (await this.bodies(request)).replace(/\s+/g, ' ').slice(0, MAX_FAILURE)));
  }

  async since() {
    if (!this.possible) return [];
    const { requests } = await this.#ask('getHttpProfile', { updatedSince: `${this.#since}` });
    return requests.filter(({ startTime }) => startTime > this.#since);
  }

  async pending() {
    return (await this.since()).filter(({ request, response }) => !request?.error && !response?.error && !response?.endTime).map(({ id }) => id);
  }

  line(sent) {
    const { startTime, endTime, request = {}, response = {} } = sent;
    const answered = response.statusCode && !(request.error ?? response.error);
    return `${this.#outcome(sent)}${answered ? `, ${Math.round(((response.endTime ?? endTime) - startTime) / 1000)} ms` : ''}`;
  }

  lines(requests) {
    const alike = new Map();
    for (const sent of requests) alike.set(this.#outcome(sent), [...(alike.get(this.#outcome(sent)) ?? []), sent]);
    return [...alike].map(([outcome, sent]) => (sent.length > 1 ? `${outcome}, ${sent.length} times` : this.line(sent[0])));
  }

  #outcome({ method, uri, request = {}, response = {} }) {
    const failure = request.error ?? response.error;
    return `${method} ${address(uri)} ${failure ? `failed: ${failure}` : response.statusCode || 'no answer yet'}`;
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
    await this.record();
    const note = await sendGet(this.#live, this.#app, path);
    const wanted = path.split('?')[0].replace(/\/$/, '');
    const sent = (await this.since()).findLast(({ method, uri }) => method === 'GET' && new URL(uri).pathname.replace(/\/$/, '').endsWith(wanted));
    return sent ? `${note}${await this.bodies(sent)}` : `The app answered \`${path}\` without a request that could be recorded, from a cache or a native client.`;
  }

  async report(find) {
    if (!this.possible) return NOT_RECORDED;
    if (await this.record()) return 'Recording the requests of the app from now on. Repeat what sends the request, with `drive_app` or by asking the user, and call this again.';
    const all = await this.all();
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
