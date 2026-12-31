import { readFileSync } from 'node:fs';
import { STATUS_CODES } from 'node:http';
import { dioClients, registered } from './app-dio.mjs';
import { fileIn } from './app-photos.mjs';
import { address, shownBody, urlOf } from './app-requests.mjs';
import { dart } from './live-app.mjs';
import { Refusal } from './refusal.mjs';

const MAX_ANSWERS = 5;
const STEP = /^fake\s+(?:(get|post|put|patch|delete|head)(?:\s+|(?=:)))?(\S*?):(?:\s+(.*))?$/is;
const ONE_PART = /^(?:\*|:\w+|\{\w+\})$/;
const FROM_FILE = /^(?:([2-5]\d\d)\s+)?([^\s[{].*\.json["'`]?)$/is;
const LONG = 400;
const MOST_SENT = 20000;
const MOST_KEPT = 40;
const HELD = -1;
const CHANGES = ['POST', 'PUT', 'PATCH', 'DELETE'];
const RENEWS = [
  String.raw`(?:refresh|renew)[_-]?(?:access[_-]?)?(?:auth|session|jwt|token|login|credential)s?(?![a-z])`,
  String.raw`(?:^|/)(?:auth|oauth2?|identity|sso)(?:/[\w.-]+)*/(?:refresh|renew)\w*/?$`,
  String.raw`(?:^|/)(?:sessions?|tokens?|jwt|login|sign-?in)/(?:refresh|renew)\w*/?$`,
  String.raw`(?:^|/)(?:refresh|renew)/(?:access[_-]?)?(?:auth|session|token)/?$`,
  String.raw`^(?:/(?:api|rest|app|mobile|v\d+(?:\.\d+)?))*/(?:refresh|token)/?$`,
  String.raw`(?:^|/)(?:oauth2?|auth|connect|openid-connect)/token/?$`,
].join('|');
const AFTER_A_REFUSAL = String.raw`refresh|renew|extend|rotate|reissue|prolong|exchange|(?:^|/)tokens?(?:$|/)`;
const ENDS_SESSION = 'log[_-]?(?:out|off)|sign[_-]?(?:out|off)|revoke|invalidate|blacklist';
export function renews(path, wasRefused) {
  const isLike = (form) => new RegExp(form, 'i').test(path);
  return !isLike(ENDS_SESSION) && (isLike(RENEWS) || (wasRefused && isLike(AFTER_A_REFUSAL)));
}
export const RENEWAL = (path, wasRefused) => `(!RegExp(${dart(ENDS_SESSION)}, caseSensitive: false).hasMatch(${path}) &&
      (RegExp(${dart(RENEWS)}, caseSensitive: false).hasMatch(${path}) || (RegExp(${dart(AFTER_A_REFUSAL)}, caseSensitive: false).hasMatch(${path}) && ${wasRefused})))`;
const SOON = 5000;
export const REFUSED_LATELY = `HttpProfiler.serializeHttpProfileRequests(DateTime.now().microsecondsSinceEpoch - ${SOON * 1000}).any((one) => (one['response'] as Map?)?['statusCode'] == 401)`;
const RENEWED_EVERY = 20000;
const MOST_SOCKETS = 20;
export const CLOSED_FOR_NOW = 'closed while nobody watches';
const FORM =
  '`fake /trips: <reply>`, with `loading`, `empty`, `offline`, a status such as `500`, or a status and a body such as `422 {"message": "Full"}` as the reply. The path of a `.json` file stands for its body, and `again` for the last reply to that request';

const INSTALL = (clients) => `() {
  final fakes = <String, Map<String, dynamic>>{};
  final answers = <String, int>{};
  final told = <String>[];
  final passed = <String>[];
  final renewed = <String>[];
  final held = <void Function()>[];
  final undo = <void Function()>[];
  var limit = Timer(Duration.zero, () {});

  bool changes(RequestOptions options) => !const ['GET', 'HEAD'].contains(options.method.toUpperCase());

  String sentIn(RequestOptions options) {
    final dynamic data = options.data;
    if (data == null || !changes(options)) return '';
    final dynamic given = '\${data.runtimeType}' != 'FormData' ? data : {
      for (final field in data.fields) '\${field.key}': field.value,
      for (final file in data.files) '\${file.key}': '(file \${file.value.filename})',
    };
    try {
      return given is String ? given : jsonEncode(given);
    } catch (_) {
      return '\$given';
    }
  }

  void tell(Map<String, dynamic> fake, RequestOptions options, [int lists = 0]) {
    final sent = sentIn(options);
    told.add(jsonEncode([fake['id'], options.method, '\${options.uri}', lists, sent.length > ${MOST_SENT} ? sent.substring(0, ${MOST_SENT}) : sent, fake['shown']]));
  }

  var refusedAt = DateTime(0);

  void note(int? status) {
    if (status == 401) refusedAt = DateTime.now();
  }

  bool renews(RequestOptions options) {
    final path = options.uri.path;
    if (options.method.toUpperCase() == 'DELETE' || RegExp(${dart(ENDS_SESSION)}, caseSensitive: false).hasMatch(path)) return false;
    final sent = sentIn(options);
    final grant = RegExp(r'"grant_?type"\s*:\s*"([^"]*)"', caseSensitive: false).firstMatch(sent)?.group(1);
    if (grant != null) return grant.contains('refresh');
    if (RegExp(r'"refresh(?:[_-]?token)?"\s*:\s*"', caseSensitive: false).hasMatch(sent)) return true;
    return ${RENEWAL('path', `DateTime.now().difference(refusedAt) < const Duration(milliseconds: ${SOON})`)};
  }

  Map<String, dynamic>? fakeFor(RequestOptions options) {
    Map<String, dynamic>? found;
    for (final fake in fakes.values) {
      final query = fake['query'] as Map<String, dynamic>;
      final given = options.uri.queryParameters;
      if (fake['method'] != '' && fake['method'] != options.method.toUpperCase()) continue;
      if (!RegExp(fake['path'] as String).hasMatch(options.uri.path)) continue;
      if (fake['id'] == ${HELD} && renews(options)) {
        renewed.add('\${options.method} \${options.uri}');
        continue;
      }
      if (query.keys.every((key) => given[key] == query[key])) found = fake;
    }
    return found;
  }

  int emptied(Object? data) {
    if (data is Map) return data.values.fold<int>(0, (sum, value) => sum + emptied(value));
    if (data is! List) return 0;
    data.clear();
    return 1;
  }

  void refuse(RequestOptions options, RequestInterceptorHandler handler) {
    handler.reject(DioException.connectionError(requestOptions: options, reason: 'Failed host lookup', error: offline), true);
  }

  void remember(RequestOptions options, Map<String, dynamic> fake) {
    if (changes(options)) options.extra = {...options.extra, 'madeUp': {...fake, 'id': null}};
  }

  void pass(RequestOptions options, RequestInterceptorHandler handler) {
    if (!changes(options)) return handler.next(options);
    remember(options, <String, dynamic>{'kind': 'offline', 'shown': 'offline'});
    refuse(options, handler);
  }

  Future<void> answer(Dio dio, RequestOptions options, RequestInterceptorHandler handler, [bool waited = false]) async {
    final Map<String, dynamic>? fake = fakeFor(options) ?? options.extra['madeUp'];
    if (fake == null && waited) return pass(options, handler);
    if (fake == null || fake['kind'] == 'empty') {
      passed.add('\${options.uri}');
      return handler.next(options);
    }
    if (fake['kind'] == 'loading') {
      if (!waited) tell(fake, options);
      held.add(() => answer(dio, options, handler, true));
      return;
    }
    final request = '\${fake['id']} \${options.method} \${options.uri}';
    final times = (answers[request] ?? 0) + 1;
    answers[request] = times;
    if (times == ${MAX_ANSWERS + 1}) tell(fake, options, -1);
    if (times > ${MAX_ANSWERS}) return pass(options, handler);
    tell(fake, options);
    remember(options, fake);
    if (fake['kind'] == 'offline') return refuse(options, handler);
    final status = fake['status'] as int;
    final reply = ResponseBody.fromString(
      fake['body'] as String,
      status,
      statusMessage: fake['reason'] as String,
      headers: {Headers.contentTypeHeader: [fake['type'] as String]},
    );
    try {
      final data = await dio.transformer.transformResponse(options, reply);
      final response = Response<dynamic>(
        requestOptions: options,
        data: data == '' && options.responseType == ResponseType.json ? null : data,
        statusCode: status,
        statusMessage: reply.statusMessage,
        headers: Headers.fromMap(reply.headers),
      );
      if (options.validateStatus(status)) return handler.resolve(response, true);
      handler.reject(DioException.badResponse(statusCode: status, requestOptions: options, response: response), true);
    } catch (error) {
      handler.reject(DioException(requestOptions: options, error: error), true);
    }
  }

  void release() {
    final waiting = held.toList();
    held.clear();
    for (final go in waiting) {
      go();
    }
  }

  void stop() {
    limit.cancel();
    fakes.clear();
    answers.clear();
    told.clear();
    passed.clear();
    renewed.clear();
    release();
  }

  void end() {
    for (final remove in undo) {
      remove();
    }
  }

  void set(String request, String fake) {
    limit.cancel();
    limit = Timer(const Duration(minutes: 5), stop);
    fakes.remove(request);
    if (fake.isNotEmpty) fakes[request] = jsonDecode(fake) as Map<String, dynamic>;
    release();
  }

  final known = Set<Dio>.identity();

  void add(Dio dio) {
    if (!known.add(dio)) return;
    final first = InterceptorsWrapper(onResponse: (response, handler) {
      note(response.statusCode);
      final fake = fakeFor(response.requestOptions);
      if (fake != null && fake['kind'] == 'empty') tell(fake, response.requestOptions, emptied(response.data));
      handler.next(response);
    }, onError: (error, handler) {
      note(error.response?.statusCode);
      if (error.response?.statusCode == 401 && !changes(error.requestOptions)) passed.add('\${error.requestOptions.uri}');
      handler.next(error);
    });
    final last = InterceptorsWrapper(onRequest: (options, handler) => answer(dio, options, handler));
    dio.interceptors.insert(0, first);
    dio.interceptors.add(last);
    undo.add(() => dio.interceptors.removeWhere((item) => identical(item, first) || identical(item, last)));
  }

  <Dio>[${clients}].forEach(add);
  return <String, Object>{'set': set, 'stop': stop, 'end': end, 'add': add, 'told': told, 'passed': passed, 'renewed': renewed};
}()`;

const REFUSE = ({ path, query }) => `() {
  final before = HttpOverrides.current;
  final usual = HttpOverrides.runZoned(() => HttpOverrides.current!);
  final wanted = <String, String>{${Object.entries(query).map((pair) => pair.map(dart).join(': ')).join(', ')}};
  final refused = <Uri>[];
  final refusing = HttpOverrides.runZoned(() => HttpOverrides.current!, findProxyFromEnvironment: (uri, environment) {
    final isNamed = RegExp(${dart(path)}).hasMatch(uri.path) && wanted.keys.every((key) => uri.queryParameters[key] == wanted[key]);
    if (!isNamed || !StackTrace.current.toString().contains('package:dio/')) return usual.findProxyFromEnvironment(uri, environment);
    refused.add(uri);
    throw const SocketException('Failed host lookup');
  });
  HttpOverrides.global = refusing;
  late final Timer limit;

  void end() {
    limit.cancel();
    if (identical(HttpOverrides.current, refusing)) HttpOverrides.global = before;
  }

  limit = Timer(const Duration(minutes: 1), end);
  return <String, Object>{'refused': refused, 'end': end};
}()`;

const READS = ['_HttpClient\\.(?:get|getUrl|head|headUrl)\\b', 'BaseClient\\.(?:get|head|read|readBytes)\\b', 'painting/_network_image_io', 'package:flutter_cache_manager/'].join('|');

const GUARD = (passed, isInHttp) => `() {
  final before = HttpOverrides.current;
  final linesBefore = IOOverrides.current;
  final usual = HttpOverrides.runZoned(() => HttpOverrides.current!);
  final IOOverrides lines = linesBefore ?? IOOverrides.runZoned(() => IOOverrides.current!);
  final passed = ${passed};
  final held = <String>[];
  final reads = RegExp(${dart(READS)});
  final changes = RegExp(${dart(`(?:_HttpClient|BaseClient)\\.(${CHANGES.join('|').toLowerCase()})(?:Url)?\\b`)});
  bool wasRefused() => ${isInHttp ? REFUSED_LATELY : 'false'};
  final guard = HttpOverrides.runZoned(() => HttpOverrides.current!, findProxyFromEnvironment: (uri, environment) {
    final stack = StackTrace.current.toString();
    if (stack.contains('_WebSocketImpl')) throw const SocketException(${dart(CLOSED_FOR_NOW)});
    final change = changes.firstMatch(stack)?.group(1);
    final isKnown = stack.contains('_openUrlFromRequest') || (stack.contains('package:dio/') ? passed.remove('\$uri') : reads.hasMatch(stack)) || (change != 'delete' && ${RENEWAL('uri.path', 'wasRefused()')});
    if (isKnown) return usual.findProxyFromEnvironment(uri, environment);
    held.add('\${change ?? (stack.contains('package:dio/') ? 'dio' : '')} \$uri');
    throw const SocketException('Failed host lookup');
  });
  void check(Object? host, int port) {
    if (const [53, 80, 443].contains(port) || StackTrace.current.toString().contains('dart:_http')) return;
    held.add('send socket://\$host:\$port');
    throw const SocketException('Failed host lookup');
  }

  final others = IOOverrides.runZoned(() => IOOverrides.current!, socketConnect: (host, port, {sourceAddress, sourcePort = 0, timeout}) {
    check(host, port);
    return lines.socketConnect(host, port, sourceAddress: sourceAddress, sourcePort: sourcePort, timeout: timeout);
  }, socketStartConnect: (host, port, {sourceAddress, sourcePort = 0}) {
    check(host, port);
    return lines.socketStartConnect(host, port, sourceAddress: sourceAddress, sourcePort: sourcePort);
  });
  HttpOverrides.global = guard;
  IOOverrides.global = others;
  late final Timer limit;

  void end() {
    limit.cancel();
    if (identical(HttpOverrides.current, guard)) HttpOverrides.global = before;
    if (identical(IOOverrides.current, others)) IOOverrides.global = linesBefore;
  }

  limit = Timer(const Duration(minutes: 6), end);
  return <String, Object>{'held': held, 'end': end};
}()`;

function parse(step) {
  const [, method = '', target = '', reply = ''] = STEP.exec(step) ?? [];
  return (method || target) && { method: method.toUpperCase(), target: target || '/', reply: reply.trim() };
}

function requestOf(step) {
  const { method, target } = parse(step);
  return target && `${method} ${target}`;
}

function readTarget(target, method) {
  const [path, query = ''] = target.replace(/^https?:\/\/[^/]+|\$$/gi, '').split('?');
  const parts = path.split('/').filter(Boolean);
  const literal = (text) => text.replace(/[.+?^${}()|[\]\\]/g, '\\$&').replaceAll('*', '[^/]*');
  const pattern = parts.map((part) => (ONE_PART.test(part) ? '[^/]+' : literal(part)));
  const below = path.endsWith('/') ? '/.*' : '';
  const rest = /[^/]\*$/.test(path) || !['', 'GET', 'HEAD'].includes(method) ? '(?:/.*)?' : below;
  const wanted = [...new URLSearchParams(query)].filter((pair) => !pair.includes('*'));
  return { path: `${pattern.map((part) => `/${part}`).join('')}${rest}/?$`, query: Object.fromEntries(wanted) };
}

function fromFile(root, reply) {
  const [, status = '', name] = FROM_FILE.exec(reply) ?? [];
  return name ? `${status} ${readFileSync(fileIn(root, name, FORM), 'utf8')}`.trim() : reply;
}

function readReply(reply) {
  const word = reply.toLowerCase();
  if (['loading', 'empty', 'offline'].includes(word)) return { kind: word };
  const [, status, body] = /^(?:([2-5]\d\d)(?:\s+|$))?(.*)$/s.exec(reply);
  const json = /^[[{]/.test(body);
  if (!status && !json) throw new Refusal(`write it as ${FORM}.`);
  try {
    if (json) JSON.parse(body);
  } catch (error) {
    throw new Refusal(`its body is not valid JSON: ${error.message}.`);
  }
  return { kind: 'reply', status: Number(status ?? 200), reason: STATUS_CODES[status ?? 200] ?? '', type: json || !body ? 'application/json' : 'text/plain', body };
}

function described({ kind, status, body }, method, lists) {
  if (lists < 0) return `${method === 'GET' ? 'left to the server' : 'refused'} after ${MAX_ANSWERS} answers`;
  if (kind === 'empty') return lists > 0 ? `${lists === 1 ? 'its list' : `its ${lists} lists`} emptied` : 'the reply has no list to empty';
  return kind === 'reply' ? `${status}${body ? '' : ' without a body'}` : kind;
}

function missed({ kind, method, path, known }, sent) {
  const found = sent.find((request) => !known.includes(request.id) && (!method || method === request.method) && new RegExp(path).test(urlOf(request.uri).pathname));
  if (!found) return '';
  const served = found.response?.statusCode < 400;
  return kind === 'empty' && !served ? 'the server sent no list to empty.' : 'the app sent that request with a client it made later, or without `dio`, and no fake can answer that.';
}

function counted(replies) {
  return [...new Set(replies)].map((reply) => [reply, replies.filter((other) => other === reply).length]).map(([reply, times]) => (times > 1 ? `${reply} (${times} times)` : reply));
}

function answered(replies) {
  const [first, ...others] = replies.map(({ sent }) => sent);
  const isSame = first && others.length > 0 && others.every((sent) => sent === first);
  const told = counted(replies.map(({ reply, sent }) => `${reply}${sent && !isSame ? `, sent ${sent}` : ''}`)).join(', ');
  return isSame ? `${told}, each time sent ${first}` : told;
}

export function isFake(step) {
  return /^fake\b/i.test(step);
}

export function followsUp(step, taken) {
  return isFake(step) && taken.some((other) => !isFake(other) || requestOf(other) === requestOf(step));
}

export class AppFakes {
  #live;
  #app;
  #root;
  #state;
  #refusing;
  #library;
  #adapter;
  #guarding;
  #renewed = 0;
  #renewals = new Set();
  #fakes = [];
  #before = [];
  #set = new Map();

  constructor(live, app, root) {
    this.#live = live;
    this.#app = app;
    this.#root = root;
  }

  async start() {
    this.#state ??= await this.#install();
    return this.#state !== undefined;
  }

  async set(step, known) {
    const { method, target, reply: given } = parse(step);
    if (!target) throw new Refusal(`write it as ${FORM}.`);
    const request = `${method} ${target}`;
    const last = (this.#app.known.replies ??= new Map()).get(request);
    if (/^again$/i.test(given) && !last) throw new Refusal(`\`${request.trim()}\` got no made-up reply before, so there is none to give again.`);
    const reply = /^again$/i.test(given) ? last : fromFile(this.#root, given);
    const answer = readReply(reply);
    const fake = { id: this.#fakes.length, step, known, method, ...readTarget(target, method), ...answer, shown: described(answer) };
    if (!(await this.start())) throw new Refusal('the app has made no `dio` client yet. Open a screen that sends a request first, or use `states`, which needs none.');
    await this.#put(request, fake);
    await this.#refuseNoMore();
    this.#fakes.push(fake);
    this.#app.known.replies.set(request, reply);
    return given === last && given.length > LONG ? `\`fake ${request.trim()}: again\` is enough to give the last reply once more.` : undefined;
  }

  async refuse(step) {
    const { method, target } = parse(step);
    this.#refusing = (await this.#live.run(this.#app, REFUSE(readTarget(target, method)), { library: this.#adapter })).id;
  }

  async refused() {
    return (await this.#live.evaluate(this.#app, `() { return '\${state['refused'].isNotEmpty}'; }()`, { scope: { state: this.#refusing } })) === 'true';
  }

  current(step) {
    return this.#set.get(requestOf(step));
  }

  async clear(step, earlier) {
    await this.#put(requestOf(step), earlier);
  }

  async latest() {
    const id = this.#fakes.length - 1;
    const [, method, , lists] = (await this.#told()).find(([used]) => used === id) ?? [];
    return method && { method, lists };
  }

  async holdBack() {
    if (await this.start().catch(() => false)) {
      const refusal = { id: HELD, query: {}, kind: 'reply', status: 400, reason: STATUS_CODES[400], type: 'application/json', body: '{"message": "Not saved"}', shown: 'held back' };
      for (const method of CHANGES) await this.#put(`${method} /`, { ...refusal, method, path: '' });
    }
    const isIn = (uri) => this.#app.libraries.find((library) => library.uri === uri)?.id;
    const guard = async (library, isInHttp) => {
      const { id } = await this.#live.run(this.#app, GUARD(this.#state ? "state['passed'] as List<String>" : '<String>[]', isInHttp), { library, scope: this.#state && { state: this.#state } });
      return { library, scope: { state: id } };
    };
    const other = this.#adapter ?? isIn('package:flutter/src/painting/_network_image_io.dart') ?? isIn('package:flutter/src/foundation/_platform_io.dart');
    this.#guarding = await guard(isIn('dart:_http'), true).catch(() => guard(other, false));
    this.#renewed = Date.now();
    await this.#closeWebSockets(isIn('dart:_http')).catch(() => {});
  }

  async #closeWebSockets(library) {
    const { classes } = await this.#live.ask(this.#app, 'getObject', { objectId: library });
    const { id: objectId } = classes.find(({ name }) => name === '_WebSocketImpl');
    const { instances } = await this.#live.ask(this.#app, 'getInstances', { objectId, limit: MOST_SOCKETS });
    for (const { id: targetId } of instances) await this.#live.ask(this.#app, 'invoke', { targetId, selector: 'close', argumentIds: [], disableBreakpoints: true });
  }

  isRenewal({ method, uri }) {
    return this.#renewals.has(`${method} ${uri}`) || (method !== 'DELETE' && renews(urlOf(uri).pathname, true));
  }

  async heldBack() {
    await this.#renew();
    if (this.#state) JSON.parse(await this.#live.evaluate(this.#app, `() { return jsonEncode(state['renewed']); }()`, this.#place())).forEach((one) => this.#renewals.add(one));
    const fresh = this.#state ? (await this.#drain()).filter(([id]) => id === HELD).map(([, method, uri]) => ({ request: `${method} ${urlOf(uri).pathname}`, isChange: true })) : [];
    const others = await this.#live.evaluate(this.#app, `() { final held = (state['held'] as List<String>).join('\\n'); (state['held'] as List<String>).clear(); return held; }()`, this.#guarding);
    const held = others.split('\n').filter(Boolean).map((one) => one.split(' '));
    if (held.some(([method]) => method === 'dio')) await this.#addClients();
    return [...fresh, ...held.map(([method, uri]) => ({ request: `${method.toUpperCase()} ${urlOf(uri).pathname || uri}`, isChange: !['', 'dio'].includes(method), isLate: method === 'dio' }))];
  }

  async #renew() {
    if (Date.now() - this.#renewed < RENEWED_EVERY) return;
    this.#renewed = Date.now();
    const again = async (place) => (await this.#live.run(this.#app, 'state', place)).id;
    if (this.#state) this.#state = await again(this.#place());
    this.#guarding.scope = { state: await again(this.#guarding) };
  }

  async #drain() {
    const fresh = JSON.parse(await this.#live.evaluate(this.#app, `() { final told = state['told'] as List<String>; final fresh = '[\${told.join(',')}]'; told.clear(); return fresh; }()`, this.#place()));
    this.#before.push(...fresh.filter(([id]) => id !== HELD));
    return fresh;
  }

  async #addClients() {
    if (!this.#state) {
      await this.letGo();
      return this.holdBack();
    }
    const { clients = {} } = (await dioClients(this.#live, this.#app)) ?? {};
    await this.#live.evaluate(this.#app, `() { <Dio>[${Object.keys(clients).join(', ')}].forEach(state['add'] as void Function(Dio)); return ''; }()`, { library: this.#library, scope: { ...clients, state: this.#state } });
    return undefined;
  }

  async letGo() {
    const guarding = this.#guarding;
    this.#guarding = undefined;
    if (guarding) await this.#live.evaluate(this.#app, `() { state['end'](); return ''; }()`, guarding);
  }

  missed(sent) {
    return missed(this.#fakes.at(-1), sent);
  }

  async report(sent) {
    const told = [...this.#before, ...(this.#state ? await this.#told() : await this.#toldLater('stop'))];
    const { known } = this.#app;
    const replies = new Map();
    for (const [id, method, uri, lists, sent, shown] of told) {
      const request = `${method} ${address(uri)}`;
      const reply = id === null && lists === 0 ? `${shown} again, since the app repeated the request that got it` : described(this.#fakes[id] ?? {}, method, lists);
      replies.set(request, [...(replies.get(request) ?? []), { reply, sent: sent && shownBody(sent, true) }]);
      known.madeUp = [...(known.madeUp ?? []), `${request}: ${reply}${sent ? `\nSent: ${shownBody(sent)}` : ''}`].slice(-MOST_KEPT);
    }
    return {
      sent: told.filter(([, , , , sent]) => sent).map(([, method, uri, , sent]) => ({ method, uri, body: sent })),
      answered: [...replies].map(([request, found]) => `${request}: ${answered(found)}`),
      unused: this.#fakes.filter(({ id }) => !told.some(([used]) => used === id)).map((fake) => ({ step: fake.step, reason: missed(fake, sent) || 'no matching request followed it.' })),
    };
  }

  get isOn() {
    return this.#state !== undefined || this.#refusing !== undefined;
  }

  forget() {
    this.#state = undefined;
    this.#refusing = undefined;
    this.#guarding = undefined;
  }

  async stop() {
    await this.#refuseNoMore().catch(() => {});
    await this.letGo().catch(() => {});
    const { known = {} } = this.#app;
    const end = () => this.#do(`state['stop'](); return ''`);
    if (this.#state) {
      await end().catch(() => this.#live.find().then(end)).catch(() => {});
      known.stopped = this.#place();
    }
    this.#state = undefined;
  }

  async #refuseNoMore() {
    const state = this.#refusing;
    this.#refusing = undefined;
    if (state) await this.#live.evaluate(this.#app, `() { state['end'](); return ''; }()`, { scope: { state } });
  }

  async #told() {
    return JSON.parse(await this.#live.repeat(this.#app, `() { return '[\${state['told'].join(',')}]'; }()`, this.#place()));
  }

  async #toldLater(then) {
    const { stopped } = this.#app.known ?? {};
    const read = `() { final told = '[\${state['told'].join(',')}]'; state['${then}'](); return told; }()`;
    return stopped ? JSON.parse(await this.#live.repeat(this.#app, read, stopped).catch(() => '[]')) : [];
  }

  async #put(request, fake) {
    await this.#do(`state['set'](${dart(request)}, ${dart(fake ? JSON.stringify(fake) : '')}); return ''`);
    this.#set.set(request, fake);
  }

  #do(action) {
    return this.#live.evaluate(this.#app, `() { ${action}; }()`, this.#place());
  }

  #place() {
    return { library: this.#library, scope: { state: this.#state } };
  }

  async #install() {
    const found = await dioClients(this.#live, this.#app);
    if (!found) throw new Refusal('only requests sent with `dio` can be answered this way, and this app does not use it. `emit <state>` shows a state of a cubit instead.');
    const { library } = found;
    this.#library = library('dio_mixin.dart');
    this.#adapter = library('adapters/io_adapter.dart');
    const clients = Object.keys(found.clients).length > 0 ? found.clients : await registered(this.#live, this.#app, found);
    if (Object.keys(clients).length === 0) return undefined;
    const offline = await this.#live.run(this.#app, `const SocketException('Failed host lookup')`, { library: this.#adapter });
    const scope = { ...clients, offline: offline.id };
    const { id } = await this.#live.run(this.#app, INSTALL(Object.keys(clients).join(', ')), { library: this.#library, scope });
    this.#before = await this.#toldLater('end');
    return id;
  }
}
