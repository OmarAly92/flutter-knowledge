const NEAR = /^ws:\/\/(?:127\.0\.0\.1|localhost|\[::1\])[:/]/;
const NEWS = ['Flutter.Error', 'Flutter.RebuiltWidgets'];

export function isNear(uri) {
  return typeof WebSocket !== 'undefined' && NEAR.test(uri);
}

export class VmLine {
  #socket;
  #open;
  #pending = new Map();
  #streams = new Map();
  #followed = new Map();
  #count = 0;
  closed = false;

  constructor(uri) {
    this.#socket = new WebSocket(uri);
    this.#open = new Promise((resolve, reject) => {
      this.#socket.onopen = resolve;
      const end = () => {
        const gone = new Error('the app is gone');
        this.closed = true;
        reject(gone);
        for (const { reject: refuse } of this.#pending.values()) refuse(gone);
      };
      this.#socket.onclose = end;
      this.#socket.onerror = end;
    });
    this.#open.catch(() => {});
    this.#socket.onmessage = ({ data }) => this.#receive(JSON.parse(data));
  }

  async ask(method, params, limit) {
    const id = `${++this.#count}`;
    let timer;
    const answer = this.#open.then(
      () =>
        new Promise((resolve, reject) => {
          this.#pending.set(id, { resolve, reject });
          this.#socket.send(JSON.stringify({ jsonrpc: '2.0', id, method, params }));
        }),
    );
    const late = new Promise((_, reject) => {
      timer = setTimeout(() => reject(Object.assign(new Error(`the app did not answer in ${limit / 1000} seconds`), { late: true })), limit);
    });
    try {
      return await Promise.race([answer, late]);
    } finally {
      clearTimeout(timer);
      this.#pending.delete(id);
    }
  }

  async events(stream, limit) {
    const known = this.#streams.get(stream);
    if (known) {
      await this.ask('getVM', {}, limit);
    } else {
      this.#streams.set(stream, { kept: [], last: undefined });
      await this.ask('streamListen', { streamId: stream }, limit).catch((error) => {
        this.#streams.delete(stream);
        throw error;
      });
    }
    const { kept, last } = this.#streams.get(stream);
    return last ? [...kept, last] : [...kept];
  }

  follow(stream, act, limit) {
    this.#followed.set(stream, act);
    return this.ask('streamListen', { streamId: stream }, limit);
  }

  async service(name, limit) {
    const events = await this.events('Service', limit);
    const isGone = ({ method }) => events.some((event) => event.kind === 'ServiceUnregistered' && event.method === method);
    return events.findLast((event) => event.kind === 'ServiceRegistered' && event.service === name && !isGone(event))?.method;
  }

  close() {
    this.#socket.close();
  }

  #receive({ id, result, error, method, params }) {
    if (method === 'streamNotify') return this.#keep(params);
    const { resolve, reject } = this.#pending.get(id) ?? {};
    const [reason] = `${error?.data?.details ?? ''}`.split('\n');
    return error ? reject?.(Object.assign(new Error([error.message, reason].filter(Boolean).join(': ')), { refused: true })) : resolve?.(result);
  }

  #keep({ streamId, event }) {
    this.#followed.get(streamId)?.(event);
    const stream = this.#streams.get(streamId);
    if (!stream) return;
    const isNews = event.kind !== 'Extension' || NEWS.includes(event.extensionKind);
    if (isNews) stream.kept.push(event);
    stream.last = isNews ? undefined : { timestamp: event.timestamp };
  }
}
