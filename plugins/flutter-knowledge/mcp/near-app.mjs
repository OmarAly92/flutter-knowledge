import { LiveApp } from './live-app.mjs';
import { readRecord } from './project.mjs';

const ANSWER_LIMIT = 1000;

class VmLine {
  #socket;
  #open;
  #pending = new Map();
  #count = 0;

  constructor(uri) {
    this.#socket = new WebSocket(uri);
    this.#open = new Promise((resolve, reject) => {
      this.#socket.onopen = resolve;
      const end = () => {
        const gone = new Error('the app is gone');
        reject(gone);
        for (const { reject: refuse } of this.#pending.values()) refuse(gone);
      };
      this.#socket.onclose = end;
      this.#socket.onerror = end;
    });
    this.#open.catch(() => {});
    this.#socket.onmessage = ({ data }) => {
      const { id, result, error } = JSON.parse(data);
      const { resolve, reject } = this.#pending.get(id) ?? {};
      if (error) reject?.(new Error(error.message));
      else resolve?.(result);
    };
  }

  async ask(method, params) {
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
      timer = setTimeout(() => reject(Object.assign(new Error('the app does not answer'), { late: true })), ANSWER_LIMIT);
    });
    try {
      return await Promise.race([answer, late]);
    } finally {
      clearTimeout(timer);
      this.#pending.delete(id);
    }
  }

  close() {
    this.#socket.close();
  }
}

export class NearApp extends LiveApp {
  #known;
  #lines = new Map();

  constructor(root) {
    super(root);
    this.#known = readRecord(root, 'found').apps ?? [];
  }

  async listed() {
    return typeof WebSocket === 'undefined' ? [] : this.#known;
  }

  ask({ uri, isolate }, method, args) {
    if (!this.#lines.has(uri)) this.#lines.set(uri, new VmLine(uri));
    return this.#lines.get(uri).ask(method, { ...(isolate && { isolateId: isolate }), ...args });
  }

  close() {
    for (const line of this.#lines.values()) line.close();
  }
}
