import { spawn } from 'node:child_process';
import { pathToFileURL } from 'node:url';
import { WINDOWS, dartCommand, eachLine } from './project.mjs';

const START_LIMIT = 300000;

async function within(limit, message, work) {
  let timer;
  const late = new Promise((_, reject) => {
    timer = setTimeout(() => reject(Object.assign(new Error(message), { late: true })), limit);
  });
  try {
    return await Promise.race([work, late]);
  } finally {
    clearTimeout(timer);
  }
}

export class DartServer {
  #child;
  #ready;
  #started = false;
  #pending = new Map();
  #count = 0;
  #root;
  #limit;
  #patience;
  #ping;
  closed = false;

  constructor(root, { limit = 45000, patience = 5000 } = {}) {
    const dart = dartCommand(root);
    this.#root = root;
    this.#limit = limit;
    this.#patience = patience;
    this.#child = spawn(dart, ['mcp-server'], {
      cwd: root,
      stdio: ['pipe', 'pipe', 'ignore'],
      shell: WINDOWS && dart === 'dart',
    });
    this.#child.on('error', () => this.#stopped('Dart could not be started'));
    this.#child.on('exit', () => this.#stopped('the Dart MCP server stopped'));
    this.#child.stdin.on('error', () => {});
    eachLine(this.#child.stdout, (line) => this.#receive(line));
    this.#ready = this.#start();
    this.#ready.catch(() => this.close());
  }

  async call(name, args = {}, limit = this.#limit) {
    if (!this.#started) await within(this.#limit, 'the Dart MCP server is still starting, which takes longer the first time. Call again in a minute', this.#ready);
    const check = setInterval(() => this.#check(), this.#patience);
    try {
      const { content } = await this.#request('tools/call', { name, arguments: args }, limit);
      return content.filter((part) => part.type === 'text').map((part) => part.text);
    } finally {
      clearInterval(check);
    }
  }

  close() {
    this.closed = true;
    this.#child.stdin.end();
    this.#child.kill();
  }

  async #start() {
    const params = {
      protocolVersion: '2025-06-18',
      capabilities: { roots: {} },
      clientInfo: { name: 'flutter-knowledge', version: '1' },
    };
    await this.#request('initialize', params, START_LIMIT);
    this.#send({ method: 'notifications/initialized' });
    this.#started = true;
  }

  #check() {
    this.#ping ??= this.#request('ping', {}, 2 * this.#patience)
      .catch(({ late }) => late && this.#stopped('the Dart MCP server stopped answering. The next call starts it again', true))
      .finally(() => {
        this.#ping = undefined;
      });
  }

  #send(message) {
    this.#child.stdin.write(`${JSON.stringify({ jsonrpc: '2.0', ...message })}\n`);
  }

  async #request(method, params, limit) {
    if (this.closed) throw new Error('the Dart MCP server stopped');
    const id = ++this.#count;
    const answer = new Promise((resolve, reject) => this.#pending.set(id, { resolve, reject }));
    this.#send({ id, method, params });
    try {
      return await within(limit, `the Dart MCP server did not answer in ${limit / 1000} seconds`, answer);
    } finally {
      this.#pending.delete(id);
    }
  }

  #receive(line) {
    let message;
    try {
      message = JSON.parse(line);
    } catch {
      return;
    }
    if (message.method === 'roots/list') {
      this.#send({ id: message.id, result: { roots: [{ uri: pathToFileURL(this.#root).href }] } });
    } else if (message.method && message.id !== undefined) {
      this.#send({ id: message.id, result: {} });
    } else if (message.error) {
      this.#pending.get(message.id)?.reject(new Error(message.error.message));
    } else {
      this.#pending.get(message.id)?.resolve(message.result);
    }
  }

  #stopped(reason, silent = false) {
    for (const { reject } of this.#pending.values()) reject(Object.assign(new Error(reason), { silent }));
    this.close();
  }
}
