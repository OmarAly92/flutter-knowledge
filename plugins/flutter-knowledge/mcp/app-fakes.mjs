import { STATUS_CODES } from 'node:http';
import { dioClients } from './app-dio.mjs';
import { address } from './app-requests.mjs';
import { dart } from './live-app.mjs';
import { Refusal } from './refusal.mjs';

const MAX_ANSWERS = 5;
const STEP = /^fake\s+(?:(get|post|put|patch|delete|head)(?:\s+|(?=:)))?(\S*?):(?:\s+(.*))?$/is;
const ONE_PART = /^(?:\*|:\w+|\{\w+\})$/;
const FORM =
  '`fake /trips: <reply>`, with `loading`, `empty`, `offline`, a status such as `500`, or a status and a body such as `422 {"message": "Full"}` as the reply';

const INSTALL = (clients) => `() {
  final fakes = <String, Map<String, dynamic>>{};
  final answers = <String, int>{};
  final told = <String>[];
  final held = <void Function()>[];
  final undo = <void Function()>[];
  var limit = Timer(Duration.zero, () {});

  void tell(Map<String, dynamic> fake, RequestOptions options, [int lists = 0]) {
    told.add(jsonEncode([fake['id'], options.method, '\${options.uri}', lists]));
  }

  Map<String, dynamic>? fakeFor(RequestOptions options) {
    Map<String, dynamic>? found;
    for (final fake in fakes.values) {
      final query = fake['query'] as Map<String, dynamic>;
      final given = options.uri.queryParameters;
      if (fake['method'] != '' && fake['method'] != options.method.toUpperCase()) continue;
      if (!RegExp(fake['path'] as String).hasMatch(options.uri.path)) continue;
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

  void pass(RequestOptions options, RequestInterceptorHandler handler) {
    options.method == 'GET' ? handler.next(options) : refuse(options, handler);
  }

  Future<void> answer(Dio dio, RequestOptions options, RequestInterceptorHandler handler, [bool waited = false]) async {
    final fake = fakeFor(options);
    if (fake == null && waited) return pass(options, handler);
    if (fake == null || fake['kind'] == 'empty') return handler.next(options);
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
    for (final remove in undo) {
      remove();
    }
    release();
  }

  void set(String request, String fake) {
    limit.cancel();
    limit = Timer(const Duration(minutes: 5), stop);
    fakes.remove(request);
    if (fake.isNotEmpty) fakes[request] = jsonDecode(fake) as Map<String, dynamic>;
    release();
  }

  for (final Dio dio in [${clients}]) {
    final first = InterceptorsWrapper(onResponse: (response, handler) {
      final fake = fakeFor(response.requestOptions);
      if (fake != null && fake['kind'] == 'empty') tell(fake, response.requestOptions, emptied(response.data));
      handler.next(response);
    });
    final last = InterceptorsWrapper(onRequest: (options, handler) => answer(dio, options, handler));
    dio.interceptors.insert(0, first);
    dio.interceptors.add(last);
    undo.add(() => dio.interceptors.removeWhere((item) => identical(item, first) || identical(item, last)));
  }
  return <String, Object>{'set': set, 'stop': stop, 'told': told};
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
  const found = sent.find((request) => !known.includes(request.id) && (!method || method === request.method) && new RegExp(path).test(new URL(request.uri).pathname));
  if (!found) return '';
  const served = found.response?.statusCode < 400;
  return kind === 'empty' && !served ? 'the server sent no list to empty.' : 'the app sent that request with a client it made later, or without `dio`, and no fake can answer that.';
}

function counted(replies) {
  return [...new Set(replies)].map((reply) => [reply, replies.filter((other) => other === reply).length]).map(([reply, times]) => (times > 1 ? `${reply} (${times} times)` : reply));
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
  #state;
  #library;
  #fakes = [];
  #set = new Map();

  constructor(live, app) {
    this.#live = live;
    this.#app = app;
  }

  async start() {
    this.#state ??= await this.#install();
    return this.#state !== undefined;
  }

  async set(step, known) {
    const { method, target, reply } = parse(step);
    if (!target) throw new Refusal(`write it as ${FORM}.`);
    const fake = { id: this.#fakes.length, step, known, method, ...readTarget(target, method), ...readReply(reply) };
    if (!(await this.start())) throw new Refusal('the app has made no `dio` client yet. Open a screen that sends a request first.');
    await this.#put(`${method} ${target}`, fake);
    this.#fakes.push(fake);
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

  missed(sent) {
    return missed(this.#fakes.at(-1), sent);
  }

  async report(sent) {
    const told = this.#state ? await this.#told() : [];
    const replies = new Map();
    for (const [id, method, uri, lists] of told) {
      const request = `${method} ${address(uri)}`;
      replies.set(request, [...(replies.get(request) ?? []), described(this.#fakes[id], method, lists)]);
    }
    return {
      answered: [...replies].map(([request, found]) => `${request}: ${counted(found).join(', ')}`),
      unused: this.#fakes.filter(({ id }) => !told.some(([used]) => used === id)).map((fake) => ({ step: fake.step, reason: missed(fake, sent) || 'no matching request followed it.' })),
    };
  }

  async stop() {
    const end = () => this.#do(`state['stop'](); return ''`);
    if (this.#state) await end().catch(() => this.#live.find().then(end)).catch(() => {});
    this.#state = undefined;
  }

  async #told() {
    return JSON.parse(await this.#live.repeat(this.#app, `() { return '[\${state['told'].join(',')}]'; }()`, this.#place()));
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
    if (!found) throw new Refusal('only requests sent with `dio` can be answered this way, and this app does not use it.');
    const { library, clients } = found;
    this.#library = library('dio_mixin.dart');
    if (Object.keys(clients).length === 0) return undefined;
    const offline = await this.#live.run(this.#app, `const SocketException('Failed host lookup')`, { library: library('adapters/io_adapter.dart') });
    const scope = { ...clients, offline: offline.id };
    return (await this.#live.run(this.#app, INSTALL(Object.keys(clients).join(', ')), { library: this.#library, scope })).id;
  }
}
