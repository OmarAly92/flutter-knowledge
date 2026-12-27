import { setTimeout as sleep } from 'node:timers/promises';
import { dart } from './live-app.mjs';
import { Refusal } from './refusal.mjs';

const LIBRARIES = 'package:dio/src/';
const LOCATOR = 'package:get_it/get_it.dart';
const MAX_CLIENTS = 20;
const SEND_LIMIT = 30000;
const EARLY = 'The app had not made its `dio` client yet, so this went out without what the app adds to it later, such as the sign-in.\n';

export async function dioClients(live, app) {
  const { libraries } = await live.ask(app, 'getIsolate');
  const at = (address) => libraries.find(({ uri }) => uri === address)?.id;
  const library = (file) => at(`${LIBRARIES}${file}`);
  if (!library('dio.dart')) return null;
  const { classes } = await live.ask(app, 'getObject', { objectId: library('dio.dart') });
  const { instances } = await live.ask(app, 'getInstances', {
    objectId: classes.find(({ name }) => name === 'Dio').id,
    limit: MAX_CLIENTS,
    includeSubclasses: true,
    includeImplementers: true,
  });
  return { library, locator: at(LOCATOR), clients: Object.fromEntries(instances.map(({ id }, index) => [`client${index}`, id])) };
}

async function registered(live, app, { library, locator }) {
  if (!locator) return {};
  const getIt = await live.run(app, 'GetIt.instance', { library: locator });
  const place = { library: library('dio.dart'), scope: { getIt: getIt.id } };
  const client = await live.run(app, 'getIt.isRegistered<Dio>() ? getIt.get<Dio>() : null', place).catch(() => ({ kind: 'Null' }));
  return client.kind === 'Null' ? {} : { client0: client.id };
}

const get = (clients, path) => `() {
  final done = <String>[];
  final clients = [for (final Dio dio in [${clients}]) if (dio.options.baseUrl.isNotEmpty) dio];
  if (clients.isEmpty) return done..add('none');
  clients.sort((a, b) => b.interceptors.length.compareTo(a.interceptors.length));
  final base = Uri.parse(clients.first.options.baseUrl).path.replaceFirst(RegExp(r'/$'), '');
  const path = ${dart(path)};
  clients.first.get<dynamic>(path.startsWith('$base/') ? path.substring(base.length) : path).then<void>((_) => done.add('answered'), onError: (Object error) => done.add('failed'));
  return done;
}()`;

async function sent(live, app, clients, library, path) {
  const names = Object.keys(clients);
  if (names.length === 0) return false;
  const { id } = await live.run(app, get(names.join(', '), path), { library, scope: clients });
  const state = () => live.evaluate(app, `() { return state.join(); }()`, { scope: { state: id } });
  let done = await state();
  for (const start = Date.now(); !done && Date.now() - start < SEND_LIMIT; done = await state()) await sleep(200);
  return done !== 'none';
}

export async function sendGet(live, app, path) {
  if (!/^\/(?!\/)\S*$/.test(path)) throw new Refusal('`send` takes a path of the app\'s own server, such as `/trips/7`. It is always a GET.');
  const found = await dioClients(live, app);
  if (!found) throw new Refusal('only an app that uses `dio` can send a request this way.');
  const library = found.library('dio_mixin.dart');
  if (await sent(live, app, found.clients, library, path)) return '';
  if (await sent(live, app, await registered(live, app, found), library, path)) return EARLY;
  throw new Refusal('the app has no `dio` client with a base URL yet. Open a screen that sends a request first.');
}
