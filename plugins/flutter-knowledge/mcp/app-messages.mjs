import { dart } from './live-app.mjs';
import { Refusal } from './refusal.mjs';

const LINKS = ['com.llfbandit.app_links/events', 'uni_links/events'];
const PUSHES = 'plugins.flutter.io/firebase_messaging';
const PUSH_FORM = '`push {"title": "Hi", "body": "Your order is ready", "data": {"id": "7"}}`, or `open push {…}` for one that the user tapped';

const LISTENS = { from: 'dart:ui', source: '(String name) => channelBuffers._channels[name]?._channelCallbackRecord != null' };

const SEND = {
  from: 'package:flutter/src/services/platform_channel.dart',
  made: { listens: LISTENS },
  source: `(String channel, String method, String given) {
  if (!listens(channel)) return 'none';
  final value = const JSONMessageCodec().decodeMessage(const StringCodec().encodeMessage(given));
  final codec = channel.startsWith('flutter/') ? const JSONMethodCodec() : const StandardMethodCodec();
  final message = method.isEmpty ? codec.encodeSuccessEnvelope(value) : codec.encodeMethodCall(MethodCall(method, value));
  Timer.run(() => ServicesBinding.instance.channelBuffers.push(channel, message, (_) {}));
  return '';
}`,
};

export class AppMessages {
  #live;
  #app;

  constructor(live, app) {
    this.#live = live;
    this.#app = app;
  }

  async open(link) {
    for (const channel of link.startsWith('/') ? [] : LINKS) if (await this.send(channel, '', link)) return;
    await this.send('flutter/navigation', 'pushRouteInformation', { location: link, state: null });
  }

  async push(text, isOpened) {
    const { title, body, notification, ...message } = this.#read(text);
    const shown = notification ?? ((title ?? body) === undefined ? undefined : { title, body });
    const given = { messageId: `test-${Date.now()}`, sentTime: Date.now(), ...message, ...(shown && { notification: shown }) };
    const isSent = await this.send(PUSHES, `Messaging#onMessage${isOpened ? 'OpenedApp' : ''}`, given);
    if (!isSent) throw new Refusal('the app does not listen for pushes of `firebase_messaging` at this point.');
  }

  #read(text) {
    try {
      return JSON.parse(text);
    } catch (error) {
      throw new Refusal(`write it as ${PUSH_FORM}. This is not valid JSON: ${error.message}.`);
    }
  }

  async send(channel, method, value) {
    const given = [channel, method, JSON.stringify(value)].map(dart).join(', ');
    return !(await this.#live.using(this.#app, { send: SEND }, `send(${given})`));
  }
}
