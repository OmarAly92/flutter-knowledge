import { dart } from './live-app.mjs';
import { Refusal } from './refusal.mjs';

const HOLD = {
  from: 'package:flutter/src/services/_background_isolate_binary_messenger_io.dart',
  source: `() {
  final messenger = BackgroundIsolateBinaryMessenger._();
  return <String, dynamic>{'messenger': messenger, 'waiting': messenger._completers, 'close': messenger._receivePort.close};
}`,
};

const HELD = {
  from: 'package:flutter/src/services/platform_channel.dart',
  made: { hold: HOLD },
  source: `(MethodChannel channel, void Function() giveBack) {
  final Map<String, dynamic> held = hold();
  final Map<int, Completer<ByteData?>> waiting = held['waiting'];
  const codec = StandardMethodCodec();
  _profiledBinaryMessengers[channel] = _ProfiledBinaryMessenger(held['messenger'], 'MethodChannel', 'StandardMethodCodec');

  void answer(void Function(Completer<ByteData?> call, int index) reply) {
    final calls = waiting.values.toList();
    waiting.clear();
    for (final (index, call) in calls.indexed) {
      Timer.run(() => reply(call, index));
    }
  }

  void give(List<Object?> replies) => answer((call, index) => call.complete(codec.encodeSuccessEnvelope(replies[index < replies.length ? index : replies.length - 1])));

  late final Timer limit;
  void stop() {
    limit.cancel();
    giveBack();
    give(<Object?>[null]);
    _profiledBinaryMessengers[channel] = null;
    held['close']();
  }

  limit = Timer(const Duration(minutes: 10), stop);
  return <String, Object>{
    'give': give,
    'deny': (String code, String message) => answer((call, _) => call.complete(codec.encodeErrorEnvelope(code: code, message: message))),
    'fail': (Object error, List<String> methods) => answer((call, index) {
      call.completeError(error);
      _debugRecordDownStream('MethodChannel', '\${channel.name}#\${methods[index]}', 'StandardMethodCodec', null);
    }),
    'stop': stop,
  };
}`,
};

const start = ({ platform, own, handle = '_channel' }) => `() {
  final phone = ${platform}.instance;
  final Map<String, Object> state = held(${handle}, () => ${platform}.instance = phone);
  ${platform}.instance = ${own}();
  return state;
}()`;

export class HeldCalls {
  #live;
  #app;
  #kind;
  #state;
  #next = [];

  constructor(live, app, kind) {
    this.#live = live;
    this.#app = app;
    this.#kind = kind;
  }

  get step() {
    return this.#kind.step;
  }

  get none() {
    return this.#kind.none;
  }

  get unused() {
    return this.#next;
  }

  async start() {
    if (!this.library(this.#kind.library)) throw new Refusal(this.#kind.missing);
    const held = await this.#live.keep(this.#app, HELD.source, { from: HELD.from, made: HELD.made });
    this.#state = (await this.#live.run(this.#app, start(this.#kind), { library: this.library(this.#kind.library), scope: { held } })).id;
    this.#hold([this.#kind.channel]);
  }

  async startAgain() {
    if (!this.#state) return;
    this.#forget();
    await this.start();
  }

  async stop() {
    if (this.#state) await this.act(`state['stop']()`).catch(() => {});
    this.#forget();
  }

  keep(step) {
    this.#next.push(step);
  }

  next() {
    return this.#next.shift();
  }

  own(held) {
    const { channel } = this.#kind;
    return held.filter((call) => call.startsWith(channel)).map((call) => call.slice(channel.length + 1).replace(/\*\d$/, ''));
  }

  async answer(held) {
    const calls = this.own(held);
    const asks = calls.filter((call) => this.isAsked(call));
    if (calls.length === 0 || (asks.length > 0 && this.#next.length === 0)) return false;
    if (asks.length > 0) await this.give(this.next(), calls);
    else await this.reply(calls);
    return true;
  }

  async giveNow(step, held) {
    const calls = this.own(held);
    if (calls.some((call) => this.isAsked(call))) await this.give(step, calls);
    else await this.answer(held);
    return calls.some((call) => this.isAsked(call));
  }

  plain(call) {
    return this.#kind.plain[call];
  }

  isAsked(call) {
    return this.plain(call) === undefined;
  }

  reply(calls, value) {
    return this.act(`state['give'](<Object?>[${calls.map((call) => this.plain(call) ?? value).join(', ')}])`);
  }

  deny(code, message) {
    return this.act(`state['deny'](${dart(code)}, ${dart(message)})`);
  }

  fail(calls, error, library) {
    return this.act(`state['fail'](${error}, <String>[${calls.map(dart).join(', ')}])`, library);
  }

  act(action, library) {
    return this.#live.evaluate(this.#app, `() { ${action}; return ''; }()`, { scope: { state: this.#state }, ...(library && { library }) });
  }

  library(uri) {
    return this.#app.libraries.find((library) => library.uri === uri)?.id;
  }

  #hold(channels) {
    const { known } = this.#app;
    known.held = [...(known.held ?? []).filter((channel) => channel !== this.#kind.channel), ...channels];
  }

  #forget() {
    this.#state = undefined;
    this.#hold([]);
  }
}
